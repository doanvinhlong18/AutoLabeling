import json
import sqlite3
import subprocess
import sys
from datetime import datetime

import pytest
from annotation_fixtures import task_payload
from review_store_fixtures import RECORDED, REVIEWERS, load, make_store, submission
from typer.testing import CliRunner

from entity_matching.annotation.contracts import ReviewPacket, contract_sha256
from entity_matching.annotation.review_store import (
    ReviewStoreError,
    create_review_store,
    import_review_submission,
    inspect_review_store,
    read_initial_development_judgments,
    register_review_packet,
    reviewer_checkpoint,
)
from entity_matching.cli import app


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "fabricated-store"
    return root, make_store(root)


def sql(root, statement, args=()):
    with sqlite3.connect(root / "reviews.sqlite3") as connection:
        connection.execute(statement, args)


def import_payload(root, packet, payload, previous=None, reviewer=None, recorded=RECORDED):
    return import_review_submission(
        root,
        payload,
        assigned_reviewer_id=reviewer or packet.reviewer_id,
        expected_previous=previous
        if previous is not None
        else {judgment.task_id: None for judgment in payload.judgments},
        recorded_at=recorded,
    )


def test_registration_import_replay_and_persistence(store):
    root, (first, second) = store
    empty = inspect_review_store(root)
    assert (empty["packets"], empty["tasks"], empty["submissions"], empty["revisions"]) == (
        2,
        2,
        0,
        0,
    )
    assert (
        register_review_packet(
            root,
            first,
            assigned_reviewer_id=first.reviewer_id,
            expected_packet_sha256=contract_sha256(first),
        )["status"]
        == "replayed"
    )
    initial = load(root, first, ["unknown", "match"])
    assert initial["status"] == "imported" and initial["revisions"] == 2
    replay = load(root, first, ["unknown", "match"])
    assert replay["status"] == "replayed" and replay["head_sha256"] == initial["head_sha256"]
    result = load(root, second, ["unknown", "non_match"])
    assert result["initial_judgments"] == 4
    assert inspect_review_store(root, expected_head_sha256=result["head_sha256"])["revisions"] == 4
    assert "fabricated" not in json.dumps(inspect_review_store(root))


def test_correction_keeps_initial_and_requires_matching_predecessor(store):
    root, (packet, _) = store
    load(root, packet, ["unknown"])
    correction = submission(packet, ["match"], minute=11)
    with pytest.raises(ReviewStoreError):
        import_payload(root, packet, correction)
    assert inspect_review_store(root)["revisions"] == 1
    checkpoint = reviewer_checkpoint(
        root,
        assigned_reviewer_id=packet.reviewer_id,
        expected_packet_sha256=contract_sha256(packet),
    )
    result = import_payload(
        root,
        packet,
        correction,
        {correction.judgments[0].task_id: checkpoint[correction.judgments[0].task_id]},
    )
    assert (result["revisions"], result["initial_judgments"], result["corrections"]) == (2, 1, 1)
    _, _, initial = read_initial_development_judgments(root)
    assert initial[(packet.tasks[0].task_id, packet.reviewer_id)].label == "unknown"
    assert inspect_review_store(root)["head_sha256"] == result["head_sha256"]


def test_old_submission_replay_never_reverts_a_later_correction(store):
    root, (packet, _) = store
    load(root, packet, ["unknown"])
    corrected = load(root, packet, ["match"], minute=11)
    replay = load(root, packet, ["unknown"])
    assert replay["status"] == "replayed"
    assert replay["head_sha256"] == corrected["head_sha256"]
    assert replay["revisions"] == 2


def test_one_invalid_predecessor_rolls_back_entire_batch(store):
    root, (packet, _) = store
    before = inspect_review_store(root)
    payload = submission(packet, ["match", "unknown"])
    with pytest.raises(ReviewStoreError):
        import_payload(
            root,
            packet,
            payload,
            {packet.tasks[0].task_id: None, packet.tasks[1].task_id: "PRIVATE_STALE"},
        )
    assert inspect_review_store(root) == before


