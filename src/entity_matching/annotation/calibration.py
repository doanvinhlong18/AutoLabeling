"""Aggregate initial blind development judgments; corrections and missing stay distinct."""

from collections import Counter
from fractions import Fraction
from pathlib import Path

from entity_matching.annotation.review_store import read_initial_development_judgments

LABELS = ("match", "non_match", "unknown")


def calibration_report(directory: Path) -> dict:
    reviewers, tasks, initial = read_initial_development_judgments(directory)
    matrix = [[0 for _ in LABELS] for _ in LABELS]
    completed = [Counter(), Counter()]
    missing = {"both_missing": 0, "only_first_missing": 0, "only_second_missing": 0}
    for task in tasks:
        judgments = [initial.get((task, reviewer)) for reviewer in reviewers]
        for index, judgment in enumerate(judgments):
            if judgment is not None:
                completed[index][judgment.label] += 1
        if judgments[0] is None or judgments[1] is None:
            key = (
                "both_missing"
                if all(item is None for item in judgments)
                else "only_first_missing"
                if judgments[0] is None
                else "only_second_missing"
            )
            missing[key] += 1
            continue
        matrix[LABELS.index(judgments[0].label)][LABELS.index(judgments[1].label)] += 1
    paired = sum(sum(row) for row in matrix)
    agreements = sum(matrix[index][index] for index in range(3))
    raw = Fraction(agreements, paired) if paired else None
    row_totals = [sum(row) for row in matrix]
    column_totals = [sum(row[column] for row in matrix) for column in range(3)]
    chance = (
        Fraction(
            sum(left * right for left, right in zip(row_totals, column_totals, strict=True)),
            paired * paired,
        )
        if paired
        else None
    )
    kappa = (raw - chance) / (1 - chance) if paired and chance != 1 else None
    return {
        "schema_version": "annotation_calibration_report.v1",
        "status": "COMPUTED",
        "purpose": "development",
        "basis": "initial_judgments_only",
        "expected_tasks": len(tasks),
        "paired_tasks": paired,
        "agreements": agreements,
        "disagreements": paired - agreements,
        "missing": missing,
        "labels": list(LABELS),
        "confusion_matrix": matrix,
        "reviewer_counts": [{label: counts[label] for label in LABELS} for counts in completed],
        "raw_agreement": float(raw) if raw is not None else None,
        "expected_agreement": float(chance) if chance is not None else None,
        "cohen_kappa": float(kappa) if kappa is not None else None,
        "kappa_status": "ESTIMATED" if kappa is not None else "NOT_ESTIMABLE",
        "kappa_not_estimable_reason": None
        if kappa is not None
        else "no_paired_judgments"
        if not paired
        else "degenerate_marginals",
        "reviewer_timing": "NOT_RECORDED",
        "label_quality": "NOT_EVALUATED",
        "release_decision": "NOT_MADE",
    }
