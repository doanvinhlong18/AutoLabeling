"""Explicit user launch only; preparation/preflight/demo never call an API."""

import json
import sqlite3
from pathlib import Path
from typing import Annotated

import typer

from entity_matching.annotation.labeling_contracts import (
    SourceLabelingConfig,
    output_token_limit,
    parse_labeling_config,
)
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    import_labeling_review,
    load_labeling_setup,
    prepare_labeling_setup,
    run_labeling_setup,
)
from entity_matching.annotation.legacy.labeling_demo import labeling_demo

DEFAULT_LAUNCH = Path("configs/annotation/legacy/labeling_launch_50.json")


def register_labeling_commands(app):
    app.command("labeling-preflight")(preflight_command)
    app.command("run-labeling")(run_command)
    app.command("prepare-labeling")(prepare_command)
    app.command("labeling-demo")(demo_command)
    app.command("import-labeling-review")(import_command)
    app.command("prepare-optimized40")(prepare_optimized_command)
    app.command("optimized-preflight")(optimized_preflight_command)
    app.command("run-optimized40")(optimized_run_command)


def prepare_optimized_command(
    no_explanations: Annotated[bool, typer.Option()] = False,
    minimal_review: Annotated[bool, typer.Option()] = False,
    sonnet_default: Annotated[bool, typer.Option()] = False,
    output: Annotated[Path, typer.Option()] = Path("data/annotation/optimized-comparison-40-v1"),
    index: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/legacy/optimized40_launches.v1.json"
    ),
):
    """Prepare independent run/smoke roots from the frozen40; no network or env reads."""
    from entity_matching.annotation.legacy.labeling_optimized_setup import (
        prepare_optimized_comparison,
    )

    try:
        report = prepare_optimized_comparison(
            output,
            index,
            no_explanations=no_explanations,
            minimal_review=minimal_review,
            sonnet_default=sonnet_default,
        )
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError):
        _error()
    typer.echo(json.dumps(report, indent=2))


def optimized_preflight_command(
    run_id: Annotated[str, typer.Option()],
    index: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/legacy/optimized40_launches.v1.json"
    ),
):
    """Verify selection, execution/config/code and role binding, never inspect keys."""
    from entity_matching.annotation.legacy.labeling_optimized_setup import resolve_optimized_job

    try:
        root, pin, config, count = resolve_optimized_job(index, run_id)
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError):
        _error()
    typer.echo(
        json.dumps(
            {
                "status": "OFFLINE_VERIFIED",
                "job": run_id,
                "execution_id": config.execution_id,
                "pairs": count,
                "setup_manifest_sha256": pin,
                "models": {"llm": config.annotator_model, "agent": config.agent_model},
                "credentials": {
                    "annotator": "API_KEY_LLM",
                    "agent": "API_KEY_AGENT",
                    "status": "NOT_TESTED",
                },
                "caps": {
                    "calls": config.max_calls,
                    "total_tokens": config.max_total_tokens,
                    "output_by_role": {
                        r: output_token_limit(config, r) for r in ("annotator", "agent")
                    },
                },
                "api_calls_this_command": 0,
                "checkpoint_present": (root / "run/ledger.sqlite3").is_file(),
                "cost_usd": None,
                "gold_pairs": 0,
            },
            indent=2,
        )
    )


def optimized_run_command(
    run_id: Annotated[str, typer.Option()],
    index: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/legacy/optimized40_launches.v1.json"
    ),
    live: Annotated[bool, typer.Option()] = False,
    max_new_pairs: Annotated[int | None, typer.Option(min=1, max=40)] = None,
    workers: Annotated[int, typer.Option(min=1, max=4)] = 4,
):
    """One explicit optimized run; no automatic smoke/batch/repetition chain."""
    from entity_matching.annotation.legacy.labeling_optimized_setup import resolve_optimized_job

    try:
        root, pin, _, count = resolve_optimized_job(index, run_id, validate_setup=False)
        if max_new_pairs is not None and max_new_pairs > count:
            raise ValueError("Operator limit exceeds this job")
        report = run_labeling_setup(
            root,
            expected_manifest_sha256=pin,
            live=live,
            max_new_pairs=max_new_pairs,
            workers=workers,
        )
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError, sqlite3.Error):
        _error()
    typer.echo(json.dumps(report, indent=2))


def _launch(path):
    data = json.loads(Path(path).read_bytes())
    if (
        set(data) != {"schema_version", "setup_directory", "setup_manifest_sha256"}
        or data["schema_version"] != "candidate_labeling_launch.v1"
    ):
        raise ValueError
    return Path(data["setup_directory"]), data["setup_manifest_sha256"]


def _error():
    typer.echo(
        "Error: Labeling setup/run validation failed. No raw response or credential is displayed.",
        err=True,
    )
    raise typer.Exit(code=1) from None


