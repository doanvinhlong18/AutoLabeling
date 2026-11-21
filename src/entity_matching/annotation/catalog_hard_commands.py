"""CLI for top-ten expansion, teacher-selected five, and cooperative pause."""

import json
import sqlite3
from pathlib import Path
from typing import Annotated

import typer

from entity_matching.annotation.catalog_choice_commands import app

POLICY = Path("configs/annotation/catalog_choice_hard5.v2.json")
BASE_POLICY = Path("configs/annotation/catalog_choice_vthh_pilot.v1.json")
SELECTION = Path("configs/annotation/catalog_roundtrip_labeling.v1.json")


@app.command("prepare-hard-campaign")
def prepare_hard_command(base: Path, output: Path) -> None:
    try:
        from entity_matching.annotation.catalog_choice_teacher import TeacherPolicy
        from entity_matching.annotation.catalog_hard_campaign import (
            build_hard_campaign,
            validate_hard_campaign,
        )
        from entity_matching.annotation.catalog_hard_expansion import expand_remaining
        from entity_matching.annotation.catalog_roundtrip_labeling import PoolLabelingConfig

        old = TeacherPolicy.model_validate_json(BASE_POLICY.read_bytes())
        new = TeacherPolicy.model_validate_json(POLICY.read_bytes())
        config = PoolLabelingConfig.model_validate_json(SELECTION.read_bytes())
        if (output / "ready.json").exists():
            _, report = validate_hard_campaign(output, new)
            if Path(report["source"]["source_directory"]).resolve() != base.resolve():
                raise ValueError("Hard campaign belongs to another source")
        else:
            expand_remaining(
                base,
                output,
                "data/baseline/real_catalog_v0_published",
                "data/representatives/runs/pilot-v2-500k-50k-fixed",
                "data/indexes/catalog_hybrid_v1",
                old,
                config,
                on_progress=lambda row: typer.echo(json.dumps(row)),
            )
            report = build_hard_campaign(base, output, old, new, config)
        typer.echo(
            json.dumps(
                {
                    key: report[key]
                    for key in ("tasks", "strata", "old_top5_prefix_changed", "api_calls")
                }
            )
        )
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo(
            "Error: Verify paused source, ten-candidate expansion and hard selection contracts.",
            err=True,
        )
        raise typer.Exit(1) from None


@app.command("run-hard-campaign")
def run_hard_command(
    directory: Path,
    max_calls: Annotated[int | None, typer.Option(min=1)] = None,
    resume: Annotated[bool, typer.Option()] = False,
    live: Annotated[bool, typer.Option()] = False,
) -> None:
    try:
        from entity_matching.annotation.catalog_choice_commands import run_teacher_command
        from entity_matching.annotation.catalog_choice_teacher import TeacherPolicy
        from entity_matching.annotation.catalog_hard_campaign import (
            export_hard_run,
            validate_hard_campaign,
        )
        from entity_matching.annotation.labeling_pipeline import exclusive_run

        policy = TeacherPolicy.model_validate_json(POLICY.read_bytes())
        _, report = validate_hard_campaign(directory, policy)
        budget = report["source"]["new_call_budget"]
        marker = directory / "teacher-run" / "PAUSE_REQUESTED.json"
        if marker.exists() and not resume:
            raise ValueError("Explicit resume required after pause")
        with exclusive_run(Path(report["source"]["source_directory"]) / "teacher-run"):
            if resume and live:
                marker.unlink(missing_ok=True)
            try:
                run_teacher_command(
                    directory / "batch.json",
                    directory / "teacher-run",
                    POLICY,
                    max_calls=min(max_calls or budget, budget),
                    call_budget=budget,
                    provider="deepseek",
                    max_output_tokens=16384,
                    concurrency=20,
                    overnight=True,
                    live=live,
                )
            finally:
                if (directory / "teacher-run" / "catalog-choice-teacher.sqlite3").exists():
                    typer.echo(json.dumps({"export": export_hard_run(directory, policy)}))
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo(
            "Error: Verify pinned hard selection, remaining budget and provider configuration.",
            err=True,
        )
        raise typer.Exit(1) from None


@app.command("export-hard-campaign")
def export_hard_command(directory: Path) -> None:
    try:
        from entity_matching.annotation.catalog_choice_teacher import TeacherPolicy
        from entity_matching.annotation.catalog_hard_campaign import export_hard_run

        report = export_hard_run(directory, TeacherPolicy.model_validate_json(POLICY.read_bytes()))
        typer.echo(json.dumps(report))
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo("Error: Cannot verify hard selection export.", err=True)
        raise typer.Exit(1) from None


@app.command("request-teacher-pause")
def pause_teacher_command(directory: Path) -> None:
    try:
        from contextlib import closing

        from entity_matching.catalog.source import read_only

        with closing(read_only(directory / "catalog-choice-teacher.sqlite3")) as db:
            binding = json.loads(db.execute("SELECT value FROM binding WHERE id=1").fetchone()[0])
        marker = {"batch_sha256": binding["batch_sha256"], "reason": "user_requested_pause"}
        (directory / "PAUSE_REQUESTED.json").write_text(json.dumps(marker), encoding="utf-8")
        typer.echo(
            "Pause requested: existing calls will drain; no attempted task will be replayed."
        )
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo("Error: Verify the active teacher checkpoint.", err=True)
        raise typer.Exit(1) from None
