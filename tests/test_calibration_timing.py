import json
from datetime import datetime

import pytest
from review_store_fixtures import load, make_store
from typer.testing import CliRunner

from entity_matching.annotation.calibration import calibration_report
from entity_matching.annotation.calibration_timing import (
    MAX_TIMING_BYTES,
    load_timing_sidecars,
    timed_calibration_report,
)
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.review_session import ReviewTiming
from entity_matching.annotation.review_store import ReviewStoreError, inspect_review_store
from entity_matching.cli import app


def timing(packet, count=2):
    return ReviewTiming.model_validate_json(
        json.dumps(
            {
                "schema_version": "review_timing.v1",
                "packet_sha256": contract_sha256(packet),
                "reviewer_id": packet.reviewer_id,
                "review_mode": "blind_reference",
                "captured_at": "2026-10-26T09:30:00+07:00",
                "clock_source": "performance",
                "idle_threshold_ms": 30000,
                "clock_anomalies": 0,
                "observations_only": True,
                "tasks": [
                    {
                        "task_id": task.task_id,
                        "wall_ms": 10000 * (i + 1),
                        "active_ms": 5000 * (i + 1),
                        "visits": 1,
                        "actions": {"select": 1},
                    }
                    for i, task in enumerate(packet.tasks[:count])
                ],
            }
        )
    )


def test_missing_is_null_and_observations_do_not_create_judgments(tmp_path):
    root = tmp_path / "fabricated"
    first, _ = make_store(root)
    load(root, first, ["match"])
    before = inspect_review_store(root)
    report = timed_calibration_report(root, (timing(first),))
    assert inspect_review_store(root) == before
    a, b = report["timing"]["reviewers"]
    assert a["active_ms"] == 15000 and a["wall_ms"] == 30000
    assert a["median_observed_active_ms"] == 7500
    assert a["initial_judgments_with_timing"] == 1
    assert a["observations_without_initial_judgment"] == 1
    assert b["active_ms"] is None and b["missing_task_timings"] == 2
    assert report["timing"]["initial_review_duration"] == "NOT_ISOLATED"
    assert report["agreement"] == calibration_report(root)
    assert report["agreement"]["paired_tasks"] == 0
    assert report["release_decision"] == "NOT_MADE"
    assert "fabricated" not in json.dumps(report)


def test_partial_timing_does_not_turn_missing_into_zero_or_unknown(tmp_path):
    root = tmp_path / "fabricated"
    first, second = make_store(root)
    load(root, first, ["match", "unknown"])
    load(root, second, ["match", "non_match"])
    report = timed_calibration_report(root, (timing(first, 1),))
    a = report["timing"]["reviewers"][0]
    assert a["initial_judgments_with_timing"] == 1
    assert a["initial_judgments_missing_timing"] == 1
    assert report["agreement"]["paired_tasks"] == 2
    assert report["agreement"]["raw_agreement"] == 0.5


@pytest.mark.parametrize("purpose", ["train", "held_out"])
def test_other_partitions_are_rejected_before_reporting(tmp_path, purpose):
    root = tmp_path / "fabricated"
    make_store(root, purpose=purpose)
    with pytest.raises(ReviewStoreError):
        timed_calibration_report(root, ())


@pytest.mark.parametrize(
    "update",
    [
        {"packet_sha256": "0" * 64},
        {"reviewer_id": "FABRICATED-PRIVATE-REVIEWER"},
        {"review_mode": "assisted"},
        {"captured_at": datetime.fromisoformat("2026-10-26T08:00:00+07:00")},
    ],
)
def test_binding_and_mode_mismatch_are_sanitized(tmp_path, update):
    root = tmp_path / "fabricated"
    first, _ = make_store(root)
    item = timing(first).model_copy(update=update)
    with pytest.raises(ReviewStoreError) as error:
        timed_calibration_report(root, (item,))
    assert str(error.value) == "Timed development calibration report failed"


