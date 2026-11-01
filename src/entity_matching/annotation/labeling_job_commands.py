"""Job-level prepare/preflight/status/stop/run commands; offline is the default."""

import json
import sqlite3
from pathlib import Path
from typing import Annotated

import typer

from entity_matching.annotation.labeling_job_contracts import parse_labeling_job_config
from entity_matching.annotation.labeling_job_runtime import atomic_json, run_labeling_job
from entity_matching.annotation.labeling_job_setup import load_labeling_job, write_labeling_job
from entity_matching.annotation.labeling_pipeline import LabelingPipelineError


def register_job_commands(app):
    app.command("prepare-labeling-job")(prepare_job_command)
    app.command("labeling-job-status")(status_job_command)
    app.command("stop-labeling-job")(stop_job_command)
    app.command("run-labeling-job")(run_job_command)
    app.command("export-labeling-job-review")(export_job_review_command)
    app.command("import-labeling-job-review")(import_job_review_command)
    app.command("pack-labeling-job-review")(pack_job_review_command)
    app.command("prepare-labeling-continuation")(prepare_continuation_command)


def prepare_continuation_command(
    snapshot: Annotated[Path, typer.Option()],
    snapshot_pin: Annotated[str, typer.Option()],
    output: Annotated[Path, typer.Option()],
    workers: Annotated[int | None, typer.Option(min=1, max=4)] = None,
):
    from entity_matching.annotation.labeling_job_recovery import prepare_job_continuation

    try:
        report = prepare_job_continuation(snapshot, snapshot_pin, output, workers=workers)
    except (ValueError, TypeError, KeyError, OSError, AttributeError, sqlite3.Error):
        _error()
    typer.echo(json.dumps(report, indent=2))


def pack_job_review_command(
    job: Annotated[Path, typer.Option()],
    manifest_pin: Annotated[str, typer.Option()],
    reviewer: Annotated[str, typer.Option()],
    output: Annotated[Path, typer.Option()],
):
    from entity_matching.annotation.labeling_job_review import pack_job_review

    try:
        report = pack_job_review(job, manifest_pin, reviewer, output)
    except (ValueError, TypeError, KeyError, OSError, AttributeError, sqlite3.Error):
        _error()
    typer.echo(json.dumps(report, indent=2))


def export_job_review_command(
    job: Annotated[Path, typer.Option()],
    manifest_pin: Annotated[str, typer.Option()],
):
    from entity_matching.annotation.labeling_job_review import export_job_review

    try:
        report = export_job_review(job, manifest_pin)
    except (ValueError, TypeError, KeyError, OSError, AttributeError, sqlite3.Error):
        _error()
    typer.echo(json.dumps(report, indent=2))


def import_job_review_command(
    job: Annotated[Path, typer.Option()],
    manifest_pin: Annotated[str, typer.Option()],
    submission: Annotated[Path, typer.Option()],
    timing: Annotated[Path | None, typer.Option()] = None,
):
    from entity_matching.annotation.labeling_job_review import import_job_review

    try:
        report = import_job_review(job, manifest_pin, submission, timing_path=timing)
    except (ValueError, TypeError, KeyError, OSError, AttributeError, IndexError, sqlite3.Error):
        _error()
    typer.echo(json.dumps(report, indent=2))


def _error():
    typer.echo(
        "Error: Job validation/execution failed; no source rows, responses or keys displayed.",
        err=True,
    )
    raise typer.Exit(code=1) from None


def prepare_job_command(
    output: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()],
    workset: Annotated[Path, typer.Option()],
    workset_pin: Annotated[str, typer.Option()],
    expanded: Annotated[Path, typer.Option()],
    snapshot: Annotated[Path, typer.Option()],
    index_run: Annotated[Path, typer.Option()],
):
    from entity_matching.annotation.attribute_tools import (
        ConsistencyPolicy,
        extractor_reference,
        load_attribute_rules,
    )
    from entity_matching.annotation.contracts import VersionedReference, contract_sha256
    from entity_matching.annotation.evidence_contracts import text_sha256
    from entity_matching.annotation.labeling_contracts import LabelingBatch
    from entity_matching.annotation.labeling_decision_policy import (
        decision_policy_prompt,
        load_decision_policy,
    )
    from entity_matching.annotation.workset import PreparedWorkItem, verify_workset

    try:
        settings = parse_labeling_job_config(config.read_bytes())
        verify_workset(workset, expanded, snapshot, index_run, expected_manifest_sha256=workset_pin)
        items = tuple(
            PreparedWorkItem.model_validate_json(line)
            for line in (workset / "train.jsonl").read_bytes().splitlines()
        )
        policy = load_decision_policy(settings.labeler.decision_policy_sha256)
        guideline = decision_policy_prompt(policy, settings.labeler.policy_group)
        template = LabelingBatch(
            data_kind="business",
            source_workset_manifest_sha256=workset_pin,
            guideline=guideline,
            policy=ConsistencyPolicy(
                reference=VersionedReference(
                    version=policy["version"], sha256=text_sha256(guideline)
                ),
                discriminators=(),
                required_for_match=(),
            ),
            extractor=extractor_reference(),
            attribute_rules_sha256=contract_sha256(load_attribute_rules()),
            items=items[: settings.batch_size],
        )
        report = write_labeling_job(output, items, template, settings, source_workset=workset)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        _error()
    typer.echo(json.dumps(report, indent=2))


