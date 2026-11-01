"""Two private assisted review packets; imports append revisions, never approve gold."""

import json
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from entity_matching.annotation.assisted_form import SCRIPT, render_assisted_payload
from entity_matching.annotation.contracts import AnnotationContract, HumanJudgment, contract_sha256
from entity_matching.annotation.labeling_contracts import LabelingResult
from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult
from entity_matching.annotation.legacy.labeling_compact_contracts import (
    CompactLabelingResult,
    NoExplanationLabelingResult,
)
from entity_matching.annotation.legacy.labeling_minimal_contracts import MinimalLabelingResult
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank

REVIEW_SCRIPT = SCRIPT.replace(
    "assisted_review_submission.v1", "candidate_review_submission.v1"
).replace("emlab.assisted.v1:", "emlab.candidate-review.v1:")


class WorkReviewPacket(AnnotationContract):
    schema_version: Literal["candidate_review_packet.v1"] = "candidate_review_packet.v1"
    reviewer_id: Literal["reviewer-01", "reviewer-02"]
    created_at: AwareDatetime
    batch_sha256: Sha256
    guideline: str = Field(repr=False)
    items: tuple[PreparedWorkItem, ...] = Field(min_length=1, repr=False)
    results: tuple[LabelingResult, ...] = Field(min_length=1, repr=False)
    exposure: Literal["machine_proposals_visible"] = "machine_proposals_visible"

    @model_validator(mode="after")
    def bindings(self):
        ids = set()
        for item, result in zip(self.items, self.results, strict=True):
            if (
                result.item_sha256 != contract_sha256(item)
                or result.status != "review_ready"
                or item.pair.pair_id in ids
                or item.purpose != "train"
            ):
                raise ValueError("Review packet binding failed")
            ids.add(item.pair.pair_id)
        return self


class WorkHumanReview(AnnotationContract):
    result_sha256: Sha256
    judgment: HumanJudgment


class CompactWorkReviewPacket(WorkReviewPacket):
    schema_version: Literal["candidate_review_packet.v2"] = "candidate_review_packet.v2"
    results: tuple[CompactLabelingResult, ...] = Field(min_length=1, repr=False)
    execution_id: str = Field(min_length=3, max_length=80)


class NoExplanationWorkReviewPacket(CompactWorkReviewPacket):
    schema_version: Literal["candidate_review_packet.v3"] = "candidate_review_packet.v3"
    results: tuple[NoExplanationLabelingResult, ...] = Field(min_length=1, repr=False)


class MinimalWorkReviewPacket(NoExplanationWorkReviewPacket):
    schema_version: Literal["candidate_review_packet.v4"] = "candidate_review_packet.v4"
    results: tuple[MinimalLabelingResult, ...] = Field(min_length=1, repr=False)


class DecisionWorkReviewPacket(WorkReviewPacket):
    schema_version: Literal["candidate_review_packet.v5"] = "candidate_review_packet.v5"
    results: tuple[SourceLabelingResult, ...] = Field(min_length=1, max_length=100, repr=False)
    origin_sha256: Sha256
    execution_id: str = Field(min_length=3, max_length=100)


def parse_work_review_packet(value):
    version = json.loads(value).get("schema_version")
    if version == "candidate_review_packet.v1":
        return WorkReviewPacket.model_validate_json(value)
    if version == "candidate_review_packet.v2":
        return CompactWorkReviewPacket.model_validate_json(value)
    if version == "candidate_review_packet.v3":
        return NoExplanationWorkReviewPacket.model_validate_json(value)
    if version == "candidate_review_packet.v4":
        return MinimalWorkReviewPacket.model_validate_json(value)
    if version == "candidate_review_packet.v5":
        return DecisionWorkReviewPacket.model_validate_json(value)
    raise ValueError("Unsupported review packet version")


class WorkReviewSubmission(AnnotationContract):
    schema_version: Literal["candidate_review_submission.v1"]
    packet_sha256: Sha256
    reviewer_id: Nonblank
    submitted_at: AwareDatetime
    reviews: tuple[WorkHumanReview, ...] = Field(min_length=1)


