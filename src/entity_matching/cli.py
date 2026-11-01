from pathlib import Path
from typing import Annotated

import typer

from entity_matching import __version__
from entity_matching.annotation.expansion_commands import register_expansion_commands
from entity_matching.annotation.labeling_commands import register_labeling_commands
from entity_matching.annotation.labeling_job_commands import register_job_commands
from entity_matching.annotation.reference_commands import register_reference_commands
from entity_matching.catalog.contracts import BaselineConfig
from entity_matching.catalog.pipeline import build_baseline
from entity_matching.catalog.source import CatalogError, inspect_catalog
from entity_matching.config import (
    ConfigurationError,
    load_domain_policy,
    load_source_config,
    read_config,
)
from entity_matching.ingestion.inspection import InspectionError, inspect_source
from entity_matching.lexical.report_commands import register_reporting_commands

app = typer.Typer(
    no_args_is_help=True,
    help="EntityMatchingLab: versioned data contracts and read-only ingestion preflight.",
)
register_reporting_commands(app)
register_reference_commands(app)
register_expansion_commands(app)
register_labeling_commands(app)
register_job_commands(app)


@app.command("assisted-demo")
def assisted_demo_command(
    output: Annotated[Path, typer.Option()],
    cases: Annotated[Path, typer.Option()] = Path(
        "tests/fixtures/annotation_calibration_cases.json"
    ),
) -> None:
    """Run a scripted fabricated LLM/Agent/human-packet demo, never a real model."""
    import json

    from entity_matching.annotation.assisted_contracts import AssistedError
    from entity_matching.annotation.assisted_demo import fabricated_demo

    try:
        report = fabricated_demo(output, cases)
    except AssistedError:
        typer.echo("Error: Fabricated assisted demo failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("run-assisted")
def run_assisted_command(
    inputs: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()],
    permits: Annotated[Path, typer.Option()],
    output: Annotated[Path, typer.Option()],
) -> None:
    """Explicitly run an approved development batch with a configured provider."""
    import json

    from entity_matching.annotation.assisted_contracts import (
        AssistedConfig,
        AssistedError,
        ExecutionPermit,
    )
    from entity_matching.annotation.assisted_io import AssistedBatch, publish_assisted_run
    from entity_matching.annotation.model_provider import (
        DeepSeekProvider,
        HHTechProvider,
        OllamaProvider,
    )

    try:
        batch = AssistedBatch.model_validate_json(inputs.read_bytes())
        settings = AssistedConfig.model_validate_json(config.read_bytes())
        grants = tuple(
            ExecutionPermit.model_validate_json(json.dumps(row))
            for row in json.loads(permits.read_bytes())
        )
        providers = {
            "deepseek": DeepSeekProvider,
            "ollama": OllamaProvider,
            "hhtech": HHTechProvider,
        }
        if settings.provider not in providers:
            raise AssistedError("Scripted runs use the demo command")
        report = publish_assisted_run(
            output,
            batch,
            settings,
            providers[settings.provider](),
            permits=grants,
        )
    except (AssistedError, OSError, ValueError, TypeError, KeyError):
        typer.echo(
            "Error: Assisted development run failed; check approved inputs/config/permits", err=True
        )
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))
    if report["failed"]:
        raise typer.Exit(code=2)


@app.command("smoke-hhtech")
def smoke_hhtech_command(
    live: Annotated[
        bool, typer.Option(help="Send ONE small fabricated request (may be billed).")
    ] = False,
    model: Annotated[str, typer.Option()] = "claude-sonnet-5-5",
) -> None:
    """Check gateway configuration; default is offline and never prints the key."""
    import json
    import time

    from entity_matching.annotation.model_provider import HHTechProvider, ProviderError

    if model not in HHTechProvider.models:
        typer.echo("Error: Gateway model is not allowlisted", err=True)
        raise typer.Exit(code=1)
    available = HHTechProvider.credential_available(model)
    if not live:
        typer.echo(json.dumps({"mode": "offline", "credential_available": available, "calls": 0}))
        return
    try:
        started = time.monotonic()
        reply = HHTechProvider().complete(
            model=model,
            messages=[
                {"role": "system", "content": 'Return only JSON: {"ok": true}.'},
                {"role": "user", "content": "Fabricated connectivity test; no business data."},
            ],
            max_tokens=128,
            timeout=30,
        )
        if reply.finish_reason != "stop" or json.loads(reply.content) != {"ok": True}:
            raise ValueError("Smoke response is invalid")
    except (ProviderError, ValueError, TypeError, OSError) as error:
        code = getattr(error, "status_code", None)
        suffix = f" HTTP status: {code}." if type(code) is int and 100 <= code <= 599 else ""
        typer.echo(
            "Error: Gateway smoke failed; check local key, credit, model entitlement and endpoint. "
            "No response body or credential is displayed." + suffix,
            err=True,
        )
        raise typer.Exit(code=1) from None
    typer.echo(
        json.dumps(
            {
                "mode": "live_fabricated_only",
                "calls": 1,
                "requested_model": model,
                "returned_model_matches_requested": reply.model == model,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "billing_verified": False,
                "matching_quality": "NOT_EVALUATED",
            }
        )
    )


