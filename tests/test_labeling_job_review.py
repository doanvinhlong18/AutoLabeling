"""Offline job pages and source/reviewer-bound human import; fabricated data only."""

import json
import shutil
import sqlite3
import subprocess
import zipfile

import pytest
from test_labeling_decision_review import submission
from test_labeling_decision_runtime import DecisionFixture
from test_labeling_job import prepare
from typer.testing import CliRunner

from entity_matching.annotation.labeling_job_review import export_job_review, import_job_review
from entity_matching.annotation.labeling_job_runtime import run_labeling_job
from entity_matching.annotation.labeling_review import parse_work_review_packet
from entity_matching.cli import app


def test_pending_index_has_no_fake_machine_labels_and_export_is_offline(tmp_path):
    root, pin, _ = prepare(tmp_path)
    report = export_job_review(root, pin)
    index = json.loads((root / "run/review/index.json").read_bytes())
    assert report["ready"] == 0 and index["pending"] == 12
    assert len(index["batches"]) == 4
    assert all(not b["pages"] and not b["labels"] for b in index["batches"])
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 0
    result = CliRunner().invoke(
        app, ["export-labeling-job-review", "--job", str(root), "--manifest-pin", pin]
    )
    assert result.exit_code == 0 and json.loads(result.stdout)["ready"] == 0


def test_job_review_import_resumes_without_model_call_or_progress_loss(tmp_path):
    root, pin, _ = prepare(tmp_path)
    provider = DecisionFixture()
    run_labeling_job(root, pin, provider=provider, max_new_pairs=2)
    packet_path = next((root / "run/review/batch-00000/review-packets").glob("*.json"))
    packet = parse_work_review_packet(packet_path.read_bytes())
    human = tmp_path / "human.json"
    human.write_text(json.dumps(submission(packet)), encoding="utf-8")
    a = import_job_review(root, pin, human)
    assert a["reviewed_by_at_least_one"] == 2 and a["reviewed_by_both"] == 0
    assert len(provider.requests) == 2
    assert import_job_review(root, pin, human) == a
    run_labeling_job(root, pin, provider=provider)
    assert len(provider.requests) == 12
    data = json.loads((root / "run/review/index.json").read_bytes())
    assert data["human"]["reviewed_by_at_least_one"] == 2 and data["ready"] == 12
    assert data["human"]["gold_pairs"] == 0
    rows = json.loads((root / "run/review/human-revisions.json").read_bytes())
    assert len(rows) == 2 and all(r["result_sha256"] for r in rows)
    from test_calibration_packets import Scripts

    packet_html = root / "run/review/batch-00000" / (packet.reviewer_id + ".html")
    parser = Scripts()
    parser.feed(packet_html.read_text(encoding="utf-8"))
    payload = json.loads(parser.scripts[0]["text"])
    assert len(payload["server_answers"]) == 2
    assert json.loads((root / "run/report.json").read_bytes())["human_reviewed_pairs"] == 2
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM calls WHERE role='agent'").fetchone()[0] == 0


def test_wrong_origin_or_result_import_is_atomic(tmp_path):
    root, pin, _ = prepare(tmp_path)
    run_labeling_job(root, pin, provider=DecisionFixture(), max_new_pairs=2)
    packet = parse_work_review_packet(
        next((root / "run/review/batch-00000/review-packets").glob("*.json")).read_bytes()
    )
    bad = submission(packet)
    bad["reviews"][-1]["result_sha256"] = "0" * 64
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError):
        import_job_review(root, pin, path)
    result = export_job_review(root, pin)
    assert result["human_review"]["reviewed_by_at_least_one"] == 0


def test_index_js_filters_and_paginates_200_batches_without_loading_pair_payload(tmp_path):
    from entity_matching.annotation.labeling_job_review import INDEX_SCRIPT

    batches = [
        {
            "id": f"batch-{i:05d}",
            "ready": 50,
            "total": 50,
            "pending": 0,
            "errors": 0,
            "labels": {"unknown": 50},
            "causes": ["missing_identity"],
            "flags": ["profile_unsupported"],
            "challenge": False,
            "human": {"reviewer-01": 0, "reviewer-02": 0},
            "pages": {"reviewer-01": f"batch-{i:05d}/reviewer-01.html"},
        }
        for i in range(200)
    ]
    fixture = tmp_path / "index.json"
    fixture.write_text(json.dumps({"batches": batches}), encoding="utf-8")
    program = tmp_path / "index.js"
    program.write_text(INDEX_SCRIPT, encoding="utf-8")
    harness = tmp_path / "harness.cjs"
    harness.write_text(
        r"""
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
class E{constructor(){this.value='';this.textContent='';this.children=[];this.events={};}addEventListener(k,f){this.events[k]=f;}appendChild(e){this.children.push(e);}replaceChildren(){this.children=[];}}
const e=Object.fromEntries(['payload','filter','batch','rows','page','prev','next'].map(id=>[id,new E()]));
e.payload.textContent=fs.readFileSync(process.argv[2],'utf8');e.filter.value='all';
vm.runInNewContext(fs.readFileSync(process.argv[3],'utf8'),{document:{getElementById:id=>e[id],createElement:()=>new E(),createTextNode:t=>({textContent:t})}});
assert.equal(e.rows.children.length,25);assert.match(e.page.textContent,/1 \/ 8/);
e.next.events.click();assert.match(e.page.textContent,/2 \/ 8/);
e.filter.value='match';e.filter.events.change();assert.equal(e.rows.children.length,0);
e.filter.value='cause:missing_identity';e.filter.events.change();assert.equal(e.rows.children.length,25);
e.batch.value='batch-00199';e.batch.events.input();assert.equal(e.rows.children.length,1);assert.equal(e.prev.disabled,true);
process.stdout.write('PASS');
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [shutil.which("node"), str(harness), str(fixture), str(program)],
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")


def test_offline_bundle_includes_only_selected_reviewer(tmp_path):
    from entity_matching.annotation.labeling_job_review import pack_job_review

    root, pin, _ = prepare(tmp_path)
    provider = DecisionFixture()
    run_labeling_job(root, pin, provider=provider, max_new_pairs=4)
    output = tmp_path / "long.zip"
    result = pack_job_review(root, pin, "reviewer-02", output)
    assert result["api_calls"] == 0 and len(provider.requests) == 4
    with zipfile.ZipFile(output) as archive:
        names = archive.namelist()
        assert "index.html" in names and "bundle-manifest.json" in names
        assert all("reviewer-01.html" not in name for name in names)
        manifest = json.loads(archive.read("bundle-manifest.json"))
        assert manifest["reviewer_id"] == "reviewer-02" and manifest["origin_sha256"] == pin
        for name in names:
            if "/review-packets/" in name:
                assert parse_work_review_packet(archive.read(name)).reviewer_id == "reviewer-02"
    with pytest.raises(ValueError):
        pack_job_review(root, pin, "reviewer-02", output)