@pytest.mark.parametrize(
    "mutation",
    ["packet_hash", "reviewer", "evidence", "unassigned_task", "time", "unregistered_packet"],
)
def test_submission_tamper_or_invalid_payload_cannot_change_store(store, mutation):
    root, (packet, _) = store
    before = inspect_review_store(root)
    payload = submission(packet, ["unknown"])
    # model_copy deliberately bypasses schema validation to exercise the API boundary.
    if mutation == "packet_hash":
        payload = payload.model_copy(update={"packet_sha256": "0" * 64})
    elif mutation == "reviewer":
        payload = payload.model_copy(update={"reviewer_id": "PRIVATE_REVIEWER"})
    elif mutation == "time":
        payload = payload.model_copy(
            update={"submitted_at": datetime.fromisoformat("2026-10-26T08:00:00+07:00")}
        )
    elif mutation == "unregistered_packet":
        payload = payload.model_copy(update={"packet_id": "PRIVATE_PACKET"})
    else:
        judgment = payload.judgments[0].model_copy(
            update={"task_id": "PRIVATE_TASK"}
            if mutation == "unassigned_task"
            else {"evidence_ids": ("PRIVATE_EVIDENCE",)}
        )
        payload = payload.model_copy(update={"judgments": (judgment,)})
    with pytest.raises(ReviewStoreError) as error:
        import_payload(root, packet, payload)
    assert "PRIVATE" not in str(error.value)
    assert error.value.__suppress_context__
    assert inspect_review_store(root) == before


@pytest.mark.parametrize("caller", ["PRIVATE_INTRUDER", REVIEWERS[1]])
def test_other_reviewers_cannot_submit_or_read_checkpoint_for_this_packet(store, caller):
    root, (packet, _) = store
    with pytest.raises(ReviewStoreError):
        import_payload(root, packet, submission(packet, ["match"]), reviewer=caller)
    with pytest.raises(ReviewStoreError):
        reviewer_checkpoint(
            root, assigned_reviewer_id=caller, expected_packet_sha256=contract_sha256(packet)
        )
    assert inspect_review_store(root)["revisions"] == 0


def test_packet_replacement_and_duplicate_assignment_are_rejected(store):
    root, (packet, _) = store
    for changes in (
        {"created_at": "2026-10-26T09:01:00+07:00"},
        {"packet_id": "fabricated-second-assignment"},
    ):
        replacement = ReviewPacket.model_validate_json(
            json.dumps(packet.model_dump(mode="json") | changes)
        )
        with pytest.raises(ReviewStoreError):
            register_review_packet(
                root,
                replacement,
                assigned_reviewer_id=replacement.reviewer_id,
                expected_packet_sha256=contract_sha256(replacement),
            )
    assert inspect_review_store(root)["packets"] == 2


def test_registration_requires_trusted_digest_and_shared_context(store):
    root, (packet, _) = store
    with pytest.raises(ReviewStoreError):
        register_review_packet(
            root, packet, assigned_reviewer_id=packet.reviewer_id, expected_packet_sha256="0" * 64
        )
    payload = packet.model_dump(mode="json")
    payload["context"]["purpose"] = "held_out"
    changed = ReviewPacket.model_validate_json(json.dumps(payload))
    with pytest.raises(ReviewStoreError):
        register_review_packet(
            root,
            changed,
            assigned_reviewer_id=changed.reviewer_id,
            expected_packet_sha256=contract_sha256(changed),
        )


def test_cross_packet_record_hash_drift_is_atomic(store):
    root, (packet, _) = store
    payload = packet.model_dump(mode="json")
    task = task_payload("fabricated-new-task", "fabricated-record-c-new")
    task["pair"]["left"]["record_sha256"] = "f" * 64
    task["evidence"][0]["record_sha256"] = "f" * 64
    payload.update(packet_id="fabricated-new-packet", tasks=[task])
    changed = ReviewPacket.model_validate_json(json.dumps(payload))
    before = inspect_review_store(root)
    with pytest.raises(ReviewStoreError):
        register_review_packet(
            root,
            changed,
            assigned_reviewer_id=changed.reviewer_id,
            expected_packet_sha256=contract_sha256(changed),
        )
    assert inspect_review_store(root) == before