@app.command("prepare-assisted")
def prepare_assisted_command(
    snapshot_dir: Annotated[Path, typer.Option()],
    run_dir: Annotated[Path, typer.Option()],
    calibration_dir: Annotated[Path, typer.Option()],
    calibration_protocol: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()],
    assisted_approval: Annotated[Path, typer.Option()],
    guideline: Annotated[Path, typer.Option()],
    output: Annotated[Path, typer.Option()],
) -> None:
    """Prepare new assisted inputs from verified calibration; no model calls or labels."""
    import json

    from entity_matching.annotation.assisted_contracts import AssistedConfig, AssistedError
    from entity_matching.annotation.assisted_preparation import (
        AssistedPreparationApproval,
        prepare_assisted_inputs,
    )
    from entity_matching.annotation.calibration_packets import CalibrationProtocol

    try:
        report = prepare_assisted_inputs(
            snapshot_dir,
            run_dir,
            calibration_dir,
            output,
            CalibrationProtocol.model_validate_json(calibration_protocol.read_bytes()),
            AssistedConfig.model_validate_json(config.read_bytes()),
            AssistedPreparationApproval.model_validate_json(assisted_approval.read_bytes()),
            guideline_path=guideline,
        )
    except (AssistedError, OSError, ValueError, TypeError):
        typer.echo(
            "Error: Assisted source preparation or scoped approval verification failed", err=True
        )
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("evaluate-assisted")
def evaluate_assisted_command(
    run_dir: Annotated[Path, typer.Option()],
    expected_manifest: Annotated[str, typer.Option()],
    reference: Annotated[Path | None, typer.Option()] = None,
) -> None:
    """Verify the run then report fixture metrics, independent evaluation or alignment."""
    import json

    from entity_matching.annotation.assisted_contracts import AssistedError
    from entity_matching.annotation.assisted_evaluation import AssistedReference, evaluate_assisted
    from entity_matching.annotation.assisted_io import load_assisted_run

    try:
        batch, _, results, _, report = load_assisted_run(
            run_dir, expected_manifest_sha256=expected_manifest
        )
        if reference is not None:
            truth = AssistedReference.model_validate_json(reference.read_bytes())
            report = evaluate_assisted(batch.inputs, results, reference=truth)
    except (AssistedError, OSError, ValueError, TypeError):
        typer.echo("Error: Assisted run or evaluation reference verification failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("compare-assisted-reviews")
def compare_assisted_reviews_command(
    run_dir: Annotated[Path, typer.Option()],
    expected_manifest: Annotated[str, typer.Option()],
    first: Annotated[Path, typer.Option()],
    second: Annotated[Path, typer.Option()],
) -> None:
    """Validate two human JSON exports and report disagreements; never accept gold."""
    import json

    from entity_matching.annotation.assisted_contracts import AssistedError, AssistedSubmission
    from entity_matching.annotation.assisted_human import compare_assisted_reviews
    from entity_matching.annotation.assisted_io import load_assisted_run

    try:
        _, _, _, packets, _ = load_assisted_run(run_dir, expected_manifest_sha256=expected_manifest)
        submissions = tuple(
            AssistedSubmission.model_validate_json(path.read_bytes()) for path in (first, second)
        )
        report = compare_assisted_reviews(packets, submissions)
    except (AssistedError, OSError, ValueError, TypeError):
        typer.echo("Error: Assisted human review verification failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("serve-data")
def serve_data_command(
    data_dir: Annotated[Path, typer.Option()] = Path("data"),
    port: Annotated[int, typer.Option(min=1024, max=65535)] = 8787,
) -> None:
    """Browse real local SQLite, JSON and JSONL files read-only on loopback."""
    from entity_matching.data_browser import BrowserError
    from entity_matching.web import serve_data

    try:
        serve_data(data_dir, port)
    except (BrowserError, OSError, RuntimeError, ValueError):
        typer.echo("Error: Cannot start read-only Data Explorer; check root and port", err=True)
        raise typer.Exit(code=1) from None


@app.command("inspect-catalog")
def inspect_catalog_command(
    dataset_dir: Annotated[Path, typer.Option()],
) -> None:
    """Validate the complete catalog read-only; emit aggregate counts only."""
    import json

    try:
        report = inspect_catalog(dataset_dir)
    except (CatalogError, OSError, ValueError):
        typer.echo("Error: Catalog integrity or content validation failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("build-baseline")
def build_baseline_command(
    output: Annotated[Path, typer.Option()],
    dataset_dir: Annotated[Path | None, typer.Option()] = None,
    config: Annotated[Path, typer.Option()] = Path("configs/baselines/catalog_v0.json"),
    domain_config: Annotated[Path, typer.Option()] = Path("configs/domains/material_goods.json"),
    resume: Annotated[bool, typer.Option()] = False,
    stop_after_queries: Annotated[int | None, typer.Option(min=1)] = None,
) -> None:
    """Build real-catalog cross-company pairs, or resume an unchanged partial run."""
    import json
    import sys

    live_progress = sys.stdout.isatty()
    rendered_progress = False

    def render_progress(completed: int, total: int, session_seconds: float) -> None:
        nonlocal rendered_progress
        if not live_progress:
            return
        percent = (completed / total * 100) if total else 100.0
        filled = round((completed / total) * 30) if total else 30
        bar = "#" * filled + "-" * (30 - filled)
        minutes, seconds = divmod(int(session_seconds), 60)
        hours, minutes = divmod(minutes, 60)
        elapsed = f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes:02}:{seconds:02}"
        sys.stdout.write(
            f"\rRetrieval [{bar}] {completed:,}/{total:,} ({percent:5.1f}%) | session {elapsed}".ljust(
                110
            )
        )
        sys.stdout.flush()
        rendered_progress = True

    try:
        if live_progress:
            typer.echo("Baseline: preparing source and catalog; retrieval progress follows.")
        baseline_config = read_config(config, BaselineConfig)
        if output.resolve().is_relative_to(Path("data").resolve()):
            typer.echo(
                "Error: --output must be outside the project data directory; use artifacts/",
                err=True,
            )
            raise typer.Exit(code=1)
        effective_dataset_dir = dataset_dir or baseline_config.dataset_dir
        if effective_dataset_dir is None:
            typer.echo(
                "Error: --dataset-dir is required (or set dataset_dir in the config file)", err=True
            )
            raise typer.Exit(code=1)
        report = build_baseline(
            effective_dataset_dir,
            output,
            baseline_config,
            load_domain_policy(domain_config),
            resume,
            stop_after_queries,
            progress_callback=render_progress,
        )
    except (CatalogError, ConfigurationError, OSError, ValueError):
        typer.echo(
            "Error: Baseline validation or execution failed; no snapshot published", err=True
        )
        raise typer.Exit(code=1) from None
    finally:
        if rendered_progress:
            sys.stdout.write("\n")
            sys.stdout.flush()
    typer.echo(json.dumps(report, indent=2))
    if report["status"] == "paused":
        raise typer.Exit(code=2)


@app.command("watch-baseline")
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
        total_seconds = int(seconds)
        minutes, remainder = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02}:{remainder:02}" if hours else f"{minutes:02}:{remainder:02}"

    def render_progress() -> tuple[str, bool]:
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
        if (partial / "failure.json").is_file():
            return "Baseline status: failed; no complete snapshot was published", True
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
            return
        time.sleep(interval_seconds)


@app.command("inspect-handoff")
def inspect_handoff_command(
    snapshot_dir: Annotated[Path, typer.Option()],
    run_dir: Annotated[Path, typer.Option()],
) -> None:
    """Check lexical pairs/bundles/hits against a locked snapshot, without raw output."""
    import json

    from entity_matching.annotation.handoff import HandoffError, inspect_handoff

    try:
        report = inspect_handoff(snapshot_dir, run_dir)
    except HandoffError:
        typer.echo("Error: Candidate handoff validation failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command()
def version() -> None:
    """Show the package version."""
    typer.echo(__version__)


@app.command("inspect-review-store")
def inspect_review_store_command(
    store_dir: Annotated[Path, typer.Option()],
    expected_head: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Verify a coordinator's review store; report counts and hashes only."""
    import json

    from entity_matching.annotation.review_store import ReviewStoreError, inspect_review_store

    try:
        report = inspect_review_store(store_dir, expected_head_sha256=expected_head)
    except ReviewStoreError:
        typer.echo("Error: Review store verification failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("import-review-submission")
def import_review_submission_command(
    store_dir: Annotated[Path, typer.Option()],
    submission: Annotated[Path, typer.Option()],
    previous: Annotated[Path, typer.Option()],
    reviewer_id: Annotated[str, typer.Option()],
) -> None:
    """Coordinator import with an explicit reviewer assignment and predecessor map."""
    import json

    from entity_matching.annotation.contracts import ReviewSubmission
    from entity_matching.annotation.review_store import ReviewStoreError, import_review_submission

    try:
        payload = ReviewSubmission.model_validate_json(submission.read_bytes())
        predecessors = json.loads(previous.read_bytes())
        if not isinstance(predecessors, dict):
            raise TypeError("Predecessors must be an explicit object")
        report = import_review_submission(
            store_dir,
            payload,
            assigned_reviewer_id=reviewer_id,
            expected_previous=predecessors,
        )
    except (OSError, ValueError, TypeError, ReviewStoreError):
        typer.echo("Error: Review submission import failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("calibration-report")
def calibration_report_command(
    store_dir: Annotated[Path, typer.Option()],
    timing: Annotated[list[Path] | None, typer.Option()] = None,
) -> None:
    """Aggregate initial development judgments; held-out/train are rejected."""
    import json

    from entity_matching.annotation.calibration import calibration_report
    from entity_matching.annotation.review_store import ReviewStoreError

    try:
        if timing:
            from entity_matching.annotation.calibration_timing import (
                load_timing_sidecars,
                timed_calibration_report,
            )

            report = timed_calibration_report(store_dir, load_timing_sidecars(timing))
        else:
            report = calibration_report(store_dir)
    except ReviewStoreError:
        typer.echo("Error: Development calibration report failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("prepare-calibration")
def prepare_calibration_command(
    snapshot_dir: Annotated[Path, typer.Option()],
    run_dir: Annotated[Path, typer.Option()],
    output: Annotated[Path, typer.Option()],
    protocol: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/calibration_development_v1.json"
    ),
    guideline: Annotated[Path, typer.Option()] = Path(
        "docs/material-goods-annotation-guideline.md"
    ),
) -> None:
    """Prepare approved development packets; never create judgments or gold."""
    import json
    from datetime import UTC, datetime

    from entity_matching.annotation.calibration_packets import (
        CalibrationPacketError,
        CalibrationProtocol,
        prepare_calibration,
    )

    try:
        config = CalibrationProtocol.model_validate_json(protocol.read_bytes())
        report = prepare_calibration(
            snapshot_dir,
            run_dir,
            output,
            config,
            guideline_path=guideline,
            created_at=datetime.now(UTC),
        )
    except (OSError, ValueError, TypeError, CalibrationPacketError):
        typer.echo("Error: Development calibration packet preparation failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("inspect-calibration")
def inspect_calibration_command(
    release_dir: Annotated[Path, typer.Option()],
    expected_manifest: Annotated[str, typer.Option()],
    protocol: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/calibration_development_v1.json"
    ),
) -> None:
    """Verify a calibration release using a coordinator's trusted digest."""
    import json

    from entity_matching.annotation.calibration_packets import (
        CalibrationPacketError,
        CalibrationProtocol,
        load_calibration_release,
    )

    try:
        config = CalibrationProtocol.model_validate_json(protocol.read_bytes())
        plan, packets = load_calibration_release(
            release_dir, config, expected_manifest_sha256=expected_manifest
        )
        report = {
            "status": "PASS",
            "purpose": "development",
            "sample_pairs": len(plan.selected),
            "reviewers": len(packets),
            "reserved_development_records": len(plan.reserved_development_records),
            "labels_created": 0,
        }
    except (OSError, ValueError, TypeError, CalibrationPacketError):
        typer.echo("Error: Calibration release verification failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("init-calibration-store")
def init_calibration_store_command(
    release_dir: Annotated[Path, typer.Option()],
    store_dir: Annotated[Path, typer.Option()],
    expected_manifest: Annotated[str, typer.Option()],
    protocol: Annotated[Path, typer.Option()] = Path(
        "configs/annotation/calibration_development_v1.json"
    ),
) -> None:
    """Coordinator bootstrap from verified packets; repeated calls preserve history."""
    import json

    from entity_matching.annotation.calibration_packets import (
        CalibrationPacketError,
        CalibrationProtocol,
        load_calibration_release,
    )
    from entity_matching.annotation.contracts import contract_sha256
    from entity_matching.annotation.review_store import (
        ReviewStoreError,
        create_review_store,
        inspect_review_store,
        register_review_packet,
    )

    try:
        config = CalibrationProtocol.model_validate_json(protocol.read_bytes())
        plan, packets = load_calibration_release(
            release_dir, config, expected_manifest_sha256=expected_manifest
        )
        root = store_dir.resolve()
        release = release_dir.resolve(strict=True)
        if root == release or release in root.parents or root in release.parents:
            raise ValueError("Mutable review storage must be separate from the packet release")
        if not root.exists():
            create_review_store(root, plan.context, config.reviewer_ids)
        for packet in packets:
            register_review_packet(
                root,
                packet,
                assigned_reviewer_id=packet.reviewer_id,
                expected_packet_sha256=contract_sha256(packet),
            )
        report = inspect_review_store(root)
    except (OSError, ValueError, TypeError, CalibrationPacketError, ReviewStoreError):
        typer.echo("Error: Calibration store bootstrap failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))


@app.command("build-lexical-run")
def build_lexical_run_command(
    snapshot_dir: Annotated[Path, typer.Option()],
    run_id: Annotated[str, typer.Option()],
    experiments_root: Annotated[Path, typer.Option()] = Path("data/experiments"),
    config: Annotated[Path, typer.Option()] = Path("configs/experiments/catalog_lexical_v2.json"),
    domain_config: Annotated[Path, typer.Option()] = Path("configs/domains/material_goods.json"),
    gold: Annotated[Path | None, typer.Option()] = None,
    resume: Annotated[bool, typer.Option()] = False,
    stop_after_queries: Annotated[int | None, typer.Option(min=1)] = None,
) -> None:
    """Build an isolated lexical v2 run over a published snapshot; counts only."""
    import json

    from entity_matching.lexical.contracts import LexicalExperimentConfig
    from entity_matching.lexical.pipeline import LexicalRunError, build_lexical_run

    try:
        report = build_lexical_run(
            snapshot_dir,
            experiments_root,
            run_id,
            read_config(config, LexicalExperimentConfig),
            load_domain_policy(domain_config),
            gold_path=gold,
            resume=resume,
            stop_after_queries=stop_after_queries,
        )
    except (ConfigurationError, LexicalRunError, OSError, ValueError):
        typer.echo("Error: Lexical run validation or execution failed; no run published", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(json.dumps(report, indent=2))
    if report["status"] == "paused":
        raise typer.Exit(code=2)


@app.command("evaluate-lexical-run")
def evaluate_lexical_run_command(
    run_dir: Annotated[Path, typer.Option()],
    gold: Annotated[Path | None, typer.Option()] = None,
) -> None:
    """Score a complete lexical run against development gold; NOT_RUN without valid gold."""
    from entity_matching.lexical.pipeline import LexicalRunError, evaluate_run

    try:
        report = evaluate_run(run_dir, gold)
    except (LexicalRunError, OSError, ValueError):
        typer.echo("Error: Lexical run evaluation failed", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(report.model_dump_json(indent=2))
    if report.status == "NOT_RUN":
        raise typer.Exit(code=2)


@app.command("report-lexical-run")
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


@app.command("validate-config")
def validate_config(
    source_config: Annotated[Path, typer.Option()] = Path("configs/sources/tax_vthh.json"),
    domain_config: Annotated[Path, typer.Option()] = Path("configs/domains/material_goods.json"),
) -> None:
    """Validate source and provisional domain configuration without loading raw data."""
    try:
        source = load_source_config(source_config)
        domain = load_domain_policy(domain_config)
    except ConfigurationError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(f"Source config valid: {source.source_id} ({source.config_version})")
    typer.echo(f"Domain config valid: {domain.domain} ({domain.policy_version})")
    typer.echo(f"Identity policy provisional: {domain.provisional}")


@app.command("inspect-source")
def inspect_source_command(
    rows: Annotated[Path, typer.Option(exists=True, file_okay=True, dir_okay=False)],
    headers: Annotated[Path, typer.Option(exists=True, file_okay=True, dir_okay=False)],
    source_config: Annotated[Path, typer.Option()] = Path("configs/sources/tax_vthh.json"),
) -> None:
    """Report counts/hashes only; never publish a dataset, labels or raw row values."""
    try:
        source = load_source_config(source_config)
        report = inspect_source(rows, headers, source)
    except (ConfigurationError, InspectionError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=1) from None
    typer.echo(report.model_dump_json(indent=2))
    if report.blocked_rows:
        raise typer.Exit(code=2)