def render_work_review(packet):
    packet = parse_work_review_packet(packet.model_dump_json())
    if isinstance(packet, DecisionWorkReviewPacket):
        from entity_matching.annotation.labeling_decision_review import render_decision_review

        return render_decision_review(packet)
    tasks = []
    for item, result in zip(packet.items, packet.results, strict=True):
        agent_decision = result.agent.decision.model_dump(mode="json")
        if result.validation.reason_codes:
            agent_decision["explanation"] += "\n\nCờ cần kiểm tra: " + ", ".join(
                result.validation.reason_codes
            )
        if isinstance(result, MinimalLabelingResult):
            gate = result.agent_gate
            agent_decision["explanation"] += "\nController gate: " + (
                "pass (chưa gold)"
                if gate.accepted
                else "policy hold: " + ", ".join(gate.issue_codes)
            )
            agent_decision["explanation"] += "\nScope: " + result.scope.eligibility
            agent_decision["explanation"] += "\nAgent shadow would_route: " + str(
                result.shadow_route.would_route
            )
            agent_decision["explanation"] += "\nRole checks: " + "; ".join(
                p.ref
                + ":"
                + p.claimed_key
                + "="
                + ("verified" if p.role_verified else "unverified")
                for p in gate.role_proofs
            )
            if not result.patch_audit.applied:
                agent_decision["explanation"] += "\nPatch bị chặn: " + ", ".join(
                    result.patch_audit.block_codes
                )
        comparisons = []
        left = {f.name: f for f in result.agent.left.facts}
        right = {f.name: f for f in result.agent.right.facts}
        for comparison in result.agent.comparisons:
            a, b = left[comparison.attribute], right[comparison.attribute]
            comparisons.append(
                f"{comparison.attribute}: A={a.value or a.status}; B={b.value or b.status}; {comparison.relation}"
            )
        if comparisons:
            agent_decision["explanation"] += (
                "\n\nThuộc tính model đối chiếu (cần người xác minh):\n" + "\n".join(comparisons)
            )
        if isinstance(result, CompactLabelingResult):
            profile = result.agent_profile
            lines = [f"{f.side}.{f.key}: {f.value}" for f in profile.facts]
            if lines:
                agent_decision["explanation"] += (
                    "\n\nThuộc tính trích từ nguồn (cần người xác minh):\n" + "\n".join(lines)
                )
            missing = [
                f"{side}: {', '.join(keys)}"
                for side, keys in profile.required_not_verified.items()
                if keys
            ]
            if missing:
                agent_decision["explanation"] += "\n\nThuộc tính chưa xác minh đủ:\n" + "\n".join(
                    missing
                )
            if result.routing == "policy_review":
                agent_decision["explanation"] += (
                    "\n\nCần kiểm policy trước khi chấp nhận match; máy chưa xác minh đủ identity."
                )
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
                "initial": result.initial.decision.model_dump(mode="json"),
                "agent": agent_decision,
            }
        )
    payload = {
        "packet_sha256": contract_sha256(packet),
        "reviewer_id": packet.reviewer_id,
        "review_mode": "assisted",
        "created_at": packet.created_at.isoformat(),
        "data_kind": "fabricated"
        if all(
            e.record.scope_id.startswith("fabricated-") for i in packet.items for e in i.evidence
        )
        else "business",
        "tasks": tasks,
    }
    rendered = render_assisted_payload(payload, script=REVIEW_SCRIPT)
    if isinstance(packet, NoExplanationWorkReviewPacket):
        rendered = rendered.replace(
            '<details><summary>Xem giải thích của LLM</summary><p id="llm-explanation" class="explanation"></p></details>',
            '<p id="llm-explanation" hidden></p><p class="muted">Không yêu cầu model sinh giải thích; đối chiếu nhãn, mã lý do và evidence.</p>',
        )
    return rendered