def test_duplicate_snapshots_and_out_of_assignment_tasks_are_rejected(tmp_path):
    root = tmp_path / "fabricated"
    first, _ = make_store(root)
    item = timing(first)
    with pytest.raises(ReviewStoreError):
        timed_calibration_report(root, (item, item))
    task = item.tasks[0].model_copy(update={"task_id": "fabricated-other-task"})
    with pytest.raises(ReviewStoreError):
        timed_calibration_report(root, (item.model_copy(update={"tasks": (task,)}),))


def test_clock_flags_are_reported_and_corrections_do_not_change_initial_agreement(tmp_path):
    root = tmp_path / "fabricated"
    first, second = make_store(root)
    load(root, first, ["match", "non_match"])
    load(root, second, ["non_match", "match"])
    item = timing(first).model_copy(update={"clock_anomalies": 2, "clock_source": "date_fallback"})
    before = timed_calibration_report(root, (item,))
    load(root, second, ["match", "non_match"], minute=11)
    after = timed_calibration_report(root, (item,))
    assert before["agreement"] == after["agreement"]
    assert before["store_head_sha256"] != after["store_head_sha256"]
    assert after["timing"]["clock_anomalies"] == 2
    assert after["timing"]["date_fallback_sidecars"] == 1


def test_concurrent_store_change_during_report_is_rejected(tmp_path, monkeypatch):
    import entity_matching.annotation.calibration_timing as module

    root = tmp_path / "fabricated"
    first, _ = make_store(root)

    def change_store(directory):
        report = calibration_report(directory)
        load(root, first, ["match"])
        return report

    monkeypatch.setattr(module, "calibration_report", change_store)
    with pytest.raises(ReviewStoreError):
        timed_calibration_report(root, ())


def test_sidecar_file_limit_and_checkpoint_rejection(tmp_path):
    path = tmp_path / "fabricated-timing.json"
    path.write_text('{"schema_version":"review_checkpoint.v1","draft_state":{}}')
    with pytest.raises(ReviewStoreError):
        load_timing_sidecars((path,))
    path.write_bytes(b" " * (MAX_TIMING_BYTES + 1))
    with pytest.raises(ReviewStoreError):
        load_timing_sidecars((path,))


def test_assignment_change_is_detected_even_without_new_judgments(tmp_path, monkeypatch):
    from annotation_fixtures import task_payload

    import entity_matching.annotation.calibration_timing as module
    from entity_matching.annotation.contracts import ReviewTask
    from entity_matching.annotation.review_store import register_review_packet

    root = tmp_path / "fabricated"
    first, _ = make_store(root)
    task = ReviewTask.model_validate_json(
        json.dumps(task_payload("fabricated-extra-task", "fabricated-record-b-extra"))
    )
    extra = first.model_copy(update={"packet_id": "fabricated-extra-packet", "tasks": (task,)})

    def change_assignments(directory):
        report = calibration_report(directory)
        register_review_packet(
            root,
            extra,
            assigned_reviewer_id=extra.reviewer_id,
            expected_packet_sha256=contract_sha256(extra),
        )
        return report

    monkeypatch.setattr(module, "calibration_report", change_assignments)
    with pytest.raises(ReviewStoreError):
        timed_calibration_report(root, ())


def test_cli_timing_is_opt_in_and_legacy_report_remains_unchanged(tmp_path):
    root = tmp_path / "fabricated"
    first, _ = make_store(root)
    file = tmp_path / "fabricated-timing.json"
    file.write_text(timing(first).model_dump_json(), encoding="utf-8")
    old = CliRunner().invoke(app, ["calibration-report", "--store-dir", str(root)])
    assert old.exit_code == 0 and json.loads(old.stdout) == calibration_report(root)
    result = CliRunner().invoke(
        app, ["calibration-report", "--store-dir", str(root), "--timing", str(file)]
    )
    assert result.exit_code == 0
    assert json.loads(result.stdout)["timing"]["selected_sidecars"] == 1
    broken = CliRunner().invoke(
        app,
        [
            "calibration-report",
            "--store-dir",
            str(root),
            "--timing",
            str(file.with_suffix(".missing")),
        ],
    )
    assert broken.exit_code == 1 and "fabricated" not in broken.output
