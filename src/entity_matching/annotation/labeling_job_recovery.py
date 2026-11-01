"""Explicit, pinned continuation of stopped jobs. Never resets the original ledger."""

import json
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_job_contracts import ResilientJobConfig
from entity_matching.annotation.labeling_job_setup import _load_labeling_job, load_labeling_job
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    exclusive_run,
    implementation_sha256,
)
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.pipeline import write_json


def capture_job_snapshot(parent, pin, output, *, compatibility_id="provider-isolation.v1"):
    if compatibility_id not in {"provider-isolation.v1", "annotation-layout.v1"}:
        raise LabelingPipelineError("Unsupported continuation compatibility")
    config, _, manifest = load_labeling_job(parent, pin)
    parent, output = Path(parent).resolve(), Path(output).resolve()
    if (
        output.exists()
        or output == parent
        or output.is_relative_to(parent)
        or parent.is_relative_to(output)
    ):
        raise LabelingPipelineError("Invalid snapshot output")
    with (
        exclusive_run(parent / "run"),
        closing(
            sqlite3.connect(
                "file:" + str(parent / "run/ledger.sqlite3").replace("\\", "/") + "?mode=ro",
                uri=True,
            )
        ) as db,
    ):
        _require_stopped(db)
        output.mkdir(parents=True)
        with closing(sqlite3.connect(output / "ledger.sqlite3")) as target:
            db.backup(target)
        if (parent / "run/review").exists():
            shutil.copytree(parent / "run/review", output / "review")
        record = {
            "schema_version": "candidate_job_continuation_snapshot.v1",
            "compatibility_id": compatibility_id,
            "parent_directory": str(parent),
            "parent_manifest_sha256": pin,
            "parent_implementation_sha256": manifest["implementation_sha256"],
            "parent_config_sha256": contract_sha256(config),
            "ordered_items_sha256": manifest["ordered_items_sha256"],
            "ledger_artifact": digest_file(output / "ledger.sqlite3"),
            "review_artifacts": {
                str(p.relative_to(output)).replace("\\", "/"): digest_file(p)
                for p in (output / "review").rglob("*")
                if p.is_file()
            },
            "states": dict(db.execute("SELECT status,COUNT(*) FROM pairs GROUP BY status")),
            "calls": db.execute("SELECT COUNT(*) FROM calls").fetchone()[0],
            "api_calls_this_operation": 0,
        }
        write_json(output / "snapshot.json", record)
    return digest_file(output / "snapshot.json")["sha256"]


def _require_stopped(db):
    if (
        db.execute("SELECT COUNT(*) FROM pairs WHERE status='in_flight'").fetchone()[0]
        or db.execute("SELECT COUNT(*) FROM job_phases WHERE elapsed_seconds IS NULL").fetchone()[0]
        or db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
    ):
        raise LabelingPipelineError("Stop the parent job cleanly before continuation")


def _equal_tables(left, right):
    def tables(db):
        return sorted(
            r[0]
            for r in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        )

    names = tables(left)
    if names != tables(right):
        return False
    for name in names:
        identifier = '"' + name.replace('"', '""') + '"'
        if list(left.execute("SELECT * FROM " + identifier + " ORDER BY rowid")) != list(
            right.execute("SELECT * FROM " + identifier + " ORDER BY rowid")
        ):
            return False
    return True


