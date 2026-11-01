"""Conservative profile resolution/coverage, never an automatic pair labeler."""

import json
import re
import unicodedata
from decimal import Decimal
from pathlib import Path

from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.legacy.labeling_compact_contracts import ProfileAssessment

PROFILE_PATH = Path("configs/annotation/identity_profiles.runtime.v1.json")
# The design's condition prose is NOT executed. Explicit subtype requirements below
# are versioned with this implementation, and pinned to the approved design bytes.
DESIGN_PIN = "976a79261684dd0e257a232dc6b2520e52e5f9abda4aec97df83f62c6157dbf7"
PROFILE_PIN = "0725301dc434019a0a164e6e7abb75a791d4cf6fd72d55e002afd9589436c112"
RULES = (
    (
        "beverage_packaged",
        "drink",
        r"\b(?:nước (?:ngọt|khoáng|suối|ép)|sữa (?:tươi|uống)|pepsi|coca[- ]cola)\b",
    ),
    (
        "food_packaged",
        "food",
        r"\b(?:bánh (?:quy|snack)|mì (?:gói|tôm|ăn liền)|nước mắm|dầu ăn|cà phê)\b",
    ),
    ("pipe_fitting", "pipe", r"\b(?:ống|ong)\s+(?:pvc|ppr|hdpe|thép|inox)\b"),
    ("pipe_fitting", "fitting", r"\b(?:co|tê|cút|măng sông)\s+(?:pvc|ppr|hdpe|ren|inox)\b"),
    ("steel_sheet_bar", "sheet", r"\b(?:thép tấm|tôn mạ|tôn lạnh|tôn sóng)\b"),
    ("steel_sheet_bar", "bar", r"\b(?:thép tròn|thép cốt)\b"),
    ("steel_sheet_bar", "flat_bar", r"\b(?:thép thanh dẹt|thép la)\b"),
    ("steel_sheet_bar", "coil", r"\b(?:thép cuộn|tôn cuộn)\b"),
    ("fastener", "bolt", r"\b(?:bu lông|bu long|bulong)\b"),
    ("fastener", "screw", r"\b(?:vít|oc vit)\b"),
    ("fastener", "nut", r"\b(?:đai ốc|dai oc)\b"),
    ("fastener", "washer", r"\b(?:long đền|long den|vòng đệm)\b"),
    ("electronics_ssd_ram", "ssd", r"\bssd\b"),
    ("electronics_ssd_ram", "ram", r"\bram\b.{0,40}(?:\d+\s*(?:gb|mb)|ddr[345])\b"),
    ("writing_instrument", "pen", r"\bbút (?:bi|gel|kim)\b"),
    ("writing_instrument", "marker", r"\bbút (?:lông|dạ)\b"),
    ("writing_instrument", "pencil", r"\b(?:bút chì|chì bấm|ruột chì)\b"),
    ("writing_instrument", "refill", r"\bruột bút\b"),
)
SUBTYPE_REQUIRED = {
    "drink": {"relevant_formulation_variant"},
    "food": {"relevant_food_variant"},
    "sheet": {"thickness", "width", "profile_geometry", "cut_length"},
    "bar": {"nominal_diameter", "bar_type", "cut_length"},
    "flat_bar": {"thickness", "width", "profile_geometry", "cut_length"},
    "coil": {"thickness", "width", "profile_geometry", "roll_sellable_specification"},
    "pipe": {"diameter_with_role", "wall_specification", "cut_length"},
    "fitting": {"port_count_and_sizes", "fitting_geometry"},
    "bolt": {
        "thread_system",
        "thread_diameter",
        "thread_pitch",
        "length",
        "head_drive_type",
        "strength_class",
    },
    "screw": {
        "thread_system",
        "thread_diameter",
        "thread_pitch",
        "length",
        "head_drive_type",
        "strength_class",
    },
    "nut": {
        "thread_system",
        "thread_diameter",
        "thread_pitch",
        "nut_form_or_standard",
        "strength_class",
    },
    "washer": {"inner_diameter", "outer_diameter", "thickness", "washer_type"},
    "ssd": {"interface_and_protocol", "ssd_variant"},
    "ram": {"memory_generation", "speed", "ecc_registered_variant", "module_count"},
    "pen": {"tip_size", "ink_color"},
    "marker": {"ink_type", "ink_color", "tip_shape_and_size"},
    "pencil": {"hardness", "lead_size_or_explicit_pencil_specification"},
    "refill": {"refill_model_or_compatibility", "tip_size", "ink_color"},
}


