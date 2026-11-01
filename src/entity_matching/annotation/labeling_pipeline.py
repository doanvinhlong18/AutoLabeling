"""Current V5 setup, durable checkpoint and assisted review helpers."""

import json
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.attribute_tools import extractor_reference, load_attribute_rules
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_contracts import (
    LabelingBatch,
    parse_labeling_config,
    parse_labeling_result,
)
from entity_matching.annotation.labeling_observability import (
    SharedExtractionCache,
    execution_phase,
    observe_pair,
)
from entity_matching.annotation.labeling_review import (
    WorkReviewSubmission,
    import_work_review,
    parse_work_review_packet,
)
from entity_matching.annotation.labeling_runtime import CallLedger, run_labeling_pair
from entity_matching.annotation.model_provider import HHTechProvider
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.pipeline import artifact_digests, write_json


class LabelingPipelineError(ValueError):
    pass


def protocol_version(config):
    return "candidate-source-decision.v2"


def validate_protocol(config):
    from entity_matching.annotation.labeling_decision_policy import load_decision_policy

    load_decision_policy(config.decision_policy_sha256)
    if config.reviewer_mode != "off":
        raise ValueError("Advisory runtime is not enabled")


def implementation_sha256():
    directory = Path(__file__).parent
    paths = sorted(directory.rglob("*.py"))
    return text_sha256(
        json.dumps(
            [[p.relative_to(directory).as_posix(), digest_file(p)] for p in paths], sort_keys=True
        )
    )


def _workset_anchor(root, pin):
    root = Path(root).resolve()
    if digest_file(root / "manifest.json")["sha256"] != pin:
        raise ValueError("Workset manifest mismatch")
    manifest = json.loads((root / "manifest.json").read_bytes())
    if manifest["schema_version"] != "gold_candidate_workset.v1":
        raise ValueError("Wrong workset")
    for name, expected in manifest["artifacts"].items():
        path = root / name
        if path.resolve().parent != root or digest_file(path) != expected:
            raise ValueError("Workset artifact mismatch")


def write_labeling_setup(output, batch, config, *, source_workset=None):
    """Business sources require an exact pinned train membership; no invented approvers."""
    try:
        batch = LabelingBatch.model_validate_json(batch.model_dump_json())
        config = parse_labeling_config(config.model_dump_json())
        validate_protocol(config)
        from entity_matching.annotation.labeling_decision_policy import validate_decision_batch

        validate_decision_batch(batch, config)
        if batch.data_kind == "business" and config.execution_id is None:
            raise ValueError("Versioned business runs require an execution ID")
        if len(batch.items) > config.max_pairs or (
            config.provider == "fixture" and batch.data_kind != "fabricated"
        ):
            raise ValueError
        if batch.data_kind == "business":
            if source_workset is None:
                raise ValueError
            _workset_anchor(source_workset, batch.source_workset_manifest_sha256)
            available = set()
            with (Path(source_workset) / "train.jsonl").open("rb") as stream:
                for line in stream:
                    available.add(contract_sha256(PreparedWorkItem.model_validate_json(line)))
            if not {contract_sha256(i) for i in batch.items} <= available:
                raise ValueError
        output = Path(output).resolve()
        partial = output.with_name(output.name + ".partial")
        if output.exists() or partial.exists() or output.name.endswith(".partial"):
            raise ValueError
        if source_workset is not None:
            source = Path(source_workset).resolve()
            if source == output or source in output.parents or output in source.parents:
                raise ValueError
        partial.mkdir(parents=True)
        write_json(partial / "batch.json", batch.model_dump(mode="json"))
        write_json(partial / "config.json", config.model_dump(mode="json"))
        manifest = {
            "schema_version": "candidate_labeling_setup.v1",
            "status": "READY_FOR_USER_LIVE_LAUNCH",
            "batch_sha256": contract_sha256(batch),
            "config_sha256": contract_sha256(config),
            "implementation_sha256": implementation_sha256(),
            "prompt_version": protocol_version(config),
            "source_workset": str(Path(source_workset).resolve())
            if source_workset is not None
            else None,
            "artifacts": artifact_digests(partial),
            "api_calls": 0,
            "requires_explicit_live_launch": True,
        }
        manifest["execution_id"] = config.execution_id
        write_json(partial / "manifest.json", manifest)
        os.rename(partial, output)
        return {
            "status": "READY_FOR_USER_LIVE_LAUNCH",
            "pairs": len(batch.items),
            "api_calls": 0,
            "manifest_sha256": digest_file(output / "manifest.json")["sha256"],
        }
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Labeling setup preparation failed") from None


