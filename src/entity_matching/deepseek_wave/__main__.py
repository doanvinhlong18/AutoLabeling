"""Operator entry point for the pinned DeepSeek silver waves."""

import argparse
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.labeling_pipeline import LabelingPipelineError, exclusive_run
from entity_matching.catalog.source import read_only
from entity_matching.deepseek_wave import provider, runtime, sampling

LAUNCH = Path("configs/annotation/deepseek_wave_10k.v1.json")
LAUNCH_20K = Path("configs/annotation/deepseek_wave_20k.v2.json")
CONTINUATION_WORKERS = 12


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    for name in ("prepare", "live", "stop", "export"):
        mode.add_argument(f"--{name}", action="store_true")
    parser.add_argument("--wave", choices=("10k", "20k"), default="10k")
    parser.add_argument("--continue", dest="continuing", action="store_true")
    parser.add_argument("--clear-stop", action="store_true")
    args = parser.parse_args()
    if (args.continuing or args.clear_stop) and not args.live:
        parser.error("--continue and --clear-stop require --live")
    try:
        expanded = args.wave == "20k"
        launch = sampling.read(LAUNCH_20K if expanded else LAUNCH)
        version, candidates, checkpoint_at, max_workers, max_tokens = (
            ("v2", 20_000, 0, 8, 40_000_000) if expanded else ("v1", 10_000, 500, 3, 35_000_000)
        )
        if (
            launch["schema_version"] != f"deepseek_silver_wave_launch.{version}"
            or sum(launch["quotas"].values()) != candidates
            or launch["checkpoint_at"] != checkpoint_at
            or not 1 <= launch["workers"] <= max_workers
            or not 1 <= launch["max_total_tokens"] <= max_tokens
            or expanded
            and not launch["previous_deepseek_sha256"]
        ):
            raise ValueError("Invalid wave launch contract")
        continuation_workers = launch["workers"] if expanded else CONTINUATION_WORKERS
        root = Path(launch["output"]).resolve()
        ledger, stop = root / runtime.LEDGER, root / "STOP"
        if args.stop:
            if not ledger.is_file():
                raise ValueError("Prepare the job before setting STOP")
            stop.touch()
            print("STOP set. In-flight requests will finish.")
            return 0
        if not (args.live or args.prepare or args.export):
            with closing(read_only(ledger)) as db, db:
                db.execute("BEGIN")
                report = runtime._report(db, launch["checkpoint_at"])
            report.update(
                checkpoint=str(ledger),
                stop_set=stop.exists(),
                model=provider.MODEL,
                continuation_workers=continuation_workers,
            )
            print(json.dumps(report, ensure_ascii=False))
            return 0
        if args.prepare and not Path(launch["source"]).exists():
            sampling.prepare(launch)
        entries, binding = runtime.load_source(launch)
        with exclusive_run(root):
            if args.prepare:
                runtime.initialize(root, entries, binding)
            if not ledger.is_file():
                raise ValueError("Prepare the job before running or exporting")
            with closing(sqlite3.connect(ledger)) as db:
                runtime.validate_checkpoint(db, binding, len(entries))
                if args.prepare:
                    atomic_json(root / "manifest.json", binding)
                    report = runtime._report(db, launch["checkpoint_at"]) | {"api_calls": 0}
                elif args.export:
                    report = runtime.export(root, db, entries, binding)
                else:
                    key = os.environ.get("API_KEY_LLM", "").strip()
                    if not key:
                        print("API_KEY_LLM is missing.", file=sys.stderr)
                        return 2
                    if args.clear_stop:
                        stop.unlink(missing_ok=True)
                    continuing = args.continuing or expanded
                    workers = continuation_workers if continuing else launch["workers"]
                    print(
                        f"DeepSeek | workers: {workers} | checkpoint: {ledger}",
                        flush=True,
                    )
                    started = time.monotonic()
                    outcome = runtime.execute(
                        db,
                        root,
                        entries,
                        launch | {"workers": workers},
                        key,
                        continuing=continuing,
                        progress=lambda line: print(line, flush=True),
                    )
                    wall_seconds = round(time.monotonic() - started, 3)
                    report = runtime.export(root, db, entries, binding) | {
                        "outcome": outcome,
                        "session_workers": workers,
                        "session_wall_seconds": wall_seconds,
                    }
                    atomic_json(root / "summary.json", report)
                print(json.dumps(report | {"output": str(root)}, ensure_ascii=False))
                if report.get("outcome") in (
                    "provider_or_usage_guard",
                    "technical_failure_guard",
                    "token_cap",
                    "request_too_large",
                ):
                    return 3
    except KeyboardInterrupt:
        print("Interrupted. Use status to inspect the saved checkpoint.", file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, LabelingPipelineError):
        print(
            "DeepSeek wave could not proceed. Check preparation, phase order, "
            "source and checkpoint pins, and whether another process is running.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
