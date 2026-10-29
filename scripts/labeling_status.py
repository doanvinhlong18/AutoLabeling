"""Read-only progress display, no credentials, raw rows or provider execution."""

import argparse
import hashlib
import json
import sqlite3
import time
from pathlib import Path


def status(launch_path):
    launch = json.loads(Path(launch_path).read_bytes())
    root = Path(launch["setup_directory"]).resolve()
    raw = (root / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != launch["setup_manifest_sha256"]:
        raise ValueError("Setup pin mismatch")
    manifest = json.loads(raw)
    database = root / "run/ledger.sqlite3"
    if not database.is_file():
        return {"status": "NOT_STARTED", "api_calls": 0}
    connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
    try:
        expected = ":".join(
            manifest[k] for k in ("batch_sha256", "config_sha256", "implementation_sha256")
        )
        if (
            connection.execute("SELECT value FROM meta WHERE key='signature'").fetchone()[0]
            != expected
        ):
            raise ValueError("Run pin mismatch")
        states = dict(connection.execute("SELECT status,COUNT(*) FROM pairs GROUP BY status"))
        role_counts = dict(connection.execute("SELECT role,COUNT(*) FROM calls GROUP BY role"))
        return {
            "status": "RUNNING_OR_PENDING"
            if states.get("pending", 0) + states.get("in_flight", 0)
            else "FINISHED",
            "pairs": sum(states.values()),
            "states": states,
            "calls_by_role": role_counts,
            "charged_or_reserved_tokens": connection.execute(
                "SELECT COALESCE(SUM(charged_tokens+reserved_tokens),0) FROM calls"
            ).fetchone()[0],
            "cost_usd": None,
        }
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--launch-config", type=Path, default=Path("configs/annotation/labeling_launch_50.json")
    )
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    while True:
        try:
            report = status(args.launch_config)
        except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
            print(json.dumps({"status": "ERROR", "reason": "Setup or progress validation failed"}))
            return 1
        print(json.dumps(report), flush=True)
        if not args.watch or report["status"] in {"FINISHED", "NOT_STARTED"}:
            return 0
        time.sleep(10)


if __name__ == "__main__":
    raise SystemExit(main())
