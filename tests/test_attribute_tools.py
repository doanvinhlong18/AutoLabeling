import json
from pathlib import Path

import pytest

from entity_matching.annotation.attribute_tools import (
    ConsistencyPolicy,
    ExtractionCache,
    compare_quantity_unit,
    extract_attributes,
    extractor_reference,
    get_evidence,
    load_attribute_rules,
    validate_consistency,
)
from entity_matching.annotation.contracts import VersionedReference
from entity_matching.annotation.evidence_contracts import (
    AttributeComparison,
    EvidenceAnalysis,
    EvidenceDecision,
    EvidenceText,
    EvidenceValidationError,
    text_sha256,
)
from entity_matching.lexical.contracts import ScopedRecordReference

CASES = json.loads(Path("tests/fixtures/evidence_annotation_cases.v1.json").read_bytes())["cases"]


def sources(case):
    evidence = []
    for side in ("left", "right"):
        data = case[side]
        record = ScopedRecordReference(
            entity_id="fabricated-" + side,
            scope_id="fabricated-scope-" + side,
            record_sha256=text_sha256(json.dumps(data, ensure_ascii=False, sort_keys=True)),
        )
        for field, value, status in (
            ("raw.name", data["name"], "observed"),
            ("trusted_unit_name", data["trusted_unit_name"], data["unit_status"]),
        ):
            evidence.append(
                EvidenceText(
                    evidence_id=side + ":" + field,
                    record=record,
                    field=field,
                    status=status,
                    text=value if status == "observed" else None,
                    text_sha256=text_sha256(value) if status == "observed" else None,
                )
            )
    return tuple(evidence)


def facts(record):
    return {f.name: f for f in record.facts}


@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_fabricated_attribute_expectations_without_inheriting_pair_labels(case):
    evidence = sources(case)
    rules = load_attribute_rules()
    left = extract_attributes(evidence[0], evidence[1], rules)
    right = extract_attributes(evidence[2], evidence[3], rules)
    key = case["expected"]["comparison_attribute"]
    a, b = facts(left)[key], facts(right)[key]
    if key == "manufacturer_model":
        assert a.status == b.status == "observed"
        assert a.value == b.value
        assert facts(left)["mass"].status == "missing"
        assert facts(left)["pack_count"].status == "missing"
    else:
        result = compare_quantity_unit(a, b, evidence, rules)
        assert result.relation == case["expected"]["comparison_relation"]
    assert not hasattr(left, "label")  # Tools must never inherit fixture expected labels.


def test_pack_total_mass_does_not_replace_count_or_per_unit_quantity():
    evidence = sources(CASES[6])
    rules = load_attribute_rules()
    a = facts(extract_attributes(evidence[0], evidence[1], rules))
    b = facts(extract_attributes(evidence[2], evidence[3], rules))
    assert (
        compare_quantity_unit(a["pack_count"], b["pack_count"], evidence, rules).relation
        == "different"
    )
    assert (
        compare_quantity_unit(
            a["per_unit_quantity"], b["per_unit_quantity"], evidence, rules
        ).relation
        == "different"
    )
    assert a["mass"].value == "500 g"  # Per-unit source quantity, not fabricated total 1kg.


def test_mixed_or_conflicting_dimensions_are_not_guessed():
    case = {
        "left": {
            "name": "FBR-A dài 20 mm đường kính 5 mm",
            "trusted_unit_name": "cây",
            "unit_status": "observed",
        },
        "right": {
            "name": "FBR-A dài 20 mm đường kính 7 mm",
            "trusted_unit_name": "cây",
            "unit_status": "observed",
        },
    }
    evidence = sources(case)
    rules = load_attribute_rules()
    a, b = (facts(extract_attributes(evidence[i], evidence[i + 1], rules)) for i in (0, 2))
    assert compare_quantity_unit(a["length"], b["length"], evidence, rules).relation == "equal"
    assert (
        compare_quantity_unit(a["diameter"], b["diameter"], evidence, rules).relation == "different"
    )
    assert (
        compare_quantity_unit(a["length"], b["diameter"], evidence, rules).relation
        == "not_comparable"
    )


