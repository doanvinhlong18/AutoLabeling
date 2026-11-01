"""Explicit, audited checkpoint upgrade; preserve paid/uncertain rows, never reset a run."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_contracts import LabelingBatch, LabelingConfig
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    _initialize,
    exclusive_run,
    export_labeling_run,
    implementation_sha256,
    write_labeling_setup,
)
from entity_matching.annotation.labeling_runtime import CallLedger
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.pipeline import write_json


def upgrade_labeling_setup(previous, output, *, previous_manifest_sha256):
    try:
        previous, output = Path(previous).resolve(), Path(output).resolve()
        if previous == output or previous in output.parents or output in previous.parents:
            raise ValueError
        if digest_file(previous / "manifest.json")["sha256"] != previous_manifest_sha256:
            raise ValueError
        manifest = json.loads((previous / "manifest.json").read_bytes())
        for name, expected in manifest["artifacts"].items():
            if (
                name not in {"batch.json", "config.json"}
                or digest_file(previous / name) != expected
            ):
                raise ValueError
        batch = LabelingBatch.model_validate_json((previous / "batch.json").read_bytes())
        config = LabelingConfig.model_validate_json((previous / "config.json").read_bytes())
        if (
            contract_sha256(batch) != manifest["batch_sha256"]
            or contract_sha256(config) != manifest["config_sha256"]
        ):
            raise ValueError
        result = write_labeling_setup(
            output, batch, config, source_workset=manifest["source_workset"]
        )
        prior_run = previous / "run"
        if (prior_run / "ledger.sqlite3").exists():
            with exclusive_run(prior_run), exclusive_run(output / "run"):
                before = digest_file(prior_run / "ledger.sqlite3")
                with (
                    closing(
                        sqlite3.connect(
                            (prior_run / "ledger.sqlite3").as_uri() + "?mode=ro", uri=True
                        )
                    ) as old,
                    closing(sqlite3.connect(output / "run/ledger.sqlite3")) as new,
                ):
                    prefix = contract_sha256(batch) + ":" + contract_sha256(config) + ":"
                    if (
                        old.execute("SELECT value FROM meta WHERE key='signature'").fetchone()[0]
                        != prefix + manifest["implementation_sha256"]
                    ):
                        raise ValueError
                    old.backup(new)
                    new.execute(
                        "UPDATE meta SET value=? WHERE key='signature'",
                        (prefix + implementation_sha256(),),
                    )
                    new.commit()
                    _initialize(new, batch, config)
                    if (prior_run / "review-packets").exists():
                        shutil.copytree(prior_run / "review-packets", output / "run/review-packets")
                    report = export_labeling_run(
                        output / "run", batch, config, new, CallLedger(new, config)
                    )
                if digest_file(prior_run / "ledger.sqlite3") != before:
                    raise ValueError
            audit = {
                "schema_version": "labeling_checkpoint_upgrade.v1",
                "previous_setup_manifest_sha256": previous_manifest_sha256,
                "previous_ledger_digest": before,
                "previous_ledger_unchanged": True,
                "states_preserved": report["states"],
                "calls_preserved": sum(role["calls"] for role in report["role_usage"].values()),
                "api_calls": 0,
            }
            write_json(output / "checkpoint_upgrade.json", audit)
        return result
    except (ValueError, TypeError, KeyError, OSError, AttributeError, sqlite3.Error):
        raise LabelingPipelineError(
            "Checkpoint upgrade failed; previous run was not reset"
        ) from None
