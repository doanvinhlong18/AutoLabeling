"""Fabricated review/export/import and actual JavaScript behavior, not label quality."""

import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_calibration_packets import Scripts
from test_labeling_decision_runtime import DecisionFixture, setup

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_pipeline import import_labeling_review, run_labeling_setup
from entity_matching.annotation.labeling_review import parse_work_review_packet


def packet_page(root, reviewer="reviewer-01"):
    parser = Scripts()
    parser.feed((root / "run" / (reviewer + ".html")).read_text(encoding="utf-8"))
    payload = json.loads(parser.scripts[0]["text"])
    packet = parse_work_review_packet(
        (root / "run/review-packets" / (payload["packet_sha256"] + ".json")).read_bytes()
    )
    return parser, payload, packet


def submission(packet, label="match", timestamp=None):
    return {
        "schema_version": "candidate_review_submission.v1",
        "packet_sha256": contract_sha256(packet),
        "reviewer_id": packet.reviewer_id,
        "submitted_at": timestamp or (packet.created_at + timedelta(minutes=1)).isoformat(),
        "reviews": [
            {
                "result_sha256": contract_sha256(r),
                "judgment": {
                    "task_id": i.pair.pair_id,
                    "label": label,
                    "reason_codes": [
                        "identity_supported" if label == "match" else "identity_conflict"
                    ],
                    "evidence_ids": [e.evidence_id for e in i.evidence if e.field == "raw.name"],
                },
            }
            for i, r in zip(packet.items, packet.results, strict=True)
        ],
    }


def test_v5_renderer_never_invents_agent_and_binds_independent_reviewers(tmp_path):
    root, pin, *_ = setup(tmp_path)
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=DecisionFixture())
    _, a, packet = packet_page(root)
    _, b, _ = packet_page(root, "reviewer-02")
    assert all(t["reviewer"] is None and "agent" not in t for t in a["tasks"])
    assert a["storage_namespace"] != b["storage_namespace"]
    assert "Agent đã review" not in (root / "run/reviewer-01.html").read_text(encoding="utf-8")
    assert "Nhãn đề xuất của LLM" in (root / "run/reviewer-01.html").read_text(encoding="utf-8")
    with pytest.raises(ValidationError):
        type(packet).model_validate(packet.model_dump() | {"exposure": "initial_blind"})


def test_incremental_packet_archive_keeps_namespace_and_old_import_binding(tmp_path):
    root, pin, *_ = setup(tmp_path)
    provider = DecisionFixture()
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider, max_new_pairs=1)
    _, a, old = packet_page(root)
    path = tmp_path / "human.json"
    path.write_text(json.dumps(submission(old)), encoding="utf-8")
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    _, b, new = packet_page(root)
    assert a["storage_namespace"] == b["storage_namespace"]
    assert a["packet_sha256"] != b["packet_sha256"]
    assert a["packet_sha256"] in b["compatible_packet_sha256s"]
    assert old.items[0] in new.items
    report = import_labeling_review(root, path, expected_manifest_sha256=pin)
    assert report["reviewed_by_at_least_one"] == 1
    assert len(provider.requests) == 2 and report["gold_pairs"] == 0


def test_replay_stale_conflicting_revision_and_wrong_reviewer(tmp_path):
    root, pin, *_ = setup(tmp_path)
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=DecisionFixture())
    _, _, packet = packet_page(root)
    good = submission(packet)
    path = tmp_path / "human.json"
    path.write_text(json.dumps(good), encoding="utf-8")
    assert (
        import_labeling_review(root, path, expected_manifest_sha256=pin)["reviewed_by_at_least_one"]
        == 2
    )
    assert (
        import_labeling_review(root, path, expected_manifest_sha256=pin)["reviewed_by_at_least_one"]
        == 2
    )
    for bad in (submission(packet, "non_match"), good | {"reviewer_id": "reviewer-02"}):
        path.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError):
            import_labeling_review(root, path, expected_manifest_sha256=pin)


