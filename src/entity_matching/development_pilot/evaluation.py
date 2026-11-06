"""Bind blind reviews and report paired development metrics by sampling lane."""

import json
import random
from collections import Counter, defaultdict
from datetime import UTC, datetime

from entity_matching.annotation.contracts import (
    AnnotationContext,
    ReviewPacket,
    ReviewSubmission,
    contract_sha256,
    validate_submission,
)
from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.review_session import ReviewTiming, validate_timing_binding
from entity_matching.catalog.source import digest_file

from .setup import REVIEWERS, task_id, write_review

BINARY = {"match", "non_match"}
VARIANTS = ("baseline_1", "baseline_2", "rule_only", "rule_agent")


def _review(root, reviewer):
    packet = ReviewPacket.model_validate_json((root / reviewer / "packet.json").read_bytes())
    submission = ReviewSubmission.model_validate_json(
        (root / "submissions" / (reviewer + ".json")).read_bytes()
    )
    validate_submission(packet, submission)
    judgments = {row.task_id: row.label for row in submission.judgments}
    if judgments.keys() != {task.task_id for task in packet.tasks}:
        raise ValueError("A complete blind review is required")
    times = {}
    path = root / "submissions" / (reviewer + "-timing.json")
    if path.is_file():
        timing = validate_timing_binding(
            ReviewTiming.model_validate_json(path.read_bytes()),
            packet_sha256=contract_sha256(packet),
            reviewer_id=reviewer,
            review_mode="blind_reference",
            task_ids=judgments,
        )
        times = {task.task_id: task.active_ms for task in timing.tasks}
    return judgments, times


def _label(row, variant):
    proposal = row[variant]["proposal"]
    return proposal["label"] if proposal else None


def _cluster_interval(observations):
    """Descriptive component bootstrap; sparse or degenerate inputs remain inconclusive."""
    components = {}

    def find(key):
        components.setdefault(key, key)
        while components[key] != key:
            key = components[key]
        return key

    for groups, _ in observations:
        for group in groups[1:]:
            components[find(group)] = find(groups[0])
    bins = defaultdict(list)
    for groups, outcome in observations:
        bins[find(groups[0])].append(outcome)
    if len(bins) < 10 or len({outcome for _, outcome in observations}) < 2:
        return {"groups": len(bins), "interval_95": None, "status": "insufficient_or_degenerate"}
    summaries = [(sum(values), len(values)) for values in bins.values()]
    rng = random.Random(4054)
    ratios = []
    for _ in range(1000):
        draw = rng.choices(summaries, k=len(summaries))
        ratios.append(sum(n for n, _ in draw) / sum(d for _, d in draw))
    ratios.sort()
    return {"groups": len(bins), "interval_95": [ratios[24], ratios[974]], "status": "descriptive"}


def _metrics(rows, reference, selected):
    output = {"pairs": len(rows)}
    for variant in VARIANTS:
        counts = Counter()
        new_errors, decisions = [], []
        for row in rows:
            key = row["pair_id"]
            truth = reference[task_id(key)]
            before, after = (_label(row, name) for name in ("baseline_1", variant))
            counts["resolved"] += after in BINARY
            decisions.append((selected[key]["source_groups"], after in BINARY))
            counts["filtered_human_resolved"] += (
                row[variant]["status"] == "filtered" and truth in BINARY
            )
            counts["binary_when_human_unknown"] += after in BINARY and truth == "unknown"
            counts["match_tp"] += after == truth == "match"
            counts["match_fp"] += after == "match" and truth == "non_match"
            counts["match_fn"] += truth == "match" and after != "match"
            if truth not in BINARY:
                continue
            counts["correct"] += after == truth
            counts["wrong"] += after in BINARY and after != truth
            counts["correct_to_wrong"] += before == truth and after in BINARY and after != truth
            counts["correct_lost"] += before == truth and after != truth
            counts["correct_gained"] += before != truth and after == truth
            if before not in BINARY and after in BINARY:
                new_errors.append((selected[key]["source_groups"], after != truth))
        errors = sum(outcome for _, outcome in new_errors)
        judged = len(new_errors)
        net = counts["correct_gained"] - counts["correct_lost"]
        if variant not in {"rule_only", "rule_agent"}:
            decision = None
        elif net <= 0 or (judged >= 30 and errors / judged >= 0.10):
            decision = "stop_variant"
        elif judged >= 30 and errors / judged <= 0.05:
            decision = "eligible_for_independent_confirmation"
        else:
            decision = "revise_and_repeat_once"
        output[variant] = {
            **dict(counts),
            "coverage": counts["resolved"] / len(rows),
            "coverage_interval": _cluster_interval(decisions),
            "new_binary_judged": judged,
            "new_binary_errors": errors,
            "new_binary_error_rate": errors / judged if judged else None,
            "new_binary_error_interval": _cluster_interval(new_errors),
            "correct_net": net,
            "pilot_decision": decision,
        }
    comparable = [
        row
        for row in rows
        if _label(row, "baseline_1") is not None and _label(row, "baseline_2") is not None
    ]
    output["baseline_replicate"] = {
        "comparable": len(comparable),
        "label_flips": sum(
            _label(row, "baseline_1") != _label(row, "baseline_2") for row in comparable
        ),
    }
    agent_changes = Counter()
    for row in rows:
        truth = reference[task_id(row["pair_id"])]
        before, after = (_label(row, name) for name in ("rule_only", "rule_agent"))
        if truth in BINARY and before != after:
            agent_changes["correct_gained"] += after == truth
            agent_changes["correct_lost"] += before == truth
            if before not in BINARY and after in BINARY:
                agent_changes["new_binary_judged"] += 1
                agent_changes["new_binary_errors"] += after != truth
    output["agent_increment_over_rule"] = dict(agent_changes)
    return output


