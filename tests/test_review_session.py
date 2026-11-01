import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest
import test_calibration_packets as calibration
from pydantic import ValidationError

from entity_matching.annotation.calibration_packets import (
    CalibrationPacketError,
    DisplayRecord,
    load_calibration_release,
)
from entity_matching.annotation.contracts import (
    ReviewSubmission,
    contract_sha256,
    validate_submission,
)
from entity_matching.annotation.review_form import render_review_form
from entity_matching.annotation.review_session import (
    ReviewTiming,
    TaskTiming,
    validate_timing_binding,
)

source = calibration.source
protocol = calibration.protocol
release = calibration.release


@pytest.mark.parametrize("mode", ["blind_reference"])
def test_timing_backup_restore_and_existing_submissions(mode, release, protocol, tmp_path):
    root, report = release
    _, packets = load_calibration_release(
        root, protocol, expected_manifest_sha256=report["manifest_sha256"]
    )
    packet = packets[0]
    records = tuple(
        DisplayRecord.model_validate_json(json.dumps(r))
        for r in json.loads((root / "reviewer-01/evidence.json").read_bytes())
    )
    markup = render_review_form(packet, records)
    parser = calibration.Scripts()
    parser.feed(markup)
    payload = json.loads(parser.scripts[0]["text"])
    assert payload["packet"]["review_mode"] == "blind_reference"
    assert not any(k in json.dumps(payload) for k in ('"initial"', '"agent"', '"proposal"'))
    fixture = tmp_path / "session-fixture.json"
    script = tmp_path / "session.js"
    fixture.write_text(
        json.dumps({"payload": payload, "ids": parser.ids, "mode": mode}), encoding="utf-8"
    )
    script.write_text(parser.scripts[1]["text"], encoding="utf-8")
    node = shutil.which("node")
    assert node, "Node required for offline behavior verification"
    process = subprocess.run(
        [
            node,
            str(Path(__file__).with_name("review_session_harness.cjs")),
            str(fixture),
            str(script),
        ],
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert process.returncode == 0, process.stderr.decode(errors="replace")
    data = json.loads(process.stdout)
    timing = ReviewTiming.model_validate_json(json.dumps(data["timing"]))
    task_ids = (
        tuple(t.task_id for t in packet.tasks)
        if mode == "blind_reference"
        else tuple(i.task.task_id for i in packet.inputs)
    )
    validate_timing_binding(
        timing,
        packet_sha256=contract_sha256(packet),
        reviewer_id=packet.reviewer_id,
        review_mode=mode,
        task_ids=task_ids,
    )
    submission = ReviewSubmission.model_validate_json(json.dumps(data["submission"]))
    validate_submission(packet, submission)


def test_blind_renderer_rejects_mode_and_evidence_status_changes(release, protocol):
    root, report = release
    _, packets = load_calibration_release(
        root, protocol, expected_manifest_sha256=report["manifest_sha256"]
    )
    packet = packets[0]
    records = tuple(
        DisplayRecord.model_validate_json(json.dumps(r))
        for r in json.loads((root / "reviewer-01/evidence.json").read_bytes())
    )
    with pytest.raises(CalibrationPacketError):
        render_review_form(packet.model_copy(update={"review_mode": "assisted"}), records)
    value = json.loads(records[0].model_dump_json())
    unit = next(e for e in value["evidence"] if e["reference"]["field"] == "trusted_unit_name")
    unit["reference"]["status"] = "missing"
    unit["value"] = None
    with pytest.raises(CalibrationPacketError):
        render_review_form(
            packet, (DisplayRecord.model_validate_json(json.dumps(value)), *records[1:])
        )


def test_blind_renderer_filters_records_outside_assignment(release, protocol):
    root, report = release
    _, packets = load_calibration_release(
        root, protocol, expected_manifest_sha256=report["manifest_sha256"]
    )
    records = tuple(
        DisplayRecord.model_validate_json(json.dumps(r))
        for r in json.loads((root / "reviewer-01/evidence.json").read_bytes())
    )
    extra = json.loads(records[0].model_dump_json())
    extra["record"]["entity_id"] = "fabricated-outside-assignment"
    for proof in extra["evidence"]:
        proof["reference"]["entity_id"] = extra["record"]["entity_id"]
        proof["reference"]["evidence_id"] += "-outside"
        if proof["reference"]["status"] == "observed":
            proof["value"] = "FABRICATED_NOT_FOR_PACKET"
    markup = render_review_form(
        packets[0], (*records, DisplayRecord.model_validate_json(json.dumps(extra)))
    )
    assert "FABRICATED_NOT_FOR_PACKET" not in markup


def test_invalid_timing_and_cross_packet_bindings_are_rejected():
    with pytest.raises(ValidationError):
        TaskTiming(task_id="fabricated", wall_ms=10, active_ms=11, visits=1, actions={})
    report = ReviewTiming(
        schema_version="review_timing.v1",
        packet_sha256="a" * 64,
        reviewer_id="fabricated-reviewer",
        review_mode="blind_reference",
        captured_at=datetime.fromisoformat("2026-10-29T10:00:00+07:00"),
        clock_source="performance",
        idle_threshold_ms=30000,
        clock_anomalies=0,
        observations_only=True,
        tasks=(),
    )
    with pytest.raises(ValueError, match="Review timing verification failed"):
        validate_timing_binding(
            report,
            packet_sha256="b" * 64,
            reviewer_id=report.reviewer_id,
            review_mode=report.review_mode,
            task_ids=(),
        )
