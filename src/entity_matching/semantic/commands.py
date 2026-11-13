import json
import sys
import time
from pathlib import Path
from typing import Annotated

import typer

from entity_matching.catalog.query_selection import (
    CatalogQueryConfig,
    QuerySetError,
    build_catalog_queries,
    inspect_catalog_queries,
)
from entity_matching.config import ConfigurationError, load_domain_policy, read_config
from entity_matching.semantic.bucketed import build_bucketed_candidates
from entity_matching.semantic.cluster_preflight import (
    ClusterExperimentConfig,
    ClusterPreflightError,
    preflight_cluster_experiment,
)
from entity_matching.semantic.contracts import (
    HybridBucketedCandidateConfig,
    HybridCandidateConfig,
    HybridIndexConfig,
)
from entity_matching.semantic.index import (
    HybridIndexError,
    build_hybrid_index,
    inspect_hybrid_index,
)
from entity_matching.semantic.model import SemanticModelError, prepare_semantic_model
from entity_matching.semantic.pipeline import HybridRunError, build_hybrid_candidates


class _ProgressRenderer:
    """TTY-only progress bar showing counts and session time; no record data."""

    def __init__(self, label: str, unit: str) -> None:
        self.label = label
        self.unit = unit
        self.live = sys.stdout.isatty()
        self.rendered = False

    def __call__(self, completed: int, total: int, session_seconds: float) -> None:
        if not self.live:
            return
        percent = (completed / total * 100) if total else 100.0
        filled = round((completed / total) * 30) if total else 30
        bar = "#" * filled + "-" * (30 - filled)
        minutes, seconds = divmod(int(session_seconds), 60)
        hours, minutes = divmod(minutes, 60)
        elapsed = f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"
        sys.stdout.write(
            f"\r{self.label} [{bar}] {completed:,}/{total:,} {self.unit}"
            f" ({percent:5.1f}%) | session {elapsed}".ljust(110)
        )
        sys.stdout.flush()
        self.rendered = True

    def finish(self) -> None:
        if self.rendered:
            sys.stdout.write("\n")
            sys.stdout.flush()
            self.rendered = False


