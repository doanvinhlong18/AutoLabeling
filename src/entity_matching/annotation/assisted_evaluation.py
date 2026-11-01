"""Development metrics distinguish independent reference from assisted alignment."""

from collections import Counter
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.assisted_contracts import (
    AssistedError,
    checked,
    validate_decision,
)
from entity_matching.annotation.contracts import AnnotationContract, Label, contract_sha256
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank

LABELS = ("match", "non_match", "unknown")


class ReferenceJudgment(AnnotationContract):
    input_sha256: Sha256
    label: Label


class AssistedReference(AnnotationContract):
    schema_version: Literal["assisted_evaluation_reference.v1"] = "assisted_evaluation_reference.v1"
    purpose: Literal["development"]
    origin: Literal[
        "fabricated_expected", "independent_blind_adjudication", "assisted_human_review"
    ]
    context_sha256: Sha256
    provenance_reference: Nonblank = Field(repr=False)
    judgments: tuple[ReferenceJudgment, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique(self):
        if len({j.input_sha256 for j in self.judgments}) != len(self.judgments):
            raise ValueError("Reference repeats an input")
        return self


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _stage_metrics(predictions, truth):
    matrix = [[0] * 3 for _ in LABELS]
    missing = Counter()
    tp = fp = fn = correct = resolved = emitted = 0
    for key, label in truth.items():
        prediction = predictions.get(key)
        if prediction is None:
            missing["no_valid_decision"] += 1
        else:
            matrix[LABELS.index(label)][LABELS.index(prediction)] += 1
        if label == "unknown":
            continue
        resolved += 1
        emitted += prediction in {"match", "non_match"}
        correct += prediction == label
        tp += label == "match" and prediction == "match"
        fp += label == "non_match" and prediction == "match"
        fn += label == "match" and prediction != "match"
    return {
        "labels": list(LABELS),
        "matrix_rows_reference_columns_prediction": matrix,
        "reference_pairs": len(truth),
        "resolved_reference_pairs": resolved,
        "unknown_reference_pairs": len(truth) - resolved,
        "missing_predictions": missing["no_valid_decision"],
        "binary_predictions_on_resolved_reference": emitted,
        "coverage_on_resolved_reference": _ratio(emitted, resolved),
        "accuracy_on_all_resolved_reference": _ratio(correct, resolved),
        "precision_match": _ratio(tp, tp + fp),
        "recall_match": _ratio(tp, tp + fn),
        "f1_match": _ratio(2 * tp, 2 * tp + fp + fn),
        "true_positive": tp,
        "false_positive": fp,
        "false_negative_including_abstentions": fn,
    }


def evaluate_assisted(inputs, results, *, reference: AssistedReference | None = None):
    try:
        inputs = tuple(checked(item) for item in inputs)
        results = tuple(checked(item) for item in results)
        if not inputs or len(inputs) != len(results):
            raise ValueError("Inputs/results do not reconcile")
        context = inputs[0].context
        keys = set()
        initial, agent = {}, {}
        for item, result in zip(inputs, results, strict=True):
            key = contract_sha256(item)
            if context != item.context or key in keys or key != result.input_sha256:
                raise ValueError("Evaluation lineage mismatch")
            keys.add(key)
            for decision, destination in ((result.initial, initial), (result.agent, agent)):
                if decision is not None:
                    validate_decision(item, decision)
                    destination[key] = decision.label
        states = Counter(result.reason for result in results)
        calls = [call for result in results for call in result.calls]
        unknown_usage = sum(call.cost_usd is None for call in calls)
        report = {
            "schema_version": "assisted_evaluation_report.v1",
            "purpose": "development",
            "data_kind": "fabricated"
            if all(i.data_kind == "fabricated" for i in inputs)
            else "business",
            "input_pairs": len(inputs),
            "review_ready": states["complete"],
            "failed": len(results) - states["complete"],
            "reasons": dict(states),
            "initial_label_counts": dict(Counter(initial.values())),
            "agent_label_counts": dict(Counter(agent.values())),
            "agent_changed_labels": sum(initial[key] != label for key, label in agent.items()),
            "agent_unknown": sum(label == "unknown" for label in agent.values()),
            "model_calls": len(calls),
            "tool_calls": sum(len(r.tools) for r in results),
            "known_input_tokens": sum(call.input_tokens or 0 for call in calls),
            "known_output_tokens": sum(call.output_tokens or 0 for call in calls),
            "calls_with_unknown_usage_or_cost": unknown_usage,
            "estimated_cost_usd_at_configured_rates": None
            if unknown_usage
            else str(sum((call.cost_usd for call in calls), Decimal(0))),
            "accounted_cost_usd_including_reservations": None
            if calls and all(c.cost_usd is None and c.reserved_usd == 0 for c in calls)
            else str(sum((r.accounted_cost_usd for r in results), Decimal(0))),
            "pair_elapsed_seconds": sum(r.elapsed_seconds for r in results),
            "quality_status": "NOT_EVALUATED",
            "reference_origin": None,
            "metrics": None,
            "agent_correction_effect": None,
            "gold_release": "NOT_APPROVED",
            "metric_scope": "unweighted_selected_pairs_only",
            "population_retrieval_recall": "NOT_ESTIMATED",
            "confidence_intervals": "NOT_COMPUTED",
        }
        if reference is not None:
            reference = checked(reference)
            if reference.context_sha256 != contract_sha256(context):
                raise ValueError("Reference belongs to another context")
            truth = {j.input_sha256: j.label for j in reference.judgments}
            if not set(truth) <= keys:
                raise ValueError("Reference contains outside inputs")
            if reference.origin == "fabricated_expected" and report["data_kind"] != "fabricated":
                raise ValueError("Fabricated reference cannot evaluate business data")
            report["reference_origin"] = reference.origin
            report["reference_pairs"] = len(truth)
            report["unreferenced_input_pairs"] = len(keys) - len(truth)
            report["quality_status"] = {
                "fabricated_expected": "SOFTWARE_FIXTURE_ONLY",
                "independent_blind_adjudication": "COMPARED_TO_DECLARED_INDEPENDENT_REFERENCE",
                "assisted_human_review": "ASSISTED_ALIGNMENT_NOT_INDEPENDENT_ACCURACY",
            }[reference.origin]
            metrics = {
                "initial_llm": _stage_metrics(initial, truth),
                "after_agent": _stage_metrics(agent, truth),
            }
            if reference.origin == "assisted_human_review":
                report["assisted_alignment"] = metrics
            else:
                report["metrics"] = metrics
                compared = {
                    key
                    for key in truth
                    if key in initial and key in agent and truth[key] != "unknown"
                }
                report["agent_correction_effect"] = {
                    "comparable_resolved_reference_pairs": len(compared),
                    "wrong_to_correct": sum(
                        initial[k] != truth[k] and agent[k] == truth[k] for k in compared
                    ),
                    "correct_to_wrong": sum(
                        initial[k] == truth[k] and agent[k] != truth[k] for k in compared
                    ),
                    "wrong_to_wrong": sum(
                        initial[k] != truth[k] and agent[k] != truth[k] and initial[k] != agent[k]
                        for k in compared
                    ),
                }
        return report
    except (ValueError, TypeError, AttributeError, KeyError):
        raise AssistedError("Assisted evaluation lineage or reference validation failed") from None
