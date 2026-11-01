"""Deterministic evidence gates, bounded patching and pre-Agent shadow routing."""

import json
import re
import unicodedata
from pathlib import Path

from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_profiles import (
    assess_profile,
    canonical_claim_value,
    profile_keys,
    requirements_for_item,
)
from entity_matching.annotation.legacy.labeling_minimal_contracts import (
    DecisionGate,
    PatchAudit,
    RoleProof,
    ScopeAssessment,
    ShadowRoute,
)

MINIMAL_POLICY_PIN = "0c0e6b3617896589243baf9acca11927bf56e52532bd5c0be34b4b5bd31e3c31"
POLICY_PATH = Path("configs/annotation/legacy/minimal_review_policy.v1.json")
ANCHORS = {
    "brand": r"(?:hãng|brand|thương hiệu)",
    "manufacturer_model": r"(?:model|mã model)",
    "product_type": r"(?:loại hàng|product type)",
    "mass": r"(?:khối lượng|trọng lượng|mass)",
    "volume": r"(?:dung tích|volume)",
    "length": r"(?:dài|length)",
    "cut_length": r"(?:dài cắt|cut length)",
    "width": r"(?:rộng|width)",
    "thickness": r"(?:dày|thickness)",
    "inner_diameter": r"(?:đường kính trong|inner diameter)",
    "outer_diameter": r"(?:đường kính ngoài|outer diameter)",
    "nominal_diameter": r"(?:đường kính danh nghĩa|nominal diameter)",
    "ink_color": r"(?:màu mực|ink color)",
    "tip_size": r"(?:ngòi|tip size)",
    "writing_medium": r"(?:công nghệ viết|writing medium)",
    "product_line": r"(?:dòng sản phẩm|product line)",
    "formulation_variant": r"(?:biến thể|variant)",
    "net_content_per_base_item": r"(?:khối lượng tịnh mỗi|dung tích mỗi|net content per item)",
    "container_type": r"(?:bao bì|container)",
    "sellable_unit": r"(?:đơn vị bán|sellable unit)",
    "pack_structure": r"(?:quy cách bán|pack)",
    "standard_identity": r"(?:tiêu chuẩn|standard)",
    "material": r"(?:vật liệu|material)",
    "material_grade": r"(?:mác|grade)",
}
NUMERIC_ROLES = {
    "mass",
    "volume",
    "length",
    "cut_length",
    "width",
    "thickness",
    "inner_diameter",
    "outer_diameter",
    "tip_size",
}
EXPECTED_DIMENSIONS = {
    "mass": "mass",
    "volume": "volume",
    "length": "length",
    "cut_length": "length",
    "width": "length",
    "thickness": "length",
    "inner_diameter": "length",
    "outer_diameter": "length",
    "tip_size": "length",
}


def norm(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value).strip().casefold())


def load_minimal_policy(pin=MINIMAL_POLICY_PIN, path=POLICY_PATH):
    raw = path.read_bytes().decode("utf-8")
    if pin != MINIMAL_POLICY_PIN or text_sha256(raw) != pin:
        raise ValueError("Minimal policy binding drift")
    data = json.loads(raw)
    if (
        data["schema_version"] != "minimal_review_policy.v1"
        or data["selective_agent_enabled"]
        or data["gold_auto_approval"]
    ):
        raise ValueError("Unsupported minimal policy")
    return data


def assess_scope(item, policy, pin):
    states = {}
    ids = []
    for side in ("left", "right"):
        name = norm(
            next(
                e.text
                for e in item.evidence
                if e.record == getattr(item.pair, side) and e.field == "raw.name"
            )
        )
        goods = any(re.search(p, name) for p in policy["goods_context_patterns"])
        if name in policy["scope_exact_services"] and not goods:
            state = "out_of_scope"
            rule = "scope_exact_service.v1"
        elif any(re.search(p, name) for p in policy["scope_review_patterns"]):
            state = "scope_review"
            rule = "scope_ambiguous_context.v1"
        elif goods:
            state = "in_scope"
            rule = "scope_goods_context.v1"
        else:
            state = "scope_review"
            rule = "scope_not_established.v1"
        states[side] = state
        ids.append(rule)
    eligibility = (
        "out_of_scope"
        if "out_of_scope" in states.values()
        else "scope_review"
        if "scope_review" in states.values()
        else "in_scope"
    )
    return ScopeAssessment(
        eligibility=eligibility, side_states=states, rule_ids=tuple(ids), policy_sha256=pin
    )