def load_labeling_setup(directory, *, expected_manifest_sha256):
    try:
        root = Path(directory).resolve()
        if digest_file(root / "manifest.json")["sha256"] != expected_manifest_sha256:
            raise ValueError
        manifest = json.loads((root / "manifest.json").read_bytes())
        if manifest["schema_version"] != "candidate_labeling_setup.v1" or set(
            manifest["artifacts"]
        ) != {"batch.json", "config.json"}:
            raise ValueError
        for name, expected in manifest["artifacts"].items():
            if digest_file(root / name) != expected:
                raise ValueError
        batch = LabelingBatch.model_validate_json((root / "batch.json").read_bytes())
        config = parse_labeling_config((root / "config.json").read_bytes())
        validate_protocol(config)
        from entity_matching.annotation.labeling_decision_policy import validate_decision_batch

        validate_decision_batch(batch, config)
        if manifest.get("execution_id") != config.execution_id:
            raise ValueError("Execution ID binding failed")
        if (
            contract_sha256(batch) != manifest["batch_sha256"]
            or contract_sha256(config) != manifest["config_sha256"]
            or implementation_sha256() != manifest["implementation_sha256"]
            or (manifest["prompt_version"] != protocol_version(config))
            or (len(batch.items) > config.max_pairs)
            or (batch.extractor != extractor_reference())
            or (batch.attribute_rules_sha256 != contract_sha256(load_attribute_rules()))
        ):
            raise ValueError
        if batch.data_kind == "business":
            _workset_anchor(manifest["source_workset"], batch.source_workset_manifest_sha256)
        return (batch, config)
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Labeling setup validation failed") from None


@contextmanager
def exclusive_run(directory):
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    handle = (path / "execution.lock").open("a+b")
    locked = False
    try:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise LabelingPipelineError("This labeling batch is already running") from None
        locked = True
        yield
    finally:
        if locked:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def _initialize(db, batch, config):
    from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult
    from entity_matching.annotation.labeling_decision_policy import validate_decision_checkpoint

    db.executescript(
        "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT); CREATE TABLE IF NOT EXISTS pairs(item_sha256 TEXT PRIMARY KEY,status TEXT,result TEXT);"
    )
    signature = (
        contract_sha256(batch) + ":" + contract_sha256(config) + ":" + implementation_sha256()
    )
    found = db.execute("SELECT value FROM meta WHERE key='signature'").fetchone()
    if found and found[0] != signature:
        raise LabelingPipelineError("Run checkpoint signature differs from setup")
    if not found:
        with db:
            db.execute("INSERT INTO meta VALUES('signature',?)", (signature,))
            db.execute("INSERT INTO meta VALUES('created_at',?)", (datetime.now(UTC).isoformat(),))
            db.executemany(
                "INSERT INTO pairs VALUES(?,'pending',NULL)",
                [(contract_sha256(i),) for i in batch.items],
            )
    items = {contract_sha256(i): i for i in batch.items}
    rows = list(db.execute("SELECT item_sha256,status,result FROM pairs"))
    if {r[0] for r in rows} != set(items):
        raise LabelingPipelineError("Run checkpoint items differ from setup")
    for sha, status, raw in rows:
        if status not in {"pending", "in_flight", "review_ready", "failed", "interrupted"}:
            raise LabelingPipelineError("Invalid checkpoint state")
        if raw is not None:
            result = parse_labeling_result(raw)
            if (
                result.item_sha256 != sha
                or result.status != status
                or result.reviewer_status != "not_requested"
            ):
                raise LabelingPipelineError("Result checkpoint binding failed")
            validate_decision_checkpoint(result, items[sha], config.decision_policy_sha256)
        elif status not in {"pending", "in_flight"}:
            raise LabelingPipelineError("Missing committed checkpoint result")
    with db:
        for sha, status, _ in rows:
            if status == "in_flight":
                result = SourceLabelingResult(
                    item_sha256=sha, execution_status="interrupted", error_code="ambiguous_dispatch"
                )
                db.execute(
                    "UPDATE pairs SET status='interrupted',result=? WHERE item_sha256=?",
                    (result.model_dump_json(), sha),
                )


def export_labeling_run(root, batch, config, db, ledger, *, stop_reason=None, workers=None):
    from entity_matching.annotation.labeling_decision_export import export_source_run

    return export_source_run(
        root, batch, config, db, ledger, stop_reason=stop_reason, workers=workers
    )


