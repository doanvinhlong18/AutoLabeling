"""Pinned one-pass Sonnet wave with an operator checkpoint at 500 candidates."""

import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_decision_policy import (
    DECISION_POLICY_PIN,
    decision_sources,
)
from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.source import digest_file, read_only
from entity_matching.development_pilot.benchmark import _messages, _stage
from entity_matching.pilot_live import ADAPTER_VERSION, PilotHHTechProvider, execute_with_recovery

LAUNCH_PATH = Path("configs/annotation/silver_wave_1000.v1.json")
STAGE = "baseline_1"  # Shared one-pass checkpoint engine.
LABELS = ("match", "non_match", "unknown")


def _read(path):
    return json.loads(path.read_bytes())


def load_wave(launch):
    source = Path(launch["source"]).resolve()
    if digest_file(source / "manifest.json")["sha256"] != launch["source_manifest_sha256"]:
        raise ValueError("Wave source pin mismatch")
    manifest = _read(source / "manifest.json")
    if (
        launch["schema_version"] != "silver_wave_launch.v1"
        or manifest["schema_version"] != "silver_wave_sampling_draft.v2"
        or manifest["prepared"] != launch["candidates"]
        or manifest["held_out_record_overlap"] != 0
        or any(manifest["shortfall"].values())
    ):
        raise ValueError("Wave source does not meet the launch contract")
    for name in ("items.jsonl", "selection.json"):
        if digest_file(source / name) != manifest["artifacts"][name]:
            raise ValueError("Wave source artifact mismatch")
    with (source / "items.jsonl").open("rb") as stream:
        items = [PreparedWorkItem.model_validate_json(line) for line in stream]
    selection = _read(source / "selection.json")
    if (
        len(items) != launch["candidates"]
        or len(items) != len(selection)
        or any(item.purpose != "train" for item in items)
        or len({(i.pair.left.entity_id, i.pair.right.entity_id) for i in items}) != len(items)
        or len({i.pair.pair_id for i in items}) != len(items)
        or any(
            item.pair.pair_id != row["pair_id"]
            or type(row["passes_draft_gate"]) is not bool
            or not 0 < row["inclusion_probability"] <= 1
            for item, row in zip(items, selection, strict=True)
        )
    ):
        raise ValueError("Wave selection binding mismatch")
    return list(zip(items, selection, strict=True))


def _phases(root, launch, entries):
    split = launch["checkpoint_at"]
    if not 1 <= split <= 500 or not 1 <= len(entries) - split <= 500:
        raise ValueError("Wave requires two phases with at most 500 candidates each")
    return ((root / "phase-01", entries[:split]), (root / "phase-02", entries[split:]))


def _checkpoint(phase, pin):
    path = phase / "run" / f"{STAGE}.sqlite3"
    if not path.is_file():
        return {}, {}, False
    with closing(read_only(path)) as db:
        db.execute("BEGIN")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"binding", "results", "calls"} <= tables:
            return {}, {}, True
        binding = db.execute("SELECT pin FROM binding").fetchall()
        if binding == []:
            return {}, {}, True
        if binding != [(pin,)]:
            raise ValueError("Wave checkpoint binding mismatch")
        results = {key: json.loads(raw) for key, raw in db.execute("SELECT * FROM results")}
        calls = {
            key: (status, charged, reserved)
            for key, status, charged, reserved in db.execute(
                "SELECT item_sha256,status,charged_tokens,reserved_tokens FROM calls"
            )
        }
        if len(calls) != db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]:
            raise ValueError("Wave checkpoint has repeated paid attempts")
    return results, calls, True


