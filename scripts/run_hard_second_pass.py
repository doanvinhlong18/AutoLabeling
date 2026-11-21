"""Run one separately budgeted retry pass, retaining the completed first-pass ledger."""

import argparse
import ctypes
import json
import sqlite3
import time
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.catalog_choice_overnight import OvernightPolicy, run_overnight
from entity_matching.annotation.catalog_choice_provider import (
    DeepSeekReasoningProvider,
    DeepSeekTeacherProvider,
)
from entity_matching.annotation.catalog_choice_retry import prepare_continuation, prepare_retry
from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.catalog_choice_teacher import TeacherPolicy
from entity_matching.annotation.catalog_hard_campaign import export_hard_run
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import digest_file

PARENT = Path("artifacts/catalog-hard5-remaining-2026-11-21")
ROOT = PARENT / "pass-2"


def save(path, value):
    partial = path.with_suffix(path.suffix + ".tmp")
    partial.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def main(*, workers=100, resume=False, prepare_only=False, thinking_enabled=False, max_calls=None):
    if type(workers) is not int or not 1 <= workers <= 100:
        raise ValueError("Invalid concurrency")
    if max_calls is not None and (type(max_calls) is not int or max_calls < 1):
        raise ValueError("Invalid call limit")
    if not thinking_enabled and (ROOT / "thinking-enabled" / "retry-plan.json").exists():
        raise ValueError("Resume the established thinking-enabled continuation")
    policy = TeacherPolicy.model_validate_json(
        Path("configs/annotation/catalog_choice_hard5.v2.json").read_bytes()
    )
    batch, plan = prepare_retry(PARENT, ROOT, policy)
    provider = DeepSeekReasoningProvider() if thinking_enabled else DeepSeekTeacherProvider()
    output = ROOT
    if thinking_enabled:
        output = ROOT / "thinking-enabled"
        plan = prepare_continuation(ROOT, output, plan, provider.request_binding())
    budget = plan["call_budget"]
    print(
        json.dumps(
            {
                "pass": 2,
                "eligible_queries": budget,
                "uncertain_excluded": len(plan["excluded_uncertain_ids"]),
                "max_new_calls": budget,
                "workers": workers,
                "prepare_only": prepare_only,
            }
        ),
        flush=True,
    )
    if prepare_only:
        return 0
    binding = plan["source_binding"]
    if (
        not provider.credential_available()
        or provider.name != binding["provider"]
        or provider.model != binding["model"]
        or provider.request_binding() != binding.get("request_settings")
    ):
        raise ValueError("Provider configuration differs from source pass")
    run = output / "teacher-run"
    with (
        exclusive_run(output / "recovery-supervisor"),
        exclusive_run(PARENT / "recovery-supervisor"),
        exclusive_run(PARENT / "teacher-run"),
        ExitStack() as extra_locks,
    ):
        if thinking_enabled:
            extra_locks.enter_context(exclusive_run(ROOT / "recovery-supervisor"))
            extra_locks.enter_context(exclusive_run(ROOT / "teacher-run"))
            if digest_file(ROOT / "teacher-run" / DB_NAME) != plan["continuation_source_ledger"]:
                raise ValueError("Continuation source changed")
        if digest_file(PARENT / "teacher-run" / DB_NAME) != plan["source_ledger"]:
            raise ValueError("Source pass changed")
        marker = run / "PAUSE_REQUESTED.json"
        if marker.exists():
            if not resume:
                raise ValueError("Explicit resume required")
            with exclusive_run(run):
                marker.unlink()
        started = time.monotonic()
        last_console = 0.0

        def progress(update):
            nonlocal last_console
            counts = update.get("attempts", {})
            value = {
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "pass_number": 2,
                "phase": "labeling",
                "target_queries": budget,
                **update,
                "remaining_unsent": budget - sum(counts.values()),
                "session_elapsed_seconds": round(time.monotonic() - started, 1),
            }
            run.mkdir(exist_ok=True)
            save(run / "progress.json", value)
            with (run / "events.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(value) + "\n")
            if time.monotonic() - last_console >= 30 or update.get("in_flight") == 0:
                last_console = time.monotonic()
                print(json.dumps({"progress": value}), flush=True)

        progress({"phase": "starting", "concurrency": workers, "in_flight": 0})
        operating = OvernightPolicy.model_validate_json(
            Path("configs/annotation/catalog_choice_overnight.v1.json").read_bytes()
        )
        result = run_overnight(
            batch,
            policy,
            run,
            provider,
            overnight_policy=operating,
            task_ids=plan["retry_task_ids"],
            model=provider.model,
            max_calls=min(max_calls or budget, budget),
            call_budget=budget,
            max_output_tokens=binding["max_output_tokens"],
            concurrency=workers,
            continue_on_label_errors=True,
            on_progress=progress,
        )
        phase = (
            "stopped"
            if result["stop_reason"]
            else (
                "completed_with_errors" if sum(result["attempts"].values()) >= budget else "paused"
            )
        )
        if result["stop_reason"] == "paused_by_user":
            phase = "paused"
        progress({**result, "phase": phase, "in_flight": 0})
        print(
            json.dumps(
                {
                    "export": export_hard_run(
                        PARENT,
                        policy,
                        teacher_directory=run,
                        output_directory=output,
                        expected_call_budget=budget,
                    )
                }
            ),
            flush=True,
        )
        with sqlite3.connect((run / DB_NAME).resolve().as_uri() + "?mode=ro", uri=True) as db:
            errors = [
                {"task_id": task, "status": status}
                for task, status in db.execute(
                    "select task_id,status from attempts where status<>'accepted' order by rowid"
                )
            ]
        save(
            output / "remaining-errors.json",
            {
                "schema_version": "catalog_retry_remaining_errors.v1",
                "pass_number": 2,
                "batch_sha256": plan["batch_sha256"],
                "queries": errors,
                "uncertain_excluded_from_source": len(plan["excluded_uncertain_ids"]),
                "automatic_next_pass": False,
            },
        )
        print(json.dumps({"result": result, "remaining_error_queries": len(errors)}), flush=True)
        return 2 if phase == "paused" else (1 if result["stop_reason"] else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(1, 101), default=100)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--thinking-enabled", action="store_true")
    parser.add_argument("--max-calls", type=int)
    args = parser.parse_args()
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        raise SystemExit(
            main(
                workers=args.workers,
                resume=args.resume,
                prepare_only=args.prepare_only,
                thinking_enabled=args.thinking_enabled,
                max_calls=args.max_calls,
            )
        )
    except Exception as error:  # noqa: BLE001 - Preserve diagnostics without exposing source rows or API payloads.
        print(json.dumps({"supervisor_error_type": type(error).__name__}), flush=True)
        raise SystemExit(1) from None
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
