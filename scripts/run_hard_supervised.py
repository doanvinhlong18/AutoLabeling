"""Explicit, bounded recovery of the unchanged campaign; metadata-only reporting."""

import argparse
import ctypes
import json
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.catalog_choice import ChoiceBatch
from entity_matching.annotation.catalog_choice_overnight import OvernightPolicy, run_overnight
from entity_matching.annotation.catalog_choice_provider import DeepSeekTeacherProvider
from entity_matching.annotation.catalog_choice_run import DB_NAME, run_teacher
from entity_matching.annotation.catalog_choice_teacher import TeacherPolicy
from entity_matching.annotation.catalog_hard_campaign import export_hard_run, validate_hard_campaign
from entity_matching.annotation.labeling_pipeline import exclusive_run

ROOT = Path("artifacts/catalog-hard5-remaining-2026-11-21")
RUN = ROOT / "teacher-run"
RECOVERY = ROOT / "validation-recovery.json"


def write(path, value):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def ledger():
    with sqlite3.connect((RUN / DB_NAME).resolve().as_uri() + "?mode=ro", uri=True) as db:
        counts = dict(db.execute("select status,count(*) from attempts group by status"))
    return counts


def start_quality_recovery(batch_hash):
    status = json.loads((RUN / "progress.json").read_bytes())
    if status.get("stop_reason") != "invalid_response_window":
        raise ValueError("Quality recovery requires a recorded validation-window stop")
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    backup = RUN / "checkpoints" / f"before-quality-recovery-{stamp}.sqlite3"
    backup.parent.mkdir(exist_ok=True)
    with exclusive_run(RUN), sqlite3.connect(RUN / DB_NAME) as db:
        boundary = db.execute("select coalesce(max(rowid),0) from attempts").fetchone()[0]
        with sqlite3.connect(backup) as target:
            db.backup(target)
            if target.execute("pragma quick_check").fetchone()[0] != "ok":
                raise ValueError("Recovery checkpoint verification failed")
    previous = json.loads(RECOVERY.read_bytes())
    if previous["batch_sha256"] != batch_hash:
        raise ValueError("Recovery batch mismatch")
    history = ROOT / f"validation-recovery-{stamp}.json"
    write(history, previous)
    epoch = {
        "batch_sha256": batch_hash,
        "after_rowid": boundary,
        "state": "probe_pending",
        "created_utc": datetime.now(UTC).isoformat(),
        "reason": "explicit_operator_quality_recovery",
        "checkpoint": str(backup),
        "previous_epoch": str(history),
        "quality_limit": 15,
        "quality_window": 50,
        "probe_calls": 10,
        "probe_min_accepted": 8,
    }
    write(RECOVERY, epoch)
    return epoch


