import json
import sys
from pathlib import Path
from typing import Annotated

import typer

from entity_matching.config import ConfigurationError, load_domain_policy, read_config
from entity_matching.data_browser import BrowserError
from entity_matching.representatives.contracts import RepresentativeConfig, RepresentativeError
from entity_matching.representatives.dashboard_server import serve_representatives
from entity_matching.representatives.pipeline import preflight, run


def register_representative_commands(app: typer.Typer) -> None:
    @app.command("serve-representatives")
    def serve_command(
        runs_dir: Annotated[Path, typer.Option()] = Path("data/representatives/runs"),
        port: Annotated[int, typer.Option(min=0, max=65535)] = 8788,
    ) -> None:
        """Serve only aggregate representative charts on localhost."""
        try:
            serve_representatives(runs_dir, port)
        except (OSError, BrowserError):
            typer.echo("Error: Representative dashboard unavailable", err=True)
            raise typer.Exit(1) from None

    @app.command("preflight-representatives")
    def preflight_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        index_dir: Annotated[Path, typer.Option()],
        config: Annotated[Path, typer.Option()] = Path("configs/experiments/representatives_v2.json"),
        domain_config: Annotated[Path, typer.Option()] = Path("configs/domains/material_goods.json"),
    ) -> None:
        try:
            report = preflight(snapshot_dir, index_dir, load_domain_policy(domain_config),
                               read_config(config, RepresentativeConfig))
        except (RepresentativeError, ConfigurationError):
            typer.echo("Error: Representative preflight failed", err=True)
            raise typer.Exit(1) from None
        typer.echo(json.dumps(report, indent=2))

    @app.command("build-representatives")
    def build_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        index_dir: Annotated[Path, typer.Option()],
        run_id: Annotated[str, typer.Option()],
        output_root: Annotated[Path, typer.Option()] = Path("data/representatives/runs"),
        config: Annotated[Path, typer.Option()] = Path("configs/experiments/representatives_v2.json"),
        domain_config: Annotated[Path, typer.Option()] = Path("configs/domains/material_goods.json"),
        resume: Annotated[bool, typer.Option()] = False,
    ) -> None:
        last_stage = None
        rendered = False

        def display(stage, completed, total, elapsed, rss, disk, free):
            nonlocal last_stage, rendered
            if not sys.stderr.isatty() and stage == last_stage and completed < total:
                return
            if sys.stderr.isatty() and stage != last_stage and rendered:
                typer.echo("", err=True)
            fraction = min(1.0, completed / total) if total else 1.0
            filled = round(fraction * 24)
            line = (f"{stage:<11} [{chr(35) * filled}{chr(45) * (24 - filled)}] "
                    f"{completed:,}/{total:,} {fraction:5.1%} | "
                    f"{elapsed / 60:.1f}m | RAM {rss / 2**30:.2f} GiB | "
                    f"run {disk / 2**30:.2f} GiB | free {free / 2**30:.1f} GiB")
            sys.stderr.write(("\r" if sys.stderr.isatty() else "") + line +
                             ("\n" if not sys.stderr.isatty() else ""))
            sys.stderr.flush()
            rendered = True
            last_stage = stage

        try:
            report = run(snapshot_dir, index_dir, output_root, run_id,
                         load_domain_policy(domain_config),
                         read_config(config, RepresentativeConfig), resume=resume, progress=display)
        except (RepresentativeError, ConfigurationError, OSError, ValueError):
            typer.echo("Error: Representative run failed; inspect local checkpoint", err=True)
            raise typer.Exit(1) from None
        finally:
            if rendered and sys.stderr.isatty():
                typer.echo("", err=True)
        typer.echo(json.dumps(report, indent=2))
