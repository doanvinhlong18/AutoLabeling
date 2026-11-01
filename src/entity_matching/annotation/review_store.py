"""Coordinator-operated, transactional reviewer history; not a gold publisher."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import model_validator

from entity_matching.annotation.contracts import (
    AnnotationContext,
    AnnotationContract,
    ReviewPacket,
    ReviewRevision,
    ReviewSubmission,
    contract_sha256,
    validate_submission,
)
from entity_matching.catalog.source import digest_file, read_only
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank

ZERO_HASH = "0" * 64


class ReviewStoreError(ValueError):
    """The file boundary never exposes packet contents or database exceptions."""


class StoreMetadata(AnnotationContract):
    schema_version: Literal["annotation_review_store.v1"] = "annotation_review_store.v1"
    context: AnnotationContext
    reviewer_ids: tuple[Nonblank, Nonblank]

    @model_validator(mode="after")
    def distinct_reviewers(self) -> "StoreMetadata":
        if self.reviewer_ids[0] == self.reviewer_ids[1]:
            raise ValueError("Initial reviewers must be distinct")
        return self


def _json(value):
    if isinstance(value, AnnotationContract):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _revalidate(value):
    return type(value).model_validate_json(value.model_dump_json())


def create_review_store(directory: Path, context: AnnotationContext, reviewer_ids: tuple[str, str]):
    """Create in operator-approved storage; the caller verifies real policy authority."""
    try:
        metadata = StoreMetadata(context=_revalidate(context), reviewer_ids=reviewer_ids)
        target = Path(directory).absolute()
        partial = target.with_name(target.name + ".partial")
        if target.exists() or target.name.endswith(".partial") or partial.exists():
            raise ReviewStoreError("Store destination is not a fresh complete path")
        partial.mkdir()
        (partial / "metadata.json").write_text(_json(metadata) + "\n", encoding="utf-8")
        with closing(sqlite3.connect(partial / "reviews.sqlite3")) as connection:
            connection.executescript("""
                CREATE TABLE header(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE packets(packet_id TEXT PRIMARY KEY,sha256 TEXT UNIQUE NOT NULL,payload TEXT NOT NULL);
                CREATE TABLE tasks(task_id TEXT PRIMARY KEY,task_sha256 TEXT NOT NULL,pair_sha256 TEXT UNIQUE NOT NULL);
                CREATE TABLE assignments(task_id TEXT,reviewer_id TEXT,packet_id TEXT,PRIMARY KEY(task_id,reviewer_id));
                CREATE TABLE submissions(sha256 TEXT PRIMARY KEY,payload TEXT NOT NULL,recorded_at TEXT NOT NULL);
                CREATE TABLE revisions(seq INTEGER PRIMARY KEY,revision_id TEXT UNIQUE NOT NULL,payload TEXT NOT NULL,previous_event_sha256 TEXT NOT NULL,event_sha256 TEXT NOT NULL);
                CREATE TABLE heads(task_id TEXT,reviewer_id TEXT,revision_id TEXT,PRIMARY KEY(task_id,reviewer_id));
            """)
            connection.execute(
                "INSERT INTO header VALUES ('metadata_sha256',?)",
                (digest_file(partial / "metadata.json")["sha256"],),
            )
            connection.commit()
        if target.exists():
            raise ReviewStoreError("Store destination already exists")
        os.rename(partial, target)
        return {"status": "created", "purpose": metadata.context.purpose, "reviewers": 2}
    except (OSError, ValueError, TypeError, sqlite3.Error):
        raise ReviewStoreError("Review store creation failed") from None


@contextmanager
def _open(directory, *, write=False):
    root = Path(directory).resolve(strict=True)
    if root.name.endswith(".partial") or not root.is_dir():
        raise ReviewStoreError("Incomplete review store")
    for name in ("metadata.json", "reviews.sqlite3"):
        if (root / name).resolve(strict=True).parent != root or not (root / name).is_file():
            raise ReviewStoreError("Review store artifact is not confined")
    metadata_path = root / "metadata.json"
    metadata_digest = digest_file(metadata_path)["sha256"]
    metadata = StoreMetadata.model_validate_json(metadata_path.read_bytes())
    path = root / "reviews.sqlite3"
    connection = (
        sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=0, isolation_level=None)
        if write
        else read_only(path)
    )
    with closing(connection):
        connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            if dict(connection.execute("SELECT key,value FROM header")) != {
                "metadata_sha256": metadata_digest
            }:
                raise ReviewStoreError("Store metadata anchor mismatch")
            yield connection, metadata, metadata_digest
            if digest_file(metadata_path)["sha256"] != metadata_digest:
                raise ReviewStoreError("Store metadata changed during operation")
            if write:
                connection.commit()
        except BaseException:
            if write:
                connection.rollback()
            raise


def _state(connection, metadata, metadata_digest):
    packets, expected_tasks, expected_assignments = {}, {}, {}
    records = {}
    for packet_id, packet_digest, payload in connection.execute(
        "SELECT packet_id,sha256,payload FROM packets"
    ):
        packet = ReviewPacket.model_validate_json(payload)
        if (
            packet.packet_id != packet_id
            or contract_sha256(packet) != packet_digest
            or packet.context != metadata.context
            or packet.reviewer_id not in metadata.reviewer_ids
        ):
            raise ReviewStoreError("Registered packet integrity failed")
        packets[packet_id] = packet
        for task in packet.tasks:
            for record in (task.pair.left, task.pair.right):
                if records.setdefault(record.entity_id, record) != record:
                    raise ReviewStoreError("Registered record scope or hash drift")
            task_row = (contract_sha256(task), contract_sha256(task.pair))
            if expected_tasks.setdefault(task.task_id, task_row) != task_row:
                raise ReviewStoreError("Registered task identity drift")
            key = task.task_id, packet.reviewer_id
            if key in expected_assignments:
                raise ReviewStoreError("Repeated reviewer assignment")
            expected_assignments[key] = packet_id
    tasks = {
        task_id: (task_hash, pair_hash)
        for task_id, task_hash, pair_hash in connection.execute(
            "SELECT task_id,task_sha256,pair_sha256 FROM tasks"
        )
    }
    assignments = {
        (task_id, reviewer): packet_id
        for task_id, reviewer, packet_id in connection.execute(
            "SELECT task_id,reviewer_id,packet_id FROM assignments"
        )
    }
    if tasks != expected_tasks or assignments != expected_assignments:
        raise ReviewStoreError("Store task or assignment index mismatch")
    submissions = {}
    for submission_digest, payload, recorded_at in connection.execute(
        "SELECT sha256,payload,recorded_at FROM submissions"
    ):
        submission = ReviewSubmission.model_validate_json(payload)
        packet = packets.get(submission.packet_id)
        if packet is None or contract_sha256(submission) != submission_digest:
            raise ReviewStoreError("Stored submission integrity failed")
        validate_submission(packet, submission)
        recorded = datetime.fromisoformat(recorded_at)
        if recorded.tzinfo is None or recorded < submission.submitted_at:
            raise ReviewStoreError("Submission recording time is invalid")
        submissions[submission_digest] = submission, recorded
    heads, revisions, initial = {}, {}, {}
    previous_event, seen_judgments = ZERO_HASH, set()
    for expected_seq, row in enumerate(
        connection.execute(
            "SELECT seq,revision_id,payload,previous_event_sha256,event_sha256 FROM revisions ORDER BY seq"
        ),
        start=1,
    ):
        seq, revision_id, payload, event_previous, event_hash = row
        revision = ReviewRevision.model_validate_json(payload)
        if (
            seq != expected_seq
            or revision.revision_id != revision_id
            or event_previous != previous_event
            or event_hash
            != _sha(["review_event.v1", seq, previous_event, revision.model_dump(mode="json")])
        ):
            raise ReviewStoreError("Review event chain integrity failed")
        stored = submissions.get(revision.submission_sha256)
        if stored is None:
            raise ReviewStoreError("Review event has no submission")
        submission, recorded = stored
        packet = packets[submission.packet_id]
        task = next(
            (task for task in packet.tasks if task.task_id == revision.judgment.task_id), None
        )
        key = revision.judgment.task_id, revision.reviewer_id
        cited = revision.submission_sha256, revision.judgment.task_id
        expected_id = "rev-" + _sha(
            [metadata_digest, revision.submission_sha256, revision.judgment.task_id]
        )
        if (
            task is None
            or revision.reviewer_id != submission.reviewer_id
            or revision.judgment not in submission.judgments
            or revision.packet_sha256 != contract_sha256(packet)
            or revision.context_sha256 != contract_sha256(metadata.context)
            or revision.pair_sha256 != contract_sha256(task.pair)
            or revision.recorded_at != recorded
            or revision.previous_revision_id != heads.get(key)
            or revision_id != expected_id
            or cited in seen_judgments
        ):
            raise ReviewStoreError("Review revision lineage failed")
        if key in heads and recorded < revisions[heads[key]].recorded_at:
            raise ReviewStoreError("Review revision timestamps are not monotonic")
        if revision.kind == "initial":
            initial[key] = revision.judgment
        heads[key], revisions[revision_id] = revision_id, revision
        seen_judgments.add(cited)
        previous_event = event_hash
    expected_judgments = {
        (digest, judgment.task_id)
        for digest, (submission, _) in submissions.items()
        for judgment in submission.judgments
    }
    actual_heads = {
        (task, reviewer): revision
        for task, reviewer, revision in connection.execute(
            "SELECT task_id,reviewer_id,revision_id FROM heads"
        )
    }
    if expected_judgments != seen_judgments or actual_heads != heads:
        raise ReviewStoreError("Review head or submission event index mismatch")
    return {
        "packets": packets,
        "tasks": tasks,
        "submissions": submissions,
        "heads": heads,
        "revisions": revisions,
        "initial": initial,
        "head_sha256": previous_event,
    }


def _report(state, *, status):
    return {
        "status": status,
        "packets": len(state["packets"]),
        "tasks": len(state["tasks"]),
        "submissions": len(state["submissions"]),
        "revisions": len(state["revisions"]),
        "initial_judgments": len(state["initial"]),
        "corrections": len(state["revisions"]) - len(state["initial"]),
        "head_sha256": state["head_sha256"],
    }


def register_review_packet(
    directory: Path,
    packet: ReviewPacket,
    *,
    assigned_reviewer_id: str,
    expected_packet_sha256: Sha256,
):
    """Coordinator registers a source-verified packet and its trusted manifest digest."""
    try:
        packet = _revalidate(packet)
        if (
            packet.reviewer_id != assigned_reviewer_id
            or contract_sha256(packet) != expected_packet_sha256
        ):
            raise ReviewStoreError("Packet registration does not match trusted assignment")
        with _open(directory, write=True) as (connection, metadata, anchor):
            state = _state(connection, metadata, anchor)
            if (
                packet.context != metadata.context
                or assigned_reviewer_id not in metadata.reviewer_ids
            ):
                raise ReviewStoreError("Packet does not belong to this store")
            previous = state["packets"].get(packet.packet_id)
            if previous is not None:
                if previous != packet:
                    raise ReviewStoreError("Packet identifier is already registered")
                return _report(state, status="replayed")
            connection.execute(
                "INSERT INTO packets VALUES (?,?,?)",
                (packet.packet_id, expected_packet_sha256, _json(packet)),
            )
            for task in packet.tasks:
                pair_hash = contract_sha256(task.pair)
                row = state["tasks"].get(task.task_id)
                if row is None:
                    connection.execute(
                        "INSERT INTO tasks VALUES (?,?,?)",
                        (task.task_id, contract_sha256(task), pair_hash),
                    )
                elif row != (contract_sha256(task), pair_hash):
                    raise ReviewStoreError("Packet task differs from existing reference")
                connection.execute(
                    "INSERT INTO assignments VALUES (?,?,?)",
                    (task.task_id, assigned_reviewer_id, packet.packet_id),
                )
            return _report(_state(connection, metadata, anchor), status="registered")
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise ReviewStoreError("Review packet registration failed") from None


def import_review_submission(
    directory: Path,
    submission: ReviewSubmission,
    *,
    assigned_reviewer_id: str,
    expected_previous: dict[str, str | None],
    recorded_at: datetime | None = None,
):
    """Atomic batch import; caller identity comes from the trusted coordinator."""
    try:
        submission = _revalidate(submission)
        recorded = recorded_at or datetime.now(UTC)
        if (
            recorded.tzinfo is None
            or recorded < submission.submitted_at
            or assigned_reviewer_id != submission.reviewer_id
            or set(expected_previous) != {judgment.task_id for judgment in submission.judgments}
        ):
            raise ReviewStoreError("Submission caller, time or predecessor map is invalid")
        with _open(directory, write=True) as (connection, metadata, anchor):
            state = _state(connection, metadata, anchor)
            packet = state["packets"].get(submission.packet_id)
            if packet is None or assigned_reviewer_id not in metadata.reviewer_ids:
                raise ReviewStoreError("Submission does not have a registered assignment")
            validate_submission(packet, submission)
            submission_hash = contract_sha256(submission)
            if submission_hash in state["submissions"]:
                return _report(state, status="replayed")
            connection.execute(
                "INSERT INTO submissions VALUES (?,?,?)",
                (submission_hash, _json(submission), recorded.isoformat()),
            )
            head = state["head_sha256"]
            sequence = len(state["revisions"])
            for judgment in submission.judgments:
                key = judgment.task_id, assigned_reviewer_id
                previous = state["heads"].get(key)
                if previous != expected_previous[judgment.task_id] or (
                    previous is not None and recorded < state["revisions"][previous].recorded_at
                ):
                    raise ReviewStoreError(
                        "Submission is stale or conflicts with an existing revision"
                    )
                task = next(task for task in packet.tasks if task.task_id == judgment.task_id)
                revision = ReviewRevision(
                    schema_version="annotation_revision.v1",
                    revision_id="rev-" + _sha([anchor, submission_hash, judgment.task_id]),
                    previous_revision_id=previous,
                    kind="initial" if previous is None else "correction",
                    packet_sha256=contract_sha256(packet),
                    context_sha256=contract_sha256(metadata.context),
                    pair_sha256=contract_sha256(task.pair),
                    submission_sha256=submission_hash,
                    reviewer_id=assigned_reviewer_id,
                    recorded_at=recorded,
                    judgment=judgment,
                )
                sequence += 1
                event_hash = _sha(
                    ["review_event.v1", sequence, head, revision.model_dump(mode="json")]
                )
                connection.execute(
                    "INSERT INTO revisions VALUES (?,?,?,?,?)",
                    (sequence, revision.revision_id, _json(revision), head, event_hash),
                )
                connection.execute(
                    "INSERT INTO heads VALUES (?,?,?) ON CONFLICT(task_id,reviewer_id) DO UPDATE SET revision_id=excluded.revision_id",
                    (*key, revision.revision_id),
                )
                head = event_hash
            return _report(_state(connection, metadata, anchor), status="imported")
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise ReviewStoreError("Review submission import failed") from None


def inspect_review_store(directory: Path, *, expected_head_sha256: Sha256 | None = None):
    try:
        with _open(directory) as (connection, metadata, anchor):
            state = _state(connection, metadata, anchor)
            if expected_head_sha256 is not None and expected_head_sha256 != state["head_sha256"]:
                raise ReviewStoreError("Review history does not match its trusted checkpoint")
            return _report(state, status="PASS") | {"purpose": metadata.context.purpose}
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise ReviewStoreError("Review store integrity verification failed") from None


def read_initial_development_judgments(directory: Path):
    """Coordinator-only calibration access. Reject other purposes before reading labels."""
    try:
        with _open(directory) as (connection, metadata, anchor):
            if metadata.context.purpose != "development":
                raise ReviewStoreError("Calibration cannot consume another purpose")
            state = _state(connection, metadata, anchor)
            return metadata.reviewer_ids, tuple(sorted(state["tasks"])), dict(state["initial"])
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise ReviewStoreError("Initial development judgment access failed") from None


def read_development_timing_context(directory: Path):
    """Coordinator-only verified assignments and initial-presence keys, no labels."""
    try:
        with _open(directory) as (connection, metadata, anchor):
            if metadata.context.purpose != "development":
                raise ReviewStoreError("Timing calibration cannot consume another purpose")
            state = _state(connection, metadata, anchor)
            return (
                metadata.reviewer_ids,
                tuple(state["packets"].values()),
                frozenset(state["initial"]),
                state["head_sha256"],
            )
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise ReviewStoreError("Development timing context access failed") from None


def reviewer_checkpoint(
    directory: Path, *, assigned_reviewer_id: str, expected_packet_sha256: Sha256
):
    """Return only this assigned packet's predecessor IDs, never another reviewer's labels."""
    try:
        with _open(directory) as (connection, metadata, anchor):
            state = _state(connection, metadata, anchor)
            packet = next(
                (
                    packet
                    for packet in state["packets"].values()
                    if contract_sha256(packet) == expected_packet_sha256
                ),
                None,
            )
            if packet is None or packet.reviewer_id != assigned_reviewer_id:
                raise ReviewStoreError("Checkpoint assignment mismatch")
            return {
                task.task_id: state["heads"].get((task.task_id, assigned_reviewer_id))
                for task in packet.tasks
            }
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise ReviewStoreError("Reviewer checkpoint access failed") from None
