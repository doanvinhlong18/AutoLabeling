from collections import Counter
from fractions import Fraction

import pytest
import test_annotation_sampling as original

from entity_matching.annotation.contracts import VersionedReference
from entity_matching.annotation.reserved_sampling import (
    ReservedFrame,
    inspect_reserved_plan,
    plan_reserved_frame,
)
from entity_matching.annotation.sampling import GroupingLink, SamplingError

frame = original.frame
config = original.config


def locked(frame, reservations=None):
    return ReservedFrame(
        candidate_snapshot_id=frame[0].pair.candidate_snapshot_id,
        retrieval_policy_version=frame[0].pair.retrieval_policy_version,
        pairs=frame,
        development_reservations=reservations
        if reservations is not None
        else (frame[0].pair.left,),
        reservation_source=VersionedReference(version="fabricated-prior-dev.v1", sha256="d" * 64),
    )


def test_reserved_components_stay_development_and_conditional_probabilities_reconcile(
    frame, config
):
    source = locked(frame)
    link = GroupingLink(
        basis="parent_lineage",
        record_ids=(frame[0].pair.left.entity_id, frame[1].pair.right.entity_id),
        provenance_sha256="e" * 64,
    )
    plan = plan_reserved_frame(source, config, grouping_links=(link,))
    report = inspect_reserved_plan(plan, source, config, grouping_links=(link,))
    assert report["selected_by_purpose"] == {"train": 18, "development": 6, "held_out": 6}
    assignments = {a.pair.pair.pair_id: a for a in plan.assignments}
    assert assignments[frame[0].pair.pair_id].purpose == "development"
    assert assignments[frame[1].pair.pair_id].purpose == "development"
    purposes, populations, samples = {}, Counter(), Counter()
    for a in plan.assignments:
        key = a.purpose, a.pair.stratum
        populations[key] += 1
        samples[key] += a.selected
        for r in (a.pair.pair.left, a.pair.pair.right):
            assert purposes.setdefault(r.entity_id, a.purpose) == a.purpose
    for a in plan.assignments:
        key = a.purpose, a.pair.stratum
        assert a.stratum_population == populations[key]
        assert Fraction(a.stratum_sample_size, a.stratum_population) == Fraction(
            samples[key], populations[key]
        )


def test_replay_is_stable_under_input_order_and_detects_tamper(frame, config):
    source = locked(frame)
    plan = plan_reserved_frame(source, config)
    assert plan == plan_reserved_frame(
        source.model_copy(update={"pairs": tuple(reversed(frame))}), config
    )
    first = plan.assignments[0].model_copy(update={"selected": not plan.assignments[0].selected})
    changed = plan.model_copy(update={"assignments": (first, *plan.assignments[1:])})
    with pytest.raises(SamplingError):
        inspect_reserved_plan(changed, source, config)


def test_wrong_scope_hash_or_outside_reservation_rejected(frame, config):
    for change in (
        {"scope_id": "fabricated-other"},
        {"record_sha256": "e" * 64},
        {"entity_id": "fabricated-outside"},
    ):
        reservation = frame[0].pair.left.model_copy(update=change)
        with pytest.raises(SamplingError):
            plan_reserved_frame(locked(frame, (reservation,)), config)


def test_infeasible_reservations_fail_without_cutting_groups_or_reroll(frame, config):
    all_reserved = tuple(r for p in frame for r in (p.pair.left, p.pair.right))
    with pytest.raises(SamplingError):
        plan_reserved_frame(locked(frame, all_reserved), config)


def test_duplicate_or_mixed_frame_is_rejected(frame, config):
    for changed in (
        (frame[0], frame[0], *frame[1:]),
        (
            frame[0].model_copy(
                update={
                    "pair": frame[0].pair.model_copy(
                        update={"candidate_snapshot_id": "fabricated-other"}
                    )
                }
            ),
            *frame[1:],
        ),
    ):
        with pytest.raises(SamplingError):
            plan_reserved_frame(locked(tuple(changed)), config)