def import_work_review(connection, packet, submission):
    """Coordinator import, not reviewer authentication. All rows validate before mutation."""
    packet = parse_work_review_packet(packet.model_dump_json())
    submission = WorkReviewSubmission.model_validate_json(submission.model_dump_json())
    if (
        submission.packet_sha256 != contract_sha256(packet)
        or submission.reviewer_id != packet.reviewer_id
        or submission.submitted_at < packet.created_at
    ):
        raise ValueError("Review submission binding failed")
    tasks = {i.pair.pair_id: (i, r) for i, r in zip(packet.items, packet.results, strict=True)}
    seen = set()
    for review in submission.reviews:
        judgment = review.judgment
        if judgment.task_id in seen or judgment.task_id not in tasks:
            raise ValueError("Review task binding failed")
        seen.add(judgment.task_id)
        item, result = tasks[judgment.task_id]
        if review.result_sha256 != contract_sha256(result):
            raise ValueError("Machine result exposure binding failed")
        sources = {e.evidence_id: e for e in item.evidence}
        cited = [sources[key] for key in judgment.evidence_ids]
        if {
            e.record.entity_id for e in cited if e.field == "raw.name" and e.status == "observed"
        } != {item.pair.left.entity_id, item.pair.right.entity_id}:
            raise ValueError("Human judgment must cite both names")
        if judgment.label != "unknown" and any(e.status != "observed" for e in cited):
            raise ValueError("Resolved human judgment cites unavailable evidence")
    connection.execute("""CREATE TABLE IF NOT EXISTS human_reviews(
        seq INTEGER PRIMARY KEY,reviewer_id TEXT,task_id TEXT,submission_sha256 TEXT,
        packet_sha256 TEXT,judgment TEXT,submitted_at TEXT,
        UNIQUE(reviewer_id,task_id,submission_sha256))""")
    digest = contract_sha256(submission)
    for review in submission.reviews:
        replay = connection.execute(
            "SELECT 1 FROM human_reviews WHERE reviewer_id=? AND task_id=? AND submission_sha256=?",
            (submission.reviewer_id, review.judgment.task_id, digest),
        ).fetchone()
        previous = connection.execute(
            "SELECT submitted_at,judgment FROM human_reviews WHERE reviewer_id=? AND task_id=? ORDER BY seq DESC LIMIT 1",
            (submission.reviewer_id, review.judgment.task_id),
        ).fetchone()
        if (
            not replay
            and previous
            and submission.submitted_at < datetime.fromisoformat(previous[0])
        ):
            raise ValueError("Stale human revision cannot replace latest review")
        if (
            isinstance(packet, DecisionWorkReviewPacket)
            and not replay
            and previous
            and submission.submitted_at == datetime.fromisoformat(previous[0])
            and review.judgment != HumanJudgment.model_validate_json(previous[1])
        ):
            raise ValueError("Conflicting human revisions need distinct timestamps")
    with connection:
        for review in submission.reviews:
            connection.execute(
                "INSERT OR IGNORE INTO human_reviews(reviewer_id,task_id,submission_sha256,packet_sha256,judgment,submitted_at) VALUES (?,?,?,?,?,?)",
                (
                    submission.reviewer_id,
                    review.judgment.task_id,
                    digest,
                    submission.packet_sha256,
                    review.judgment.model_dump_json(),
                    submission.submitted_at.isoformat(),
                ),
            )
    return human_review_report(connection)


def human_review_report(connection):
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='human_reviews'"
    ).fetchone()
    latest = {}
    if exists:
        for reviewer, task, judgment in connection.execute(
            "SELECT reviewer_id,task_id,judgment FROM human_reviews ORDER BY seq"
        ):
            latest.setdefault(task, {})[reviewer] = json.loads(judgment)["label"]
    both = [values for values in latest.values() if len(values) == 2]
    return {
        "reviewed_by_at_least_one": len(latest),
        "reviewed_by_both": len(both),
        "disagreements": sum(len(set(v.values())) > 1 for v in both),
        "gold_pairs": 0,
        "exposure": "machine_proposals_visible_not_initial_blind",
        "release_decision": "NOT_MADE",
    }