def evaluate(root, items, selection):
    first, time_1 = _review(root, REVIEWERS[0])
    second, time_2 = _review(root, REVIEWERS[1])
    by_task = {task_id(item.pair.pair_id): item for item in items}
    if first.keys() != second.keys() or first.keys() != by_task.keys():
        raise ValueError("Blind review tasks differ from pilot")
    disagreements = [key for key in by_task if first[key] != second[key]]
    reference = {key: first[key] for key in by_task if key not in disagreements}
    if disagreements:
        adjudication = root / "adjudication"
        if not adjudication.is_dir():
            context = AnnotationContext.model_validate_json((root / "context.json").read_bytes())
            write_review(
                adjudication,
                context,
                [by_task[key] for key in disagreements],
                "adjudication",
                datetime.now(UTC),
            )
        if not (root / "submissions/adjudication.json").is_file():
            return {
                "status": "adjudication_required",
                "pairs": len(by_task),
                "disagreements": len(disagreements),
            }
        decisions, _ = _review(root, "adjudication")
        if decisions.keys() != set(disagreements):
            raise ValueError("Adjudication does not match current disagreements")
        reference.update(decisions)
    channel_stats = defaultdict(Counter)
    labels_by_lane = defaultdict(Counter)
    for row in selection:
        key = task_id(row["pair_id"])
        label = reference[key]
        labels_by_lane[row["stratum"]][label] += 1
        for channel in row["channels"]:
            counts = channel_stats[channel]
            counts["reviewed_pairs"] += 1
            counts["confirmed_match"] += label == "match"
            counts["timed_reviewers"] += int(key in time_1) + int(key in time_2)
            counts["active_ms"] += time_1.get(key, 0) + time_2.get(key, 0)
    expected_agreement = sum(
        list(first.values()).count(label) * list(second.values()).count(label)
        for label in ("match", "non_match", "unknown")
    ) / (len(first) ** 2)
    observed_agreement = 1 - len(disagreements) / len(first)
    report = {
        "status": "development_reference_ready",
        "purpose": "development",
        "agreement": observed_agreement,
        "cohen_kappa": (observed_agreement - expected_agreement) / (1 - expected_agreement)
        if expected_agreement < 1
        else None,
        "disagreements": len(disagreements),
        "reference_labels": dict(Counter(reference.values())),
        "reference_by_stratum": labels_by_lane,
        "channels_in_reviewed_sample": {
            channel: {
                **counts,
                "confirmed_match_rate": counts["confirmed_match"] / counts["reviewed_pairs"],
            }
            for channel, counts in channel_stats.items()
        },
        "triggers": {
            "more_random_pairs_up_to_150": labels_by_lane["random"]["match"] < 20,
            "try_multilingual_retrieval_on_new_frame": labels_by_lane["hard_positive"]["match"]
            < 20,
        },
    }
    run_report = root / "run/report.json"
    predictions_path = root / "run/predictions.json"
    if run_report.is_file():
        machine = json.loads(run_report.read_bytes())
        if (
            machine["purpose"] != "development"
            or machine["manifest_sha256"] != digest_file(root / "manifest.json")["sha256"]
            or machine["predictions"] != digest_file(predictions_path)
        ):
            raise ValueError("Predictions do not match pilot manifest")
        predictions = json.loads(predictions_path.read_bytes())
        if [row["pair_id"] for row in predictions] != [row["pair_id"] for row in selection]:
            raise ValueError("Predictions do not cover the selected pairs")
        selected = {row["pair_id"]: row for row in selection}
        lanes = defaultdict(list)
        for row in predictions:
            lanes[selected[row["pair_id"]]["stratum"]].append(row)
        report["metrics_by_stratum"] = {
            key: _metrics(rows, reference, selected) for key, rows in lanes.items()
        }
        report["triggers"]["audit_filtered_pairs_up_to_100"] = (
            sum(row["rule_only"]["status"] == "filtered" for row in lanes["random"]) < 30
        )
        report["usage"] = machine["usage"]
    atomic_json(root / "development-reference.json", reference)
    atomic_json(root / "evaluation.json", report)
    return report