@pytest.mark.parametrize(
    "kind",
    [
        "packet",
        "assignment",
        "task",
        "submission",
        "revision",
        "event_hash",
        "head",
        "event_delete",
    ],
)
def test_stored_content_tampering_is_rejected_before_further_import(store, kind):
    root, (packet, second) = store
    load(root, packet, ["match", "unknown"])
    if kind == "packet":
        sql(root, "UPDATE packets SET payload='{}'")
    elif kind == "assignment":
        sql(root, "DELETE FROM assignments")
    elif kind == "task":
        sql(root, "UPDATE tasks SET task_sha256='PRIVATE_HASH'")
    elif kind == "submission":
        sql(root, "UPDATE submissions SET payload='{}'")
    elif kind == "revision":
        sql(root, "UPDATE revisions SET payload='{}' WHERE seq=1")
    elif kind == "event_hash":
        sql(root, "UPDATE revisions SET event_sha256='PRIVATE_HASH' WHERE seq=1")
    elif kind == "head":
        sql(root, "UPDATE heads SET revision_id='PRIVATE_HEAD'")
    else:
        sql(root, "DELETE FROM revisions WHERE seq=1")
    with pytest.raises(ReviewStoreError) as error:
        inspect_review_store(root)
    assert "PRIVATE" not in str(error.value)
    with pytest.raises(ReviewStoreError):
        load(root, second, ["match"])


def test_metadata_byte_change_is_detected(store):
    root, _ = store
    with (root / "metadata.json").open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ReviewStoreError):
        inspect_review_store(root)


def test_trusted_checkpoint_detects_coordinated_history_rollback(store):
    root, (packet, _) = store
    result = load(root, packet, ["unknown"])
    for table in ("heads", "revisions", "submissions"):
        sql(root, "DELETE FROM " + table)
    with pytest.raises(ReviewStoreError):
        inspect_review_store(root, expected_head_sha256=result["head_sha256"])


def test_single_writer_lock_refuses_concurrent_import_without_partial_changes(store):
    root, (packet, _) = store
    with sqlite3.connect(root / "reviews.sqlite3") as connection:
        connection.execute("BEGIN IMMEDIATE")
        with pytest.raises(ReviewStoreError):
            load(root, packet, ["unknown"])
        connection.rollback()
    assert inspect_review_store(root)["revisions"] == 0
    assert load(root, packet, ["unknown"])["revisions"] == 1


def test_interrupted_import_before_commit_recovers_and_replays(store, tmp_path):
    root, (packet, _) = store
    path = tmp_path / "fabricated-submission.json"
    path.write_text(submission(packet, ["unknown"]).model_dump_json(), encoding="utf-8")
    program = """
import os, sys
from datetime import datetime
from pathlib import Path
from entity_matching.annotation.contracts import ReviewSubmission
from entity_matching.annotation import review_store
original = review_store._state
def stop_after_writes(*args):
    state = original(*args)
    if state['revisions']:
        os._exit(17)
    return state
review_store._state = stop_after_writes
payload = ReviewSubmission.model_validate_json(Path(sys.argv[2]).read_bytes())
review_store.import_review_submission(Path(sys.argv[1]), payload,
    assigned_reviewer_id=payload.reviewer_id,
    expected_previous={item.task_id: None for item in payload.judgments},
    recorded_at=datetime.fromisoformat('2026-10-26T10:00:00+07:00'))
"""
    child = subprocess.run(
        [sys.executable, "-c", program, str(root), str(path)],
        check=False,
        capture_output=True,
        timeout=20,
    )
    assert child.returncode == 17, child.stderr.decode(errors="replace")
    assert load(root, packet, ["unknown"])["revisions"] == 1
    assert load(root, packet, ["unknown"])["status"] == "replayed"


