"""Deterministic grouped planning over an explicitly bounded, unlabeled frame."""

import hashlib
import json
from collections import Counter, defaultdict
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import (
    AnnotationContext,
    AnnotationContract,
    AnnotationContractError,
    PairReference,
    Purpose,
    contract_sha256,
)
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank

PURPOSES = ("train", "development", "held_out")


class SamplingStudy(AnnotationContract):
    contexts: tuple[AnnotationContext, ...] = Field(min_length=3, max_length=3, repr=False)

    @model_validator(mode="after")
    def check_contexts(self) -> "SamplingStudy":
        if {context.purpose for context in self.contexts} != set(PURPOSES):
            raise ValueError("Sampling needs one context for each purpose")
        payloads = [context.model_dump(exclude={"purpose"}) for context in self.contexts]
        if any(payload != payloads[0] for payload in payloads[1:]):
            raise ValueError("Purpose contexts must belong to the same approved study")
        return self


class FramePair(AnnotationContract):
    pair: PairReference = Field(repr=False)
    stratum: Nonblank


class GroupingLink(AnnotationContract):
    """Links come from trusted source metadata, never from match judgments."""

    basis: Literal["exact_lexical_key", "parent_lineage", "known_identity"]
    record_ids: tuple[Nonblank, ...] = Field(min_length=2, repr=False)
    provenance_sha256: Sha256

    @model_validator(mode="after")
    def unique_records(self) -> "GroupingLink":
        if len(set(self.record_ids)) != len(self.record_ids):
            raise ValueError("Grouping links cannot repeat records")
        return self


class SamplingConfig(AnnotationContract):
    schema_version: Literal["annotation_sampling.v1"] = "annotation_sampling.v1"
    version: Nonblank
    seed: int = Field(ge=0)
    train_pairs: int = Field(ge=1)
    development_pairs: int = Field(ge=1)
    held_out_pairs: int = Field(ge=1)
    train_weight: int = Field(ge=1)
    development_weight: int = Field(ge=1)
    held_out_weight: int = Field(ge=1)
    grouping: Literal["candidate_components_plus_source_links.v1"]
    allocation: Literal["proportional_strata_largest_remainder.v1"]


class PairAssignment(AnnotationContract):
    pair: PairReference = Field(repr=False)
    stratum: Nonblank
    group_sha256: Sha256
    purpose: Purpose
    context_sha256: Sha256
    selected: bool
    stratum_population: int = Field(ge=1)
    stratum_sample_size: int = Field(ge=0)

    @model_validator(mode="after")
    def probability_counts(self) -> "PairAssignment":
        if self.stratum_sample_size > self.stratum_population:
            raise ValueError("Sample size exceeds its stratum population")
        if self.selected and not self.stratum_sample_size:
            raise ValueError("Selected pairs need nonzero conditional inclusion probability")
        return self


class SamplePlan(AnnotationContract):
    schema_version: Literal["annotation_sample_plan.v1"] = "annotation_sample_plan.v1"
    study_sha256: Sha256
    config_sha256: Sha256
    frame_sha256: Sha256
    grouping_links_sha256: Sha256
    assignments: tuple[PairAssignment, ...] = Field(min_length=1, repr=False)
    probability_scope: Literal["conditional_on_frozen_purpose_and_stratum"]
    identity_disjointness: Literal["not_established_by_heuristic_grouping"]


class SamplingError(AnnotationContractError):
    """A planning failure cannot reveal source records or silently reduce quotas."""


