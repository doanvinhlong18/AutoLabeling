"""CLI for generating offline review forms and exporting reviewed catalog labels."""

import json
import os
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated

import typer

from entity_matching.annotation.catalog_choice import (
    CatalogEntry,
    ChoiceBatch,
    ChoiceQuery,
    ChoiceSubmission,
    build_choice_export,
)
from entity_matching.annotation.catalog_choice_form import render_choice_form
from entity_matching.annotation.catalog_choice_handoff import (
    preflight_handoff,
    prepare_representative_frame,
)
from entity_matching.annotation.catalog_choice_overnight import OvernightPolicy, run_overnight
from entity_matching.annotation.catalog_choice_provider import (
    DeepSeekTeacherProvider,
    DeepSeekThinkingOnlyProvider,
)
from entity_matching.annotation.catalog_choice_retrieval import METHOD, build_shortlists
from entity_matching.annotation.catalog_choice_run import (
    MODEL,
    review_proposals_from_runs,
    run_teacher,
)
from entity_matching.annotation.catalog_choice_teacher import (
    TeacherPolicy,
    TeacherReply,
    TeacherRequest,
    build_teacher_request,
    validate_teacher_reply,
)
from entity_matching.annotation.contracts import contract_sha256, parse_contract
from entity_matching.annotation.model_provider import HHTechProvider

app = typer.Typer(no_args_is_help=True, help="Offline review for five catalog choices plus NONE.")


