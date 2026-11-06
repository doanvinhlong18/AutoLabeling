"""Local entry point for offline setup, explicit paid execution and review evaluation."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.annotation.model_provider import HHTechProvider
from entity_matching.catalog.source import digest_file

from .benchmark import run
from .evaluation import evaluate
from .setup import load, prepare


def _progress(stage, complete, total):
    print(f"{stage}: {complete}/{total}", file=sys.stderr, flush=True)


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--live", action="store_true")
    modes.add_argument("--evaluate", action="store_true")
    args = parser.parse_args()
    try:
        launch = json.loads(Path("configs/annotation/development_pilot.v1.json").read_bytes())
        root = Path(launch["output"]).resolve()
        artifacts = Path("artifacts").resolve()
        if root.parent != artifacts or not root.name.startswith("development-pilot-"):
            raise ValueError("Pilot output must use its separate artifacts directory")
        root.parent.mkdir(exist_ok=True)
        with exclusive_run(root.with_name(root.name + ".lock")):
            if not root.exists() and (args.live or args.evaluate):
                print("Run the offline pilot setup first.", file=sys.stderr)
                return 2
            manifest, items, selection = (
                load(root, launch) if root.exists() else prepare(root, launch)
            )
            if args.live:
                if not all(
                    HHTechProvider.role_credential_available(role)
                    for role in ("annotator", "agent")
                ):
                    print(
                        "Set API_KEY_LLM and API_KEY_AGENT before running the live pilot.",
                        file=sys.stderr,
                    )
                    return 2
                report = run(root, items, selection, HHTechProvider(), progress=_progress)
            elif args.evaluate:
                if not all(
                    (root / "submissions" / name).is_file()
                    for name in ("reviewer-01.json", "reviewer-02.json")
                ):
                    print(
                        "Place both completed blind submissions in the pilot submissions folder.",
                        file=sys.stderr,
                    )
                    return 2
                report = evaluate(root, items, selection)
            else:
                (root / "submissions").mkdir(exist_ok=True)
                report = {
                    "status": "offline_ready",
                    "api_calls": 0,
                    "output": launch["output"],
                    "manifest_sha256": digest_file(root / "manifest.json")["sha256"],
                    "selected": manifest["selected"],
                    "shortfalls": manifest["shortfalls"],
                    "channel_pairs": manifest["channel_pairs"],
                    "channel_exclusive_pairs": manifest["channel_exclusive_pairs"],
                    "live_max_calls": 3 * len(items),
                }
    except KeyboardInterrupt:
        print(
            "Pilot interrupted. Resume the same command to continue from the checkpoint.",
            file=sys.stderr,
        )
        return 130
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        print(
            "Pilot validation or storage failed. Check its launch, inputs and private output.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "stopped" else 0


if __name__ == "__main__":
    sys.exit(main())
