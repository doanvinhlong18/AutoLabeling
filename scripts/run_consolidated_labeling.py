"""One consolidated release and one bounded reasoning-enabled repair pass."""

import argparse
import ctypes
import json
import time
from collections import Counter
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.catalog_choice import ChoiceBatch
from entity_matching.annotation.catalog_choice_overnight import OvernightPolicy, run_overnight
from entity_matching.annotation.catalog_choice_provider import DeepSeekReasoningProvider
from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.catalog_choice_teacher import TeacherBatch, TeacherPolicy
from entity_matching.annotation.catalog_consolidation import consolidate, save_json
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import digest_file, read_only

CONFIG = Path("configs/annotation/catalog_consolidation_10k.v1.json")


def main(*, workers=100, live=False):
    if not 1 <= workers <= 100:
        raise ValueError("Invalid concurrency")
    config = json.loads(CONFIG.read_bytes())
    if config["schema_version"] != "catalog_consolidation_sources.v1":
        raise ValueError("Unknown consolidation config")
    output = Path(config["output_directory"])
    sources = config["sources"]
    with exclusive_run(output / "supervisor"), ExitStack() as locks:
        for path in sorted(
            {str(Path(s["run_directory"]).resolve() / "teacher-run") for s in sources}
        ):
            locks.enter_context(exclusive_run(path))
        print("Validating and consolidating existing results; no labeling calls yet.", flush=True)
        if (output / "retry-plan.json").exists():
            plan = json.loads((output / "retry-plan.json").read_bytes())
            if plan["expected_unique_queries"] != config["expected_unique_queries"] or len(
                plan["source_runs"]
            ) != len(sources):
                raise ValueError("Consolidation plan population changed")
            for spec, saved in zip(sources, plan["source_runs"], strict=True):
                if (
                    any(saved.get(k) != v for k, v in spec.items())
                    or digest_file(Path(spec["run_directory"]) / "teacher-run" / DB_NAME)
                    != saved["ledger"]
                    or digest_file(Path(spec["batch_directory"]) / "batch.json")
                    != saved["batch_file"]
                ):
                    raise ValueError("Consolidation sources changed")
            summary = json.loads((output / "manifest.json").read_bytes())
        else:
            summary, plan = consolidate(
                sources, output, expected_queries=config["expected_unique_queries"]
            )
        print(
            json.dumps(
                {
                    "consolidated_groups": summary["training_groups"],
                    "retry_budget": plan["call_budget"],
                    "uncertain_excluded": len(plan["uncertain_excluded"]),
                    "live": live,
                }
            ),
            flush=True,
        )
        if not live:
            return 0
        provider = DeepSeekReasoningProvider()
        if not provider.credential_available():
            raise ValueError("Credential unavailable")
        run_dirs = [output / "repair-pass" / b["batch_sha256"][:12] for b in plan["batches"]]
        additional = []
        started = time.monotonic()
        last_console = 0.0

        def counts_now():
            counts = Counter()
            for root in run_dirs:
                ledger = root / "teacher-run" / DB_NAME
                if ledger.exists():
                    with closing(read_only(ledger)) as db:
                        counts.update(
                            dict(db.execute("select status,count(*) from attempts group by status"))
                        )
            return counts

        def progress(update):
            nonlocal last_console
            counts = counts_now()
            value = {
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "phase": "labeling",
                **update,
                "target_queries": plan["call_budget"],
                "attempts": dict(counts),
                "remaining_unsent": plan["call_budget"] - sum(counts.values()),
                "session_elapsed_seconds": round(time.monotonic() - started, 1),
            }
            save_json(output / "progress.json", value)
            with (output / "events.jsonl").open("a", encoding="utf-8") as out:
                out.write(json.dumps(value) + "\n")
            if time.monotonic() - last_console >= 30 or update.get("in_flight") == 0:
                last_console = time.monotonic()
                print(json.dumps({"progress": value}), flush=True)

        operating = OvernightPolicy.model_validate_json(
            Path("configs/annotation/catalog_choice_overnight.v1.json").read_bytes()
        )
        stop = None
        try:
            for index, part in enumerate(plan["batches"]):
                batch_path = Path(part["batch_directory"]) / "batch.json"
                if digest_file(batch_path) != part["batch_file"]:
                    raise ValueError("Retry batch changed")
                batch = ChoiceBatch.model_validate_json(batch_path.read_bytes())
                policy = TeacherPolicy.model_validate(part["policy"])
                if TeacherBatch(batch, policy).batch_hash != part["batch_sha256"]:
                    raise ValueError("Retry policy or batch mismatch")
                root = run_dirs[index]
                run = root / "teacher-run"
                additional.append(
                    {
                        "name": f"repair_{index + 1}",
                        "batch_directory": part["batch_directory"],
                        "run_directory": str(root.resolve()),
                    }
                )
                if (run / "PAUSE_REQUESTED.json").exists():
                    stop = "paused_by_user"
                    break
                progress({"phase": "starting", "concurrency": workers, "in_flight": 0})
                result = run_overnight(
                    batch,
                    policy,
                    run,
                    provider,
                    overnight_policy=operating,
                    task_ids=part["task_ids"],
                    model=provider.model,
                    max_calls=part["call_budget"],
                    call_budget=part["call_budget"],
                    max_output_tokens=16384,
                    concurrency=workers,
                    continue_on_label_errors=True,
                    on_progress=progress,
                )
                if result["stop_reason"]:
                    stop = result["stop_reason"]
                    break
        finally:
            # Include a previous partial batch even if the current invocation stopped earlier.
            additional = [
                {
                    "name": f"repair_{i + 1}",
                    "batch_directory": part["batch_directory"],
                    "run_directory": str(run_dirs[i].resolve()),
                }
                for i, part in enumerate(plan["batches"])
                if (run_dirs[i] / "teacher-run" / DB_NAME).exists()
            ]
            refreshed, _ = consolidate(
                sources + additional,
                output,
                expected_queries=config["expected_unique_queries"],
                plan_name="remaining-retry-plan.json",
            )
            phase = "stopped" if stop else "completed_with_errors"
            progress({"phase": phase, "stop_reason": stop, "in_flight": 0})
            print(
                json.dumps(
                    {
                        "consolidated_groups": refreshed["training_groups"],
                        "accepted_unique_queries": refreshed["accepted_unique_queries"],
                        "remaining_retry_candidates": refreshed["retry_candidates"],
                    }
                ),
                flush=True,
            )
        return 1 if stop else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, choices=range(1, 101), default=100)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        raise SystemExit(main(workers=args.workers, live=args.live))
    except Exception as error:  # noqa: BLE001 - No raw rows or provider payloads in terminal.
        print(json.dumps({"supervisor_error_type": type(error).__name__}), flush=True)
        raise SystemExit(1) from None
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