def wave_status(phases, pin):
    report, detail = {}, {}
    for phase, entries in phases:
        results, calls, checkpoint = _checkpoint(phase, pin)
        allowed = {contract_sha256(item) for item, row in entries if row["passes_draft_gate"]}
        if not (results.keys() | calls.keys()) <= allowed:
            raise ValueError("Wave checkpoint includes out-of-phase evidence")
        counts = Counter()
        for result in results.values():
            proposal = result["proposal"]
            counts[proposal["label"] if proposal else "technical_failure"] += 1
        counts["filtered"] = len(entries) - len(allowed)
        report[phase.name] = {
            "candidates": len(entries),
            "processed": sum(counts.values()),
            "pending": len(allowed) - len(results),
            "counts": {key: counts[key] for key in (*LABELS, "filtered", "technical_failure")},
            "checkpoint": str(phase / "run" / f"{STAGE}.sqlite3") if checkpoint else None,
            "calls": len(calls),
            "accounted_tokens": sum(charge for _, charge, _ in calls.values()),
            "reserved_uncertain_tokens": sum(reserve for _, _, reserve in calls.values()),
            "unfinalized_intents": sum(
                status == "dispatch_intent" and key not in results
                for key, (status, _, _) in calls.items()
            ),
        }
        detail[phase.name] = (results, calls)
    return report, detail


def _pair_output(item, selection, position, aliases):
    record_ids, catalog_ids = aliases
    evidence = decision_sources(item)
    row = {
        "pair_id": f"W{position:04d}",
        "stratum": selection["stratum"],
        "retrieval_channel": selection["retrieval_channel"],
        "inclusion_probability": selection["inclusion_probability"],
    }
    for alias, side in (("L", "left"), ("R", "right")):
        name, unit = evidence[alias + "0"], evidence[alias + "1"]
        ref = name.record
        row[side] = {
            "record_id": record_ids.setdefault(ref.entity_id, f"R{len(record_ids) + 1:05d}"),
            "catalog_id": catalog_ids.setdefault(ref.scope_id, f"C{len(catalog_ids) + 1:05d}"),
            "name": name.text,
            "unit": unit.text,
            "unit_status": unit.status,
        }
    return row


def export_wave(root, phases, pin, launch):
    status, detail = wave_status(phases, pin)
    buckets = defaultdict(list)
    by_stratum, by_channel = defaultdict(Counter), defaultdict(Counter)
    aliases = ({}, {})
    position = 0
    for phase, entries in phases:
        results, calls = detail[phase.name]
        for item, selection in entries:
            position += 1
            key = contract_sha256(item)
            saved = results.get(key)
            proposal = saved["proposal"] if saved else None
            outcome = (
                "filtered"
                if not selection["passes_draft_gate"]
                else proposal["label"]
                if proposal
                else "technical_failure"
                if saved
                else "pending"
            )
            for counter in (
                by_stratum[selection["stratum"]],
                by_channel[selection["retrieval_channel"]],
            ):
                counter[outcome] += 1
                if key in calls:
                    _, charged, reserved = calls[key]
                    counter["calls"] += 1
                    counter["accounted_tokens"] += charged
                    counter["reserved_uncertain_tokens"] += reserved
            if outcome == "pending":
                continue
            row = _pair_output(item, selection, position, aliases)
            if proposal is not None:
                row.update(
                    label=outcome, label_source="sonnet", reason_code=proposal["reason_code"]
                )
                if outcome == "unknown":
                    row["unknown_cause"] = proposal["unknown_cause"]
            else:
                row["status"] = saved["status"] if saved else "filtered"
                if not saved:
                    row["reason"] = "draft_evidence_gate"
            buckets[outcome].append(row)
    complete = not any(phase["pending"] for phase in status.values())
    resolved = len(buckets["match"]) + len(buckets["non_match"])
    processed = sum(phase["processed"] for phase in status.values())
    metadata = {
        "schema_version": "silver_wave_export.v1",
        "dataset_tier": "silver",
        "acceptance_basis": launch["acceptance_basis"],
        "human_reference_status": launch["human_reference_status"],
        "wave_manifest_sha256": pin,
        "planned_candidates": launch["candidates"],
        "processed_candidates": processed,
        "resolved_coverage_on_processed": resolved / processed if processed else None,
        "complete": complete,
        "counts": {key: len(buckets[key]) for key in (*LABELS, "filtered", "technical_failure")},
    }
    for name, records in (
        ("resolved-machine.json", buckets["match"] + buckets["non_match"]),
        ("unknown-pool.json", buckets["unknown"]),
        ("excluded.json", buckets["filtered"] + buckets["technical_failure"]),
    ):
        atomic_json(root / name, {"metadata": metadata, "records": records})
    report = {
        **metadata,
        "phases": status,
        "by_stratum": by_stratum,
        "by_retrieval_channel": by_channel,
        "provider_adapter": ADAPTER_VERSION,
        "agent_calls": 0,
    }
    atomic_json(root / "report.json", report)
    return report