def test_multiple_quantities_in_one_role_remain_ambiguous():
    case = {
        side: {
            "name": "FBR-A 500 g hoặc 700 g",
            "trusted_unit_name": None,
            "unit_status": "missing",
        }
        for side in ("left", "right")
    }
    evidence = sources(case)
    result = facts(extract_attributes(evidence[0], evidence[1], load_attribute_rules()))
    assert result["mass"].status == "ambiguous" and result["mass"].value is None
    assert len(result["mass"].spans) == 2


def test_model_number_and_unqualified_pack_token_do_not_become_physical_facts():
    case = {
        side: {"name": "FBR-A M500 X12", "trusted_unit_name": None, "unit_status": "missing"}
        for side in ("left", "right")
    }
    evidence = sources(case)
    result = facts(extract_attributes(evidence[0], evidence[1], load_attribute_rules()))
    assert result["manufacturer_model"].status == "ambiguous"
    assert result["mass"].status == result["pack_count"].status == "missing"


def test_untrusted_units_do_not_use_hidden_values_or_default_pack():
    evidence = sources(CASES[8])
    result = facts(extract_attributes(evidence[0], evidence[1], load_attribute_rules()))
    assert result["unit"].status == "missing" and result["pack_count"].value is None


def test_cache_preserves_record_scope_and_evidence_identity(monkeypatch):
    evidence = sources(CASES[0])
    cache = ExtractionCache()
    rules = load_attribute_rules()
    policy = VersionedReference(version="fabricated-policy.v0", sha256="d" * 64)
    first = cache.extract(evidence[0], evidence[1], rules, policy)
    monkeypatch.setattr(
        "entity_matching.annotation.attribute_tools.extract_attributes",
        lambda *args: pytest.fail("Same validated record should use cached extraction"),
    )
    assert cache.extract(evidence[0], evidence[1], rules, policy) == first
    assert cache.extract(evidence[0], evidence[1], rules, policy) is not first
    # Even a cache hit must revalidate source bytes/hash, not trust model_copy.
    with pytest.raises(EvidenceValidationError):
        cache.extract(
            evidence[0].model_copy(update={"text": "fabricated-tamper"}), evidence[1], rules, policy
        )


def test_cache_invalidates_on_policy_and_does_not_return_old_aliases():
    evidence = sources(CASES[0])
    cache, rules = ExtractionCache(), load_attribute_rules()
    policy = VersionedReference(version="fabricated-policy.v0", sha256="d" * 64)
    first = cache.extract(evidence[0], evidence[1], rules, policy)
    new_name = evidence[0].model_copy(update={"evidence_id": "fabricated-new-alias"})
    other = cache.extract(new_name, evidence[1], rules, policy)
    assert facts(first)["mass"].spans[0].evidence_id != facts(other)["mass"].spans[0].evidence_id
    cache.extract(evidence[0], evidence[1], rules, policy.model_copy(update={"sha256": "e" * 64}))
    assert len(cache._entries) == 3


def test_scoped_get_evidence_cannot_read_another_record():
    evidence = sources(CASES[0])
    assert get_evidence(evidence, evidence[0].evidence_id) == evidence[0]
    with pytest.raises(EvidenceValidationError):
        get_evidence(evidence, "fabricated-outside-pair")


def case_analysis(case, label="match", comparison=None):
    evidence = sources(case)
    rules = load_attribute_rules()
    policy = VersionedReference(version="fabricated-policy.v0", sha256="d" * 64)
    attribute = case["expected"]["comparison_attribute"]
    result = EvidenceAnalysis(
        purpose="development",
        policy=policy,
        extractor=extractor_reference(),
        left=extract_attributes(evidence[0], evidence[1], rules),
        right=extract_attributes(evidence[2], evidence[3], rules),
        comparisons=(
            AttributeComparison(
                attribute=attribute, relation=comparison or case["expected"]["comparison_relation"]
            ),
        ),
        decision=EvidenceDecision(
            label=label,
            reason_codes=("identity_supported" if label == "match" else "insufficient_evidence",),
            evidence_ids=(evidence[0].evidence_id, evidence[2].evidence_id),
            explanation="Fabricated candidate decision for validator tests.",
        ),
    )
    return result, evidence, rules, policy


