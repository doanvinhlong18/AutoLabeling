"""Read-only, coordinator-operated timing joins; not reading proof or gold authority."""

import math
from pathlib import Path
from statistics import median

from entity_matching.annotation.calibration import calibration_report
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.review_session import ReviewTiming, validate_timing_binding
from entity_matching.annotation.review_store import (
    ReviewStoreError,
    read_development_timing_context,
)

MAX_TIMING_BYTES = 2 * 1024 * 1024


def load_timing_sidecars(paths):
    """Bounded file inputs, sanitized errors; never read a checkpoint containing drafts."""
    try:
        reports = []
        for path in paths:
            with Path(path).open("rb") as stream:
                data = stream.read(MAX_TIMING_BYTES + 1)
            if len(data) > MAX_TIMING_BYTES:
                raise ValueError
            reports.append(ReviewTiming.model_validate_json(data))
        return tuple(reports)
    except (OSError, ValueError, TypeError):
        raise ReviewStoreError("Timing sidecar loading failed") from None


def timed_calibration_report(directory, reports):
    """Join one explicitly selected cumulative snapshot per assigned blind packet.

    Missing task timing is missing, never zero. Corrections cannot change initial
    agreement; cumulative observation time cannot be isolated to initial judgment.
    No timing or machine agreement approves a release.
    """
    try:
        reviewers, packets, initial, head = read_development_timing_context(directory)
        packet_index = {contract_sha256(packet): packet for packet in packets}
        selected, observations = {}, {}
        for raw in reports:
            report = ReviewTiming.model_validate_json(raw.model_dump_json(warnings="error"))
            packet = packet_index[report.packet_sha256]
            if report.packet_sha256 in selected or report.captured_at < packet.created_at:
                raise ValueError
            report = validate_timing_binding(
                report,
                packet_sha256=contract_sha256(packet),
                reviewer_id=packet.reviewer_id,
                review_mode="blind_reference",
                task_ids=tuple(task.task_id for task in packet.tasks),
            )
            selected[report.packet_sha256] = report
            for task in report.tasks:
                key = (task.task_id, report.reviewer_id)
                if key in observations:
                    raise ValueError
                observations[key] = task

        summaries = []
        for index, reviewer in enumerate(reviewers, 1):
            assigned = {
                (task.task_id, reviewer)
                for packet in packets
                if packet.reviewer_id == reviewer
                for task in packet.tasks
            }
            rows = [observations[key] for key in assigned if key in observations]
            completed = [observations[key] for key in assigned & initial if key in observations]
            wall = math.fsum(row.wall_ms for row in rows)
            active = math.fsum(row.active_ms for row in rows)
            if not math.isfinite(wall) or not math.isfinite(active):
                raise ValueError
            summaries.append(
                {
                    "reviewer_index": index,
                    "assigned_tasks": len(assigned),
                    "initial_judgments": len(assigned & initial),
                    "observed_task_timings": len(rows),
                    "missing_task_timings": len(assigned) - len(rows),
                    "initial_judgments_with_timing": len(completed),
                    "initial_judgments_missing_timing": len(assigned & initial) - len(completed),
                    "observations_without_initial_judgment": len(rows) - len(completed),
                    "wall_ms": wall if rows else None,
                    "active_ms": active if rows else None,
                    "median_observed_active_ms": median(row.active_ms for row in rows)
                    if rows
                    else None,
                    "zero_active_observations": sum(row.active_ms == 0 for row in rows),
                }
            )

        agreement = calibration_report(directory)
        # Fail if labels changed between verified reads; never silently mix store revisions.
        current_reviewers, current_packets, current_initial, current_head = (
            read_development_timing_context(directory)
        )
        if (
            current_reviewers != reviewers
            or {contract_sha256(p) for p in current_packets} != set(packet_index)
            or current_initial != initial
            or current_head != head
        ):
            raise ValueError
        return {
            "schema_version": "annotation_timed_calibration_report.v1",
            "purpose": "development",
            "store_head_sha256": head,
            "agreement": agreement,
            "timing": {
                "status": "OBSERVED" if selected else "NOT_RECORDED",
                "basis": "cumulative_local_observations_not_authenticated",
                "initial_review_duration": "NOT_ISOLATED",
                "assigned_packets": len(packets),
                "selected_sidecars": len(selected),
                "missing_packet_sidecars": len(packets) - len(selected),
                "clock_anomalies": sum(r.clock_anomalies for r in selected.values()),
                "date_fallback_sidecars": sum(
                    r.clock_source == "date_fallback" for r in selected.values()
                ),
                "sidecar_sha256": sorted(contract_sha256(r) for r in selected.values()),
                "reviewers": summaries,
            },
            "label_quality": "NOT_EVALUATED",
            "release_decision": "NOT_MADE",
        }
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise ReviewStoreError("Timed development calibration report failed") from None