COMPUTED_FIELDS = {
    "industrial_identity_path": "backend derives from brand or explicit unbranded + standard; cite underlying facts",
    "subtype_dimensions": "backend derives from concrete subtype dimensions",
    "subtype_variant": "backend derives from concrete subtype variant facts",
    "brand_both_sides": "cite brand on each side",
    "manufacturer_model_or_product_line": "cite manufacturer_model or product_line",
    "material_or_grade": "cite material or material_grade",
    "relevant_formulation_variant": "cite formulation_variant",
    "relevant_food_variant": "cite formulation_variant",
}


def load_profiles(pin, path=PROFILE_PATH):
    raw = path.read_bytes().decode("utf-8")
    if text_sha256(raw) != pin or pin != PROFILE_PIN:
        raise ValueError("Identity profile runtime drift")
    binding = json.loads(raw)
    if (
        binding["schema_version"] != "identity_profile_runtime_binding.v1"
        or binding["design_sha256"] != DESIGN_PIN
    ):
        raise ValueError("Identity profile binding drift")
    design_raw = PROFILE_PATH.with_name("identity_profiles.v1.json").read_bytes().decode("utf-8")
    if text_sha256(design_raw) != DESIGN_PIN:
        raise ValueError("Identity profile design drift")
    data = json.loads(design_raw)
    if data["schema_version"] != "identity_profile_design.v1" or len(data["profiles"]) != 7:
        raise ValueError("Unsupported identity profiles")
    return data


def profile_keys(profiles):
    from typing import get_args

    from entity_matching.annotation.evidence_contracts import AttributeName

    keys = set(profiles["common_required"]) | set(get_args(AttributeName)) | {"quantity_in_unit"}
    for profile in profiles["profiles"]:
        keys.update(profile["required"])
        for condition in profile["conditional"]:
            keys.update(condition["require"])
    return keys


def resolve_profile(text):
    # Preserve accents: bia and bìa must not be conflated by an accent-fold classifier.
    text = unicodedata.normalize("NFC", text).casefold()
    hits = {(profile, subtype) for profile, subtype, pattern in RULES if re.search(pattern, text)}
    if len(hits) == 1:
        return "identified", *next(iter(hits))
    return ("ambiguous" if hits else "unsupported"), None, None


def pair_profile(item, profiles):
    names = {e.record.entity_id: e.text for e in item.evidence if e.field == "raw.name"}
    left = resolve_profile(names[item.pair.left.entity_id])
    right = resolve_profile(names[item.pair.right.entity_id])
    if left[0] != "identified" or right[0] != "identified":
        status = "ambiguous" if "ambiguous" in {left[0], right[0]} else "unsupported"
        return status, None, left[2], right[2]
    if left[1] != right[1]:
        return "different_profiles", None, left[2], right[2]
    return "identified", left[1], left[2], right[2]


def required_fields(profile, subtype, profiles):
    if profile is None:
        return set()
    spec = next(p for p in profiles["profiles"] if p["id"] == profile)
    required = set(profiles["common_required"]) | set(spec["required"])
    required |= SUBTYPE_REQUIRED[subtype]
    return required


def requirements_for_item(item, facts, profiles, *, fallback_common=False):
    """Single conditional policy used before prompting and after source binding."""
    _, profile, left_type, right_type = pair_profile(item, profiles)
    required = {
        side: required_fields(profile, subtype, profiles)
        for side, subtype in (("left", left_type), ("right", right_type))
    }
    if profile is None and fallback_common:
        required = {side: set(profiles["common_required"]) for side in ("left", "right")}
    issues = set()
    names = {
        side: next(
            e.text
            for e in item.evidence
            if e.record == getattr(item.pair, side) and e.field == "raw.name"
        ).casefold()
        for side in ("left", "right")
    }
    for side in ("left", "right"):
        if profile == "pipe_fitting":
            if re.search(r"\b(?:ren|bsp|npt)\b", names[side]):
                required[side] |= {"thread_system", "thread_size", "thread_gender"}
            if re.search(r"\b(?:pn\s*\d|sdr\s*\d|chịu áp)", names[side]):
                required[side].add("pressure_class_or_explicit_standard_specification")
            elif not re.search(r"\b(?:không chịu áp|non[- ]pressure|thoát nước)\b", names[side]):
                issues.add("conditional_applicability_unverified")
        if profile == "electronics_ssd_ram" and re.search(r"\b(?:mpn|part number)\b", names[side]):
            required[side].add("manufacturer_part_number_namespace_and_variant_reconciliation")
        if profile == "writing_instrument" and re.search(
            r"\b(?:màu thân|thân màu|bấm|nắp)\b", names[side]
        ):
            required[side].add("body_color_or_mechanism")
        if any(f.key == "brand" for f in facts):
            required[side].add("brand")
    return required, issues