def register_semantic_commands(app: typer.Typer) -> None:
    @app.command("preflight-cluster-candidates")
    def preflight_cluster_candidates_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        index_dir: Annotated[Path, typer.Option()],
        config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/cluster_candidates_500k_v1.json"
        ),
        domain_config: Annotated[Path, typer.Option()] = Path(
            "configs/domains/material_goods.json"
        ),
    ) -> None:
        """Read-only eligibility check; does not build clusters or candidate pairs."""
        try:
            report = preflight_cluster_experiment(
                snapshot_dir,
                index_dir,
                load_domain_policy(domain_config),
                read_config(config, ClusterExperimentConfig),
            )
        except (ConfigurationError, ClusterPreflightError):
            typer.echo("Error: Cluster experiment preflight failed", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))
    @app.command("build-cluster-candidates")
    def build_cluster_candidates_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        index_dir: Annotated[Path, typer.Option()],
        run_id: Annotated[str, typer.Option()],
        experiments_root: Annotated[Path, typer.Option()] = Path(
            "data/experiments/cluster_candidates_v1"
        ),
        config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/cluster_candidates_500k_v1.json"
        ),
        domain_config: Annotated[Path, typer.Option()] = Path(
            "configs/domains/material_goods.json"
        ),
        resume: Annotated[bool, typer.Option()] = False,
    ) -> None:
        """Build isolated unlabeled cluster-local candidates; never change the baseline."""
        try:
            from entity_matching.semantic.cluster_candidates import run_cluster_candidates
            report = run_cluster_candidates(
                snapshot_dir,
                index_dir,
                experiments_root,
                run_id,
                load_domain_policy(domain_config),
                read_config(config, ClusterExperimentConfig),
                resume=resume,
            )
        except (ConfigurationError, ClusterPreflightError):
            typer.echo("Error: Cluster candidate run failed; inspect checkpoint and sanitized events", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))
    @app.command("study-cluster-feasibility")
    def study_cluster_feasibility_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        index_dir: Annotated[Path, typer.Option()],
        output: Annotated[Path, typer.Option()],
        config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/cluster_candidates_500k_v1.json"
        ),
        study_config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/cluster_feasibility_v1.json"
        ),
        domain_config: Annotated[Path, typer.Option()] = Path(
            "configs/domains/material_goods.json"
        ),
    ) -> None:
        """Evaluate sampled quantized vectors; never modify the existing index."""
        try:
            from entity_matching.semantic.cluster_study import (
                ClusterStudyConfig,
                study_cluster_feasibility,
            )
            report = study_cluster_feasibility(
                snapshot_dir,
                index_dir,
                load_domain_policy(domain_config),
                read_config(config, ClusterExperimentConfig),
                read_config(study_config, ClusterStudyConfig),
                output,
            )
        except (ConfigurationError, ClusterPreflightError, ImportError, OSError, ValueError):
            typer.echo("Error: Cluster feasibility study failed", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))

    @app.command("build-catalog-queries")
    def build_queries_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        output: Annotated[Path, typer.Option()],
        config: Annotated[Path, typer.Option()] = Path(
            "configs/experiments/catalog_queries_50k_v1.json"
        ),
    ) -> None:
        """Select a larger versioned query set from the immutable catalog."""
        progress = _ProgressRenderer("Query selection", "records")
        started = time.monotonic()
        try:
            report = build_catalog_queries(
                snapshot_dir,
                output,
                read_config(config, CatalogQueryConfig),
                progress_callback=lambda completed, total, _seconds: progress(
                    completed, total, time.monotonic() - started
                ),
            )
        except QuerySetError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(code=1) from None
        except (ConfigurationError, OSError, ValueError):
            typer.echo("Error: Query selection failed; no complete query set published", err=True)
            raise typer.Exit(code=1) from None
        finally:
            progress.finish()
        typer.echo(json.dumps(report, indent=2))

    @app.command("inspect-catalog-queries")
    def inspect_queries_command(
        snapshot_dir: Annotated[Path, typer.Option()],
        query_set_dir: Annotated[Path, typer.Option()],
    ) -> None:
        """Verify a query set and report aggregate coverage only."""
        try:
            report = inspect_catalog_queries(snapshot_dir, query_set_dir)
        except (QuerySetError, OSError, ValueError):
            typer.echo("Error: Query set verification failed", err=True)
            raise typer.Exit(code=1) from None
        typer.echo(json.dumps(report, indent=2))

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
        lexical_progress = _ProgressRenderer("Lexical", "records")
        semantic_progress = _ProgressRenderer("Semantic", "records")
        semantic_started = False

        def render_semantic(completed: int, total: int, session_seconds: float) -> None:
            nonlocal semantic_started
            if not semantic_started:
                lexical_progress.finish()
                semantic_started = True
            semantic_progress(completed, total, session_seconds)

        try:
            if lexical_progress.live:
                typer.echo("Hybrid index: building lexical and semantic indexes.")
            report = build_hybrid_index(
                snapshot_dir,
                model_dir,
                output,
                read_config(config, HybridIndexConfig),
                resume=resume,
                stop_after_records=stop_after_records,
                lexical_progress_callback=lexical_progress,
                progress_callback=render_semantic,
            )
        except (ConfigurationError, HybridIndexError, ValueError) as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(code=1) from None
        except OSError:
            typer.echo(
                "Error: Hybrid index filesystem operation failed; check free space and permissions",
                err=True,
            )
            raise typer.Exit(code=1) from None
        finally:
            lexical_progress.finish()
            semantic_progress.finish()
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
            "configs/experiments/catalog_hybrid_bucketed_candidates_100k_v2.json"
        ),
        domain_config: Annotated[Path, typer.Option()] = Path(
            "configs/domains/material_goods.json"
        ),
        attribute_rules: Annotated[Path, typer.Option()] = Path(
            "configs/annotation/attribute_rules.v1.json"
        ),
        query_set_dir: Annotated[Path | None, typer.Option()] = None,
        resume: Annotated[bool, typer.Option()] = False,
        stop_after_queries: Annotated[int | None, typer.Option(min=1)] = None,
    ) -> None:
        """Build a standard unlabeled candidate handoff from the reusable hybrid index."""
        progress = _ProgressRenderer("Retrieval", "queries")
        started = time.monotonic()

        def bucket_progress(stage, completed, total, extra, extra_total):
            if progress.rendered and stage != progress.label:
                progress.finish()
            progress.label = stage
            progress.unit = "queries" if stage == "Retrieval" else "pairs"
            progress(completed, total, time.monotonic() - started)
            if progress.live:
                sys.stdout.write(
                    f" | {'raw pairs' if stage == 'Retrieval' else 'buckets missing'} {extra:,}/{extra_total:,}"
                )
                sys.stdout.flush()

        try:
            schema = json.loads(config.read_bytes()).get("schema_version")
            if schema == "catalog_hybrid_bucketed_candidates.v2":
                report = build_bucketed_candidates(
                    snapshot_dir,
                    index_dir,
                    experiments_root,
                    run_id,
                    read_config(config, HybridBucketedCandidateConfig),
                    load_domain_policy(domain_config),
                    attribute_rules_path=attribute_rules,
                    query_set_dir=query_set_dir,
                    resume=resume,
                    stop_after_queries=stop_after_queries,
                    progress_callback=bucket_progress,
                )
            elif schema == "catalog_hybrid_candidates.v1":
                if query_set_dir is not None:
                    raise ConfigurationError("External query sets require bucketed v2")
                report = build_hybrid_candidates(
                    snapshot_dir,
                    index_dir,
                    experiments_root,
                    run_id,
                    read_config(config, HybridCandidateConfig),
                    load_domain_policy(domain_config),
                    resume=resume,
                    stop_after_queries=stop_after_queries,
                    progress_callback=progress,
                )
            else:
                raise ConfigurationError("Unsupported hybrid candidate config version")
        except (ConfigurationError, HybridRunError, OSError, ValueError):
            typer.echo("Error: Hybrid candidate run failed; no complete run published", err=True)
            raise typer.Exit(code=1) from None
        finally:
            progress.finish()
        typer.echo(json.dumps(report, indent=2))
        if report["status"] == "paused":
            raise typer.Exit(code=2)
