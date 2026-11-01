"""Compare two explicit assisted submissions. Agreement is not gold acceptance."""

from collections import Counter

from entity_matching.annotation.assisted_contracts import (
    AssistedError,
    checked,
    validate_assisted_submission,
)
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.legacy.assisted_evaluation import (
    AssistedReference,
    ReferenceJudgment,
    evaluate_assisted,
)


def compare_assisted_reviews(packets, submissions):
    try:
        packets, submissions = (
            tuple(checked(p) for p in packets),
            tuple(checked(s) for s in submissions),
        )
        if (
            len(packets) != 2
            or len(submissions) != 2
            or packets[0].reviewer_id == packets[1].reviewer_id
        ):
            raise ValueError("Exactly two separate reviewers are required")
        if packets[0].inputs != packets[1].inputs or packets[0].results != packets[1].results:
            raise ValueError("Reviewers were not shown the same machine run")
        by_reviewer = {s.reviewer_id: s for s in submissions}
        if len(by_reviewer) != 2:
            raise ValueError("Duplicate reviewer submission")
        reviews = []
        for packet in packets:
            submission = by_reviewer[packet.reviewer_id]
            validate_assisted_submission(packet, submission)
            reviews.append({r.judgment.task_id: r.judgment for r in submission.reviews})
        matrix = [[0] * 3 for _ in range(3)]
        labels = ("match", "non_match", "unknown")
        missing = paired = agreements = 0
        aligned = []
        counts = [Counter(), Counter()]
        for item in packets[0].inputs:
            decisions = [review.get(item.task.task_id) for review in reviews]
            for i, judgment in enumerate(decisions):
                if judgment is not None:
                    counts[i][judgment.label] += 1
            if any(j is None for j in decisions):
                missing += 1
                continue
            paired += 1
            matrix[labels.index(decisions[0].label)][labels.index(decisions[1].label)] += 1
            if decisions[0].label == decisions[1].label:
                agreements += 1
                aligned.append(
                    ReferenceJudgment(input_sha256=contract_sha256(item), label=decisions[0].label)
                )
        report = {
            "schema_version": "assisted_human_comparison.v1",
            "purpose": "development",
            "basis": "two_assisted_submissions_not_blind_reference",
            "expected_tasks": len(packets[0].inputs),
            "paired_tasks": paired,
            "missing_tasks": missing,
            "agreements": agreements,
            "disagreements": paired - agreements,
            "agreement_rate": agreements / paired if paired else None,
            "labels": list(labels),
            "confusion_matrix": matrix,
            "reviewer_counts": [dict(c) for c in counts],
            "adjudication_required": paired - agreements,
            "quality": "NOT_INDEPENDENTLY_AUDITED",
            "gold_release": "NOT_APPROVED",
        }
        if aligned:
            report["consensus_alignment"] = evaluate_assisted(
                packets[0].inputs,
                packets[0].results,
                reference=AssistedReference(
                    purpose="development",
                    origin="assisted_human_review",
                    context_sha256=contract_sha256(packets[0].inputs[0].context),
                    provenance_reference="validated-assisted-consensus-not-independent-truth",
                    judgments=tuple(aligned),
                ),
            )
        return report
    except (ValueError, TypeError, AttributeError, KeyError):
        raise AssistedError("Assisted human review comparison failed") from None