def prepare_job_continuation(
    snapshot, snapshot_pin, output, *, workers=None, max_provider_errors=None, cooldown_seconds=None
):
    snapshot, output = Path(snapshot).resolve(), Path(output).resolve()
    partial = output.with_name(output.name + ".partial")
    if digest_file(snapshot / "snapshot.json")["sha256"] != snapshot_pin:
        raise LabelingPipelineError("Continuation snapshot pin mismatch")
    record = json.loads((snapshot / "snapshot.json").read_bytes())
    if record["schema_version"] != "candidate_job_continuation_snapshot.v1" or record[
        "compatibility_id"
    ] not in {"provider-isolation.v1", "annotation-layout.v1"}:
        raise LabelingPipelineError("Unsupported continuation compatibility")
    if digest_file(snapshot / "ledger.sqlite3") != record["ledger_artifact"]:
        raise LabelingPipelineError("Continuation ledger snapshot drift")
    for filename, expected in record["review_artifacts"].items():
        path = (snapshot / filename).resolve()
        if (
            not filename.startswith("review/")
            or not path.is_relative_to(snapshot)
            or digest_file(path) != expected
        ):
            raise LabelingPipelineError("Continuation review snapshot drift")
    parent = Path(record["parent_directory"]).resolve()
    if (
        output.exists()
        or partial.exists()
        or output.name.endswith(".partial")
        or output == parent
        or output.is_relative_to(parent)
        or parent.is_relative_to(output)
        or output.is_relative_to(snapshot)
        or snapshot.is_relative_to(output)
    ):
        raise LabelingPipelineError("Invalid continuation output")
    with exclusive_run(parent / "run"):
        # Only this explicit migration reads the old implementation pin. Normal
        # launch/preflight STILL requires the current checkout implementation.
        old, batches, manifest = _load_labeling_job(
            parent,
            record["parent_manifest_sha256"],
            implementation_pin=record["parent_implementation_sha256"],
        )
        layout_only = record["compatibility_id"] == "annotation-layout.v1"
        expected_version = (
            "candidate_labeling_job_config.v2"
            if layout_only
            else "candidate_labeling_job_config.v1"
        )
        if (
            old.schema_version != expected_version
            or contract_sha256(old) != record["parent_config_sha256"]
            or manifest["ordered_items_sha256"] != record["ordered_items_sha256"]
        ):
            raise LabelingPipelineError("Continuation policy/frame compatibility failed")
        if layout_only:
            overrides = {
                "workers": workers,
                "max_provider_errors": max_provider_errors,
                "provider_cooldown_seconds": cooldown_seconds,
            }
            if any(v is not None and v != getattr(old, k) for k, v in overrides.items()):
                raise LabelingPipelineError("Layout continuation cannot change configuration")
            config = old
        else:
            config = ResilientJobConfig.model_validate_json(
                json.dumps(
                    old.model_dump(mode="json")
                    | {
                        "schema_version": "candidate_labeling_job_config.v2",
                        "workers": 2 if workers is None else workers,
                        "max_provider_errors": 100
                        if max_provider_errors is None
                        else max_provider_errors,
                        "provider_cooldown_seconds": 2
                        if cooldown_seconds is None
                        else cooldown_seconds,
                    }
                )
            )
        review_origin = manifest.get("review_origin_sha256", record["parent_manifest_sha256"])
        with (
            closing(
                sqlite3.connect(
                    "file:" + str(parent / "run/ledger.sqlite3").replace("\\", "/") + "?mode=ro",
                    uri=True,
                )
            ) as source,
            closing(sqlite3.connect(snapshot / "ledger.sqlite3")) as archived,
        ):
            _require_stopped(source)
            if not _equal_tables(source, archived):
                raise LabelingPipelineError(
                    "Parent changed after snapshot; recapture before continuing"
                )
            partial.mkdir(parents=True)
            shutil.copytree(parent / "batches", partial / "batches")
            write_json(partial / "config.json", config.model_dump(mode="json"))
            updated = manifest | {
                "implementation_sha256": implementation_sha256(),
                "config_artifact": digest_file(partial / "config.json"),
                "config_sha256": contract_sha256(config),
                "status": "CHECKPOINT_CONTINUATION_NOT_NEW_DATASET",
                "api_calls": 0,
                "review_origin_sha256": review_origin,
                "continuation": {
                    "compatibility_id": record["compatibility_id"],
                    "snapshot_sha256": snapshot_pin,
                    "parent_manifest_sha256": record["parent_manifest_sha256"],
                    "parent_implementation_sha256": record["parent_implementation_sha256"],
                    "inherited_ledger_artifact": record["ledger_artifact"],
                    "inherited_calls": record["calls"],
                },
            }
            write_json(partial / "manifest.json", updated)
            pin = digest_file(partial / "manifest.json")["sha256"]
            (partial / "run").mkdir()
            with closing(sqlite3.connect(partial / "run/ledger.sqlite3")) as db, db:
                archived.backup(db)
                db.execute("UPDATE meta SET value=? WHERE key='job_manifest'", (pin,))
                previous = db.execute(
                    "SELECT value FROM meta WHERE key='parent_job_manifest'"
                ).fetchone()
                chain = db.execute(
                    "SELECT value FROM meta WHERE key='ancestor_job_manifests'"
                ).fetchone()
                ancestors = json.loads(chain[0]) if chain else []
                for ancestor in ([previous[0]] if previous else []) + [
                    record["parent_manifest_sha256"]
                ]:
                    if ancestor not in ancestors:
                        ancestors.append(ancestor)
                db.execute(
                    "INSERT OR REPLACE INTO meta VALUES('ancestor_job_manifests',?)",
                    (json.dumps(ancestors),),
                )
                db.execute(
                    "INSERT OR REPLACE INTO meta VALUES('parent_job_manifest',?)",
                    (record["parent_manifest_sha256"],),
                )
            if (snapshot / "review").exists():
                shutil.copytree(snapshot / "review", partial / "run/review")
        load_labeling_job(partial, pin)
        from entity_matching.annotation.labeling_job_review import write_job_review
        from entity_matching.annotation.labeling_job_runtime import _export_job, _initialize_job
        from entity_matching.annotation.labeling_runtime import CallLedger

        with closing(sqlite3.connect(partial / "run/ledger.sqlite3")) as db, db:
            ledger = CallLedger(db, config.labeler)
            _initialize_job(db, batches, config, pin)
            report = _export_job(
                partial / "run", db, batches, config, ledger, pin, "prepared_continuation_not_run"
            )
            write_job_review(partial / "run", db, batches, config, review_origin)
        os.rename(partial, output)
    return {
        "status": "CONTINUATION_READY_NOT_LIVE",
        "manifest_sha256": pin,
        "states": report["states"],
        "inherited_calls": record["calls"],
        "api_calls": 0,
    }