def run_labeling_setup(
    directory, *, expected_manifest_sha256, live=False, provider=None, max_new_pairs=None, workers=1
):
    batch, config = load_labeling_setup(
        directory, expected_manifest_sha256=expected_manifest_sha256
    )
    if max_new_pairs is not None and (
        type(max_new_pairs) is not int or not 1 <= max_new_pairs <= config.max_pairs
    ):
        raise LabelingPipelineError("Invalid operator pair limit")
    if type(workers) is not int or not 1 <= workers <= 4:
        raise LabelingPipelineError("Invalid worker count")
    if config.provider == "hhtech":
        if not live or provider is not None:
            raise LabelingPipelineError(
                "Live HH Tech requires explicit launch and built-in provider"
            )
        credentials_available = HHTechProvider.role_credential_available("annotator")
        if not credentials_available:
            raise LabelingPipelineError(
                "Required model credentials are unavailable before dispatch"
            )
        provider = HHTechProvider()
    elif (
        batch.data_kind != "fabricated" or live or provider is None or (provider.name != "fixture")
    ):
        raise LabelingPipelineError("Fixture provider is restricted to fabricated offline batches")
    root = Path(directory) / "run"
    with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        _initialize(db, batch, config)
        ledger = CallLedger(db, config)
        cache = SharedExtractionCache()
        stop_reason = None
        with execution_phase(db, workers=workers, cache=cache):
            if workers > 1:
                from entity_matching.annotation.labeling_parallel import run_parallel_pairs

                stop_reason = run_parallel_pairs(
                    root,
                    db,
                    batch,
                    config,
                    provider,
                    workers=workers,
                    max_new_pairs=max_new_pairs,
                    cache=cache,
                )
            else:
                failures = processed = 0
                for item in batch.items:
                    sha = contract_sha256(item)
                    if (
                        db.execute(
                            "SELECT status FROM pairs WHERE item_sha256=?", (sha,)
                        ).fetchone()[0]
                        != "pending"
                    ):
                        continue
                    if max_new_pairs is not None and processed >= max_new_pairs:
                        stop_reason = "operator_pair_limit"
                        break
                    queued = time.monotonic()
                    db.execute("UPDATE pairs SET status='in_flight' WHERE item_sha256=?", (sha,))
                    db.commit()
                    processed += 1
                    started = time.monotonic()
                    result, halt = run_labeling_pair(
                        item, batch, config, provider, ledger, cache=cache
                    )
                    with db:
                        db.execute(
                            "UPDATE pairs SET status=?,result=? WHERE item_sha256=?",
                            (result.status, result.model_dump_json(), sha),
                        )
                        observe_pair(db, sha, queued, started, time.monotonic())
                    failures = failures + 1 if result.status in {"failed", "interrupted"} else 0
                    if halt or failures >= config.max_consecutive_failures:
                        stop_reason = result.reason
                        break
        return export_labeling_run(
            root, batch, config, db, ledger, stop_reason=stop_reason, workers=workers
        )


def import_labeling_review(
    directory, submission_path, *, expected_manifest_sha256, timing_path=None
):
    batch, config = load_labeling_setup(
        directory, expected_manifest_sha256=expected_manifest_sha256
    )
    try:
        path = Path(submission_path)
        if path.stat().st_size > 2 * 1024 * 1024:
            raise ValueError
        submission = WorkReviewSubmission.model_validate_json(path.read_bytes())
        root = Path(directory) / "run"
        with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
            _initialize(db, batch, config)
            packet = parse_work_review_packet(
                (root / "review-packets" / (submission.packet_sha256 + ".json")).read_bytes()
            )
            if packet.batch_sha256 != contract_sha256(batch):
                raise ValueError
            if (
                packet.schema_version != "candidate_review_packet.v5"
                or packet.origin_sha256 != expected_manifest_sha256
            ):
                raise ValueError("Decision review origin binding failed")
            if packet.execution_id != (config.execution_id or "fixture-unscoped"):
                raise ValueError("Review execution binding failed")
            for item, result in zip(packet.items, packet.results, strict=True):
                row = db.execute(
                    "SELECT status,result FROM pairs WHERE item_sha256=?", (contract_sha256(item),)
                ).fetchone()
                if (
                    row is None
                    or row[0] != "review_ready"
                    or parse_labeling_result(row[1]) != result
                ):
                    raise ValueError
            if timing_path is not None:
                from entity_matching.annotation.labeling_decision_review import import_review_timing

                db.execute("SAVEPOINT review_timing")
                try:
                    import_review_timing(db, packet, timing_path)
                    report = import_work_review(db, packet, submission)
                except BaseException:
                    if db.in_transaction:
                        db.execute("ROLLBACK")
                    raise
            else:
                report = import_work_review(db, packet, submission)
            export_labeling_run(root, batch, config, db, CallLedger(db, config))
            return report
    except (ValueError, TypeError, KeyError, OSError, AttributeError, sqlite3.Error):
        raise LabelingPipelineError("Human review import failed") from None
