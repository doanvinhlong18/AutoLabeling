"""Current V5 review packets and source-bound human revisions."""

import json
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from entity_matching.annotation.contracts import AnnotationContract, HumanJudgment, contract_sha256
from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank


class DecisionWorkReviewPacket(AnnotationContract):
    schema_version: Literal["candidate_review_packet.v5"] = "candidate_review_packet.v5"
    reviewer_id: Literal["reviewer-01", "reviewer-02"]
    created_at: AwareDatetime
    batch_sha256: Sha256
    guideline: str = Field(repr=False)
    items: tuple[PreparedWorkItem, ...] = Field(min_length=1, repr=False)
    results: tuple[SourceLabelingResult, ...] = Field(min_length=1, max_length=100, repr=False)
    exposure: Literal["machine_proposals_visible"] = "machine_proposals_visible"
    origin_sha256: Sha256
    execution_id: str = Field(min_length=3, max_length=100)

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


class WorkReviewSubmission(AnnotationContract):
    schema_version: Literal["candidate_review_submission.v1"]
    packet_sha256: Sha256
    reviewer_id: Nonblank
    submitted_at: AwareDatetime
    reviews: tuple[WorkHumanReview, ...] = Field(min_length=1)


def parse_work_review_packet(value):
    if json.loads(value).get("schema_version") != "candidate_review_packet.v5":
        raise ValueError("Only current V5 review packets are supported")
    return DecisionWorkReviewPacket.model_validate_json(value)


def render_work_review(packet):
    from entity_matching.annotation.labeling_decision_review import render_decision_review

    return render_decision_review(parse_work_review_packet(packet.model_dump_json()))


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
