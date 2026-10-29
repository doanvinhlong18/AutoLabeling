"""Draft-only reference sampling from a replayed development partition; no labels/API."""

import random
from collections import Counter, defaultdict
from typing import Literal

from pydantic import Field

from entity_matching.annotation.contracts import (
    AnnotationContract,
    VersionedReference,
    contract_sha256,
)
from entity_matching.annotation.reserved_sampling import (
    ReservedFrame,
    ReservedPlan,
    inspect_reserved_plan,
)
from entity_matching.annotation.sampling import (
    FramePair,
    SamplingConfig,
    SamplingError,
    _hash,
    _quotas,
)
from entity_matching.lexical.contracts import ScopedRecordReference, Sha256
from entity_matching.schemas import Nonblank


class ReferencePlanningConfig(AnnotationContract):
    schema_version: Literal["blind_reference_planning.v1"] = "blind_reference_planning.v1"
    version: Nonblank
    sample_pairs: int = Field(ge=300, le=500)
    seed: int = Field(ge=0)


class AdditionalExposureExclusions(AnnotationContract):
    schema_version: Literal["reference_exposure_exclusions.v1"] = "reference_exposure_exclusions.v1"
    source: VersionedReference
    records: tuple[ScopedRecordReference, ...] = Field(repr=False)


class ReferenceSelection(AnnotationContract):
    pair: FramePair = Field(repr=False)
    group_sha256: Sha256
    stratum_population: int = Field(ge=1)
    stratum_sample_size: int = Field(ge=1)


class ReferenceStratum(AnnotationContract):
    stratum: Nonblank = Field(repr=False)
    population: int = Field(ge=1)
    sample_size: int = Field(ge=0)


class ReferenceDraft(AnnotationContract):
    schema_version: Literal["blind_reference_draft.v1"] = "blind_reference_draft.v1"
    status: Literal["planning_only_pending_reference_protocol"] = (
        "planning_only_pending_reference_protocol"
    )
    purpose: Literal["development"] = "development"
    frame_sha256: Sha256
    reserved_plan_sha256: Sha256
    config_sha256: Sha256
    prior_reservation_source: VersionedReference
    additional_exclusions_sha256: Sha256 | None
    development_pairs_before_exclusion: int = Field(ge=0)
    excluded_development_pairs: int = Field(ge=0)
    excluded_groups: int = Field(ge=0)
    eligible_pairs: int = Field(ge=1)
    strata: tuple[ReferenceStratum, ...] = Field(repr=False)
    selected: tuple[ReferenceSelection, ...] = Field(min_length=300, max_length=500, repr=False)
    sampling_method: Literal["stratified_srs_without_replacement.v1"] = (
        "stratified_srs_without_replacement.v1"
    )
    probability_scope: Literal["conditional_on_replayed_development_and_exclusion_frame"] = (
        "conditional_on_replayed_development_and_exclusion_frame"
    )
    blindness_claim: Literal["excludes_registered_groups_unrecorded_exposure_not_verified"] = (
        "excludes_registered_groups_unrecorded_exposure_not_verified"
    )


