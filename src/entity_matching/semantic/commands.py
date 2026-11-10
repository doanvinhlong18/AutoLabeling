import json
from pathlib import Path
from typing import Annotated

import typer

from entity_matching.config import ConfigurationError, load_domain_policy, read_config
from entity_matching.semantic.contracts import HybridCandidateConfig, HybridIndexConfig
from entity_matching.semantic.index import (
    HybridIndexError,
    build_hybrid_index,
    inspect_hybrid_index,
)
from entity_matching.semantic.model import SemanticModelError, prepare_semantic_model
from entity_matching.semantic.pipeline import HybridRunError, build_hybrid_candidates


def register_semantic_commands(app: typer.Typer) -> None:
    @app.command("prepare-semantic-model")
    def prepare_model_command(
        output: Annotated[Path, typer.Option()],
        config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/catalog_hybrid_index_v1.json"
        ),
    ) -> None:
        """Download one pinned model revision and publish a local quantized ONNX artifact."""
        try:
            settings = read_config(config, HybridIndexConfig)
            report = prepare_semantic_model(output, settings.model)
        except (ConfigurationError, SemanticModelError, OSError, ValueError):
            typer.echo("Error: Semantic model preparation failed; no model published", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))

    @app.command("build-hybrid-index")
    def build_index_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        model_dir: Annotated[Path, typer.Option()],
        output: Annotated[Path, typer.Option()],
        config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/catalog_hybrid_index_v1.json"
        ),
        resume: Annotated[bool, typer.Option()] = False,
        stop_after_records: Annotated[int | None, typer.Option(min=1)] = None,
    ) -> None:
        """Build or resume one full-catalog lexical and semantic index."""
        try:
            report = build_hybrid_index(
                snapshot_dir,
                model_dir,
                output,
                read_config(config, HybridIndexConfig),
                resume=resume,
                stop_after_records=stop_after_records,
            )
        except (ConfigurationError, HybridIndexError, OSError, ValueError):
            typer.echo("Error: Hybrid index build failed; no complete index published", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))
        if report["status"] == "paused":
            raise typer.Exit(code=2)

    @app.command("inspect-hybrid-index")
    def inspect_index_command(
        index_dir: Annotated[Path, typer.Option()],
    ) -> None:
        """Verify a published hybrid index and print aggregate metadata only."""
        try:
            report = inspect_hybrid_index(index_dir)
        except (HybridIndexError, OSError, ValueError):
            typer.echo("Error: Hybrid index verification failed", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))

    @app.command("build-hybrid-candidates")
    def build_candidates_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        index_dir: Annotated[Path, typer.Option()],
        run_id: Annotated[str, typer.Option()],
        experiments_root: Annotated[Path, typer.Option()] = Path("data/experiments"),
        config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/catalog_hybrid_candidates_100k_v1.json"
        ),
        domain_config: Annotated[Path, typer.Option()] = Path(
            "configs/domains/material_goods.json"
        ),
        resume: Annotated[bool, typer.Option()] = False,
        stop_after_queries: Annotated[int | None, typer.Option(min=1)] = None,
    ) -> None:
        """Build a standard unlabeled candidate handoff from the reusable hybrid index."""
        try:
            report = build_hybrid_candidates(
                snapshot_dir,
                index_dir,
                experiments_root,
                run_id,
                read_config(config, HybridCandidateConfig),
                load_domain_policy(domain_config),
                resume=resume,
                stop_after_queries=stop_after_queries,
            )
        except (ConfigurationError, HybridRunError, OSError, ValueError):
            typer.echo("Error: Hybrid candidate run failed; no complete run published", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))
        if report["status"] == "paused":
            raise typer.Exit(code=2)