def _hash(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _validated(model):
    # Nested legacy reference models are mutable; revalidate at every API boundary.
    return type(model).model_validate_json(model.model_dump_json())


def _validate_frame(frame, study):
    context = study.contexts[0]
    seen_ids, seen_pairs, records = set(), set(), {}
    for item in frame:
        pair = item.pair
        key = (pair.left.entity_id, pair.right.entity_id)
        if pair.pair_id in seen_ids or key in seen_pairs:
            raise SamplingError("Sampling frame contains duplicate pairs")
        seen_ids.add(pair.pair_id)
        seen_pairs.add(key)
        if (
            pair.candidate_snapshot_id != context.retrieval.candidate_snapshot_id
            or pair.retrieval_policy_version != context.retrieval.policy_version
        ):
            raise SamplingError("Sampling frame does not match its study lineage")
        for record in (pair.left, pair.right):
            if records.setdefault(record.entity_id, record) != record:
                raise SamplingError("Sampling frame has inconsistent record references")
    return records


def _groups(frame, records, links):
    parent = {entity: entity for entity in records}

    def find(entity):
        while parent[entity] != entity:
            parent[entity] = parent[parent[entity]]
            entity = parent[entity]
        return entity

    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parent[max(left, right)] = min(left, right)

    for item in frame:
        union(item.pair.left.entity_id, item.pair.right.entity_id)
    record_ids = set(records)
    for link in links:
        if not set(link.record_ids) <= record_ids:
            raise SamplingError("Grouping link references records outside the frame")
        for entity in link.record_ids[1:]:
            union(link.record_ids[0], entity)
    members = defaultdict(list)
    for entity in sorted(records):
        members[find(entity)].append(records[entity].model_dump(mode="json"))
    group_hashes = {root: _hash(values) for root, values in members.items()}
    return {entity: group_hashes[find(entity)] for entity in records}


def _purpose(group, config):
    weights = (config.train_weight, config.development_weight, config.held_out_weight)
    bucket = int(_hash(["purpose.v1", config.seed, group]), 16) % sum(weights)
    for purpose, weight in zip(PURPOSES, weights, strict=True):
        if bucket < weight:
            return purpose
        bucket -= weight
    raise SamplingError("Purpose allocation failed")


def _quotas(populations, target):
    total = sum(populations.values())
    if total < target:
        raise SamplingError("Frozen purpose population cannot satisfy the requested sample size")
    quotas = {key: size * target // total for key, size in populations.items()}
    remainder = target - sum(quotas.values())
    order = sorted(populations, key=lambda key: (-(populations[key] * target % total), key))
    for key in order[:remainder]:
        quotas[key] += 1
    return quotas


def plan_sample(
    study: SamplingStudy,
    frame: tuple[FramePair, ...],
    config: SamplingConfig,
    *,
    grouping_links: tuple[GroupingLink, ...],
) -> SamplePlan:
    """Plan only: no disk writes, label access, reroll, group cuts or gold approval."""
    try:
        study, config = _validated(study), _validated(config)
        frame = tuple(
            sorted((_validated(item) for item in frame), key=lambda item: item.pair.pair_id)
        )
        links = tuple(
            sorted(
                (
                    GroupingLink(
                        basis=item.basis,
                        record_ids=tuple(sorted(item.record_ids)),
                        provenance_sha256=item.provenance_sha256,
                    )
                    for item in (_validated(link) for link in grouping_links)
                ),
                key=contract_sha256,
            )
        )
        if not frame:
            raise SamplingError("Sampling requires an explicit nonempty frame")
        records = _validate_frame(frame, study)
        groups = _groups(frame, records, links)
        partitions = defaultdict(list)
        for item in frame:
            purpose = _purpose(groups[item.pair.left.entity_id], config)
            partitions[(purpose, item.stratum)].append(item)
        chosen, quotas, populations = set(), {}, {}
        for purpose in PURPOSES:
            sizes = {
                stratum: len(items)
                for (split, stratum), items in partitions.items()
                if split == purpose
            }
            allocated = _quotas(sizes, getattr(config, purpose + "_pairs"))
            for stratum, size in sizes.items():
                key = (purpose, stratum)
                quotas[key], populations[key] = allocated[stratum], size
                ordered = sorted(
                    partitions[key],
                    key=lambda item: (
                        _hash(
                            ["sample.v1", config.seed, purpose, item.pair.model_dump(mode="json")]
                        ),
                        item.pair.pair_id,
                    ),
                )
                chosen.update(item.pair.pair_id for item in ordered[: allocated[stratum]])
        context_hashes = {context.purpose: contract_sha256(context) for context in study.contexts}
        assignments = []
        for item in frame:
            group = groups[item.pair.left.entity_id]
            purpose = _purpose(group, config)
            key = purpose, item.stratum
            assignments.append(
                PairAssignment(
                    pair=item.pair,
                    stratum=item.stratum,
                    group_sha256=group,
                    purpose=purpose,
                    context_sha256=context_hashes[purpose],
                    selected=item.pair.pair_id in chosen,
                    stratum_population=populations[key],
                    stratum_sample_size=quotas[key],
                )
            )
        return SamplePlan(
            study_sha256=_hash(sorted(contract_sha256(context) for context in study.contexts)),
            config_sha256=contract_sha256(config),
            frame_sha256=_hash([item.model_dump(mode="json") for item in frame]),
            grouping_links_sha256=_hash([item.model_dump(mode="json") for item in links]),
            assignments=tuple(assignments),
            probability_scope="conditional_on_frozen_purpose_and_stratum",
            identity_disjointness="not_established_by_heuristic_grouping",
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        raise SamplingError("Grouped sampling validation or planning failed") from None


def inspect_plan(
    plan: SamplePlan,
    study: SamplingStudy,
    frame: tuple[FramePair, ...],
    config: SamplingConfig,
    *,
    grouping_links: tuple[GroupingLink, ...],
) -> dict:
    """Replay deterministic planning before consuming an untrusted serialized plan."""
    expected = plan_sample(study, frame, config, grouping_links=grouping_links)
    try:
        supplied = _validated(plan)
        if supplied != expected:
            raise SamplingError("Sample plan does not reproduce from its pinned inputs")
        counts = Counter(item.purpose for item in supplied.assignments if item.selected)
        return {
            "status": "PASS",
            "population_pairs": len(supplied.assignments),
            "selected_pairs": sum(counts.values()),
            "selected_by_purpose": dict(sorted(counts.items())),
            "groups": len({item.group_sha256 for item in supplied.assignments}),
            "identity_disjointness": supplied.identity_disjointness,
        }
    except (ValueError, TypeError, AttributeError):
        raise SamplingError("Sample plan verification failed") from None