def _execute_phase(phase, entries, pin, provider):
    run_root = phase / "run"
    run_root.mkdir(parents=True, exist_ok=True)
    eligible = [
        (item, _messages(decision_sources(item)))
        for item, row in entries
        if row["passes_draft_gate"]
    ]

    def execute():
        results, usage, halt = _stage(
            run_root,
            STAGE,
            pin,
            eligible,
            provider,
            lambda _, done, total: print(
                f"{phase.name}: {done}/{total}", file=sys.stderr, flush=True
            ),
        )
        return {
            "status": "stopped" if halt or len(results) != len(eligible) else "completed",
            "phase": STAGE,
            "processed": len(results),
            "usage": usage,
        }

    return execute_with_recovery(phase, execute)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--continue", dest="continue_wave", action="store_true")
    args = parser.parse_args()
    if args.continue_wave and not args.live:
        parser.error("--continue requires --live")
    try:
        launch = _read(LAUNCH_PATH)
        root = Path(launch["output"]).resolve()
        if root.parent != Path("artifacts").resolve() or not root.name.startswith("silver-wave-"):
            raise ValueError("Wave must use its separate artifact directory")
        entries = load_wave(launch)
        phases = _phases(root, launch, entries)
        lock = root.with_name(root.name + ".lock")
        expected = {
            "schema_version": "silver_wave_job.v1",
            "launch": launch,
            "decision_policy_sha256": DECISION_POLICY_PIN,
            "provider_adapter": ADAPTER_VERSION,
            "model": "claude-sonnet-5-5",
            "max_calls_per_candidate": 1,
            "agent_mode": "off",
        }
        manifest_path = root / "manifest.json"
        if not manifest_path.is_file():
            with exclusive_run(lock):
                root.mkdir(exist_ok=True)
                if not manifest_path.exists():
                    atomic_json(manifest_path, expected)
        if _read(manifest_path) != expected:
            raise ValueError("Wave manifest differs from launch")
        pin = digest_file(manifest_path)["sha256"]
        if not args.live:
            status, _ = wave_status(phases, pin)
            print(
                json.dumps({"status": "offline_ready", "phases": status, "api_calls": 0}, indent=2)
            )
            return 0
        if not PilotHHTechProvider.role_credential_available("annotator"):
            print("Set API_KEY_LLM before running the wave.", file=sys.stderr)
            return 2
        with exclusive_run(lock):
            status, _ = wave_status(phases, pin)
            if args.continue_wave and status["phase-01"]["pending"]:
                print("Complete and inspect phase 1 before continuing.", file=sys.stderr)
                return 2
            phase, selected = phases[1 if args.continue_wave else 0]
            result = _execute_phase(phase, selected, pin, PilotHHTechProvider())
            report = export_wave(root, phases, pin, launch)
            result.update(
                wave_complete=report["complete"], output=str(root), counts=report["counts"]
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2 if result["status"] == "stopped" else 0
    except KeyboardInterrupt:
        print("Wave interrupted. Run the same command to resume.", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        print("Wave preflight or checkpoint verification failed.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
