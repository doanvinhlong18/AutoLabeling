"""Fabricated frame tests: grouping leakage, exact sampling design and replay."""

import json
from collections import Counter
from copy import deepcopy
from hashlib import sha256

import pytest
from annotation_fixtures import context_payload
from pydantic import ValidationError

from entity_matching.annotation.contracts import AnnotationContext, PairReference
from entity_matching.annotation.sampling import (
    FramePair,
    GroupingLink,
    SamplePlan,
    SamplingConfig,
    SamplingError,
    SamplingStudy,
    inspect_plan,
    plan_sample,
)


@pytest.fixture
def study():
    return SamplingStudy(
        contexts=tuple(
            AnnotationContext.model_validate_json(
                json.dumps(context_payload() | {"purpose": purpose})
            )
            for purpose in ("train", "development", "held_out")
        )
    )


@pytest.fixture
def config():
    return SamplingConfig(
        version="fabricated-sampling.v1",
        seed=42,
        train_pairs=18,
        development_pairs=6,
        held_out_pairs=6,
        train_weight=4,
        development_weight=1,
        held_out_weight=1,
        grouping="candidate_components_plus_source_links.v1",
        allocation="proportional_strata_largest_remainder.v1",
    )


@pytest.fixture
def frame():
    values = []
    for index in range(90):

        def record(side, index=index):
            entity_id = f"fabricated-{index:03d}-{side}"
            return {
                "entity_id": entity_id,
                "scope_id": "fabricated-scope-" + side,
                "record_sha256": sha256(entity_id.encode()).hexdigest(),
            }

        values.append(
            FramePair(
                pair=PairReference(
                    pair_id=f"fabricated-pair-{index:03d}",
                    candidate_snapshot_id="fabricated-candidate-snapshot",
                    retrieval_policy_version="fabricated-retrieval-policy.v1",
                    left=record("a"),
                    right=record("b"),
                ),
                stratum=("fabricated-clear", "fabricated-missing", "fabricated-conflict")[
                    index % 3
                ],
            )
        )
    return tuple(values)


def make(study, frame, config, links=()):
    return plan_sample(study, frame, config, grouping_links=links)


def test_exact_counts_disjoint_both_sides_and_conditional_probabilities(study, frame, config):
    plan = make(study, frame, config)
    report = inspect_plan(plan, study, frame, config, grouping_links=())
    assert report["status"] == "PASS"
    assert report["selected_pairs"] == 30
    assert report["selected_by_purpose"] == {"train": 18, "development": 6, "held_out": 6}
    refs, populations, samples = {}, Counter(), Counter()
    for assignment in plan.assignments:
        key = assignment.purpose, assignment.stratum
        populations[key] += 1
        samples[key] += assignment.selected
        for record in (assignment.pair.left, assignment.pair.right):
            assert refs.setdefault(record.entity_id, assignment.purpose) == assignment.purpose
    for assignment in plan.assignments:
        key = assignment.purpose, assignment.stratum
        assert assignment.stratum_population == populations[key]
        assert assignment.stratum_sample_size == samples[key]
    assert len(plan.assignments) == len(frame)
    assert plan.identity_disjointness == "not_established_by_heuristic_grouping"
    assert plan.probability_scope == "conditional_on_frozen_purpose_and_stratum"
    assert SamplePlan.model_validate_json(plan.model_dump_json()) == plan


def test_permutation_does_not_change_content_or_selection(study, frame, config):
    links = (
        GroupingLink(
            basis="parent_lineage",
            record_ids=(frame[0].pair.left.entity_id, frame[1].pair.left.entity_id),
            provenance_sha256="a" * 64,
        ),
        GroupingLink(
            basis="exact_lexical_key",
            record_ids=(frame[2].pair.right.entity_id, frame[3].pair.right.entity_id),
            provenance_sha256="b" * 64,
        ),
    )
    reversed_links = tuple(
        GroupingLink(
            basis=link.basis,
            record_ids=tuple(reversed(link.record_ids)),
            provenance_sha256=link.provenance_sha256,
        )
        for link in reversed(links)
    )
    assert make(study, frame, config, links) == make(
        SamplingStudy(contexts=tuple(reversed(study.contexts))),
        tuple(reversed(frame)),
        config,
        reversed_links,
    )


def test_shared_record_across_left_and_right_stays_in_one_group(study, frame, config):
    bridge = FramePair(
        pair=PairReference(
            pair_id="fabricated-bridge",
            candidate_snapshot_id=frame[0].pair.candidate_snapshot_id,
            retrieval_policy_version=frame[0].pair.retrieval_policy_version,
            left=frame[0].pair.right,
            right=frame[1].pair.left,
        ),
        stratum="fabricated-clear",
    )
    plan = make(study, (*frame, bridge), config)
    related = [
        item
        for item in plan.assignments
        if item.pair.pair_id in {bridge.pair.pair_id, frame[0].pair.pair_id, frame[1].pair.pair_id}
    ]
    assert len({item.group_sha256 for item in related}) == 1
    assert len({item.purpose for item in related}) == 1


@pytest.mark.parametrize("basis", ["exact_lexical_key", "parent_lineage", "known_identity"])
def test_explicit_source_links_are_never_cut_to_meet_quota(study, frame, config, basis):
    link = GroupingLink(
        basis=basis,
        record_ids=(frame[0].pair.left.entity_id, frame[1].pair.right.entity_id),
        provenance_sha256="a" * 64,
    )
    plan = make(study, frame, config, (link,))
    related = [
        item
        for item in plan.assignments
        if item.pair.pair_id in {frame[0].pair.pair_id, frame[1].pair.pair_id}
    ]
    assert len({item.group_sha256 for item in related}) == 1
    assert len({item.purpose for item in related}) == 1