def test_three_validator_levels_and_no_automatic_label_approval():
    result, evidence, rules, ref = case_analysis(CASES[1])
    policy = ConsistencyPolicy(
        reference=ref,
        discriminators=("diameter",),
        required_for_match=("diameter",),
        approval_reference="fabricated-approved-rule",
    )
    blocked = validate_consistency(result, evidence, rules, policy)
    assert blocked.level == "policy_block" and blocked.label_truth_verified is False
    unapproved = policy.model_copy(update={"approval_reference": None})
    assert validate_consistency(result, evidence, rules, unapproved).level == "warning"
    changed = result.model_copy(update={"policy": ref.model_copy(update={"sha256": "e" * 64})})
    assert validate_consistency(changed, evidence, rules, policy).level == "technical_reject"
    good, evidence, rules, ref = case_analysis(CASES[0])
    policy = ConsistencyPolicy(
        reference=ref, discriminators=("mass",), required_for_match=("mass",)
    )
    accepted_structure = validate_consistency(good, evidence, rules, policy)
    assert accepted_structure.level == "pass" and accepted_structure.label_truth_verified is False


def test_rule_model_disagreement_is_warning_not_silent_relabel():
    result, evidence, rules, ref = case_analysis(CASES[1], label="unknown", comparison="equal")
    policy = ConsistencyPolicy(reference=ref, discriminators=(), required_for_match=())
    report = validate_consistency(result, evidence, rules, policy)
    assert report.level == "warning" and "rule_model_disagreement" in report.reason_codes
    assert result.decision.label == "unknown"


@pytest.mark.parametrize(
    "name,attribute",
    [
        ("FBR-A 1.000 g", "mass"),
        ("FBR-A 1,000 g", "mass"),
        ("FBR-A 10-20 mm", "size"),
        ("FBR-A 20x30 mm", "size"),
        ("FBR-A 2x500 g", "pack_count"),
    ],
)
def test_ambiguous_notation_or_dimensions_do_not_become_exact_facts(name, attribute):
    case = {
        side: {"name": name, "trusted_unit_name": None, "unit_status": "missing"}
        for side in ("left", "right")
    }
    evidence = sources(case)
    extracted = facts(extract_attributes(evidence[0], evidence[1], load_attribute_rules()))
    assert extracted[attribute].status == "ambiguous"
    assert extracted[attribute].value is None
    if "20x30" in name:
        assert extracted["pack_count"].status == "missing"


def test_omitted_comparison_cannot_hide_a_known_policy_conflict():
    result, evidence, rules, ref = case_analysis(CASES[1])
    result = result.model_copy(update={"comparisons": ()})
    policy = ConsistencyPolicy(
        reference=ref,
        discriminators=("diameter",),
        required_for_match=("diameter",),
        approval_reference="fabricated-approved-rule",
    )
    report = validate_consistency(result, evidence, rules, policy)
    assert report.level == "policy_block"
    assert "missing_attribute_comparison" in report.reason_codes


def test_unsupported_brand_is_not_reported_as_missing_source_information():
    evidence = sources(CASES[0])
    extracted = facts(extract_attributes(evidence[0], evidence[1], load_attribute_rules()))
    assert "brand" not in extracted and "color" not in extracted


def test_cache_does_not_cross_record_or_tenant_with_identical_content_hash():
    evidence = sources(CASES[0])
    cache, rules = ExtractionCache(), load_attribute_rules()
    policy = VersionedReference(version="fabricated-policy.v0", sha256="d" * 64)
    first = cache.extract(evidence[0], evidence[1], rules, policy)
    other_record = evidence[0].record.model_copy(
        update={"entity_id": "fabricated-other-record", "scope_id": "fabricated-other-scope"}
    )
    name = evidence[0].model_copy(update={"record": other_record})
    unit = evidence[1].model_copy(update={"record": other_record})
    other = cache.extract(name, unit, rules, policy)
    assert other.record == other_record and other.record != first.record
    assert len(cache._entries) == 2


def test_extractor_spans_match_original_unicode_text_for_every_fixture():
    from entity_matching.annotation.evidence_contracts import resolve_span

    rules = load_attribute_rules()
    for case in CASES:
        evidence = sources(case)
        lookup = {e.evidence_id: e for e in evidence}
        for i in (0, 2):
            for fact in extract_attributes(evidence[i], evidence[i + 1], rules).facts:
                for proof in fact.spans:
                    quote = resolve_span(proof, lookup)
                    if fact.status == "observed":
                        assert fact.value == quote