def role_value(fact, item, policy):
    source = next(e for e in item.evidence if e.evidence_id == fact.span.evidence_id)
    prefix = norm(source.text[max(0, fact.span.start - 50) : fact.span.start])
    key = fact.key
    value = norm(fact.value)
    anchor = ANCHORS.get(key)
    if anchor is None or not re.search(anchor + r"\s*[:=]?\s*$", prefix):
        return False, None, "semantic_role_unverified"
    if key in NUMERIC_ROLES or key == "net_content_per_base_item":
        canonical = canonical_claim_value(
            "mass" if key == "net_content_per_base_item" else key, value
        )
        if (
            canonical[0] == "literal"
            or key in EXPECTED_DIMENSIONS
            and canonical[0] != EXPECTED_DIMENSIONS[key]
        ):
            return False, None, "measurement_dimension_unverified"
        return True, canonical, "explicit_measurement_role"
    if key == "brand" and (
        re.fullmatch(r"[\d.,]+\s*(?:kg|g|ml|l|mm|cm|m)", value)
        or not any(c.isalpha() for c in value)
    ):
        return False, None, "brand_role_invalid"
    if key == "ink_color":
        return (
            (True, ("ink_color", policy["colors"][value]), "explicit_ink_color")
            if value in policy["colors"]
            else (False, None, "color_value_ambiguous")
        )
    if key == "product_type":
        return (
            (True, ("product_type", policy["product_types"][value]), "closed_product_type")
            if value in policy["product_types"]
            else (False, None, "product_type_unverified")
        )
    if key == "pack_structure":
        from entity_matching.annotation.labeling_profiles import verified_pack_quote

        if not verified_pack_quote(value):
            return False, None, "pack_structure_unverified"
    return True, (key, value), "explicit_role_anchor"


def fact_pool(proposal, claims, registry):
    pool = dict(registry)
    original = {ref: f.key for ref, f in registry.items()}
    for n, (claim, fact) in enumerate(zip(proposal.attributes, claims, strict=True)):
        ref = "C" + str(n)
        pool[ref] = fact
        original[ref] = registry[claim.fact_id].key if claim.fact_id else "untyped_source_quote"
    return pool, original


def decision_gate(proposal, claims, registry, item, profiles, profile_pin, policy):
    pool, original = fact_pool(proposal, claims, registry)
    proofs = []
    verified = {}
    canonical = {}
    for ref, fact in pool.items():
        ok, value, reason = role_value(fact, item, policy)
        proofs.append(
            RoleProof(
                ref=ref,
                side=fact.side,
                original_key=original[ref],
                claimed_key=fact.key,
                role_verified=ok,
                reason_code=reason,
            )
        )
        if ok:
            verified[ref] = fact
            canonical[ref] = value
    # Deduplicate same source claims without silently choosing conflicting values for a key.
    unique = {
        (f.side, f.key, f.span.evidence_id, f.span.start, f.span.end): f for f in verified.values()
    }
    facts = tuple(unique.values())
    coverage = assess_profile(item, facts, profiles, profile_pin, fallback_common=True)
    required, applicability = requirements_for_item(item, facts, profiles, fallback_common=True)
    snapshot = {
        "required": {s: sorted(v) for s, v in required.items()},
        "applicability": sorted(applicability),
        "sources": [e.text_sha256 for e in item.evidence],
        "facts": [(f.side, f.key, f.span.text_sha256, f.span.start, f.span.end) for f in facts],
    }
    issues = set()
    discriminator_ok = False
    if proposal.label in {"match", "non_match"}:
        from entity_matching.annotation.legacy.labeling_compact_runtime import source_quantity_flags

        if source_quantity_flags(item):
            issues.add("internal_quantity_role_unverified")
    if proposal.label == "non_match":
        refs = proposal.discriminator
        if refs is None:
            issues.add("discriminator_missing")
        elif any(ref not in verified for ref in refs):
            issues.add("discriminator_role_unverified")
        else:
            left, right = (verified[r] for r in refs)
            a, b = (canonical[r] for r in refs)
            if left.side == right.side or left.key != right.key or a[0] != b[0]:
                issues.add("discriminator_not_comparable")
            elif left.key not in NUMERIC_ROLES | {
                "manufacturer_model",
                "ink_color",
                "product_type",
            }:
                issues.add("discriminator_comparator_unverified")
            elif left.key == "manufacturer_model" and not any(
                x.side == "left"
                and x.key == "brand"
                and any(
                    y.side == "right" and y.key == "brand" and canonical[yr] == canonical[xr]
                    for yr, y in verified.items()
                )
                for xr, x in verified.items()
            ):
                issues.add("model_namespace_unverified")
            elif a == b:
                issues.add("discriminator_not_different")
            else:
                discriminator_ok = True
    elif proposal.label == "match":
        if not coverage.identity_coverage_complete:
            issues.add("match_coverage_incomplete")
        if any(not p.role_verified for p in proofs if p.ref.startswith("C")):
            issues.add("match_role_unverified")
    elif proposal.unknown_cause is None:
        issues.add("unknown_cause_missing")
    repeated = {}
    for ref, f in verified.items():
        repeated.setdefault((f.side, f.key), set()).add(canonical[ref])
    if any(len(values) > 1 for values in repeated.values()):
        issues.add("multiple_values_same_role")
    return DecisionGate(
        accepted=not issues,
        issue_codes=tuple(sorted(issues)),
        role_proofs=tuple(proofs),
        requirements={s: tuple(sorted(v)) for s, v in required.items()},
        requirements_sha256=text_sha256(json.dumps(snapshot, sort_keys=True)),
        coverage=coverage,
        discriminator_verified=discriminator_ok,
    )


