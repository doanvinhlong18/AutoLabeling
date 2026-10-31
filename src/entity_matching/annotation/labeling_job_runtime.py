"""Sequential batches with one ledger, transactional global caps and bounded workers."""

import json
import os
import sqlite3
import threading
import time
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult
from entity_matching.annotation.labeling_decision_policy import validate_decision_checkpoint
from entity_matching.annotation.labeling_job_contracts import ResilientJobConfig
from entity_matching.annotation.labeling_job_setup import load_labeling_job
from entity_matching.annotation.labeling_observability import (
    SharedExtractionCache,
    execution_phase,
    observation_report,
    stage_report,
)
from entity_matching.annotation.labeling_parallel import run_parallel_pairs
from entity_matching.annotation.labeling_pipeline import LabelingPipelineError, exclusive_run
from entity_matching.annotation.labeling_runtime import CallLedger, StopLabeling
from entity_matching.annotation.model_provider import HHTechProvider
from entity_matching.catalog.source import digest_file


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


class JobReservationGuard:
    def __init__(self, root, config, *, deadline):
        self.root, self.config, self.deadline = Path(root), config, deadline
        self.stop_reason = None
        self.provider_streak = self.other_streak = 0
        self.cooldown_until = 0.0
        self.cooldown_lock = threading.Lock()

    def before_dispatch(self, stop_event):
        if not isinstance(self.config, ResilientJobConfig):
            return
        started = time.monotonic()
        while True:
            if stop_event is not None and stop_event.is_set():
                raise StopLabeling("batch_stopped", halt=True)
            if (self.root / "STOP").exists():
                self.halt("operator_stop")
            if time.monotonic() >= self.deadline:
                self.halt("job_time_cap")
            with self.cooldown_lock:
                remaining = self.cooldown_until - time.monotonic()
            if remaining <= 0:
                return time.monotonic() - started
            time.sleep(min(remaining, 0.1))

    def provider_error(self, db, status, kind):
        if not isinstance(self.config, ResilientJobConfig):
            return True
        fatal_kind = (
            "authentication"
            if status in {401, 403}
            else "billing"
            if status == 402
            else "invalid_request"
            if status in {400, 404, 405, 410, 413, 422}
            else kind
        )
        if fatal_kind in {
            "authentication",
            "billing",
            "invalid_request",
            "redirect",
            "response_too_large",
        }:
            self.stop_reason = "provider_" + fatal_kind
            return True
        count = db.execute("SELECT COUNT(*) FROM calls WHERE status='provider_error'").fetchone()[0]
        if count >= self.config.max_provider_errors:
            self.stop_reason = "provider_error_total_cap"
            return True
        with self.cooldown_lock:
            self.cooldown_until = max(
                self.cooldown_until, time.monotonic() + self.config.provider_cooldown_seconds
            )
        return False

    def pair_outcome(self, result):
        if not isinstance(self.config, ResilientJobConfig):
            return None
        if result.status == "review_ready":
            self.provider_streak = self.other_streak = 0
        elif result.reason == "provider_error":
            self.provider_streak += 1
            self.other_streak = 0
            if self.provider_streak >= self.config.max_consecutive_provider_errors:
                self.stop_reason = self.stop_reason or "provider_error_circuit_open"
                return True
        else:
            self.provider_streak = 0
            self.other_streak += 1
            return self.other_streak >= self.config.labeler.max_consecutive_failures
        return False

    def halt(self, code):
        self.stop_reason = self.stop_reason or (
            "budget_exhausted"
            if code in {"job_budget_exhausted", "batch_budget_exhausted"}
            else code
        )
        raise StopLabeling(code, halt=True)

    def check(self, db, item_sha, reserved, turn_attempt, timeout):
        if (self.root / "STOP").exists():
            self.halt("operator_stop")
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            self.halt("job_time_cap")
        calls, tokens, retries = db.execute(
            "SELECT COUNT(*),COALESCE(SUM(reserved_tokens+charged_tokens),0),"
            "COALESCE(SUM(stage_call_index>1),0) FROM calls"
        ).fetchone()
        cfg = self.config
        if (
            calls >= cfg.max_calls
            or tokens + reserved > cfg.max_total_tokens
            or (
                (
                    turn_attempt > 1
                    or db.execute(
                        "SELECT COUNT(*) FROM calls WHERE item_sha256=?", (item_sha,)
                    ).fetchone()[0]
                    > 0
                )
                and retries >= cfg.max_retry_calls
            )
        ):
            self.halt("job_budget_exhausted")
        batch_id = db.execute(
            "SELECT batch_id FROM job_items WHERE item_sha256=?", (item_sha,)
        ).fetchone()
        if batch_id is None:
            raise StopLabeling("execution_binding_invalid", halt=True)
        n, consumed = db.execute(
            "SELECT COUNT(*),COALESCE(SUM(c.reserved_tokens+c.charged_tokens),0) "
            "FROM calls c JOIN job_items j ON c.item_sha256=j.item_sha256 WHERE j.batch_id=?",
            (batch_id[0],),
        ).fetchone()
        if n >= cfg.labeler.max_calls or consumed + reserved > cfg.labeler.max_total_tokens:
            self.halt("batch_budget_exhausted")
        return min(timeout, remaining)


