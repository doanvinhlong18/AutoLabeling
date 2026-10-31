"""Chunked job review index and source-bound imports; no model calls or gold approval."""

import hashlib
import html
import json
import os
import sqlite3
import zipfile
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult
from entity_matching.annotation.labeling_decision_review import (
    atomic_text,
    export_decision_packets,
    import_review_timing,
    stored_review_answers,
)
from entity_matching.annotation.labeling_job_runtime import _initialize_job, atomic_json
from entity_matching.annotation.labeling_job_setup import load_labeling_job
from entity_matching.annotation.labeling_pipeline import LabelingPipelineError, exclusive_run
from entity_matching.annotation.labeling_review import (
    DecisionWorkReviewPacket,
    WorkReviewSubmission,
    human_review_report,
    import_work_review,
    parse_work_review_packet,
)
from entity_matching.annotation.labeling_runtime import CallLedger
from entity_matching.annotation.review_form import _integrity
from entity_matching.catalog.source import digest_file

INDEX_STYLE = """body{font:16px/1.5 Arial,sans-serif;background:#f4f6f6;color:#173c43;margin:0}
main{max-width:1200px;margin:auto;padding:24px}h1{font-size:26px}table{width:100%;border-collapse:collapse;background:white}
th,td{padding:10px;text-align:left;border-bottom:1px solid #dae4e4}select,input,button{font:inherit;padding:9px;margin:4px}
a{color:#12685d}small,.muted{color:#566f73}.notice{padding:12px;background:#fff6df;border:1px solid #ead6a4}
@media(max-width:700px){main{padding:12px}table{font-size:13px}th,td{padding:5px}}
"""
INDEX_SCRIPT = r"""'use strict';
const data=JSON.parse(document.getElementById('payload').textContent);let page=0;
const el=id=>document.getElementById(id);
function render(){const f=el('filter').value,q=el('batch').value.trim();
const rows=data.batches.filter(b=>(!q||b.id.includes(q))&&(f==='all'||
(f==='pending'&&b.pending>0)||(f==='failed'&&b.errors>0)||
(['match','non_match','unknown'].includes(f)&&(b.labels[f]||0)>0)||
(f==='challenge'&&b.challenge)||(f.startsWith('cause:')&&b.causes.includes(f.slice(6)))||
(f.startsWith('flag:')&&b.flags.includes(f.slice(5)))));
const pages=Math.max(1,Math.ceil(rows.length/25));page=Math.min(page,pages-1);const body=el('rows');body.replaceChildren();
for(const b of rows.slice(page*25,(page+1)*25)){const row=document.createElement('tr');
for(const value of [b.id,b.ready+'/'+b.total,b.pending,b.errors,JSON.stringify(b.labels),b.human['reviewer-01']+'/'+b.human['reviewer-02']]){const cell=document.createElement('td');cell.textContent=value;row.appendChild(cell);}
const cell=document.createElement('td');for(const r of ['reviewer-01','reviewer-02']){if(b.pages[r]){const a=document.createElement('a');a.href=b.pages[r];a.textContent=r;cell.appendChild(a);cell.appendChild(document.createTextNode(' '));}}row.appendChild(cell);body.appendChild(row);}
el('page').textContent=(page+1)+' / '+pages+' · '+rows.length+' batch';el('prev').disabled=page===0;el('next').disabled=page===pages-1;}
el('filter').addEventListener('change',()=>{page=0;render();});el('batch').addEventListener('input',()=>{page=0;render();});
el('prev').addEventListener('click',()=>{page--;render();});el('next').addEventListener('click',()=>{page++;render();});render();
"""