def shadow_route(proposal, gate, scope):
    signals = set(gate.issue_codes)
    if proposal.label == "match":
        signals.add("proposed_match")
    if proposal.unknown_cause in {
        "ambiguous_role",
        "internal_conflict",
        "policy_unclear",
        "extractor_gap",
    }:
        signals.add("uncertainty_can_be_reviewed")
    if any(not p.role_verified for p in gate.role_proofs if p.ref.startswith("C")):
        signals.add("claim_role_unverified")
    if scope.eligibility != "in_scope":
        signals.add("scope_review")
    return ShadowRoute(would_route=bool(signals), signals=tuple(sorted(signals)))


def apply_patch(
    action, proposal, claims, registry, item, profiles, profile_pin, policy, initial_gate
):
    audit = {
        "action": action.action,
        "requested_label": action.label,
        "issue_code": action.issue_code,
        "refs": action.refs,
        "field": action.field,
    }
    if action.action == "keep":
        return proposal, initial_gate, PatchAudit(**audit, applied=True)
    pool, _ = fact_pool(proposal, claims, registry)
    block = set()
    if action.label == "match" and proposal.label != "match":
        block.add("match_upgrade_denied")
    if action.issue_code == "extractor_gap":
        if (
            action.field not in profile_keys(profiles)
            or not action.refs
            or any(r not in {"L0", "L1", "R0", "R1"} for r in action.refs)
        ):
            block.add("extractor_gap_reference_invalid")
    elif any(r not in pool for r in action.refs):
        block.add("patch_reference_invalid")
    if action.label == "non_match" and len(action.refs) != 2:
        block.add("patch_discriminator_required")
    cause = {
        "unsupported_discriminator": "ambiguous_role",
        "missing_identity": "missing_identity",
        "role_issue": "ambiguous_role",
        "extractor_gap": "extractor_gap",
        "policy_unclear": "policy_unclear",
        "internal_conflict": "internal_conflict",
        "scope_issue": "policy_unclear",
    }.get(action.issue_code)
    replacement = proposal.model_copy(
        update={
            "label": action.label,
            "reason_code": "identity_conflict"
            if action.label == "non_match"
            else "identity_supported"
            if action.label == "match"
            else "insufficient_evidence",
            "discriminator": tuple(action.refs)
            if action.label == "non_match" and len(action.refs) == 2
            else None,
            "unknown_cause": cause if action.label == "unknown" else None,
        }
    )
    gate = decision_gate(replacement, claims, registry, item, profiles, profile_pin, policy)
    if not gate.accepted:
        block.update(gate.issue_codes)
    if block:
        return (
            proposal,
            initial_gate,
            PatchAudit(**audit, applied=False, block_codes=tuple(sorted(block))),
        )
    return replacement, gate, PatchAudit(**audit, applied=True)