def queue_provider_recovery(db, config):
    if not isinstance(config, ResilientJobConfig):
        raise LabelingPipelineError("Explicit provider recovery requires job config v2")
    db.execute(
        "CREATE TABLE IF NOT EXISTS provider_recoveries(item_sha256 TEXT PRIMARY KEY,previous_result TEXT,previous_calls INTEGER,requested_at TEXT,previous_observation TEXT)"
    )
    queued = 0
    with db:
        for sha, raw in list(
            db.execute("SELECT item_sha256,result FROM pairs WHERE status='failed'")
        ):
            if json.loads(raw).get("error_code") != "provider_error":
                continue
            count = db.execute("SELECT COUNT(*) FROM calls WHERE item_sha256=?", (sha,)).fetchone()[
                0
            ]
            if (
                count >= config.labeler.max_pair_calls
                or db.execute(
                    "SELECT 1 FROM provider_recoveries WHERE item_sha256=?", (sha,)
                ).fetchone()
            ):
                continue
            observation = db.execute(
                "SELECT * FROM pair_observations WHERE item_sha256=?", (sha,)
            ).fetchone()
            db.execute(
                "INSERT INTO provider_recoveries VALUES(?,?,?,?,?)",
                (sha, raw, count, datetime.now(UTC).isoformat(), json.dumps(observation)),
            )
            db.execute("UPDATE pairs SET status='pending',result=NULL WHERE item_sha256=?", (sha,))
            queued += 1
    return queued
