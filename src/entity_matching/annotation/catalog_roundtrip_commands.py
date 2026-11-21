"""Prepare the independent unlabeled roundtrip pool. Never invokes a teacher."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated, Literal

import typer

from entity_matching.annotation.catalog_choice_commands import app
from entity_matching.annotation.catalog_roundtrip_pool import PoolConfig, RoundtripPool
from entity_matching.annotation.labeling_pipeline import exclusive_run


@app.command("prepare-roundtrip-pool")
def prepare_roundtrip_pool(
    directory: Path,
    output: Path,
    snapshot_dir: Annotated[Path, typer.Option()],
    index_dir: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()] = Path(
        "configs/experiments/catalog_roundtrip_pool.v1.json"
    ),
    stage: Annotated[Literal["all", "forward", "reverse"], typer.Option()] = "all",
    retrieval_workers: Annotated[int | None, typer.Option(min=1, max=8)] = None,
    runtime_config: Annotated[Path | None, typer.Option()] = None,
) -> None:
    """Use ALL catalog seeds for forward retrieval before any reverse retrieval."""

    def progress(update):
        typer.echo(json.dumps(update, ensure_ascii=True), color=False)

    try:
        from entity_matching.annotation.catalog_roundtrip_parallel import (
            ForwardRuntime,
            ordered_forward,
        )
        from entity_matching.annotation.catalog_roundtrip_source import RoundtripSource

        settings = PoolConfig.model_validate_json(config.read_bytes())
        runtime = (
            ForwardRuntime.model_validate_json(runtime_config.read_bytes())
            if runtime_config
            else ForwardRuntime()
        )
        if retrieval_workers is not None:
            runtime = ForwardRuntime(**{**runtime.model_dump(), "workers": retrieval_workers})
        with (
            exclusive_run(output),
            closing(
                RoundtripSource(directory, snapshot_dir, index_dir, settings, progress)
            ) as source,
            closing(RoundtripPool(output, source.binding, settings)) as pool,
        ):
            pool.runtime = runtime.model_dump(mode="json")
            if stage != "reverse":
                progress(
                    {"phase": "forward_runtime", "runtime": pool.runtime, "labeling_api_calls": 0}
                )
                pool.forward_all(
                    source.seeds,
                    source.forward,
                    source.blocked_ids,
                    source.exposed_ids,
                    progress,
                    map_forward=lambda seeds: ordered_forward(
                        source, seeds, runtime.workers, runtime=runtime
                    ),
                )
            if stage != "forward":
                report = pool.reverse_after_full_catalog(source.reverse, progress)
                if report["clean_groups"] == settings.target_groups:
                    progress(pool.export())
                else:
                    raise typer.Exit(2)
    except (ImportError, ValueError, OSError, KeyError, TypeError, RuntimeError, sqlite3.Error):
        typer.echo(
            "Error: Check source bindings, configuration, history locks and checkpoint. No labels requested.",
            err=True,
        )
        raise typer.Exit(1) from None


@app.command("prepare-pool-labeling")
def prepare_pool_labeling_command(
    pool_directory: Path,
    output: Path,
    snapshot_dir: Annotated[Path, typer.Option()],
    policy: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/catalog_roundtrip_labeling.v1.json"
    ),
) -> None:
    """Select a disjoint subset from a complete pool without new retrieval or API calls."""
    try:
        from entity_matching.annotation.catalog_choice_teacher import TeacherPolicy
        from entity_matching.annotation.catalog_roundtrip_labeling import (
            PoolLabelingConfig,
            prepare_pool_labeling,
            validate_pool_labeling,
        )

        settings = PoolLabelingConfig.model_validate_json(config.read_bytes())
        guideline = TeacherPolicy.model_validate_json(policy.read_bytes())
        if (output / "ready.json").exists():
            _, report = validate_pool_labeling(output, guideline, settings)
            if Path(report["pool_directory"]).resolve() != pool_directory.resolve():
                raise ValueError("Selection belongs to a different pool")
        else:
            report = prepare_pool_labeling(
                pool_directory, output, snapshot_dir, guideline, settings
            )
        typer.echo(
            json.dumps(
                {
                    key: report[key]
                    for key in ("selected_groups", "unselected_groups", "strata", "api_calls")
                }
            )
        )
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo("Error: Verify complete pool, source binding and labeling selection.", err=True)
        raise typer.Exit(1) from None


@app.command("run-pool-labeling")
def run_pool_labeling_command(
    directory: Path,
    policy: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/catalog_roundtrip_labeling.v1.json"
    ),
    live: Annotated[bool, typer.Option()] = False,
) -> None:
    """Use the existing capped DeepSeek teacher on the pinned pool selection."""
    try:
        from entity_matching.annotation.catalog_choice_commands import run_teacher_command
        from entity_matching.annotation.catalog_choice_teacher import TeacherPolicy
        from entity_matching.annotation.catalog_roundtrip_labeling import (
            PoolLabelingConfig,
            validate_pool_labeling,
        )

        settings = PoolLabelingConfig.model_validate_json(config.read_bytes())
        guideline = TeacherPolicy.model_validate_json(policy.read_bytes())
        validate_pool_labeling(directory, guideline, settings)
        run_teacher_command(
            directory / "batch.json",
            directory / "teacher-run",
            policy,
            max_calls=settings.sample_groups,
            call_budget=settings.sample_groups,
            provider="deepseek",
            max_output_tokens=settings.max_output_tokens,
            concurrency=settings.concurrency,
            overnight=True,
            live=live,
        )
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo("Error: Verify unchanged pool selection and configured provider.", err=True)
        raise typer.Exit(1) from None