def shadow_reference_metrics(results, reference):
    """Reference must be independently supplied by the evaluation caller; never tunes rules."""
    rows = [
        r
        for r in results
        if r.initial is not None and r.shadow_route is not None and r.item_sha256 in reference
    ]
    if any(label not in {"match", "non_match", "unknown"} for label in reference.values()):
        raise ValueError("Invalid reference label")
    outside = [r for r in rows if not r.shadow_route.would_route]
    return {
        "reference_pairs": len(rows),
        "outside_router_reference_pairs": len(outside),
        "initial_errors_outside_router": sum(
            r.initial.decision.label != reference[r.item_sha256] for r in outside
        ),
        "reference_status": "EXTERNAL_REFERENCE_SUPPLIED"
        if rows
        else "NOT_EVALUATED_NO_HUMAN_REFERENCE",
        "not_a_gold_release": True,
    }


def validate_minimal_result(result, item, config, batch):
    """Recompute controller proofs and patch audit on resume; no trust in saved flags."""
    from entity_matching.annotation.labeling_profiles import load_profiles
    from entity_matching.annotation.legacy.labeling_compact_runtime import (
        bind_claims,
        bind_decision,
        context,
    )
    from entity_matching.annotation.legacy.labeling_minimal_contracts import MinimalAgentTurn

    if batch is None:
        raise ValueError("Minimal replay requires the bound batch")
    policy = load_minimal_policy(config.minimal_policy_sha256)
    scope = assess_scope(item, policy, config.minimal_policy_sha256)
    if result.scope is not None and result.scope != scope:
        raise ValueError("Scope proof drift")
    if result.status == "excluded":
        if config.scope_mode != "enforce" or result.scope != scope:
            raise ValueError("Unexpected scope exclusion")
        return
    if result.initial is None:
        return
    if result.initial_proposal is None or result.initial_gate is None:
        raise ValueError("Missing initial audit")
    profiles = load_profiles(config.profile_config_sha256)
    sources, records, registry, _, _ = context(item, batch, profiles, minimal=True)
    claims = bind_claims(result.initial_proposal, item, sources, registry, profiles)
    expected_initial, expected_profile, _ = bind_decision(
        result.initial_proposal,
        item,
        batch,
        records,
        sources,
        registry,
        profiles,
        config.profile_config_sha256,
    )
    if result.initial != expected_initial or result.initial_profile != expected_profile:
        raise ValueError("Initial analysis drift")
    if (
        claims != result.initial_profile.facts
        or result.initial.decision.label != result.initial_proposal.label
    ):
        raise ValueError("Initial fact drift")
    gate = decision_gate(
        result.initial_proposal,
        claims,
        registry,
        item,
        profiles,
        config.profile_config_sha256,
        policy,
    )
    if result.initial_gate != gate or result.shadow_route != shadow_route(
        result.initial_proposal, gate, scope
    ):
        raise ValueError("Initial controller audit drift")
    if result.status != "review_ready":
        return
    audit = result.patch_audit
    data = {"action": audit.action}
    if audit.action == "revise":
        data |= {
            "label": audit.requested_label,
            "issue_code": audit.issue_code,
            "refs": audit.refs,
            "field": audit.field,
        }
    action = MinimalAgentTurn.model_validate_json(json.dumps(data))
    proposal, final_gate, expected = apply_patch(
        action,
        result.initial_proposal,
        claims,
        registry,
        item,
        profiles,
        config.profile_config_sha256,
        policy,
        gate,
    )
    if (
        result.agent_proposal != proposal
        or result.agent_gate != final_gate
        or result.patch_audit != expected
    ):
        raise ValueError("Patch audit drift")
    expected_final, expected_final_profile, _ = bind_decision(
        proposal, item, batch, records, sources, registry, profiles, config.profile_config_sha256
    )
    if result.agent != expected_final or result.agent_profile != expected_final_profile:
        raise ValueError("Final analysis drift")
    if result.agent_profile.facts != claims or result.agent.decision.label != proposal.label:
        raise ValueError("Patch changed source claims")
    expected_routing = (
        "policy_review"
        if not final_gate.accepted or scope.eligibility != "in_scope" or not audit.applied
        else "human_review"
    )
    if result.routing != expected_routing:
        raise ValueError("Minimal routing drift")
