"""Fabricated coordinator registrations, reviewers and judgments only."""

import json
from datetime import datetime

from annotation_fixtures import context_payload, judgment_payload, task_payload

from entity_matching.annotation.contracts import (
    AnnotationContext,
    ReviewPacket,
    ReviewSubmission,
    contract_sha256,
)
from entity_matching.annotation.review_store import (
    create_review_store,
    import_review_submission,
    register_review_packet,
    reviewer_checkpoint,
)

RECORDED = datetime.fromisoformat("2026-10-26T10:00:00+07:00")
REVIEWERS = ("fabricated-reviewer-one", "fabricated-reviewer-two")


def make_store(root, purpose="development", count=2):
    context = AnnotationContext.model_validate_json(
        json.dumps(context_payload() | {"purpose": purpose})
    )
    create_review_store(root, context, REVIEWERS)
    packets = []
    for index, reviewer in enumerate(REVIEWERS):
        packet = ReviewPacket.model_validate_json(
            json.dumps(
                {
                    "schema_version": "annotation_packet.v1",
                    "packet_id": f"fabricated-packet-{index}",
                    "context": context.model_dump(mode="json"),
                    "review_mode": "blind_reference",
                    "reviewer_id": reviewer,
                    "created_at": "2026-10-26T09:00:00+07:00",
                    "tasks": [
                        task_payload(f"fabricated-task-{task}", f"fabricated-record-b{task}")
                        for task in range(count)
                    ],
                }
            )
        )
        register_review_packet(
            root,
            packet,
            assigned_reviewer_id=reviewer,
            expected_packet_sha256=contract_sha256(packet),
        )
        packets.append(packet)
    return tuple(packets)


def submission(packet, labels, *, minute=10):
    return ReviewSubmission.model_validate_json(
        json.dumps(
            {
                "schema_version": "annotation_submission.v1",
                "packet_id": packet.packet_id,
                "packet_sha256": contract_sha256(packet),
                "reviewer_id": packet.reviewer_id,
                "submitted_at": f"2026-10-26T09:{minute:02d}:00+07:00",
                "judgments": [
                    judgment_payload(label, task.task_id)
                    for task, label in zip(packet.tasks, labels, strict=False)
                ],
            }
        )
    )


def load(root, packet, labels, *, minute=10):
    payload = submission(packet, labels, minute=minute)
    checkpoint = reviewer_checkpoint(
        root,
        assigned_reviewer_id=packet.reviewer_id,
        expected_packet_sha256=contract_sha256(packet),
    )
    previous = {judgment.task_id: checkpoint[judgment.task_id] for judgment in payload.judgments}
    return import_review_submission(
        root,
        payload,
        assigned_reviewer_id=packet.reviewer_id,
        expected_previous=previous,
        recorded_at=RECORDED,
    )
