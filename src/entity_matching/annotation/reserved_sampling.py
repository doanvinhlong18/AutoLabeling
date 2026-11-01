"""Planning-only sampler with explicit development reservations; sealed v1 is unchanged."""

import random
from collections import Counter, defaultdict
from typing import Literal

from pydantic import Field

from entity_matching.annotation.contracts import (
    AnnotationContract,
    Purpose,
    VersionedReference,
    contract_sha256,
)
from entity_matching.annotation.sampling import (
    PURPOSES,
    FramePair,
    GroupingLink,
    SamplingConfig,
    SamplingError,
    _groups,
    _hash,
    _purpose,
    _quotas,
)
from entity_matching.lexical.contracts import ScopedRecordReference, Sha256
from entity_matching.schemas import Nonblank


class ReservedFrame(AnnotationContract):
    schema_version: Literal["reserved_annotation_frame.v1"] = "reserved_annotation_frame.v1"
    candidate_snapshot_id: Nonblank
    retrieval_policy_version: Nonblank
    population: Literal["candidate_pool"] = "candidate_pool"
    pairs: tuple[FramePair, ...] = Field(min_length=1, repr=False)
    development_reservations: tuple[ScopedRecordReference, ...] = Field(repr=False)
    reservation_source: VersionedReference


class ReservedAssignment(AnnotationContract):
    pair: FramePair = Field(repr=False)
    group_sha256: Sha256
    purpose: Purpose
    selected: bool
    stratum_population: int = Field(ge=1)
    stratum_sample_size: int = Field(ge=0)
    development_reserved: bool


class ReservedPlan(AnnotationContract):
    schema_version: Literal["reserved_sample_plan.v1"] = "reserved_sample_plan.v1"
    status: Literal["planning_only_not_release_approval"] = "planning_only_not_release_approval"
    frame_sha256: Sha256
    config_sha256: Sha256
    grouping_links_sha256: Sha256
    assignments: tuple[ReservedAssignment, ...] = Field(repr=False)
    sampling_method: Literal["stratified_srs_without_replacement.v1"] = (
        "stratified_srs_without_replacement.v1"
    )
    probability_scope: Literal["conditional_on_frozen_candidate_frame_purpose_and_stratum"] = (
        "conditional_on_frozen_candidate_frame_purpose_and_stratum"
    )
    identity_disjointness: Literal["not_established_by_record_grouping"] = (
        "not_established_by_record_grouping"
    )


def plan_reserved_frame(frame: ReservedFrame, config: SamplingConfig, *, grouping_links=()):
    """No reroll, no quota shrink, no labels. Every reserved component stays development."""
    try:
        frame = ReservedFrame.model_validate_json(frame.model_dump_json())
        config = SamplingConfig.model_validate_json(config.model_dump_json())
        links = tuple(
            GroupingLink.model_validate_json(link.model_dump_json()) for link in grouping_links
        )
        items = tuple(sorted(frame.pairs, key=lambda x: x.pair.pair_id))
        records, pair_ids, identities = {}, set(), set()
        for item in items:
            pair = item.pair
            identity = pair.left.entity_id, pair.right.entity_id
            if (
                pair.pair_id in pair_ids
                or identity in identities
                or (
                    pair.candidate_snapshot_id != frame.candidate_snapshot_id
                    or pair.retrieval_policy_version != frame.retrieval_policy_version
                )
            ):
                raise ValueError("Frame pair identity or lineage mismatch")
            pair_ids.add(pair.pair_id)
            identities.add(identity)
            for ref in (pair.left, pair.right):
                if records.setdefault(ref.entity_id, ref) != ref:
                    raise ValueError("Record binding changed")
        groups = _groups(items, records, links)
        reserved = set()
        for ref in frame.development_reservations:
            if records.get(ref.entity_id) != ref or ref.entity_id in reserved:
                raise ValueError("Reservation does not match this frame")
            reserved.add(ref.entity_id)
        reserved_groups = {groups[node] for node in reserved}
        purposes = {
            group: "development" if group in reserved_groups else _purpose(group, config)
            for group in set(groups.values())
        }
        partitions = defaultdict(list)
        for item in items:
            partitions[purposes[groups[item.pair.left.entity_id]], item.stratum].append(item)
        chosen, quotas = set(), {}
        for purpose in PURPOSES:
            populations = {
                stratum: len(values) for (p, stratum), values in partitions.items() if p == purpose
            }
            allocation = _quotas(populations, getattr(config, purpose + "_pairs"))
            for stratum, count in allocation.items():
                key = purpose, stratum
                quotas[key] = count
                rng = random.Random(
                    int(_hash(["reserved-srs.v1", config.seed, purpose, stratum]), 16)
                )
                chosen.update(item.pair.pair_id for item in rng.sample(partitions[key], count))
        assignments = []
        for item in items:
            group = groups[item.pair.left.entity_id]
            purpose = purposes[group]
            key = purpose, item.stratum
            assignments.append(
                ReservedAssignment(
                    pair=item,
                    group_sha256=group,
                    purpose=purpose,
                    selected=item.pair.pair_id in chosen,
                    stratum_population=len(partitions[key]),
                    stratum_sample_size=quotas[key],
                    development_reserved=group in reserved_groups,
                )
            )
        # Canonicalize caller ordering so replay is stable under equivalent inputs.
        frame_digest = contract_sha256(
            frame.model_copy(
                update={
                    "pairs": items,
                    "development_reservations": tuple(
                        sorted(frame.development_reservations, key=lambda r: r.entity_id)
                    ),
                }
            )
        )
        return ReservedPlan(
            frame_sha256=frame_digest,
            config_sha256=contract_sha256(config),
            grouping_links_sha256=_hash(sorted(contract_sha256(link) for link in links)),
            assignments=tuple(assignments),
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        raise SamplingError("Reserved sampling validation or planning failed") from None


def inspect_reserved_plan(plan, frame, config, *, grouping_links=()):
    expected = plan_reserved_frame(frame, config, grouping_links=grouping_links)
    try:
        plan = ReservedPlan.model_validate_json(plan.model_dump_json())
        if plan != expected:
            raise ValueError("Replay mismatch")
        return {
            "status": "PASS_PLANNING_ONLY",
            "population_pairs": len(plan.assignments),
            "selected_by_purpose": dict(Counter(a.purpose for a in plan.assignments if a.selected)),
            "reserved_development_groups": len(
                {a.group_sha256 for a in plan.assignments if a.development_reserved}
            ),
            "groups": len({a.group_sha256 for a in plan.assignments}),
            "probability_scope": plan.probability_scope,
            "identity_disjointness": plan.identity_disjointness,
        }
    except (ValueError, TypeError, AttributeError):
        raise SamplingError("Reserved sample plan failed replay verification") from None
