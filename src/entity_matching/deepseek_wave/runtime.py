"""Durable single-pass execution and silver export for the pinned DeepSeek wave."""

import json
import sqlite3
import time
from collections import Counter, defaultdict, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.source import digest_file
from entity_matching.deepseek_wave import provider, sampling
from entity_matching.development_pilot import benchmark

LEDGER = "checkpoint.sqlite3"
BINARY = {"match", "non_match"}


def load_source(launch):
    root = Path(launch["source"])
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    if (
        manifest["schema_version"] != sampling.SCHEMA
        or manifest["launch"] != launch
        or manifest["stratum_selected"] != launch["quotas"]
        or manifest["previous_pair_overlap"] != 0
        or manifest["protected_record_overlap"] != 0
    ):
        raise ValueError("Candidate frame does not match launch")
    for name in ("items.jsonl", "selection.json", "targeted-frames.jsonl"):
        if digest_file(root / name) != manifest["artifacts"][name]:
            raise ValueError("Candidate source digest mismatch")
    selection = json.loads((root / "selection.json").read_bytes())
    with (root / "items.jsonl").open("rb") as stream:
        items = [PreparedWorkItem.model_validate_json(line) for line in stream]
    entries = list(zip(items, selection, strict=True))
    if (
        len(entries) != sum(launch["quotas"].values())
        or len({item.pair.pair_id for item in items}) != len(entries)
        or len({frozenset((item.pair.left.entity_id, item.pair.right.entity_id)) for item in items})
        != len(entries)
        or any(
            item.purpose != "train"
            or item.pair.pair_id != row["pair_id"]
            or type(row["passes_evidence_gate"]) is not bool
            or not 0 < row["inclusion_probability"] <= 1
            for item, row in entries
        )
    ):
        raise ValueError("Candidate selection binding mismatch")
    return entries, {
        "schema_version": "deepseek_silver_checkpoint.v1",
        "launch": launch,
        "source_sha256": digest_file(manifest_path)["sha256"],
        "model": provider.MODEL,
        "policy": provider.DECISION_POLICY_PIN,
        "adapter_sha256": digest_file(Path(provider.__file__))["sha256"],
        "prompt_module_sha256": digest_file(Path(benchmark.__file__))["sha256"],
        "agent": False,
        "dataset_tier": "silver",
    }