def plan_blind_reference(
    frame, reserved_plan, sampling_config, config, *, grouping_links=(), additional_exclusions=None
):
    """Preserve purposes/groups; exclude entire prior-reserved or exposed groups.

    This drafts a NEW reference sample from all eligible development assignments,
    not only the earlier plan's selected flag. No source split is rerolled and no
    deficit is filled from train/held-out. Missing quota fails rather than shrinks.
    """
    try:
        frame = ReservedFrame.model_validate_json(frame.model_dump_json(warnings="error"))
        reserved_plan = ReservedPlan.model_validate_json(
            reserved_plan.model_dump_json(warnings="error")
        )
        sampling_config = SamplingConfig.model_validate_json(sampling_config.model_dump_json())
        config = ReferencePlanningConfig.model_validate_json(config.model_dump_json())
        inspect_reserved_plan(reserved_plan, frame, sampling_config, grouping_links=grouping_links)
        records = {
            record.entity_id: record
            for item in frame.pairs
            for record in (item.pair.left, item.pair.right)
        }
        excluded = {record.entity_id for record in frame.development_reservations}
        exclusion_hash = None
        if additional_exclusions is not None:
            exposure = AdditionalExposureExclusions.model_validate_json(
                additional_exclusions.model_dump_json(warnings="error")
            )
            seen = set()
            for record in exposure.records:
                if records.get(record.entity_id) != record or record.entity_id in seen:
                    raise ValueError
                seen.add(record.entity_id)
            excluded.update(seen)
            exclusion_hash = contract_sha256(
                exposure.model_copy(
                    update={"records": tuple(sorted(exposure.records, key=lambda r: r.entity_id))}
                )
            )
        excluded_groups = {
            assignment.group_sha256
            for assignment in reserved_plan.assignments
            if {assignment.pair.pair.left.entity_id, assignment.pair.pair.right.entity_id}
            & excluded
        }
        development = [a for a in reserved_plan.assignments if a.purpose == "development"]
        eligible = [a for a in development if a.group_sha256 not in excluded_groups]
        buckets = defaultdict(list)
        for assignment in eligible:
            buckets[assignment.pair.stratum].append(assignment)
        quotas = _quotas({key: len(values) for key, values in buckets.items()}, config.sample_pairs)
        selected, strata = [], []
        for key in sorted(buckets):
            values = sorted(buckets[key], key=lambda a: a.pair.pair.pair_id)
            count = quotas[key]
            rng = random.Random(int(_hash(["blind-reference-srs.v1", config.seed, key]), 16))
            chosen = rng.sample(values, count)
            strata.append(ReferenceStratum(stratum=key, population=len(values), sample_size=count))
            selected.extend(
                ReferenceSelection(
                    pair=a.pair,
                    group_sha256=a.group_sha256,
                    stratum_population=len(values),
                    stratum_sample_size=count,
                )
                for a in chosen
            )
        return ReferenceDraft(
            frame_sha256=reserved_plan.frame_sha256,
            reserved_plan_sha256=contract_sha256(reserved_plan),
            config_sha256=contract_sha256(config),
            prior_reservation_source=frame.reservation_source,
            additional_exclusions_sha256=exclusion_hash,
            development_pairs_before_exclusion=len(development),
            excluded_development_pairs=len(development) - len(eligible),
            excluded_groups=len(excluded_groups),
            eligible_pairs=len(eligible),
            strata=tuple(strata),
            selected=tuple(sorted(selected, key=lambda s: s.pair.pair.pair_id)),
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        raise SamplingError(
            "Blind reference planning failed validation or capacity checks"
        ) from None


def inspect_reference_draft(draft, frame, reserved_plan, sampling_config, config, **kwargs):
    """Full deterministic replay, not just a digest or shape check; safe summary only."""
    expected = plan_blind_reference(frame, reserved_plan, sampling_config, config, **kwargs)
    try:
        draft = ReferenceDraft.model_validate_json(draft.model_dump_json(warnings="error"))
        if draft != expected:
            raise ValueError
        counts = Counter(item.group_sha256 for item in draft.selected)
        return {
            "status": "PASS_PLANNING_ONLY",
            "draft_sha256": contract_sha256(draft),
            "development_pairs_before_exclusion": draft.development_pairs_before_exclusion,
            "excluded_development_pairs": draft.excluded_development_pairs,
            "eligible_pairs": draft.eligible_pairs,
            "selected_pairs": len(draft.selected),
            "selected_groups": len(counts),
            "largest_selected_group_pairs": max(counts.values()),
            "strata": len(draft.strata),
            "zero_probability_strata": sum(s.sample_size == 0 for s in draft.strata),
            "probability_scope": draft.probability_scope,
            "blindness_claim": draft.blindness_claim,
            "positive_yield": "NOT_ESTIMATED",
            "gold_pairs": 0,
        }
    except (ValueError, TypeError, AttributeError):
        raise SamplingError("Blind reference draft failed replay verification") from None
