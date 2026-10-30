import pytest
from test_labeling_compact import CompactFixture, fixture_batch, run

from entity_matching.annotation.labeling_compact_contracts import CompactDecision
from entity_matching.annotation.labeling_compact_runtime import bind_decision, context
from entity_matching.annotation.labeling_profiles import (
    PROFILE_PIN,
    canonical_claim_value,
    load_profiles,
)


@pytest.mark.parametrize("explicit_generic", [False, True])
def test_generic_industrial_path_needs_explicit_evidence_not_missing_brand(explicit_generic):
    name = (
        "Bu lông "
        + ("không thương hiệu " if explicit_generic else "")
        + "tiêu chuẩn STD-FIXTURE-1 M8x20 1 chiếc"
    )
    batch = fixture_batch(name, name)
    item = batch.items[0]
    profiles = load_profiles(PROFILE_PIN)
    sources, records, registry, _, _ = context(item, batch, profiles)
    proposal = CompactDecision(
        label="match",
        reason_code="identity_supported",
        evidence_ids=("L0", "R0"),
        explanation="Fabricated source-coverage fixture only.",
        attributes=tuple(
            {"side": side, "key": "standard_identity", "source": src, "quote": "STD-FIXTURE-1"}
            for side, src in [("left", "L0"), ("right", "R0")]
        ),
    )
    _, assessment, _ = bind_decision(
        proposal, item, batch, records, sources, registry, profiles, PROFILE_PIN
    )
    assert ("industrial_identity_path_unverified" in assessment.issues) is not explicit_generic
    assert "thread_pitch" in assessment.required_not_verified["left"]
    assert not assessment.identity_coverage_complete and not assessment.label_truth_verified


@pytest.mark.parametrize("right_volume,equal", [("1500 ml", True), ("2 L", False)])
def test_complete_profile_match_checks_scalar_quantity_equivalence(tmp_path, right_volume, equal):
    batch = fixture_batch(
        "Nước ngọt AX chanh 1,5 L 1 chai", f"Nước ngọt AX chanh {right_volume} 1 chai"
    )
    common = {
        "brand": "AX",
        "product_line": "AX",
        "product_type": "Nước ngọt",
        "formulation_variant": "chanh",
        "relevant_formulation_variant": "chanh",
        "container_type": "chai",
        "sellable_unit": "chai",
        "pack_structure": "1 chai",
    }

    def mutate(role, value, messages, index):
        if role == "annotator":
            value.update(
                label="match",
                reason_code="identity_supported",
                attributes=[
                    {"side": side, "key": key, "source": src, "quote": quote}
                    for side, src, volume in [
                        ("left", "L0", "1,5 L"),
                        ("right", "R0", right_volume),
                    ]
                    for key, quote in (common | {"net_content_per_base_item": volume}).items()
                ],
            )
        return value

    *_, results = run(tmp_path, CompactFixture(mutate), batch)
    final = results[0]
    assert final.agent_profile.identity_coverage_complete is equal
    assert final.routing == ("human_review" if equal else "policy_review")
    assert final.agent.decision.label == "match" and not final.gold_approved


def test_no_pack_total_collapse_model_digit_conversion_or_axis_reordering():
    assert canonical_claim_value("pack_structure", "hộp 2x500g") != canonical_claim_value(
        "pack_structure", "hộp 1x1kg"
    )
    assert canonical_claim_value("manufacturer_model", "M500") == ("literal", "m500")
    assert canonical_claim_value("subtype_dimensions", "20x30") != canonical_claim_value(
        "subtype_dimensions", "30x20"
    )
    assert canonical_claim_value("net_content_per_base_item", "500 g") == canonical_claim_value(
        "net_content_per_base_item", "0,5 kg"
    )