def _initialize_job(db, batches, config, manifest_pin):
    db.executescript("""CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT);
        CREATE TABLE IF NOT EXISTS pairs(item_sha256 TEXT PRIMARY KEY,status TEXT,result TEXT);
        CREATE TABLE IF NOT EXISTS job_items(item_sha256 TEXT PRIMARY KEY,batch_id INTEGER,position INTEGER UNIQUE);
        CREATE TABLE IF NOT EXISTS job_phases(seq INTEGER PRIMARY KEY,started_at TEXT,elapsed_seconds REAL);""")
    db.execute("CREATE INDEX IF NOT EXISTS job_items_batch ON job_items(batch_id)")
    found = db.execute("SELECT value FROM meta WHERE key='job_manifest'").fetchone()
    if found and found[0] != manifest_pin:
        raise LabelingPipelineError("Job checkpoint differs from setup")
    expected = []
    for batch_id, batch in enumerate(batches):
        for item in batch.items:
            expected.append((contract_sha256(item), batch_id, len(expected)))
    if not found:
        with db:
            db.execute("INSERT INTO meta VALUES('job_manifest',?)", (manifest_pin,))
            db.execute("INSERT INTO meta VALUES('created_at',?)", (datetime.now(UTC).isoformat(),))
            for sha, batch_id, position in expected:
                db.execute("INSERT INTO job_items VALUES(?,?,?)", (sha, batch_id, position))
                db.execute("INSERT INTO pairs VALUES(?,'pending',NULL)", (sha,))
    actual = list(
        db.execute("SELECT item_sha256,batch_id,position FROM job_items ORDER BY position")
    )
    if actual != expected:
        raise LabelingPipelineError("Job checkpoint items differ from setup")
    items = {contract_sha256(i): i for batch in batches for i in batch.items}
    rows = list(db.execute("SELECT item_sha256,status,result FROM pairs"))
    if {r[0] for r in rows} != set(items):
        raise LabelingPipelineError("Job checkpoint identities differ from setup")
    for sha, status, raw in rows:
        if status not in {"pending", "in_flight", "review_ready", "failed", "interrupted"}:
            raise LabelingPipelineError("Invalid job checkpoint state")
        if raw is None:
            if status not in {"pending", "in_flight"}:
                raise LabelingPipelineError("Missing committed job result")
        else:
            result = SourceLabelingResult.model_validate_json(raw)
            if result.status != status or result.reviewer_status != "not_requested":
                raise LabelingPipelineError("Job checkpoint result state drift")
            validate_decision_checkpoint(result, items[sha], config.labeler.decision_policy_sha256)
    # Uncertain network intentions stay reserved and are never auto-replayed.
    with db:
        for sha, status, _raw in rows:
            if status == "in_flight":
                result = SourceLabelingResult(
                    item_sha256=sha, execution_status="interrupted", error_code="ambiguous_dispatch"
                )
                db.execute(
                    "UPDATE pairs SET status='interrupted',result=? WHERE item_sha256=?",
                    (result.model_dump_json(), sha),
                )
        # For a killed process, charge wall time INCLUDING downtime conservatively;
        # clean pauses charge measured processing only. This is time budget, not billing.
        for seq, started in db.execute(
            "SELECT seq,started_at FROM job_phases WHERE elapsed_seconds IS NULL"
        ):
            elapsed = max(
                0.0, (datetime.now(UTC) - datetime.fromisoformat(started)).total_seconds()
            )
            db.execute("UPDATE job_phases SET elapsed_seconds=? WHERE seq=?", (elapsed, seq))


