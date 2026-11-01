"""Read-only operational reporting commands; no annotation model calls."""

from pathlib import Path
from typing import Annotated

import typer


def register_reporting_commands(app):
    app.command("watch-baseline")(watch_baseline_command)
    app.command("report-lexical-run")(report_lexical_run_command)


def watch_baseline_command(
    output: Annotated[Path, typer.Option()],
    interval_seconds: Annotated[int, typer.Option(min=1, max=60)] = 2,
    once: Annotated[bool, typer.Option()] = False,
) -> None:
    """Render aggregate, read-only baseline progress from a partial run."""
    import json
    import sys
    import time

    if output.name.endswith(".partial"):
        partial = output
        complete = output.with_name(output.name.removesuffix(".partial"))
    else:
        partial = output.with_name(output.name + ".partial")
        complete = output

    def duration(seconds: object) -> str:
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds < 0:
            return "--:--"
        import math

        if not math.isfinite(seconds):
            return "--:--"
        total_seconds = int(seconds)
        minutes, remainder = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02}:{remainder:02}" if hours else f"{minutes:02}:{remainder:02}"

    def render_progress() -> tuple[str, bool]:
        if (partial / "failure.json").is_file():
            return "Baseline status: failed; no complete snapshot was published", True
        progress_path = partial / "progress.json"
        if progress_path.is_file():
            try:
                progress = json.loads(progress_path.read_text(encoding="utf-8"))
                completed = progress["completed_queries"]
                total = progress["total_queries"]
                seconds = progress.get("session_seconds")
                if (
                    not isinstance(completed, int)
                    or isinstance(completed, bool)
                    or not isinstance(total, int)
                    or isinstance(total, bool)
                    or total < 1
                    or not 0 <= completed <= total
                ):
                    raise ValueError("Invalid aggregate progress")
            except (OSError, ValueError, KeyError, TypeError):
                return "Waiting for a readable aggregate progress checkpoint", False
            percent = (completed / total) * 100
            filled = round((completed / total) * 30)
            bar = "#" * filled + "-" * (30 - filled)
            return (
                (
                    f"Retrieval [{bar}] {completed:,}/{total:,} ({percent:5.1f}%) | "
                    f"session {duration(seconds)}"
                ),
                False,
            )
        if (complete / "run_summary.json").is_file():
            return "Baseline status: complete; published snapshot is available", True
        if partial.is_dir():
            return (
                "Preparing baseline artifacts; retrieval progress starts after the first checkpoint",
                False,
            )
        return "Error: no baseline partial run or published snapshot found", True

    rendered_inline = False
    while True:
        message, finished = render_progress()
        if once:
            typer.echo(message)
            if message.startswith("Error:"):
                raise typer.Exit(code=1)
            if message.startswith("Baseline status: failed"):
                raise typer.Exit(code=2)
            return
        if sys.stdout.isatty() and not finished:
            sys.stdout.write("\r" + message.ljust(110))
            sys.stdout.flush()
            rendered_inline = True
        else:
            if rendered_inline:
                sys.stdout.write("\n")
                rendered_inline = False
            typer.echo(message)
        if finished:
            if message.startswith("Error:"):
                raise typer.Exit(code=1)
            if message.startswith("Baseline status: failed"):
                raise typer.Exit(code=2)
            return
        time.sleep(interval_seconds)


def report_lexical_run_command(
    run_dir: Annotated[Path, typer.Option()],
    snapshot_dir: Annotated[Path | None, typer.Option()] = None,
    gold: Annotated[Path | None, typer.Option()] = None,
) -> None:
    """Produce a LEX05 pilot comparison report for a complete lexical run."""
    from entity_matching.lexical.pipeline import LexicalRunError
    from entity_matching.lexical.report import build_pilot_report

    try:
        report = build_pilot_report(run_dir, snapshot_dir=snapshot_dir, gold_path=gold)
    except (LexicalRunError, OSError, ValueError):
        typer.echo("Error: Lexical pilot report failed; check the run directory", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(report.model_dump_json(indent=2))
    if report.evaluation is not None and report.evaluation.status == "NOT_RUN":
        raise typer.Exit(code=2)