def _render_index(metadata):
    payload = (
        json.dumps(metadata, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )
    csp = (
        "default-src 'none'; script-src 'sha256-"
        + _integrity(INDEX_SCRIPT)
        + "'; style-src 'sha256-"
        + _integrity(INDEX_STYLE)
        + "'; base-uri 'none'; form-action 'none'"
    )
    demo = (
        '<p class="notice">DEMO · SOFTWARE_FIXTURE_ONLY · dữ liệu giả và nhãn scripted, không phải kết quả model thật.</p>'
        if metadata["data_kind"] == "fabricated"
        else ""
    )
    return f'''<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="{html.escape(csp, quote=True)}"><title>Duyệt job gán nhãn</title><style>{INDEX_STYLE}</style></head><body><main>{demo}
<h1>Duyệt kết quả gán nhãn</h1><p>{metadata["pairs"]} cặp · {metadata["ready"]} có nhãn máy · {metadata["pending"]} pending · {metadata["errors"]} lỗi/chưa rõ.</p>
<p class="notice">Nhãn máy đang chờ người kiểm. Agent chỉ hiện khi thực sự đã chạy. Chưa có gold release.</p>
<p>Hai reviewer có bản lưu riêng. Cột đã import chỉ cập nhật sau khi nhập JSON về hệ thống; nháp browser xem trong từng trang duyệt.</p>
<label>Lọc <select id="filter"><option value="all">Tất cả</option><option value="pending">Còn pending</option><option value="failed">Lỗi kỹ thuật/chưa rõ</option><option value="match">Có match</option><option value="non_match">Có non_match</option><option value="unknown">Có unknown</option><option value="challenge">Agent challenge</option><option value="flag:profile_unsupported">Profile chưa hỗ trợ</option><option value="flag:equal_discriminator_values">Cờ đại lượng bằng nhau</option><option value="cause:missing_identity">Unknown: thiếu identity</option><option value="cause:policy_unclear">Unknown: policy chưa rõ</option></select></label>
<label>Batch <input id="batch" placeholder="batch-000"></label><button id="prev">Trước</button><span id="page"></span><button id="next">Sau</button>
<table><thead><tr><th>Batch</th><th>Có nhãn/tổng</th><th>Pending</th><th>Lỗi</th><th>Nhãn máy</th><th>Đã import 01/02</th><th>Mở duyệt</th></tr></thead><tbody id="rows"></tbody></table>
<p class="muted">Mỗi trang chỉ tải tối đa100 cặp; danh sách này hiển thị25 batch mỗi lần. Máy xử lý xong không có nghĩa người đã duyệt. Không tự gửi dữ liệu.</p>
</main><script type="application/json" id="payload">{payload}</script><script>{INDEX_SCRIPT}</script></body></html>'''


def write_job_review(root, db, batches, config, origin_sha256):
    root = Path(root)
    destination = root / "review"
    destination.mkdir(exist_ok=True)
    if destination.resolve().parent != root.resolve():
        raise ValueError("Job review output escapes job directory")
    created = datetime.fromisoformat(
        db.execute("SELECT value FROM meta WHERE key='created_at'").fetchone()[0]
    )
    results = {
        sha: SourceLabelingResult.model_validate_json(raw)
        for sha, raw in db.execute("SELECT item_sha256,result FROM pairs WHERE result IS NOT NULL")
    }
    states = dict(db.execute("SELECT item_sha256,status FROM pairs"))
    human = human_review_report(db)
    human_rows = []
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='human_reviews'").fetchone():
        human_rows = [
            dict(
                zip(
                    (
                        "revision",
                        "reviewer_id",
                        "task_id",
                        "submission_sha256",
                        "packet_sha256",
                        "judgment",
                        "submitted_at",
                    ),
                    row,
                    strict=True,
                )
            )
            for row in db.execute(
                "SELECT seq,reviewer_id,task_id,submission_sha256,packet_sha256,judgment,submitted_at FROM human_reviews ORDER BY seq"
            )
        ]
    latest = {}
    for row in human_rows:
        row["judgment"] = json.loads(row["judgment"])
        latest[(row["reviewer_id"], row["task_id"])] = row
    saved_reviews = stored_review_answers(db)
    metadata = {
        "schema_version": "candidate_job_review_index.v1",
        "data_kind": batches[0].data_kind,
        "origin_sha256": origin_sha256,
        "pairs": config.expected_pairs,
        "ready": 0,
        "pending": 0,
        "errors": 0,
        "human": human,
        "batches": [],
    }
    task_results = {}
    for number, batch in enumerate(batches):
        name = f"batch-{number:05d}"
        available = [
            results[contract_sha256(i)] for i in batch.items if contract_sha256(i) in results
        ]
        ready = [r for r in available if r.execution_status == "complete"]
        statuses = Counter(states[contract_sha256(i)] for i in batch.items)
        task_ids = {i.pair.pair_id for i in batch.items}
        folder = destination / name
        folder.mkdir(exist_ok=True)
        if folder.resolve().parent != destination.resolve():
            raise ValueError("Job batch review output escapes review directory")
        pages = export_decision_packets(
            folder,
            batch,
            available,
            created_at=created,
            execution_id=config.job_id + "-" + name,
            origin_sha256=origin_sha256,
            server_reviews=saved_reviews,
        )
        entry = {
            "id": name,
            "total": len(batch.items),
            "ready": len(ready),
            "pending": statuses["pending"] + statuses["in_flight"],
            "errors": statuses["failed"] + statuses["interrupted"],
            "labels": dict(Counter(r.chosen_machine_label for r in ready)),
            "causes": sorted({r.proposal.unknown_cause for r in ready if r.proposal.unknown_cause}),
            "flags": sorted(
                {
                    f
                    for r in ready
                    for f in (
                        *r.verification.unverified,
                        *r.verification.warnings,
                        *r.verification.semantic_contradictions,
                    )
                }
            ),
            "challenge": any(r.reviewer and r.reviewer.action == "challenge" for r in ready),
            "human": {
                reviewer: sum((reviewer, task_id) in latest for task_id in task_ids)
                for reviewer in ("reviewer-01", "reviewer-02")
            },
            "pages": {reviewer: name + "/" + p["file"] for reviewer, p in pages.items()},
        }
        metadata["batches"].append(entry)
        for k in ("ready", "pending", "errors"):
            metadata[k] += entry[k]
        for item in batch.items:
            sha = contract_sha256(item)
            if sha in results and results[sha].execution_status == "complete":
                task_results[item.pair.pair_id] = contract_sha256(results[sha])
    for row in human_rows:
        row["result_sha256"] = task_results[row["task_id"]]
    atomic_json(destination / "index.json", metadata)
    atomic_text(destination / "index.html", _render_index(metadata))
    atomic_json(destination / "human-revisions.json", human_rows)
    atomic_json(destination / "human-latest.json", list(latest.values()))
    atomic_json(
        destination / "human-manifest.json",
        {
            "schema_version": "candidate_job_human_export.v1",
            "origin_sha256": origin_sha256,
            "policy_sha256": config.labeler.decision_policy_sha256,
            "human_review": human,
            "adjudication_status": "NOT_PERFORMED",
            "release_status": "not_released",
            "artifacts": {
                name: digest_file(destination / name)
                for name in ("human-revisions.json", "human-latest.json")
            },
        },
    )
    report_path = root / "report.json"
    if report_path.exists():
        report = json.loads(report_path.read_bytes())
        report.update(
            human_review=human,
            human_reviewed_pairs=human["reviewed_by_at_least_one"],
            review_index="review/index.html",
        )
        atomic_json(report_path, report)
    return {"review_index": "review/index.html", "human_review": human, "ready": metadata["ready"]}


def export_job_review(directory, manifest_pin):
    config, batches, manifest = load_labeling_job(directory, manifest_pin)
    root = Path(directory) / "run"
    with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        CallLedger(db, config.labeler)
        _initialize_job(db, batches, config, manifest_pin)
        return write_job_review(
            root, db, batches, config, manifest.get("review_origin_sha256", manifest_pin)
        )


def import_job_review(directory, manifest_pin, submission_path, *, timing_path=None):
    config, batches, manifest = load_labeling_job(directory, manifest_pin)
    path = Path(submission_path)
    if path.stat().st_size > 2 * 1024 * 1024:
        raise LabelingPipelineError("Human submission too large")
    submission = WorkReviewSubmission.model_validate_json(path.read_bytes())
    root = Path(directory) / "run"
    with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        CallLedger(db, config.labeler)
        _initialize_job(db, batches, config, manifest_pin)
        paths = list(
            (root / "review").glob("batch-*/review-packets/" + submission.packet_sha256 + ".json")
        )
        if len(paths) != 1 or not paths[0].resolve().is_relative_to((root / "review").resolve()):
            raise LabelingPipelineError("Job review packet not found")
        packet = parse_work_review_packet(paths[0].read_bytes())
        batch_id = int(paths[0].parents[1].name.removeprefix("batch-"))
        if (
            not isinstance(packet, DecisionWorkReviewPacket)
            or packet.origin_sha256 != manifest.get("review_origin_sha256", manifest_pin)
            or contract_sha256(packet) != submission.packet_sha256
        ):
            raise LabelingPipelineError("Job review packet origin mismatch")
        batch = batches[batch_id]
        if (
            packet.batch_sha256 != contract_sha256(batch)
            or packet.execution_id != config.job_id + f"-batch-{batch_id:05d}"
        ):
            raise LabelingPipelineError("Job review batch mismatch")
        allowed = {contract_sha256(i): i for i in batch.items}
        for item, result in zip(packet.items, packet.results, strict=True):
            sha = contract_sha256(item)
            found = db.execute(
                "SELECT status,result FROM pairs WHERE item_sha256=?", (sha,)
            ).fetchone()
            if (
                allowed.get(sha) != item
                or found is None
                or found[0] != "review_ready"
                or SourceLabelingResult.model_validate_json(found[1]) != result
            ):
                raise LabelingPipelineError("Job review result binding failed")
        db.execute("SAVEPOINT human_import")
        try:
            import_review_timing(db, packet, timing_path)
            report = import_work_review(db, packet, submission)
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        write_job_review(
            root, db, batches, config, manifest.get("review_origin_sha256", manifest_pin)
        )
        return report


def pack_job_review(directory, manifest_pin, reviewer_id, output):
    """Local per-reviewer handoff only; does not transmit files to another person."""
    if reviewer_id not in {"reviewer-01", "reviewer-02"}:
        raise LabelingPipelineError("Unsupported reviewer")
    config, batches, manifest = load_labeling_job(directory, manifest_pin)
    root = Path(directory) / "run"
    output = Path(output).resolve()
    partial = output.with_name(output.name + ".partial")
    if (
        output.suffix != ".zip"
        or output.exists()
        or partial.exists()
        or output.is_relative_to(Path(directory).resolve())
    ):
        raise LabelingPipelineError("Invalid or existing review bundle output")
    with exclusive_run(root), closing(sqlite3.connect(root / "ledger.sqlite3")) as db:
        CallLedger(db, config.labeler)
        _initialize_job(db, batches, config, manifest_pin)
        write_job_review(
            root, db, batches, config, manifest.get("review_origin_sha256", manifest_pin)
        )
        review = root / "review"
        metadata = json.loads((review / "index.json").read_bytes())
        assets = {}
        for batch in metadata["batches"]:
            batch["pages"] = {k: v for k, v in batch["pages"].items() if k == reviewer_id}
            for filename in batch["pages"].values():
                if not (review / filename).resolve().is_relative_to(review.resolve()):
                    raise LabelingPipelineError("Review bundle file escapes review directory")
                assets[filename] = (review / filename).read_bytes()
            archive = review / batch["id"] / "review-packets"
            for path in archive.glob("*.json"):
                packet = parse_work_review_packet(path.read_bytes())
                if packet.reviewer_id == reviewer_id:
                    if path.stem != contract_sha256(packet):
                        raise LabelingPipelineError("Review bundle archive drift")
                    assets[str(path.relative_to(review)).replace("\\", "/")] = path.read_bytes()
        assets["index.html"] = _render_index(metadata).encode("utf-8")
        assets["index.json"] = json.dumps(metadata, ensure_ascii=False).encode("utf-8")
        assets["README.txt"] = (
            f"Reviewer: {reviewer_id}\nASSISTED REVIEW, NOT BLIND / NOT GOLD\n"
            "Extract this ZIP, open index.html. Keep checkpoint/timing/submission JSON backups.\n"
            "For a stable browser origin, serve this extracted folder on localhost with a fixed port.\n"
            "Return saved submission/timing JSON to the coordinator for source-bound import.\n"
        ).encode()
        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(partial, "x", compression=zipfile.ZIP_DEFLATED) as package:
            for name, content in assets.items():
                package.writestr(name, content)
            package.writestr(
                "bundle-manifest.json",
                json.dumps(
                    {
                        "schema_version": "candidate_reviewer_bundle.v1",
                        "origin_sha256": manifest_pin,
                        "reviewer_id": reviewer_id,
                        "exposure": "machine_proposals_visible",
                        "adjudication_status": "NOT_PERFORMED",
                        "release_status": "not_released",
                        "files": {
                            name: {
                                "sha256": hashlib.sha256(value).hexdigest(),
                                "bytes": len(value),
                            }
                            for name, value in assets.items()
                        },
                    }
                ),
            )
        os.rename(partial, output)
    return {
        "status": "LOCAL_REVIEWER_BUNDLE_CREATED",
        "reviewer_id": reviewer_id,
        "files": len(assets) + 1,
        "api_calls": 0,
        "gold_pairs": 0,
    }