@pytest.mark.parametrize("purpose", ["train", "held_out"])
def test_calibration_rejects_other_purposes_before_reading_labels(tmp_path, monkeypatch, purpose):
    root = tmp_path / "fabricated-purpose-store"
    make_store(root, purpose=purpose)

    def forbidden(*args):
        pytest.fail("Non-development labels were read for calibration")

    monkeypatch.setattr("entity_matching.annotation.review_store._state", forbidden)
    with pytest.raises(ReviewStoreError):
        read_initial_development_judgments(root)


def test_creation_never_overwrites_and_rejects_provisional_policy(store, tmp_path):
    root, (packet, _) = store
    with pytest.raises(ReviewStoreError):
        create_review_store(root, packet.context, REVIEWERS)
    packet.context.policy.provisional = True
    with pytest.raises(ReviewStoreError):
        create_review_store(tmp_path / "not-created", packet.context, REVIEWERS)
    assert not (tmp_path / "not-created").exists()


@pytest.mark.parametrize("missing", ["reviews.sqlite3", "metadata.json"])
def test_missing_artifact_does_not_get_silently_recreated(store, missing):
    root, _ = store
    (root / missing).unlink()
    with pytest.raises(ReviewStoreError):
        inspect_review_store(root)
    assert not (root / missing).exists()


@pytest.mark.parametrize("kind", ["naive_time", "before_submission", "extra_predecessor"])
def test_invalid_recording_metadata_cannot_change_history(store, kind):
    root, (packet, _) = store
    payload = submission(packet, ["unknown"])
    kwargs = (
        {"recorded": datetime(2026, 10, 26, 10)}
        if kind == "naive_time"
        else {"recorded": datetime.fromisoformat("2026-10-26T09:09:00+07:00")}
        if kind == "before_submission"
        else {"previous": {payload.judgments[0].task_id: None, "PRIVATE_EXTRA": None}}
    )
    with pytest.raises(ReviewStoreError):
        import_payload(root, packet, payload, **kwargs)
    assert inspect_review_store(root)["revisions"] == 0


def test_cli_import_inspect_and_calibration_are_aggregate_only(store, tmp_path):
    root, (packet, _) = store
    payload = submission(packet, ["unknown"])
    submitted = tmp_path / "fabricated-submission.json"
    previous = tmp_path / "fabricated-predecessors.json"
    submitted.write_text(payload.model_dump_json(), encoding="utf-8")
    previous.write_text(json.dumps({payload.judgments[0].task_id: None}), encoding="utf-8")
    runner = CliRunner()
    arguments = [
        "import-review-submission",
        "--store-dir",
        str(root),
        "--submission",
        str(submitted),
        "--previous",
        str(previous),
        "--reviewer-id",
        packet.reviewer_id,
    ]
    first = runner.invoke(app, arguments)
    assert first.exit_code == 0, first.output
    assert json.loads(first.output)["status"] == "imported"
    assert json.loads(runner.invoke(app, arguments).output)["status"] == "replayed"
    for command in ("inspect-review-store", "calibration-report"):
        result = runner.invoke(app, [command, "--store-dir", str(root)])
        assert result.exit_code == 0, result.output
        assert "fabricated" not in result.output
    submitted.write_text('{"PRIVATE_COMPANY":"PRIVATE_CONTACT"}', encoding="utf-8")
    result = runner.invoke(app, arguments)
    assert result.exit_code == 1 and "PRIVATE" not in result.output


@pytest.mark.parametrize("purpose", ["train", "held_out"])
def test_calibration_cli_denies_other_purposes(tmp_path, purpose):
    root = tmp_path / "fabricated-store"
    make_store(root, purpose=purpose)
    result = CliRunner().invoke(app, ["calibration-report", "--store-dir", str(root)])
    assert result.exit_code == 1
    assert "Development calibration report failed" in result.output