def _status(job, pin):
    config, batches, _manifest = load_labeling_job(job, pin)
    report = {
        "status": "OFFLINE_VERIFIED_NOT_SCALE_APPROVED",
        "pairs": config.expected_pairs,
        "batches": len(batches),
        "job_manifest_sha256": pin,
        "api_calls_this_command": 0,
        "credentials": "NOT_TESTED",
        "reviewer_mode": "off",
        "caps": {
            k: getattr(config, k)
            for k in (
                "workers",
                "max_calls",
                "max_total_tokens",
                "max_retry_calls",
                "max_processing_seconds",
            )
        },
        "checkpoint_present": (job / "run/ledger.sqlite3").exists(),
        "stop_requested": (job / "run/STOP").exists(),
    }
    # A published snapshot is not used as execution authority; SQLite is canonical.
    if (job / "run/report.json").exists():
        snapshot = json.loads((job / "run/report.json").read_bytes())
        report["last_published_snapshot"] = {
            k: snapshot[k] for k in ("states", "labelled", "status", "stop_reason")
        }
    return report


def status_job_command(
    job: Annotated[Path, typer.Option()], manifest_pin: Annotated[str, typer.Option()]
):
    try:
        report = _status(job, manifest_pin)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        _error()
    typer.echo(json.dumps(report, indent=2))


def stop_job_command(
    job: Annotated[Path, typer.Option()], manifest_pin: Annotated[str, typer.Option()]
):
    try:
        load_labeling_job(job, manifest_pin)
        root = job / "run"
        root.mkdir(exist_ok=True)
        atomic_json(root / "STOP", {"reason": "operator_stop"})
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        _error()
    typer.echo(
        json.dumps({"status": "STOP_REQUESTED", "in_flight_calls_may_finish": True, "api_calls": 0})
    )


def run_job_command(
    job: Annotated[Path, typer.Option()],
    manifest_pin: Annotated[str, typer.Option()],
    live: Annotated[bool, typer.Option()] = False,
    max_new_pairs: Annotated[int | None, typer.Option(min=1, max=30000)] = None,
    clear_stop: Annotated[bool, typer.Option()] = False,
    recover_provider_failures: Annotated[bool, typer.Option()] = False,
):
    if not live:
        status_job_command(job, manifest_pin)
        return
    try:
        typer.echo(
            "Running pinned job; checkpoint is saved per pair. Progress is printed after each batch."
        )
        report = run_labeling_job(
            job,
            manifest_pin,
            live=True,
            max_new_pairs=max_new_pairs,
            clear_stop=clear_stop,
            recover_provider_failures=recover_provider_failures,
            progress=lambda p: typer.echo(
                f"Pass {p['pass']} batch {p['batch']}/{p['batches']}: labelled={p['labelled']} failed={p['failed']} pending={p['pending']} calls={p['calls']}"
            ),
        )
    except (
        LabelingPipelineError,
        ValueError,
        TypeError,
        KeyError,
        OSError,
        AttributeError,
        sqlite3.Error,
    ):
        _error()
    # No item hashes, batch evidence or ledger payload in console output.
    typer.echo(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "status",
                    "input_pairs",
                    "states",
                    "final_labels",
                    "role_usage",
                    "stop_reason",
                    "processing_seconds",
                    "cost_vnd",
                )
            },
            indent=2,
        )
    )
    if report["status"] != "MACHINE_PROCESSING_COMPLETE":
        typer.echo(
            "Checkpoint saved. Remaining pending and failed/interrupted pairs are listed separately; no completed pair is replayed."
        )
        raise typer.Exit(code=2)
