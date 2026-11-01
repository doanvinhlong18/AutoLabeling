"""V5 assisted review: real nullable Agent, stable drafts, immutable packet archive."""

import json
import os
import re
from pathlib import Path

from entity_matching.annotation.assisted_form import SCRIPT, render_assisted_payload
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_decision_policy import validate_decision_checkpoint
from entity_matching.annotation.labeling_review import (
    DecisionWorkReviewPacket,
    parse_work_review_packet,
)
from entity_matching.annotation.review_session import ReviewTiming, validate_timing_binding
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.pipeline import write_json


def storage_namespace(packet):
    return text_sha256(
        json.dumps(
            [
                "candidate-review.v5",
                packet.origin_sha256,
                packet.batch_sha256,
                packet.execution_id,
                packet.reviewer_id,
                packet.exposure,
            ]
        )
    )


def atomic_text(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def decision_review_script():
    # Adapt the established Agree/Edit/Save + backup/timing behavior without
    # creating a fake Agent decision to satisfy the old renderer.
    script = SCRIPT.replace("assisted_review_submission.v1", "candidate_review_submission.v1")
    script = script.replace("task.agent", "task.machine")
    script = script.replace(
        "function persist(){",
        "for(const task of tasks){if(!state.answers[task.task_id]){const a=clean(data.server_answers&&data.server_answers[task.task_id]);if(ready(a))state.answers[task.task_id]=a;}}\nfunction persist(){",
        1,
    )
    script = script.replace(
        "const key='emlab.assisted.v1:'+data.packet_sha256;",
        "const key='emlab.candidate-review.v5:'+data.storage_namespace;",
    )
    script = script.replace(
        "text('change',task.initial.label===task.machine.label?'Agent giữ nhãn LLM':'Agent đề xuất đổi nhãn LLM');",
        "text('change',task.reviewer===null?'Agent: chưa chạy':'Agent: '+task.reviewer.action);",
    )
    script = script.replace(
        "if((filter==='pending'&&done)||(filter==='reviewed'&&!done))return;",
        "if((filter==='pending'&&done)||(filter==='reviewed'&&!done))return;"
        "if(labels.includes(filter)&&task.machine.label!==filter)return;"
        "if(filter.startsWith('cause:')&&task.unknown_cause!==filter.slice(6))return;"
        "if(filter==='contradiction'&&!task.verification.semantic_contradictions.length)return;"
        "if(filter==='unverified'&&!task.verification.unverified.length)return;"
        "if(filter==='challenge'&&(!task.reviewer||task.reviewer.action!=='challenge'))return;",
    )
    script = script.replace(
        "const ts=p.tasks, ids=ts.map(t=>t.task_id), key='emlab.review.session.v1:'+mode+':'+reviewer+':'+hash;",
        "const ts=p.tasks, ids=ts.map(t=>t.task_id), key='emlab.review.session.v5:'+d.storage_namespace;",
    )
    script = script.replace(
        "const draftKey=(mode==='assisted'?'emlab.assisted.v1:':'emlab.calibration.v1:')+hash;",
        "const draftKey='emlab.candidate-review.v5:'+d.storage_namespace;",
    )
    script = script.replace(
        "old.packet_sha256!==hash||old.review_mode!==mode",
        "!d.compatible_packet_sha256s.includes(old.packet_sha256)||old.review_mode!==mode",
    )
    # Backups from an earlier incremental export are allowed only for an archived
    # packet in the same origin/batch/reviewer, with unchanged per-task result hashes.
    script = script.replace(
        "task_ids:ids,timing:timing()",
        "task_ids:ids,result_bindings:Object.fromEntries(ts.map(t=>[t.task_id,t.result_sha256])),timing:timing()",
    )
    script = script.replace(
        "value.packet_sha256!==hash||value.reviewer_id!==reviewer||value.review_mode!==mode||JSON.stringify(value.task_ids)!==JSON.stringify(ids)",
        "!d.compatible_packet_sha256s.includes(value.packet_sha256)||value.reviewer_id!==reviewer||value.review_mode!==mode||!Array.isArray(value.task_ids)||!value.task_ids.length||new Set(value.task_ids).size!==value.task_ids.length||JSON.stringify(value.task_ids)!==JSON.stringify(ids.filter(id=>value.task_ids.includes(id)))||!value.task_ids.every(id=>ids.includes(id)&&value.result_bindings&&value.result_bindings[id]===ts.find(t=>t.task_id===id).result_sha256)",
    )
    script = script.replace(
        "t.packet_sha256!==hash||t.reviewer_id!==reviewer",
        "t.packet_sha256!==value.packet_sha256||t.reviewer_id!==reviewer",
    )
    script = script.replace("s.index>=ids.length", "s.index>=value.task_ids.length")
    script = script.replace(
        "const next={index:s.index,answers:",
        "const next={index:ids.indexOf(value.task_ids[s.index]),answers:",
    )
    return script


def render_decision_review(packet, *, compatible_packet_sha256s=(), server_answers=None):
    packet = DecisionWorkReviewPacket.model_validate_json(packet.model_dump_json())
    tasks = []
    for item, result in zip(packet.items, packet.results, strict=True):
        validate_decision_checkpoint(result, item, result.verification.policy_sha256)
        flags = result.verification
        message = "Cờ kiểm chứng (không phải giải thích của model): " + ", ".join(
            (*flags.unverified, *flags.warnings, *flags.semantic_contradictions)
        )
        if result.proposal.discriminator:
            message += "\nKhác biệt model viện dẫn (cần xác nhận role): " + "; ".join(
                c.source + "." + c.role + "=" + c.quote for c in result.proposal.discriminator
            )
        if result.proposal.unknown_cause:
            message += "\nLý do unknown do model khai: " + result.proposal.unknown_cause
        machine = {
            "label": result.chosen_machine_label,
            "reason_codes": [result.proposal.reason_code],
            "explanation": message,
        }
        names = {e.record.entity_id: e.text for e in item.evidence if e.field == "raw.name"}
        tasks.append(
            {
                "task_id": item.pair.pair_id,
                "result_sha256": contract_sha256(result),
                "left_name": names[item.pair.left.entity_id],
                "right_name": names[item.pair.right.entity_id],
                "evidence": [
                    {"evidence_id": e.evidence_id, "field": e.field, "status": e.status}
                    for e in item.evidence
                ],
                "alias_evidence": {
                    ("left" if e.record == item.pair.left else "right") + ":" + e.field: {
                        "side": "A" if e.record == item.pair.left else "B",
                        "field": e.field,
                        "status": e.status,
                        "value": e.text,
                    }
                    for e in item.evidence
                },
                "guideline": packet.guideline,
                "initial": machine,
                "machine": machine,
                "reviewer": result.reviewer.model_dump(mode="json") if result.reviewer else None,
                "verification": flags.model_dump(mode="json"),
                "unknown_cause": result.proposal.unknown_cause,
            }
        )
    pin = contract_sha256(packet)
    payload = {
        "packet_sha256": pin,
        "reviewer_id": packet.reviewer_id,
        "review_mode": "assisted",
        "created_at": packet.created_at.isoformat(),
        "storage_namespace": storage_namespace(packet),
        "server_answers": server_answers or {},
        "compatible_packet_sha256s": sorted(set(compatible_packet_sha256s) | {pin}),
        "data_kind": "fabricated"
        if all(
            e.record.scope_id.startswith("fabricated-") for i in packet.items for e in i.evidence
        )
        else "business",
        "tasks": tasks,
    }
    rendered = render_assisted_payload(payload, script=decision_review_script())
    rendered = rendered.replace(
        "LLM đã gán nhãn, Agent đã review. Bạn kiểm tra và đồng ý hoặc sửa lại.",
        "LLM đã gán nhãn. Bạn kiểm tra bằng chứng, đồng ý hoặc sửa lại; đây chưa là gold.",
    )
    rendered = rendered.replace("Nhãn máy sau Agent", "Nhãn đề xuất của LLM")
    rendered = rendered.replace(
        "Kiểm hai hàng hóa và nhãn sau Agent rồi chọn thao tác.",
        "Kiểm hai hàng hóa và nhãn LLM rồi chọn thao tác.",
    )
    rendered = rendered.replace('<div class="llm-line">', '<div class="llm-line" hidden>')
    options = {
        "match": "LLM: match",
        "non_match": "LLM: non_match",
        "unknown": "LLM: unknown",
        "unverified": "Chưa kiểm chứng",
        "contradiction": "Cờ mâu thuẫn",
        "challenge": "Agent challenge",
        "cause:missing_identity": "Unknown: thiếu identity",
        "cause:ambiguous_role": "Unknown: role mơ hồ",
        "cause:internal_conflict": "Unknown: mâu thuẫn nội bộ",
        "cause:policy_unclear": "Unknown: policy chưa rõ",
        "cause:insufficient_evidence": "Unknown: thiếu evidence",
    }
    rendered = rendered.replace(
        '</select><nav id="task-list"',
        "".join('<option value="' + k + '">' + v + "</option>" for k, v in options.items())
        + '</select><nav id="task-list"',
        1,
    )
    return rendered


def export_decision_packets(
    root,
    batch,
    results,
    *,
    created_at,
    execution_id,
    origin_sha256,
    page_prefix="",
    server_reviews=None,
):
    """Page identity stable within a locked batch; packet versions remain archived."""
    root = Path(root)
    if re.fullmatch(r"[a-z0-9_-]{0,80}", page_prefix) is None:
        raise ValueError("Invalid review page prefix")
    ready = {r.item_sha256: r for r in results if r.execution_status == "complete"}
    items = tuple(i for i in batch.items if contract_sha256(i) in ready)
    if not items:
        return {}
    archive = root / "review-packets"
    archive.mkdir(parents=True, exist_ok=True)
    if archive.resolve().parent != root.resolve():
        raise ValueError("Review packet archive escapes output")
    pages = {}
    for reviewer in ("reviewer-01", "reviewer-02"):
        answers = {
            i.pair.pair_id: server_reviews[reviewer][i.pair.pair_id]
            for i in items
            if server_reviews and i.pair.pair_id in server_reviews.get(reviewer, {})
        }
        answers_pin = text_sha256(json.dumps(answers, sort_keys=True))
        packet = DecisionWorkReviewPacket(
            reviewer_id=reviewer,
            created_at=created_at,
            batch_sha256=contract_sha256(batch),
            guideline=batch.guideline,
            items=items,
            results=tuple(ready[contract_sha256(i)] for i in items),
            execution_id=execution_id,
            origin_sha256=origin_sha256,
        )
        pin = contract_sha256(packet)
        target = archive / (pin + ".json")
        if not target.exists():
            write_json(target, packet.model_dump(mode="json"))
        elif parse_work_review_packet(target.read_bytes()) != packet:
            raise ValueError("Review packet archive drift")
        filename = page_prefix + reviewer + ".html"
        page = root / filename
        state_path = root / (filename + ".manifest.json")
        # Re-export/import often revisits hundreds of unchanged completed pages.
        # Reuse only an exact packet and exact page digest, never a label-derived key.
        if state_path.exists() and page.exists():
            saved = json.loads(state_path.read_bytes())
            if (
                saved.get("packet_sha256") == pin
                and saved.get("answers_sha256") == answers_pin
                and saved.get("page_artifact") == digest_file(page)
            ):
                pages[reviewer] = {
                    "file": filename,
                    "packet_sha256": pin,
                    "storage_namespace": storage_namespace(packet),
                }
                continue
        # Only this namespace's archive is compatible, not arbitrary test/other reviewers.
        namespace = storage_namespace(packet)
        compatible = []
        for previous in archive.glob("*.json"):
            old = parse_work_review_packet(previous.read_bytes())
            if isinstance(old, DecisionWorkReviewPacket) and storage_namespace(old) == namespace:
                if previous.stem != contract_sha256(old):
                    raise ValueError("Review packet archive hash drift")
                old_results = {
                    i.pair.pair_id: contract_sha256(r)
                    for i, r in zip(old.items, old.results, strict=True)
                }
                new_results = {
                    i.pair.pair_id: contract_sha256(r)
                    for i, r in zip(packet.items, packet.results, strict=True)
                }
                if not all(new_results.get(k) == v for k, v in old_results.items()):
                    raise ValueError("Review result changed inside a locked batch")
                compatible.append(previous.stem)
        atomic_text(
            root / filename,
            render_decision_review(
                packet, compatible_packet_sha256s=compatible, server_answers=answers
            ),
        )
        atomic_text(
            state_path,
            json.dumps(
                {
                    "packet_sha256": pin,
                    "page_artifact": digest_file(page),
                    "answers_sha256": answers_pin,
                }
            ),
        )
        pages[reviewer] = {"file": filename, "packet_sha256": pin, "storage_namespace": namespace}
    return pages


def stored_review_answers(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='human_reviews'").fetchone():
        return {}
    result = {}
    for reviewer, task_id, raw in db.execute(
        "SELECT reviewer_id,task_id,judgment FROM human_reviews ORDER BY seq"
    ):
        judgment = json.loads(raw)
        result.setdefault(reviewer, {})[task_id] = {
            "label": judgment["label"],
            "reason": next(
                (
                    c
                    for c in judgment["reason_codes"]
                    if c in ("insufficient_evidence", "evidence_conflict")
                ),
                "",
            ),
        }
    return result


def import_review_timing(db, packet, timing_path):
    if timing_path is None:
        return
    path = Path(timing_path)
    if path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Review timing too large")
    timing = ReviewTiming.model_validate_json(path.read_bytes())
    validate_timing_binding(
        timing,
        packet_sha256=contract_sha256(packet),
        reviewer_id=packet.reviewer_id,
        review_mode="assisted",
        task_ids=tuple(i.pair.pair_id for i in packet.items),
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS human_review_timings(sha256 TEXT PRIMARY KEY,packet_sha256 TEXT,reviewer_id TEXT,timing TEXT)"
    )
    db.execute(
        "INSERT OR IGNORE INTO human_review_timings VALUES(?,?,?,?)",
        (
            contract_sha256(timing),
            contract_sha256(packet),
            packet.reviewer_id,
            timing.model_dump_json(),
        ),
    )