def preflight_command(launch_config: Annotated[Path, typer.Option()] = DEFAULT_LAUNCH):
    """Validate pinned source/config/code without loading credentials or contacting HH Tech."""
    try:
        root, pin = _launch(launch_config)
        batch, config = load_labeling_setup(root, expected_manifest_sha256=pin)
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError):
        _error()
    roles = ("annotator",) if isinstance(config, SourceLabelingConfig) else ("annotator", "agent")
    typer.echo(
        json.dumps(
            {
                "status": "READY_FOR_EXPLICIT_LIVE_LAUNCH",
                "pairs": len(batch.items),
                "provider": config.provider,
                "models": {"llm": config.annotator_model, "agent": config.agent_model},
                "credential_variables": {"annotator": "API_KEY_LLM", "agent": "API_KEY_AGENT"},
                "required_roles": list(roles),
                "reviewer_mode": getattr(config, "reviewer_mode", "legacy_required"),
                "protocol": getattr(config, "protocol", "evidence.v1"),
                "identity_profile_pin": getattr(config, "profile_config_sha256", None),
                "caps": {
                    "calls": config.max_calls,
                    "total_tokens": config.max_total_tokens,
                    "output_tokens_per_call": config.max_output_tokens,
                    "output_tokens_by_role": {
                        r: output_token_limit(config, r) for r in ("annotator", "agent")
                    },
                },
                "api_calls": 0,
                "credentials": "NOT_TESTED_OFFLINE",
                "cost_usd": None,
                "gold_approval": False,
            },
            indent=2,
        )
    )


def run_command(
    launch_config: Annotated[Path, typer.Option()] = DEFAULT_LAUNCH,
    live: Annotated[bool, typer.Option()] = False,
    max_new_pairs: Annotated[int | None, typer.Option(min=1, max=100)] = None,
    workers: Annotated[int, typer.Option(min=1, max=4)] = 1,
):
    """Run only the pinned train batch; --live authorizes network/billing. No automatic replay."""
    if not live:
        preflight_command(launch_config)
        return
    try:
        root, pin = _launch(launch_config)
        report = run_labeling_setup(
            root,
            expected_manifest_sha256=pin,
            live=True,
            max_new_pairs=max_new_pairs,
            workers=workers,
        )
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError, sqlite3.Error):
        _error()
    typer.echo(json.dumps(report, indent=2))
    if (
        report["stop_reason"] is not None
        or report["states"].get("failed", 0)
        or report["states"].get("interrupted", 0)
    ):
        raise typer.Exit(code=2)


def prepare_command(
    output: Annotated[Path, typer.Option()],
    workset: Annotated[Path, typer.Option()] = Path("data/annotation/workset-10k-2026-10-29"),
    expanded: Annotated[Path, typer.Option()] = Path(
        "data/experiments/catalog_expansion_v1/pool-30k-2026-10-29"
    ),
    snapshot: Annotated[Path, typer.Option()] = Path("data/baseline/catalog_handoff_pilot_v1"),
    index_run: Annotated[Path, typer.Option()] = Path(
        "data/experiments/catalog_lexical_v2/handoff-pilot-v1"
    ),
    workset_pin: Annotated[
        str, typer.Option()
    ] = "cabb6c38a689c3007aaf4531bc39292ba99ea51f2493126230d37fa81feed3f8",
    config: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/legacy/labeling_hhtech_50.json"
    ),
    guideline: Annotated[Path, typer.Option()] = Path("docs/material-goods-guideline-v0.md"),
    limit: Annotated[int, typer.Option(min=1, max=100)] = 50,
    offset: Annotated[int, typer.Option(min=0)] = 0,
):
    """Build a new source-verified train launch; never invokes providers."""
    try:
        settings = parse_labeling_config(config.read_bytes())
        report = prepare_labeling_setup(
            output,
            workset,
            expanded,
            snapshot,
            index_run,
            settings,
            workset_pin=workset_pin,
            guideline_path=guideline,
            limit=limit,
            offset=offset,
        )
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError):
        _error()
    typer.echo(json.dumps(report, indent=2))


def demo_command(output: Annotated[Path, typer.Option()]):
    """Fabricated end-to-end example, zero network, no matching-accuracy claim."""
    try:
        report = labeling_demo(output)
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError):
        _error()
    typer.echo(json.dumps(report, indent=2))


def import_command(
    submission: Annotated[Path, typer.Option()],
    launch_config: Annotated[Path, typer.Option()] = DEFAULT_LAUNCH,
    timing: Annotated[Path | None, typer.Option()] = None,
):
    """Append one reviewer's saved JSON; no model calls or gold approval."""
    try:
        root, pin = _launch(launch_config)
        report = import_labeling_review(
            root, submission, expected_manifest_sha256=pin, timing_path=timing
        )
    except (LabelingPipelineError, ValueError, TypeError, KeyError, OSError):
        _error()
    typer.echo(json.dumps(report, indent=2))