def initialize(root, entries, binding):
    with closing(sqlite3.connect(root / LEDGER)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS binding (config TEXT NOT NULL)")
        db.execute(
            """CREATE TABLE IF NOT EXISTS pairs (
                position INTEGER PRIMARY KEY, state TEXT NOT NULL,
                budget INTEGER NOT NULL DEFAULT 0, attempted INTEGER NOT NULL DEFAULT 0,
                result TEXT
            )"""
        )
        if db.execute("SELECT COUNT(*) FROM binding").fetchone()[0] == 0:
            if db.execute("SELECT COUNT(*) FROM pairs").fetchone()[0]:
                raise ValueError("Unbound checkpoint contains work")
            db.execute("INSERT INTO binding VALUES (?)", (json.dumps(binding, sort_keys=True),))
            db.executemany(
                "INSERT INTO pairs (position, state) VALUES (?, ?)",
                (
                    (pos, "pending" if row["passes_evidence_gate"] else "filtered")
                    for pos, (_, row) in enumerate(entries, 1)
                ),
            )


def validate_checkpoint(db, binding, count):
    if db.execute("SELECT config FROM binding").fetchall() != [
        (json.dumps(binding, sort_keys=True),)
    ] or db.execute("SELECT COUNT(*), MIN(position), MAX(position) FROM pairs").fetchone() != (
        count,
        1,
        count,
    ):
        raise ValueError("Checkpoint binding mismatch")


def _report(db, checkpoint):
    counts = dict(db.execute("SELECT state, COUNT(*) FROM pairs GROUP BY state"))
    first = dict(
        db.execute(
            "SELECT state, COUNT(*) FROM pairs WHERE position <= ? GROUP BY state", (checkpoint,)
        )
    )
    calls, accounted, uncertain, request_seconds = db.execute(
        """SELECT SUM(attempted),
            SUM(CASE WHEN json_extract(result, '$.usage_accounted') = 1 THEN budget ELSE 0 END),
            SUM(CASE WHEN COALESCE(json_extract(result, '$.usage_accounted'), 0) = 0
                THEN budget ELSE 0 END),
            SUM(COALESCE(json_extract(result, '$.elapsed_seconds'), 0)) FROM pairs"""
    ).fetchone()
    return {
        "counts": counts,
        "first_phase_complete": first.get("pending", 0) + first.get("in_flight", 0) == 0,
        "first_phase_counts": first,
        "calls_dispatched": calls,
        "accounted_tokens": accounted,
        "reserved_uncertain_tokens": uncertain,
        "total_request_seconds": round(request_seconds, 3),
    }


def _save(db, pos, result, budget):
    prompt, output = result.get("input_tokens"), result.get("output_tokens")
    measured = prompt is not None and output is not None
    truncated = (
        result["status"] == "incomplete_response" and result.get("finish_reason") == "length"
    )
    # A truncated reply can report extra tokens without exceeding its reservation.
    bad_usage = measured and (
        prompt + output > budget or (output > provider.OUTPUT_LIMIT and not truncated)
    )
    proposal = result["proposal"]
    state = proposal["label"] if proposal else "technical_failure"
    usage_accounted = measured and not bad_usage
    with db:
        db.execute(
            "UPDATE pairs SET state=?, result=?, budget=? WHERE position=?",
            (
                state,
                json.dumps(result | {"usage_accounted": usage_accounted}, ensure_ascii=False),
                prompt + output if usage_accounted else budget,
                pos,
            ),
        )
    return bad_usage, prompt + output if usage_accounted else budget


def execute(db, root, entries, launch, key, *, continuing, send=provider.request, progress=print):
    checkpoint = launch["checkpoint_at"]
    if (
        continuing
        and db.execute(
            "SELECT 1 FROM pairs WHERE position <= ? AND state='pending' LIMIT 1", (checkpoint,)
        ).fetchone()
    ):
        raise ValueError("Run the first phase before continuing")
    limit = len(entries) if continuing else checkpoint
    if (root / "STOP").exists():
        return "operator_stop"
    with db:
        db.execute("UPDATE pairs SET state='interrupted' WHERE state='in_flight'")
    positions = iter(
        row[0]
        for row in db.execute(
            "SELECT position FROM pairs WHERE position <= ? AND state='pending' ORDER BY position",
            (limit,),
        ).fetchall()
    )
    booked = db.execute("SELECT SUM(budget) FROM pairs").fetchone()[0]
    pending, halt = {}, None
    finished, consecutive = 0, 0
    failures = deque(maxlen=50 if continuing else None)
    heartbeat = time.monotonic()
    pos = next(positions, None)
    with ThreadPoolExecutor(max_workers=launch["workers"]) as pool:
        while pos is not None or pending:
            if (root / "STOP").exists():
                halt = halt or "operator_stop"
            while pos is not None and len(pending) < launch["workers"] and halt is None:
                item, _ = entries[pos - 1]
                request = provider.payload(item)
                size = len(json.dumps(request, ensure_ascii=False).encode())
                if size > 12_000:
                    _save(db, pos, {"status": "request_too_large", "proposal": None}, 0)
                    halt = "request_too_large"
                    break
                budget = size + 4096 + provider.OUTPUT_LIMIT
                if booked + budget > launch["max_total_tokens"]:
                    halt = "token_cap"
                    break
                with db:
                    db.execute(
                        "UPDATE pairs SET state='in_flight', budget=?, attempted=1 WHERE position=?",
                        (budget, pos),
                    )
                booked += budget
                pending[pool.submit(send, item, request, key)] = (pos, budget)
                pos = next(positions, None)
            if not pending:
                break
            done, _ = wait(pending, timeout=15, return_when=FIRST_COMPLETED)
            for future in done:
                position, budget = pending.pop(future)
                result = future.result()
                bad_usage, actual_budget = _save(db, position, result, budget)
                booked -= budget - actual_budget
                finished += 1
                failed = result["status"] != "accepted"
                failures.append(failed)
                counts_toward_streak = failed and (
                    not continuing or result["status"] == "provider_error"
                )
                consecutive = consecutive + 1 if counts_toward_streak else 0
                if (
                    bad_usage
                    or result["status"] == "model_mismatch"
                    or result.get("http_status") in (400, 401, 402, 403, 404, 429)
                ):
                    halt = halt or "provider_or_usage_guard"
                elif consecutive >= 5 or sum(failures) >= 20:
                    halt = halt or "technical_failure_guard"
            if time.monotonic() - heartbeat >= 15:
                progress(f"Finished this session: {finished} | in flight: {len(pending)}")
                heartbeat = time.monotonic()
    return halt or ("wave_complete" if continuing else "checkpoint_500")


def export(root, db, entries, binding):
    buckets = defaultdict(list)
    strata, channels, errors = defaultdict(Counter), defaultdict(Counter), Counter()
    id_prefix = binding["launch"].get("export_id_prefix", "")
    refs = [ref for item, _ in entries for ref in (item.pair.left, item.pair.right)]
    record_ids = {
        key: f"{id_prefix}R{index:05d}"
        for index, key in enumerate(sorted({r.entity_id for r in refs}), 1)
    }
    catalog_ids = {
        key: f"{id_prefix}C{index:05d}"
        for index, key in enumerate(sorted({r.scope_id for r in refs}), 1)
    }
    for pos, state, attempted, budget, raw in db.execute(
        "SELECT position, state, attempted, budget, result FROM pairs ORDER BY position"
    ):
        item, selection = entries[pos - 1]
        for counts in (strata[selection["stratum"]], channels[selection["retrieval_channel"]]):
            counts[state] += 1
            counts["calls_dispatched"] += attempted
            counts["budget_tokens"] += budget
        if state in ("pending", "in_flight"):
            continue
        row = {
            "pair_id": f"{id_prefix}W{pos:05d}",
            "stratum": selection["stratum"],
            "retrieval_channel": selection["retrieval_channel"],
            "inclusion_probability": selection["inclusion_probability"],
        }
        sources = provider.decision_sources(item)
        for prefix, side in (("L", "left"), ("R", "right")):
            name, unit = sources[prefix + "0"], sources[prefix + "1"]
            row[side] = {
                "record_id": record_ids[name.record.entity_id],
                "catalog_id": catalog_ids[name.record.scope_id],
                "name": name.text,
                "unit": unit.text,
                "unit_status": unit.status,
            }
        result = json.loads(raw) if raw else {}
        proposal = result.get("proposal")
        if proposal:
            row.update(
                label=state, reason_code=proposal["reason_code"], label_source=provider.MODEL
            )
            if state == "unknown":
                row["unknown_cause"] = proposal["unknown_cause"]
            buckets["resolved" if state in BINARY else "unknown"].append(row)
        else:
            row["status"] = result.get("status", state)
            if result.get("error_kind"):
                row["error_kind"] = result["error_kind"]
            if result.get("http_status") is not None:
                row["http_status"] = result["http_status"]
            errors[
                f"{row['status']}:{row['http_status']}" if "http_status" in row else row["status"]
            ] += 1
            buckets["excluded"].append(row)
    status = _report(db, binding["launch"]["checkpoint_at"])
    counts = status["counts"]
    accepted = sum(counts.get(label, 0) for label in (*BINARY, "unknown"))
    summary = status | {
        "dataset_tier": "silver",
        "model": binding["model"],
        "source_sha256": binding["source_sha256"],
        "planned_candidates": len(entries),
        "sampling_probability_basis": "within_frame_conditional",
        "resolved": len(buckets["resolved"]),
        "unknown_rate_on_accepted": counts.get("unknown", 0) / accepted if accepted else None,
        "by_stratum": strata,
        "by_channel": channels,
        "exclusion_reasons": errors,
    }
    for name, key in (
        ("resolved-machine.json", "resolved"),
        ("unknown-pool.json", "unknown"),
        ("excluded.json", "excluded"),
    ):
        atomic_json(root / name, {"dataset_tier": "silver", "records": buckets[key]})
    atomic_json(root / "summary.json", summary)
    return summary
