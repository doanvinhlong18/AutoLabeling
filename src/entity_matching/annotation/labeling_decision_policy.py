"""Decision-first policy and source checks. No model calls or label mutation."""

import json
import re
import unicodedata
from decimal import Decimal
from pathlib import Path

from entity_matching.annotation.attribute_tools import QUANTITY, load_attribute_rules
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import (
    EvidenceSpan,
    EvidenceValidationError,
    resolve_span,
    text_sha256,
)
from entity_matching.annotation.labeling_decision_contracts import (
    BoundDiscriminatorClaim,
    DecisionVerification,
    SourceDecision,
)
from entity_matching.annotation.workset import PreparedWorkItem

POLICY_PATH = Path("configs/annotation/decision_policy.v2.json")
DECISION_POLICY_PIN = "315560f01659f6f3f6cc4479f771fb166c2c4fb9e3d08a36ffc4182315c28548"


def load_decision_policy(expected_pin, path=POLICY_PATH):
    """Canonical JSON hash is portable across CRLF/LF; exact content is still pinned."""
    try:
        policy = json.loads(path.read_bytes())
        if (
            expected_pin != DECISION_POLICY_PIN
            or text_sha256(
                json.dumps(
                    policy,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                )
            )
            != expected_pin
            or policy["schema_version"] != "sku_decision_policy.v2"
            or policy["identity_level"] != "sellable_sku_variant_pack"
            or policy["evidence_fields"] != ["raw.name", "trusted_unit_name_when_observed"]
            or policy["machine_gold_approval"] is not False
            or not policy["general"]
        ):
            raise ValueError
        return policy
    except (ValueError, KeyError, TypeError, OSError):
        raise ValueError("Decision policy binding failed") from None


def decision_policy_prompt(policy, group=None):
    """Unknown category follows the same generic path, without a completeness gate."""
    return "\n".join(policy["general"] + policy["groups"].get(group, []))


def decision_batch(batch, config):
    """Explicit new batch/policy version; source items are never modified."""
    from entity_matching.annotation.contracts import VersionedReference
    from entity_matching.annotation.labeling_contracts import LabelingBatch

    policy = load_decision_policy(config.decision_policy_sha256)
    guideline = decision_policy_prompt(policy, config.policy_group)
    reference = VersionedReference(version=policy["version"], sha256=text_sha256(guideline))
    updated = batch.model_copy(
        update={
            "guideline": guideline,
            "policy": batch.policy.model_copy(update={"reference": reference}),
        }
    )
    return LabelingBatch.model_validate_json(updated.model_dump_json())


def validate_decision_batch(batch, config):
    if batch != decision_batch(batch, config):
        raise ValueError("Decision batch policy binding failed")


def decision_sources(item):
    try:
        item = PreparedWorkItem.model_validate_json(item.model_dump_json())
        return {
            side_prefix + str(index): next(
                e
                for e in item.evidence
                if e.record == getattr(item.pair, side) and e.field == field
            )
            for side_prefix, side in (("L", "left"), ("R", "right"))
            for index, field in enumerate(("raw.name", "trusted_unit_name"))
        }
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        raise EvidenceValidationError("Decision source verification failed") from None


def _normalized(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value).strip().casefold())


def _quantity(value):
    match = QUANTITY.fullmatch(value.strip())
    if match is None:
        return None
    dimension, factor, _ = load_attribute_rules().unit_factors[match.group("unit").casefold()]
    return dimension, Decimal(match.group("number").replace(",", ".")) * factor


def verify_source_decision(proposal, item, policy_pin, *, profile_supported=False):
    """Bind exact unique quotes; roles remain unverified without independent evidence.

    Arithmetic detects contradictions conditional on the claimed role, not label
    truth. In particular a number in a model is never parsed as a measurement.
    """
    try:
        load_decision_policy(policy_pin)
        proposal = SourceDecision.model_validate_json(proposal.model_dump_json())
        sources = decision_sources(item)
        for alias in proposal.evidence_ids:
            if sources[alias].status != "observed":
                raise EvidenceValidationError(
                    "Decision source verification failed",
                    diagnostic_code="source_status",
                    field_path=("evidence_ids",),
                )
        bound = []
        for index, claim in enumerate(proposal.discriminator or ()):
            source = sources[claim.source]
            text = source.text or ""
            start = text.find(claim.quote)
            if start < 0 or text.find(claim.quote, start + 1) >= 0:
                raise EvidenceValidationError(
                    "Decision source verification failed",
                    diagnostic_code="source_quote",
                    field_path=("discriminator", index, "quote"),
                )
            span = EvidenceSpan(
                evidence_id=source.evidence_id,
                text_sha256=source.text_sha256,
                start=start,
                end=start + len(claim.quote),
            )
            if resolve_span(span, {source.evidence_id: source}) != claim.quote:
                raise EvidenceValidationError("Decision source verification failed")
            bound.append(BoundDiscriminatorClaim(claim=claim, span=span))
        contradictions = []
        if proposal.discriminator:
            a, b = proposal.discriminator
            if _normalized(a.quote) == _normalized(b.quote):
                contradictions.append("equal_discriminator_values")
            # Manufacturer model, size shorthand, pack totals and bare numbers are
            # intentionally excluded: their dimensional/namespace meaning is unknown.
            if a.role in {"mass", "volume", "length", "width", "thickness", "diameter", "tip_size"}:
                qa, qb = _quantity(a.quote), _quantity(b.quote)
                if qa is not None and qb is not None:
                    expected = (
                        "mass" if a.role == "mass" else "volume" if a.role == "volume" else "length"
                    )
                    if qa[0] != expected or qb[0] != expected:
                        contradictions.append("incompatible_quantity_dimension")
                    elif qa == qb and "equal_discriminator_values" not in contradictions:
                        contradictions.append("equal_discriminator_values")
        flags = ["identity_semantics"]
        if bound:
            flags.append("discriminator_role")
        if not profile_supported:
            flags.append("profile_unsupported")
        warnings = ["scope_unverified"]
        if any(sources[a].status != "observed" for a in ("L1", "R1")):
            warnings.append("unit_unavailable")
        return DecisionVerification(
            proposal_sha256=contract_sha256(proposal),
            policy_sha256=policy_pin,
            abstention_cause_status=(
                "model_reported_unverified" if proposal.label == "unknown" else "not_applicable"
            ),
            discriminator_claims=tuple(bound),
            unverified=tuple(flags),
            warnings=tuple(warnings),
            semantic_contradictions=tuple(contradictions),
        )
    except EvidenceValidationError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError):
        raise EvidenceValidationError("Decision source verification failed") from None


def validate_decision_checkpoint(result, item, policy_pin, *, profile_supported=False):
    """Recompute source checks on resume; serialized flags are not self-authenticating."""
    from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult

    try:
        result = SourceLabelingResult.model_validate_json(result.model_dump_json())
        if result.item_sha256 != contract_sha256(item):
            raise ValueError
        if result.proposal is not None and result.verification != verify_source_decision(
            result.proposal, item, policy_pin, profile_supported=profile_supported
        ):
            raise ValueError
        if result.reviewer is not None:
            sources = decision_sources(item)
            if any(sources[alias].status != "observed" for alias in result.reviewer.refs):
                raise ValueError
        return result
    except (ValueError, TypeError, KeyError, AttributeError):
        raise EvidenceValidationError("Decision checkpoint verification failed") from None
