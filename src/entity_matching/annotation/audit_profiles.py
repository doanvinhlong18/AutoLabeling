"""Conservative profile resolution/coverage, never an automatic pair labeler."""

import json
import re
import unicodedata
from pathlib import Path

from entity_matching.annotation.evidence_contracts import text_sha256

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
