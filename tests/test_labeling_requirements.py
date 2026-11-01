"""Fabricated conditional requirement snapshots shared by prompt and validator."""

import pytest
from test_labeling_compact import fixture_batch

from entity_matching.annotation.labeling_profiles import (
    PROFILE_PIN,
    load_profiles,
    requirements_for_item,
)
from entity_matching.annotation.legacy.labeling_compact_runtime import (
    assessment_with_flags,
    context,
)


@pytest.mark.parametrize(
    "name,fields",
    [
        ("Ống PVC ren NPT D20", {"thread_system", "thread_size", "thread_gender"}),
        ("Ống PVC PN16 D20", {"pressure_class_or_explicit_standard_specification"}),
        ("SSD AX MPN ABC", {"manufacturer_part_number_namespace_and_variant_reconciliation"}),
        ("Bút bi AX bấm xanh", {"body_color_or_mechanism"}),
    ],
)
def test_conditional_requirements_prompt_matches_assessment(name, fields):
    batch = fixture_batch(name, name)
    item = batch.items[0]
    profiles = load_profiles(PROFILE_PIN)
    _, _, registry, prompt, _ = context(item, batch, profiles)
    facts = tuple(registry.values())
    expected, flags = requirements_for_item(item, facts, profiles)
    assessment = assessment_with_flags(item, facts, profiles, PROFILE_PIN)
    for side in ("left", "right"):
        assert fields <= set(prompt["required"][side])
        assert set(prompt["required"][side]) == expected[side]
        assert fields <= set(assessment.required_not_verified[side])
    assert set(prompt["applicability_flags"]) == flags


def test_fallback_requirement_floor_opt_in_does_not_mutate_legacy():
    batch = fixture_batch("Mặt hàng thử AX", "Mặt hàng thử AX")
    profiles = load_profiles(PROFILE_PIN)
    legacy, _ = requirements_for_item(batch.items[0], (), profiles)
    strict, _ = requirements_for_item(batch.items[0], (), profiles, fallback_common=True)
    assert legacy == {"left": set(), "right": set()}
    assert strict == {s: set(profiles["common_required"]) for s in ("left", "right")}
