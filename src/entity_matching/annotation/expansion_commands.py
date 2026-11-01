"""Offline query-expansion CLI; independent of model providers and API credentials."""

from pathlib import Path
from typing import Annotated

import typer

from entity_matching.config import load_domain_policy
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.expansion import (
    ExpansionConfig,
    ExpansionError,
    expand_candidate_pool,
    verify_expanded_pool,
)


def register_expansion_commands(app):
    app.command("build-expanded-pool")(build_expanded_pool_command)


def build_expanded_pool_command(
    snapshot_dir: Annotated[Path, typer.Option()],
    index_run: Annotated[Path, typer.Option()],
    output: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()] = Path(
        "configs/experiments/catalog_expansion_30k.json"
    ),
    lexical_config: Annotated[Path, typer.Option()] = Path(
        "configs/experiments/catalog_lexical_v2.json"
    ),
    domain_config: Annotated[Path, typer.Option()] = Path("configs/domains/material_goods.json"),
    resume: Annotated[bool, typer.Option()] = False,
    verify: Annotated[bool, typer.Option()] = False,
    manifest_sha256: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Expand immutable lexical sources or verify a completed pool; zero model calls."""
    import json

    try:
        if verify:
            if manifest_sha256 is None or resume:
                raise ExpansionError("Verification requires a manifest pin")
            report = verify_expanded_pool(
                output, snapshot_dir, index_run, expected_manifest_sha256=manifest_sha256
            )
        else:
            if manifest_sha256 is not None:
                raise ExpansionError("Manifest pin belongs to verification")
            report = expand_candidate_pool(
                snapshot_dir,
                index_run,
                output,
                ExpansionConfig.model_validate_json(config.read_bytes()),
                LexicalExperimentConfig.model_validate_json(lexical_config.read_bytes()),
                load_domain_policy(domain_config),
                resume=resume,
            )
    except (ExpansionError, ValueError, TypeError, OSError):
        typer.echo("Error: Candidate pool expansion or verification failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))