def test_v5_uses_existing_backup_timing_and_agree_edit_behavior(tmp_path):
    root, pin, *_ = setup(tmp_path)
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=DecisionFixture())
    parser, payload, _packet = packet_page(root)
    fixture = tmp_path / "fixture.json"
    fixture.write_text(
        json.dumps(
            {
                "payload": payload,
                "ids": parser.ids,
                "mode": "assisted",
                "submission_schema": "candidate_review_submission.v1",
            }
        ),
        encoding="utf-8",
    )
    script = tmp_path / "script.js"
    script.write_text(parser.scripts[1]["text"], encoding="utf-8")
    harness = tmp_path / "harness.cjs"
    harness.write_text(
        Path("tests/review_session_harness.cjs")
        .read_text(encoding="utf-8")
        .replace(
            "fixture.payload.tasks[0].agent.explanation",
            "fixture.payload.tasks[0].machine.explanation",
        ),
        encoding="utf-8",
    )
    process = subprocess.run(
        [shutil.which("node"), str(harness), str(fixture), str(script)],
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert process.returncode == 0, process.stderr.decode(errors="replace")
    exported = json.loads(process.stdout)
    human = tmp_path / "human.json"
    human.write_text(json.dumps(exported["submission"]), encoding="utf-8")
    timing = tmp_path / "timing.json"
    timing.write_text(json.dumps(exported["timing"]), encoding="utf-8")
    report = import_labeling_review(root, human, expected_manifest_sha256=pin, timing_path=timing)
    assert report["reviewed_by_at_least_one"] == 1


def test_browser_draft_and_checkpoint_survive_incremental_export(tmp_path):
    root, pin, *_ = setup(tmp_path)
    provider = DecisionFixture()
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider, max_new_pairs=1)
    _, old, _ = packet_page(root)
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    parser, current, _ = packet_page(root)
    fixture = tmp_path / "fixture.json"
    fixture.write_text(
        json.dumps({"payload": old, "new_payload": current, "ids": parser.ids}), encoding="utf-8"
    )
    script = tmp_path / "script.js"
    script.write_text(parser.scripts[1]["text"], encoding="utf-8")
    prefix = (
        Path("tests/review_session_harness.cjs")
        .read_text(encoding="utf-8")
        .split("(async()=>{", 1)[0]
    )
    harness = tmp_path / "incremental.cjs"
    harness.write_text(
        prefix
        + r"""
(async()=>{
 let app=launch();app.e.agree.click();assert.match(app.e.progress.textContent,/^1 \/ 1/);
 app.e['session-backup'].click();const backup=await last();
 app=launch(fixture.new_payload);assert.match(app.e.progress.textContent,/^1 \/ 2/);
 assert.equal(app.e.change.textContent,'Agent: chưa chạy');
 app.e.filter.value='match';app.e.filter.listeners.change({target:app.e.filter});
 assert.equal(app.e['task-list'].children.length,0);
 await app.restore(backup);assert.match(app.e['session-status'].textContent,/Đã khôi phục/);
 assert.match(app.e.progress.textContent,/^1 \/ 2/);
 const bad=structuredClone(backup);bad.result_bindings[backup.task_ids[0]]='0'.repeat(64);
 await app.restore(bad);assert.match(app.e['session-status'].textContent,/không hợp lệ/);
 assert.match(app.e.progress.textContent,/^1 \/ 2/);
 app.e.download.click();const result=await last();assert.equal(result.packet_sha256,fixture.new_payload.packet_sha256);
 process.stdout.write(JSON.stringify(result));
})().catch(e=>{process.stderr.write(e.stack);process.exitCode=1;});
""",
        encoding="utf-8",
    )
    process = subprocess.run(
        [shutil.which("node"), str(harness), str(fixture), str(script)],
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert process.returncode == 0, process.stderr.decode(errors="replace")
    human = tmp_path / "human.json"
    human.write_text(process.stdout.decode(), encoding="utf-8")
    assert (
        import_labeling_review(root, human, expected_manifest_sha256=pin)[
            "reviewed_by_at_least_one"
        ]
        == 1
    )