def _write_new(path: Path, content: str) -> None:
    """Publish a complete file, without replacing an existing path."""
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _read_jsonl(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def _record_run_status(directory, update):
    """Persist only safe aggregate CLI events; publish status atomically."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    content = json.dumps(update) + "\n"
    temporary = None
    try:
        with NamedTemporaryFile(dir=directory, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory / "progress.json")
        with (directory / "events.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(content)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@app.command("prepare-representatives")
def prepare_representatives(
    directory: Path,
    output: Path,
    limit: Annotated[int, typer.Option(min=1)] = 20,
    seed: Annotated[int, typer.Option()] = 20261120,
) -> None:
    """Prepare a source-bound sample for the first retrieval pass."""
    try:
        frame = prepare_representative_frame(directory, limit, seed)
        _write_new(output, json.dumps(frame, ensure_ascii=False, indent=2) + "\n")
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo("Error: Check the representative run, lineage and unused output path.", err=True)
        raise typer.Exit(1) from None
    typer.echo(
        json.dumps(
            {
                "selected": len(frame["selected"]),
                "clusters": len({row["stratum"] for row in frame["selected"]}),
                "api_calls": 0,
            }
        )
    )


@app.command("prepare-pilot")
def prepare_pilot_command(
    directory: Path,
    output: Path,
    snapshot_dir: Annotated[Path, typer.Option()],
    index_dir: Annotated[Path, typer.Option()],
    policy: Annotated[Path, typer.Option()],
    limit: Annotated[int, typer.Option(min=1, max=10000)] = 20,
    seed: Annotated[int, typer.Option()] = 20261120,
) -> None:
    """Create a two-pass, source-bound pilot batch without calling a remote model."""
    try:
        from entity_matching.annotation.catalog_choice_pilot import prepare_pilot
        from entity_matching.annotation.labeling_pipeline import exclusive_run

        guideline = parse_contract(policy.read_bytes(), TeacherPolicy)
        with exclusive_run(output):
            if any(
                (output / name).exists() for name in ("batch.json", "retrieval.json", "ready.json")
            ):
                raise ValueError("Pilot output must be fresh")
            batch, provenance = prepare_pilot(
                directory,
                snapshot_dir,
                index_dir,
                guideline,
                limit=limit,
                seed=seed,
                on_progress=lambda update: _prepare_progress(output, update),
            )
            _write_new(output / "batch.json", batch.model_dump_json(indent=2) + "\n")
            _write_new(
                output / "retrieval.json",
                json.dumps(provenance, ensure_ascii=False, indent=2) + "\n",
            )
            _write_new(
                output / "ready.json",
                json.dumps(
                    {
                        "batch_sha256": contract_sha256(batch),
                        "tasks": len(batch.tasks),
                        "api_calls": 0,
                    }
                )
                + "\n",
            )
    except (ImportError, ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo(
            "Error: Check the verified handoff, semantic dependencies, policy and fresh output.",
            err=True,
        )
        raise typer.Exit(1) from None
    typer.echo(
        json.dumps(
            {
                "tasks": len(batch.tasks),
                "review_candidates_per_query": 10,
                "excluded_source_records": provenance["excluded_source_records"],
                "api_calls": 0,
            }
        )
    )


def _prepare_progress(directory, update):
    update = {"timestamp_utc": datetime.now(UTC).isoformat(), **update}
    _record_run_status(directory, update)
    typer.echo(json.dumps({"preparation": update}), err=True)


@app.command("prepare-continuation")
def prepare_continuation(
    source: Path,
    directory: Path,
    output: Path,
    snapshot_dir: Annotated[Path, typer.Option()],
    index_dir: Annotated[Path, typer.Option()],
    policy: Annotated[Path, typer.Option()],
    target_total: Annotated[int, typer.Option(min=1, max=10000)] = 10000,
) -> None:
    """Prepare only the remaining total budget; never replay paid pilot queries."""
    try:
        from entity_matching.annotation.catalog_choice_continuation import (
            inspect_source,
            validate_new_batch,
        )
        from entity_matching.annotation.catalog_choice_pilot import prepare_pilot
        from entity_matching.annotation.labeling_pipeline import exclusive_run
        from entity_matching.catalog.source import digest_file

        if output.resolve() == source.resolve() or output.resolve().is_relative_to(
            source.resolve()
        ):
            raise ValueError("Continuation needs a separate output directory")
        guideline = parse_contract(policy.read_bytes(), TeacherPolicy)
        with exclusive_run(source / "teacher-run"), exclusive_run(output):
            if any(
                (output / name).exists()
                for name in ("batch.json", "retrieval.json", "ready.json", "continuation.json")
            ):
                raise ValueError("Continuation output must be fresh")
            original, source_info, excluded = inspect_source(source, guideline, target_total)
            batch, provenance = prepare_pilot(
                directory,
                snapshot_dir,
                index_dir,
                guideline,
                limit=source_info["new_call_budget"],
                excluded_query_ids=excluded,
                on_progress=lambda update: _prepare_progress(output, update),
            )
            validate_new_batch(batch, original, source_info, excluded)
            _write_new(output / "batch.json", batch.model_dump_json(indent=2) + "\n")
            _write_new(
                output / "retrieval.json",
                json.dumps(provenance, ensure_ascii=False, indent=2) + "\n",
            )
            campaign = {
                "schema_version": "catalog_choice_continuation.v1",
                "source": source_info,
                "new_batch_sha256": contract_sha256(batch),
                "retrieval_digest": digest_file(output / "retrieval.json"),
            }
            _write_new(output / "continuation.json", json.dumps(campaign, indent=2) + "\n")
            _write_new(
                output / "ready.json",
                json.dumps(
                    {
                        "batch_sha256": contract_sha256(batch),
                        "tasks": len(batch.tasks),
                        "api_calls": 0,
                    }
                )
                + "\n",
            )
        typer.echo(
            json.dumps(
                {
                    "source_attempts": source_info["source_attempts"],
                    "new_queries": len(batch.tasks),
                    "target_total_calls": target_total,
                    "seed_clusters_covered": provenance["seed_clusters_covered"],
                    "api_calls": 0,
                }
            )
        )
    except (ImportError, ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo(
            "Error: Check the source checkpoint, handoff, policy and fresh output.", err=True
        )
        raise typer.Exit(1) from None


@app.command("run-continuation")
def run_continuation(
    directory: Path,
    policy: Annotated[Path, typer.Option()],
    live: Annotated[bool, typer.Option()] = False,
) -> None:
    """Lock the original ledger and run the disjoint remainder with overnight recovery."""
    try:
        from entity_matching.annotation.catalog_choice_continuation import validate_continuation
        from entity_matching.annotation.labeling_pipeline import exclusive_run

        campaign = json.loads((directory / "continuation.json").read_bytes())
        guideline = parse_contract(policy.read_bytes(), TeacherPolicy)
        with exclusive_run(Path(campaign["source"]["source_root"]) / "teacher-run"):
            _, verified = validate_continuation(directory, guideline)
            budget = verified["source"]["new_call_budget"]
            run_teacher_command(
                directory / "batch.json",
                directory / "teacher-run",
                policy,
                max_calls=budget,
                call_budget=budget,
                provider="deepseek",
                max_output_tokens=16384,
                concurrency=20,
                overnight=True,
                live=live,
            )
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo(
            "Error: Check the pinned continuation and unchanged source checkpoint.", err=True
        )
        raise typer.Exit(1) from None


@app.command("preflight-handoff")
def preflight_handoff_command(
    directory: Path,
    snapshot_dir: Annotated[Path, typer.Option()],
    index_dir: Annotated[Path, typer.Option()],
) -> None:
    """Check downloaded artifacts and their source bindings without calling a model."""
    try:
        report = preflight_handoff(directory, snapshot_dir, index_dir)
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        typer.echo("Error: Cannot verify representative input artifacts.", err=True)
        raise typer.Exit(1) from None
    typer.echo(json.dumps(report))
    if not report["ready_for_retrieval"]:
        raise typer.Exit(2)


@app.command("build-shortlists")
def build_shortlists_command(
    catalog: Path,
    queries: Path,
    output: Path,
    top_k: Annotated[int, typer.Option(min=5, max=10)] = 5,
) -> None:
    """Produce five distinct BM25 hits for each eligible raw query."""
    try:
        entries = [CatalogEntry.model_validate(row) for row in _read_jsonl(catalog)]
        frame = [ChoiceQuery.model_validate(row) for row in _read_jsonl(queries)]
        tasks = build_shortlists(entries, frame, top_k)
        if tasks:
            _write_new(output, "".join(task.model_dump_json() + "\n" for task in tasks))
    except (ValueError, OSError, sqlite3.Error):
        typer.echo("Error: Check the catalog, query frame and unused output path.", err=True)
        raise typer.Exit(1) from None
    typer.echo(
        json.dumps(
            {
                "method": METHOD,
                "queries": len(frame),
                "tasks": len(tasks),
                "insufficient_hits": len(frame) - len(tasks),
            }
        )
    )
    if not tasks:
        raise typer.Exit(2)


@app.command("prepare-batch")
def prepare_batch(
    manifest: Path,
    catalog: Path,
    tasks: Path,
    output: Path,
) -> None:
    """Validate a catalog JSONL and shortlist JSONL against the batch manifest."""
    try:
        metadata = json.loads(manifest.read_text(encoding="utf-8-sig"))
        if not isinstance(metadata, dict) or {"catalog", "tasks"} & metadata.keys():
            raise ValueError("Expected metadata only")
        source = ChoiceBatch.model_validate_json(
            json.dumps({**metadata, "catalog": _read_jsonl(catalog), "tasks": _read_jsonl(tasks)})
        )
        _write_new(output, source.model_dump_json(indent=2) + "\n")
    except (ValueError, OSError):
        typer.echo(
            "Error: Check the catalog, shortlist, manifest and unused output path.", err=True
        )
        raise typer.Exit(1) from None
    typer.echo(json.dumps({"catalog_entries": len(source.catalog), "tasks": len(source.tasks)}))


@app.command("validate")
def validate(batch: Path) -> None:
    """Check a batch and print aggregate counts."""
    try:
        source = parse_contract(batch.read_bytes(), ChoiceBatch)
    except (ValueError, OSError):
        typer.echo("Error: Cannot read or validate the catalog-choice batch.", err=True)
        raise typer.Exit(1) from None
    typer.echo(json.dumps({"catalog_entries": len(source.catalog), "tasks": len(source.tasks)}))


@app.command("prepare-review")
def prepare_review(
    batch: Path,
    output: Path,
    reviewer_id: Annotated[str, typer.Option()],
    task: Annotated[
        list[str] | None, typer.Option(help="Restrict the form to specific tasks.")
    ] = None,
    teacher_run: Annotated[
        list[Path] | None,
        typer.Option(help="Display validated proposals. Repeat for recovery runs."),
    ] = None,
) -> None:
    """Create an offline HTML form for one reviewer."""
    try:
        source = parse_contract(batch.read_bytes(), ChoiceBatch)
        task_ids = set(task or ())
        if not reviewer_id.strip() or task_ids - {item.task_id for item in source.tasks}:
            raise ValueError("Invalid review assignment")
        proposals = (
            review_proposals_from_runs(source, teacher_run, task_ids) if teacher_run else None
        )
        _write_new(output, render_choice_form(source, reviewer_id.strip(), task_ids, proposals))
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
        typer.echo("Error: Check the batch, assignment and unused output path.", err=True)
        raise typer.Exit(1) from None
    typer.echo("Offline review form saved.")


@app.command("prepare-teacher")
def prepare_teacher(
    batch: Path,
    output: Path,
    task: Annotated[str, typer.Option()],
    policy: Annotated[Path, typer.Option()],
) -> None:
    """Prepare messages for one teacher request offline."""
    try:
        source = parse_contract(batch.read_bytes(), ChoiceBatch)
        guideline = parse_contract(policy.read_bytes(), TeacherPolicy)
        request = build_teacher_request(source, task, guideline)
        _write_new(output, request.model_dump_json(indent=2) + "\n")
    except (ValueError, OSError):
        typer.echo("Error: Check the batch, task, policy and unused output path.", err=True)
        raise typer.Exit(1) from None
    typer.echo("Offline teacher request saved.")


@app.command("import-teacher")
def import_teacher(
    batch: Path,
    request: Path,
    response: Path,
    output: Path,
    model: Annotated[str, typer.Option()],
) -> None:
    """Validate an offline response and save a machine proposal for review."""
    try:
        source = parse_contract(batch.read_bytes(), ChoiceBatch)
        prepared = parse_contract(request.read_bytes(), TeacherRequest)
        reply = parse_contract(response.read_bytes(), TeacherReply)
        proposal = validate_teacher_reply(source, prepared, reply, model)
        _write_new(output, json.dumps(proposal, ensure_ascii=False, indent=2) + "\n")
    except (ValueError, OSError):
        typer.echo("Error: Check the request binding, response evidence and output path.", err=True)
        raise typer.Exit(1) from None
    typer.echo("Machine proposal saved for review.")


@app.command("run-teacher")
def run_teacher_command(
    batch: Path,
    directory: Path,
    policy: Annotated[Path, typer.Option()],
    max_calls: Annotated[int, typer.Option(min=1)],
    task: Annotated[list[str] | None, typer.Option()] = None,
    provider: Annotated[str, typer.Option(help="sonnet or deepseek.")] = "sonnet",
    call_budget: Annotated[
        int | None, typer.Option(min=1, help="Total calls allowed for this run directory.")
    ] = None,
    max_output_tokens: Annotated[int, typer.Option(min=256, max=16384)] = 1200,
    concurrency: Annotated[
        int | None, typer.Option(min=1, max=50, help="Concurrent calls. DeepSeek defaults to 20.")
    ] = None,
    overnight: Annotated[
        bool,
        typer.Option(help="Recover transient failures on unsent queries with bounded backoff."),
    ] = False,
    transport_profile: Annotated[
        str, typer.Option(help="legacy or thinking-only; requires a separately bound run.")
    ] = "legacy",
    live: Annotated[
        bool, typer.Option(help="Send the selected records to the configured API.")
    ] = False,
) -> None:
    """Run the teacher with a capped number of calls and save results locally."""
    if (
        provider not in {"sonnet", "deepseek"}
        or transport_profile not in {"legacy", "thinking-only"}
        or (provider != "deepseek" and transport_profile != "legacy")
    ):
        typer.echo("Error: Choose an available teacher provider.", err=True)
        raise typer.Exit(1)
    teacher = (
        (
            DeepSeekThinkingOnlyProvider()
            if transport_profile == "thinking-only"
            else DeepSeekTeacherProvider()
        )
        if provider == "deepseek"
        else HHTechProvider(allow_thinking_blocks=True)
    )
    model = DeepSeekTeacherProvider.model if provider == "deepseek" else MODEL
    workers = concurrency if concurrency is not None else (20 if provider == "deepseek" else 1)
    available = (
        DeepSeekTeacherProvider.credential_available()
        if provider == "deepseek"
        else HHTechProvider.credential_available(model)
    )
    if not live or not available:
        typer.echo("Error: Live mode and a configured teacher credential are required.", err=True)
        raise typer.Exit(1)
    try:
        source = parse_contract(batch.read_bytes(), ChoiceBatch)
        guideline = parse_contract(policy.read_bytes(), TeacherPolicy)
        target_count = len(task) if task else len(source.tasks)
        last_progress = 0

        def progress(update, force=False):
            nonlocal last_progress
            now = time.monotonic()
            if not (
                force
                or update.get("completed_this_run", 1) % 20 == 0
                or update.get("in_flight") == 0
                or now - last_progress >= 30
            ):
                return
            last_progress = now
            counts = update.get("attempts", {})
            status = {
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "target_queries": target_count,
                **update,
            }
            if counts:
                status["completed_total"] = sum(
                    value for key, value in counts.items() if key != "in_flight"
                )
                status["remaining_unsent"] = target_count - sum(counts.values())
            try:
                _record_run_status(directory, status)
            except OSError:
                typer.echo("Warning: Aggregate progress log is unavailable.", err=True)
            typer.echo(json.dumps({"progress": status}), err=True)

        progress({"phase": "starting", "concurrency": workers, "overnight": overnight}, force=True)
        settings = {
            "max_calls": max_calls,
            "task_ids": task or (),
            "model": model,
            "call_budget": call_budget,
            "max_output_tokens": max_output_tokens,
            "concurrency": workers,
            "on_progress": progress,
        }
        if overnight:
            operating_policy = OvernightPolicy.model_validate_json(
                (
                    Path(__file__).resolve().parents[3]
                    / "configs/annotation/catalog_choice_overnight.v1.json"
                ).read_bytes()
            )
            result = run_overnight(
                source,
                guideline,
                directory,
                teacher,
                overnight_policy=operating_policy,
                **settings,
            )
        else:
            result = run_teacher(source, guideline, directory, teacher, **settings)
        phase = "paused"
        if result["stop_reason"] and result["stop_reason"] != "paused_by_user":
            phase = "stopped"
        elif sum(result["attempts"].values()) >= target_count:
            phase = (
                "completed_with_errors"
                if any(status != "accepted" for status in result["attempts"])
                else "completed"
            )
        progress({**result, "phase": phase, "in_flight": 0}, force=True)
    except (ValueError, OSError, sqlite3.Error):
        typer.echo("Error: Check the batch, task, policy and run directory.", err=True)
        raise typer.Exit(1) from None
    typer.echo(json.dumps(result))
    if result["stop_reason"] or any(status != "accepted" for status in result["attempts"]):
        raise typer.Exit(1)


@app.command("export")
def export(
    batch: Path,
    output: Path,
    submission: Annotated[
        list[Path], typer.Option(help="Initial review JSON. Repeat for two reviews.")
    ],
    adjudication: Annotated[
        Path | None, typer.Option(help="Review JSON for disagreements.")
    ] = None,
    teacher_run: Annotated[
        list[Path] | None, typer.Option(help="Verify machine references. Repeat for recovery runs.")
    ] = None,
) -> None:
    """Validate reviews and export group and pair labels together."""
    try:
        source = parse_contract(batch.read_bytes(), ChoiceBatch)
        initial = [parse_contract(path.read_bytes(), ChoiceSubmission) for path in submission]
        final = (
            parse_contract(adjudication.read_bytes(), ChoiceSubmission)
            if adjudication is not None
            else None
        )
        exposed = [
            item
            for review in (*initial, final)
            if review is not None
            for item in review.judgments
            if item.machine_proposal_sha256 is not None
        ]
        if exposed:
            if teacher_run is None:
                raise ValueError("Assisted submissions require the teacher run")
            proposals = review_proposals_from_runs(
                source, teacher_run, {item.task_id for item in exposed}
            )
            if any(
                item.machine_proposal_sha256
                != proposals.get(item.task_id, {}).get("proposal_sha256")
                for item in exposed
            ):
                raise ValueError("Machine proposal reference does not match the teacher run")
        result = build_choice_export(source, initial, final)
        _write_new(output, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError):
        typer.echo(
            "Error: Check the batch, reviewer submissions, evidence and unused output path.",
            err=True,
        )
        raise typer.Exit(1) from None
    typer.echo(json.dumps({"groups": len(result["groups"]), "labeled_pairs": len(result["pairs"])}))