def assess_profile(item, facts, profiles, pin, *, fallback_common=False):
    status, profile, left_type, right_type = pair_profile(item, profiles)
    required, issues = requirements_for_item(item, facts, profiles, fallback_common=fallback_common)
    missing = {}
    if status != "identified":
        issues.add("identity_profile_" + status)
    values = {s: {f.key: f.value for f in facts if f.side == s} for s in ("left", "right")}
    names = {
        s: next(
            e.text
            for e in item.evidence
            if e.record == getattr(item.pair, s) and e.field == "raw.name"
        ).casefold()
        for s in ("left", "right")
    }
    for side in ("left", "right"):
        present = set(values[side]) - set(COMPUTED_FIELDS)
        if "manufacturer_model" in present or "product_line" in present:
            present.add("manufacturer_model_or_product_line")
        if (
            "material" in present
            or "material_grade" in present
            or "material_or_grade" in values[side]
        ):
            present.add("material_or_grade")
        if "formulation_variant" in present:
            present |= {"relevant_formulation_variant", "relevant_food_variant"}
        subtype = left_type if side == "left" else right_type
        if subtype is not None and SUBTYPE_REQUIRED[subtype] <= present:
            present.add("subtype_variant")
        # Abstract coverage groups are backend conclusions, never fabricated source facts.
        if profile in {"steel_sheet_bar", "pipe_fitting", "fastener"}:
            if (
                "brand" in present
                or "standard_identity" in present
                and re.search(r"\b(?:không thương hiệu|unbranded|generic)\b", names[side])
            ):
                present.add("industrial_identity_path")
            else:
                issues.add("industrial_identity_path_unverified")
            if SUBTYPE_REQUIRED[left_type if side == "left" else right_type] <= present:
                present.add("subtype_dimensions")
        if "brand" in present:
            present.add("brand_both_sides")
        pack = values[side].get("pack_structure")
        if pack is not None and not verified_pack_quote(pack):
            present.discard("pack_structure")
            issues.add("pack_structure_not_verified")
        missing[side] = tuple(sorted(required[side] - present))
    if any(missing.values()):
        issues.add("required_identity_evidence_not_verified")
    for group, alternatives in (
        ("manufacturer_model_or_product_line", {"manufacturer_model", "product_line"}),
        ("material_or_grade", {"material", "material_grade", "material_or_grade"}),
    ):
        if group in required["left"] or group in required["right"]:
            left_paths, right_paths = (
                set(values["left"]) & alternatives,
                set(values["right"]) & alternatives,
            )
            if left_paths and right_paths and not left_paths & right_paths:
                issues.add("identity_alternative_path_not_aligned")
    # Values are claims with exact sources, not verified semantic equivalences.
    # Disagreement flags route review; they do not automatically assign non_match.
    if status == "identified" and left_type != right_type:
        issues.add("profile_subtype_disagreement")
    for key in (set(values["left"]) & set(values["right"])) - {"internal_code", "quantity_in_unit"}:
        a, b = values["left"][key], values["right"][key]
        if canonical_claim_value(key, a) != canonical_claim_value(key, b):
            issues.add("profile_attribute_disagreement")
    return ProfileAssessment(
        profile_sha256=pin,
        profile_id=profile,
        resolution=status,
        left_subtype=left_type,
        right_subtype=right_type,
        facts=tuple(facts),
        required_not_verified=missing,
        issues=tuple(sorted(issues)),
        identity_coverage_complete=status == "identified" and not issues,
    )


def verified_pack_quote(text):
    text = text.casefold()
    if re.search(r"\b(?:\d+|một|one)\s*(?:cái|chiếc|chai|lon|gói|hộp|bộ|pcs|pieces)\b", text):
        return True
    for match in re.finditer(r"\b(?:hộp|thùng|lốc|pack|bộ)\s*(?:[x×]\s*)?\d+", text):
        if not re.match(r"\s*(?:kg|mg|ml|mm|cm|g|l|m)\b|[\d.,]", text[match.end() :]):
            return True
    return False


def canonical_claim_value(key, value):
    from entity_matching.annotation.attribute_tools import load_attribute_rules

    text = unicodedata.normalize("NFC", value).strip().casefold()
    # Only normalize an explicit scalar quantity, never digits inside model/standard
    # codes or a packaging expression. Nominal sizes stay in their original system.
    if key in {
        "net_content_per_base_item",
        "length",
        "cut_length",
        "thickness",
        "width",
        "inner_diameter",
        "outer_diameter",
        "tip_size",
        "mass",
        "volume",
    }:
        match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(kg|mg|ml|mm|cm|g|l|m)", text)
        if match:
            dimension, factor, _ = load_attribute_rules().unit_factors[match[2]]
            return dimension, Decimal(match[1].replace(",", ".")) * factor
    return "literal", re.sub(r"\s+", " ", text)