def main(*, resume=False, workers=20, recover_quality_stop=False, first_pass=False):
    if type(workers) is not int or not 1 <= workers <= 100:
        raise ValueError("Worker count must be between 1 and 100")
    if recover_quality_stop and not resume:
        raise ValueError("Quality recovery requires explicit resume")
    if first_pass and recover_quality_stop:
        raise ValueError("Choose first-pass continuation or quality recovery")
    policy = TeacherPolicy.model_validate_json(
        Path("configs/annotation/catalog_choice_hard5.v2.json").read_bytes()
    )
    _, campaign = validate_hard_campaign(ROOT, policy)
    batch = ChoiceBatch.model_validate_json((ROOT / "batch.json").read_bytes())
    provider = DeepSeekTeacherProvider()
    if not provider.credential_available():
        raise ValueError("Credential unavailable")
    budget = campaign["source"]["new_call_budget"]
    old = Path(campaign["source"]["source_directory"]) / "teacher-run"
    with exclusive_run(ROOT / "recovery-supervisor"), exclusive_run(old):
        marker = RUN / "PAUSE_REQUESTED.json"
        if marker.exists():
            if not resume:
                raise ValueError("Explicit resume required")
            with exclusive_run(RUN):
                marker.unlink()
        if RECOVERY.exists():
            epoch = json.loads(RECOVERY.read_bytes())
            if epoch["batch_sha256"] != campaign["batch_sha256"]:
                raise ValueError("Recovery batch mismatch")
            if epoch["state"] != "probe_passed" and not first_pass:
                raise ValueError("Recovery requires investigation")
            if recover_quality_stop:
                epoch = start_quality_recovery(campaign["batch_sha256"])
        else:
            status = json.loads((RUN / "progress.json").read_bytes())
            if status.get("stop_reason") != "invalid_response_window":
                raise ValueError("Not a validation stop")
            backup = RUN / "checkpoints" / "before-validation-recovery.sqlite3"
            backup.parent.mkdir(exist_ok=True)
            with exclusive_run(RUN), sqlite3.connect(RUN / DB_NAME) as db:
                boundary = db.execute("select coalesce(max(rowid),0) from attempts").fetchone()[0]
                with sqlite3.connect(backup) as target:
                    db.backup(target)
                    if target.execute("pragma quick_check").fetchone()[0] != "ok":
                        raise ValueError("Checkpoint verification failed")
            epoch = {
                "batch_sha256": campaign["batch_sha256"],
                "after_rowid": boundary,
                "state": "probe_pending",
                "created_utc": datetime.now(UTC).isoformat(),
                "reason": "user_authorized_resume_after_quality_stop",
                "quality_limit": 15,
                "quality_window": 50,
                "probe_calls": 10,
                "probe_min_accepted": 8,
            }
            write(RECOVERY, epoch)

        if first_pass:
            stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
            write(
                ROOT / f"first-pass-session-{stamp}.json",
                {
                    "schema_version": "catalog_first_pass_operation.v1",
                    "batch_sha256": campaign["batch_sha256"],
                    "workers": workers,
                    "created_utc": datetime.now(UTC).isoformat(),
                    "continue_on_label_errors": True,
                    "retry_attempted_tasks": False,
                    "call_budget": budget,
                },
            )

        started = time.monotonic()
        last_console = 0.0

        def progress(update):
            nonlocal last_console
            counts = update.get("attempts", {})
            row = {
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "target_queries": budget,
                "phase": "labeling",
                **update,
                "session_elapsed_seconds": round(time.monotonic() - started, 1),
                "continue_on_label_errors": first_pass,
            }
            if counts:
                row["completed_total"] = sum(v for k, v in counts.items() if k != "in_flight")
                row["remaining_unsent"] = budget - sum(counts.values())
                row["uncertain_requests"] = 20
            write(RUN / "progress.json", row)
            with (RUN / "events.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(row) + "\n")
            now = time.monotonic()
            if now - last_console >= 30 or update.get("in_flight") == 0:
                last_console = now
                print(json.dumps({"progress": row}), flush=True)

        settings = {
            "model": provider.model,
            "call_budget": budget,
            "max_output_tokens": 16384,
            "on_progress": progress,
            "validation_after_rowid": epoch["after_rowid"],
        }
        if first_pass:
            settings["continue_on_label_errors"] = True
        print(
            "Resuming unsent queries; progress refreshes at least every 30 seconds when active.",
            flush=True,
        )
        if epoch["state"] == "probe_pending" and not first_pass:
            before = ledger()
            result = run_teacher(
                batch,
                policy,
                RUN,
                provider,
                max_calls=10,
                concurrency=5,
                invalid_window_limit=15,
                **settings,
            )
            accepted = result["attempts"].get("accepted", 0) - before.get("accepted", 0)
            epoch["probe_accepted"] = accepted
            epoch["probe_stop_reason"] = result["stop_reason"]
            passed = accepted >= 8 and result["stop_reason"] is None
            epoch["state"] = "probe_passed" if passed else "probe_failed"
            write(RECOVERY, epoch)
            print(json.dumps({"recovery_probe": epoch}), flush=True)
            if not passed:
                progress(
                    {
                        **result,
                        "phase": "stopped",
                        "stop_reason": "recovery_probe_failed",
                        "in_flight": 0,
                    }
                )
                return 1
        operating = OvernightPolicy.model_validate_json(
            Path("configs/annotation/catalog_choice_overnight.v1.json").read_bytes()
        )
        print(f"Recovery verified; continuing unsent queries with {workers} workers.", flush=True)
        result = run_overnight(
            batch,
            policy,
            RUN,
            provider,
            overnight_policy=operating,
            concurrency=workers,
            max_calls=budget,
            **settings,
        )
        phase = "stopped" if result["stop_reason"] else "completed_with_errors"
        if result["stop_reason"] == "paused_by_user":
            phase = "paused"
        progress({**result, "phase": phase, "in_flight": 0})
        print(json.dumps({"result": result}), flush=True)
        print(json.dumps({"export": export_hard_run(ROOT, policy)}), flush=True)
        if first_pass:
            with sqlite3.connect((RUN / DB_NAME).resolve().as_uri() + "?mode=ro", uri=True) as db:
                errors = [
                    {
                        "task_id": task,
                        "status": status,
                        "retry_state": "reconcile_before_retry"
                        if status == "in_flight"
                        else "pending_second_pass",
                    }
                    for task, status in db.execute(
                        "SELECT task_id,status FROM attempts WHERE status<>'accepted' ORDER BY rowid"
                    )
                ]
            write(
                ROOT / "second-pass-errors.json",
                {
                    "schema_version": "catalog_second_pass_queue.v1",
                    "batch_sha256": campaign["batch_sha256"],
                    "automatically_retried": False,
                    "queries": errors,
                },
            )
            print(json.dumps({"second_pass_error_queries": len(errors)}), flush=True)
        return 2 if phase == "paused" else (1 if result["stop_reason"] else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--workers", type=int, choices=range(1, 101), default=20)
    parser.add_argument("--recover-quality-stop", action="store_true")
    parser.add_argument("--first-pass", action="store_true")
    arguments = parser.parse_args()
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        raise SystemExit(
            main(
                resume=arguments.resume,
                workers=arguments.workers,
                recover_quality_stop=arguments.recover_quality_stop,
                first_pass=arguments.first_pass,
            )
        )
    except Exception as error:  # noqa: BLE001 - Never print provider payloads or source fields.
        print(json.dumps({"supervisor_error_type": type(error).__name__}), flush=True)
        raise SystemExit(1) from None
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