def _export_job(
    root,
    db,
    batches,
    config,
    ledger,
    manifest_pin,
    stop_reason,
    *,
    snapshot_cache=None,
    changed_batches=None,
):
    root = Path(root)
    rows = list(
        db.execute(
            "SELECT j.batch_id,j.position,p.item_sha256,p.status,p.result FROM job_items j "
            "JOIN pairs p ON j.item_sha256=p.item_sha256 ORDER BY j.position"
        )
    )
    counts, labels, batch_reports = Counter(), Counter(), []
    snapshot_cache = snapshot_cache if snapshot_cache is not None else {}
    (root / "results").mkdir(exist_ok=True)
    for batch_id in range(len(batches)):
        subset = [r for r in rows if r[0] == batch_id]
        values = []
        for _, _, sha, status, raw in subset:
            counts[status] += 1
            result = json.loads(raw) if raw is not None else None
            values.append({"item_sha256": sha, "scheduler_status": status, "result": result})
            if result and result["execution_status"] == "complete":
                labels[result["chosen_machine_label"]] += 1
        name = f"batch-{batch_id:05d}"
        if changed_batches is None or batch_id in changed_batches or batch_id not in snapshot_cache:
            body = json.dumps(values, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            filename = name + "-" + text_sha256(body) + ".json"
            path = root / "results" / filename
            expected = {"sha256": text_sha256(body), "bytes": len(body.encode("utf-8"))}
            if path.exists():
                if digest_file(path) != expected:
                    raise LabelingPipelineError("Job immutable export artifact drift")
            else:
                atomic_json(path, values)
            snapshot_cache[batch_id] = {"artifact": expected, "file": "results/" + filename}
        batch_reports.append(
            {"id": name, "states": dict(Counter(r[3] for r in subset)), **snapshot_cache[batch_id]}
        )
    used = db.execute("SELECT COALESCE(SUM(elapsed_seconds),0) FROM job_phases").fetchone()[0]
    errors = Counter(
        json.loads(r[4])["error_code"] for r in rows if r[3] in {"failed", "interrupted"} and r[4]
    )
    usage = ledger.report()
    if usage["agent"]["calls"]:
        raise LabelingPipelineError("Unexpected Agent calls in labeler-only job")
    retry_calls = db.execute("SELECT COUNT(*) FROM calls WHERE stage_call_index>1").fetchone()[0]
    report = {
        "schema_version": "candidate_labeling_job_report.v1",
        "job_id": config.job_id,
        "job_manifest_sha256": manifest_pin,
        "input_pairs": len(rows),
        "states": dict(counts),
        "final_labels": dict(labels),
        "failure_reasons": dict(errors),
        "labelled": counts["review_ready"],
        "attempted_pairs": db.execute("SELECT COUNT(DISTINCT item_sha256) FROM calls").fetchone()[
            0
        ],
        "remaining_pairs": counts["pending"] + counts["in_flight"],
        "status": "MACHINE_PROCESSING_COMPLETE"
        if counts["review_ready"] == len(rows)
        else "INCOMPLETE",
        "stop_reason": stop_reason,
        "role_usage": usage,
        "retry_calls": retry_calls,
        "provider_error_kinds": dict(
            db.execute(
                "SELECT COALESCE(provider_error_kind,'legacy_unclassified'),COUNT(*) FROM calls WHERE status='provider_error' GROUP BY provider_error_kind"
            )
        ),
        "provider_recovery_attempts": db.execute(
            "SELECT COUNT(*) FROM provider_recoveries"
        ).fetchone()[0]
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='provider_recoveries'").fetchone()
        else 0,
        "processing_seconds": used,
        "timing": observation_report(db),
        "stage_metrics": {
            "annotator": stage_report(db, len(rows))["annotator"],
            "agent": {"mode": "off"},
        },
        "caps": {
            k: getattr(config, k)
            for k in (
                "max_calls",
                "max_total_tokens",
                "max_retry_calls",
                "max_processing_seconds",
                "workers",
            )
        },
        "reviewer_mode": "off",
        "human_reviewed_pairs": 0,
        "gold_pairs": 0,
        "label_accuracy": "NOT_EVALUATED_NO_HUMAN_REFERENCE",
        "cost_vnd": None,
        "billing": "external_meter_only",
        "batches": batch_reports,
        "http_status_counts": {
            str(k): v
            for k, v in db.execute(
                "SELECT http_status,COUNT(*) FROM calls WHERE http_status IS NOT NULL GROUP BY http_status"
            )
        },
        "resume": {
            "command": "run-labeling-job",
            "job_manifest_sha256": manifest_pin,
            "requires_explicit_live": config.labeler.provider == "hhtech",
            "stop_marker_present": (root / "STOP").exists(),
        },
    }
    atomic_json(root / "report.json", report)
    return report


def run_labeling_job(
    directory,
    expected_manifest_sha256,
    *,
    live=False,
    provider=None,
    max_new_pairs=None,
    clear_stop=False,
    recover_provider_failures=False,
    progress=None,
):
    config, batches, manifest = load_labeling_job(directory, expected_manifest_sha256)
    if max_new_pairs is not None and (
        type(max_new_pairs) is not int or not 1 <= max_new_pairs <= config.expected_pairs
    ):
        raise LabelingPipelineError("Invalid job pair limit")
    if config.labeler.provider == "hhtech":
        if not live or provider is not None:
            raise LabelingPipelineError("Job live execution requires explicit built-in provider")
        if not HHTechProvider.role_credential_available("annotator"):
            raise LabelingPipelineError("Required job credential unavailable")
        provider = HHTechProvider()
    elif (
        live
        or provider is None
        or provider.name != "fixture"
        or any(b.data_kind != "fabricated" for b in batches)
    ):
        raise LabelingPipelineError("Fixture job requires fabricated offline input")
    root = Path(directory) / "run"
    with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3", timeout=30)) as db:
        ledger = CallLedger(db, config.labeler)
        _initialize_job(db, batches, config, expected_manifest_sha256)
        if recover_provider_failures:
            from entity_matching.annotation.labeling_job_recovery import queue_provider_recovery

            queue_provider_recovery(db, config)
        if clear_stop and (root / "STOP").exists():
            (root / "STOP").unlink()
        used = db.execute("SELECT COALESCE(SUM(elapsed_seconds),0) FROM job_phases").fetchone()[0]
        start = time.monotonic()
        guard = JobReservationGuard(
            root, config, deadline=start + max(0, config.max_processing_seconds - used)
        )
        cache = SharedExtractionCache()
        reason, processed = None, 0
        snapshot_cache = {}
        with db:
            phase = db.execute(
                "INSERT INTO job_phases(started_at) VALUES(?)", (datetime.now(UTC).isoformat(),)
            ).lastrowid
        try:
            with execution_phase(db, workers=config.workers, cache=cache):
                for pass_id in range(2 if recover_provider_failures else 1):
                    for batch_id, batch in enumerate(batches):
                        pending = sum(
                            db.execute(
                                "SELECT status FROM pairs WHERE item_sha256=?",
                                (contract_sha256(i),),
                            ).fetchone()[0]
                            == "pending"
                            for i in batch.items
                        )
                        if not pending:
                            continue
                        if (root / "STOP").exists():
                            reason = "operator_stop"
                            break
                        if time.monotonic() >= guard.deadline:
                            reason = "job_time_cap"
                            break
                        if max_new_pairs is not None and processed >= max_new_pairs:
                            reason = "operator_pair_limit"
                            break
                        limit = (
                            min(pending, max_new_pairs - processed)
                            if max_new_pairs is not None
                            else pending
                        )
                        reason = run_parallel_pairs(
                            root,
                            db,
                            batch,
                            config.labeler,
                            provider,
                            workers=config.workers,
                            max_new_pairs=limit,
                            cache=cache,
                            reservation_guard=guard,
                        )
                        processed += limit
                        current = _export_job(
                            root,
                            db,
                            batches,
                            config,
                            ledger,
                            expected_manifest_sha256,
                            reason,
                            snapshot_cache=snapshot_cache,
                            changed_batches={batch_id},
                        )
                        if progress is not None:
                            progress(
                                {
                                    "pass": pass_id + 1,
                                    "batch": batch_id + 1,
                                    "batches": len(batches),
                                    "labelled": current["labelled"],
                                    "failed": sum(
                                        current["states"].get(k, 0)
                                        for k in ("failed", "interrupted")
                                    ),
                                    "pending": current["remaining_pairs"],
                                    "calls": current["role_usage"]["annotator"]["calls"],
                                }
                            )
                        if reason is not None and reason != "operator_pair_limit":
                            break
                        reason = None
                    if max_new_pairs is not None and processed >= max_new_pairs:
                        if db.execute(
                            "SELECT COUNT(*) FROM pairs WHERE status='pending'"
                        ).fetchone()[0]:
                            reason = reason or "operator_pair_limit"
                        break
                    if reason is not None or not recover_provider_failures or pass_id > 0:
                        break
                    if not queue_provider_recovery(db, config):
                        break
        except KeyboardInterrupt:
            reason = "operator_interrupt"
        finally:
            with db:
                db.execute(
                    "UPDATE job_phases SET elapsed_seconds=? WHERE seq=?",
                    (time.monotonic() - start, phase),
                )
            report = _export_job(
                root, db, batches, config, ledger, expected_manifest_sha256, reason
            )
            from entity_matching.annotation.labeling_job_review import write_job_review

            ui = write_job_review(
                root,
                db,
                batches,
                config,
                manifest.get("review_origin_sha256", expected_manifest_sha256),
            )
            report.update(ui)
            report["human_reviewed_pairs"] = ui["human_review"]["reviewed_by_at_least_one"]
            atomic_json(root / "report.json", report)
        return report