def test_giant_component_fails_instead_of_cutting_or_rerolling(study, frame, config):
    link = GroupingLink(
        basis="parent_lineage",
        record_ids=tuple(item.pair.left.entity_id for item in frame),
        provenance_sha256="a" * 64,
    )
    with pytest.raises(SamplingError, match="Grouped sampling validation"):
        make(study, frame, config, (link,))


@pytest.mark.parametrize("purpose", ["train", "development", "held_out"])
def test_insufficient_population_never_silently_reduces_target(study, frame, config, purpose):
    payload = config.model_dump() | {purpose + "_pairs": 999}
    with pytest.raises(SamplingError):
        make(study, frame, SamplingConfig(**payload))


@pytest.mark.parametrize(
    "kind", ["pair_id", "unordered_pair", "scope_drift", "hash_drift", "snapshot", "policy"]
)
def test_frame_identity_and_lineage_drift_is_rejected(study, frame, config, kind):
    altered = deepcopy(frame[0].model_dump())
    if kind == "pair_id":
        altered["pair"]["pair_id"] = frame[1].pair.pair_id
    elif kind == "unordered_pair":
        altered["pair"]["pair_id"] = "fabricated-new-pair"
    elif kind in {"scope_drift", "hash_drift"}:
        altered["pair"]["pair_id"] = "fabricated-new-pair"
        altered["pair"]["right"] = frame[1].pair.right.model_dump()
        altered["pair"]["left"]["scope_id" if kind == "scope_drift" else "record_sha256"] = (
            "PRIVATE_SCOPE" if kind == "scope_drift" else "f" * 64
        )
    else:
        altered["pair"][
            "candidate_snapshot_id" if kind == "snapshot" else "retrieval_policy_version"
        ] = "PRIVATE_LINEAGE"
    candidate = FramePair(**altered)
    values = (
        (*frame, candidate)
        if kind in {"unordered_pair", "scope_drift", "hash_drift"}
        else (candidate, *frame[1:])
    )
    with pytest.raises(SamplingError) as error:
        make(study, values, config)
    assert "PRIVATE" not in str(error.value)
    assert error.value.__suppress_context__


def test_orphan_grouping_link_is_rejected_without_echo(study, frame, config):
    link = GroupingLink(
        basis="parent_lineage",
        record_ids=(frame[0].pair.left.entity_id, "PRIVATE_ORPHAN"),
        provenance_sha256="a" * 64,
    )
    with pytest.raises(SamplingError) as error:
        make(study, frame, config, (link,))
    assert "PRIVATE" not in str(error.value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("purpose", "held_out"),
        ("context_sha256", "0" * 64),
        ("group_sha256", "0" * 64),
        ("selected", False),
        ("stratum_population", 999),
    ],
)
def test_serialized_assignment_tampering_fails_replay(study, frame, config, field, value):
    plan = make(study, frame, config)
    payload = plan.model_dump()
    index = next(
        index
        for index, item in enumerate(plan.assignments)
        if item.selected and item.purpose == "train"
    )
    assert payload["assignments"][index][field] != value
    payload["assignments"][index][field] = value
    altered = SamplePlan(**payload)
    with pytest.raises(SamplingError, match="verification failed"):
        inspect_plan(altered, study, frame, config, grouping_links=())


def test_missing_assignment_or_changed_frame_rejected(study, frame, config):
    plan = make(study, frame, config)
    altered = SamplePlan(**(plan.model_dump() | {"assignments": plan.assignments[1:]}))
    with pytest.raises(SamplingError):
        inspect_plan(altered, study, frame, config, grouping_links=())


def test_nested_mutation_is_revalidated(study, frame, config):
    frame[0].pair.left.record_sha256 = "PRIVATE_INVALID_HASH"
    with pytest.raises(SamplingError) as error:
        make(study, frame, config)
    assert "PRIVATE" not in str(error.value)


@pytest.mark.parametrize("kind", ["missing", "duplicate", "source_drift", "purpose_drift"])
def test_study_purposes_and_shared_source_must_be_consistent(study, kind):
    payload = study.model_dump()
    if kind == "missing":
        payload["contexts"] = payload["contexts"][:-1]
    elif kind == "duplicate":
        payload["contexts"][0]["purpose"] = "development"
    elif kind == "source_drift":
        payload["contexts"][0]["source_id"] = "fabricated-other-source"
    else:
        payload["contexts"][0]["purpose"] = "training"
    with pytest.raises(ValidationError):
        SamplingStudy(**payload)


def test_frame_cannot_accept_labels(study, frame, config):
    with pytest.raises(ValidationError):
        FramePair(**(frame[0].model_dump() | {"label": "match"}))


def test_seed_changes_plan_but_quotas_do_not_change_group_purposes(study, frame, config):
    first = make(study, frame, config)
    assert first != make(study, frame, SamplingConfig(**(config.model_dump() | {"seed": 43})))
    larger = make(study, frame, SamplingConfig(**(config.model_dump() | {"train_pairs": 19})))
    assert [(item.pair.pair_id, item.purpose, item.group_sha256) for item in first.assignments] == [
        (item.pair.pair_id, item.purpose, item.group_sha256) for item in larger.assignments
    ]
