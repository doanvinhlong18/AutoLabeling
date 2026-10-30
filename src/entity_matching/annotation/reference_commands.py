"""Explicit offline reference planning, independent of model-provider configuration."""

from pathlib import Path
from typing import Annotated

import typer

from entity_matching.annotation.reference_planning_io import (
    prepare_reference_draft,
    verify_reference_draft,
)
from entity_matching.annotation.sampling import SamplingError


def register_reference_commands(app):
    app.command("plan-blind-reference")(plan_reference_command)
    app.command("plan-train-audit")(plan_train_audit_command)


def plan_train_audit_command(
    workset: Annotated[Path, typer.Option()],
    workset_pin: Annotated[str, typer.Option()],
    config: Annotated[Path, typer.Option()],
    exposures: Annotated[Path, typer.Option()],
    output: Annotated[Path, typer.Option()],
    verify_pin: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Plan/replay a train-only scope audit; never label or call a provider."""
    import json

    from entity_matching.annotation.train_audit import prepare_train_audit

    try:
        report = prepare_train_audit(
            workset, workset_pin, config, exposures, output, verify_pin=verify_pin
        )
    except SamplingError:
        typer.echo("Error: Train audit planning or verification failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


def plan_reference_command(
    frame: Annotated[Path, typer.Option()],
    reserved_plan: Annotated[Path, typer.Option()],
    sampling_config: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()],
    output: Annotated[Path, typer.Option()],
    grouping_links: Annotated[Path | None, typer.Option()] = None,
    additional_exclusions: Annotated[Path | None, typer.Option()] = None,
    verify: Annotated[bool, typer.Option()] = False,
    manifest_sha256: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Plan or replay a draft 300–500-pair development reference; never invoke models."""
    import json

    sources = {
        "frame": frame,
        "reserved_plan": reserved_plan,
        "sampling_config": sampling_config,
        "reference_config": config,
    }
    if grouping_links is not None:
        sources["grouping_links"] = grouping_links
    if additional_exclusions is not None:
        sources["additional_exclusions"] = additional_exclusions
    try:
        if verify:
            if manifest_sha256 is None:
                raise SamplingError("Manifest pin required")
            report = verify_reference_draft(
                output, sources, expected_manifest_sha256=manifest_sha256
            )
        else:
            if manifest_sha256 is not None:
                raise SamplingError("Manifest pin belongs to verification")
            report = prepare_reference_draft(output, sources)
    except (SamplingError, ValueError, OSError, TypeError):
        typer.echo("Error: Blind reference draft planning or verification failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))
