"""Offline deterministic MVP tools; never infer pair labels or acquire new evidence."""

import json
import re
import unicodedata
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import (
    AnnotationContract,
    VersionedReference,
    contract_sha256,
)
from entity_matching.annotation.evidence_contracts import (
    AttributeFact,
    AttributeName,
    EvidenceAnalysis,
    EvidenceSpan,
    EvidenceText,
    EvidenceValidationError,
    ExtractionCacheKey,
    RecordAttributes,
    resolve_span,
    text_sha256,
    validate_analysis_sources,
)

NUMBER = r"\d+(?:[.,]\d+)?"
UNIT = r"kg|mg|g|mm|cm|ml|m|l"
QUANTITY = re.compile(rf"(?<![\w.,])(?P<number>{NUMBER})\s*(?P<unit>{UNIT})(?!\w)", re.IGNORECASE)
PACK = re.compile(
    rf"(?<![\w.,])(?P<count>\d+)\s*[x×]\s*(?P<number>{NUMBER})\s*(?P<unit>{UNIT})(?!\w)",
    re.IGNORECASE,
)
PACK_COUNT = re.compile(
    r"\b(?:hộp|hop|pack|bộ|bo|gói|goi|túi|tui)\s*(?:[x×]\s*)?(?P<count>\d+)", re.IGNORECASE
)
EXPLICIT_MODEL = re.compile(
    r"\b(?:model|mã\s+model|ma\s+model)\s*[:\-]?\s*(?P<code>[A-Za-z][A-Za-z0-9.-]*\d[A-Za-z0-9.-]*)",
    re.IGNORECASE,
)
MODEL_CANDIDATE = re.compile(r"(?<!\w)[A-Z]+\d+[A-Z0-9.-]*(?!\w)")
FIELDS = (
    "manufacturer_model",
    "size",
    "length",
    "diameter",
    "mass",
    "volume",
    "pack_count",
    "per_unit_quantity",
    "unit",
)


def _key(text):
    return unicodedata.normalize("NFC", text).strip().casefold()


class AttributeRules(AnnotationContract):
    schema_version: Literal["attribute_rules.v1"]
    version: str
    unit_factors: dict[str, tuple[Literal["mass", "length", "volume"], Decimal, str]]
    unit_aliases: dict[str, str]
    notes: str

    @model_validator(mode="after")
    def valid_units(self):
        if any(not f.is_finite() or f <= 0 for _, f, _ in self.unit_factors.values()):
            raise ValueError("Unit factors must be finite positive numbers")
        if any(k != _key(k) for k in (*self.unit_factors, *self.unit_aliases)):
            raise ValueError("Unit keys must be canonical")
        expected = {"mass": "g", "length": "mm", "volume": "ml"}
        if any(base != expected[dim] for dim, _, base in self.unit_factors.values()):
            raise ValueError("Dimensions require a consistent canonical unit")
        return self

    def reference(self):
        return VersionedReference(version=self.version, sha256=contract_sha256(self))


def load_attribute_rules(path=Path("configs/annotation/attribute_rules.v1.json")):
    try:
        return AttributeRules.model_validate_json(path.read_bytes())
    except (ValueError, TypeError, OSError):
        raise EvidenceValidationError("Attribute rule configuration is invalid") from None


@lru_cache(maxsize=1)
def extractor_reference():
    return VersionedReference(
        version="deterministic_attributes.v1",
        sha256=text_sha256(Path(__file__).read_text(encoding="utf-8")),
    )


def _span(source, start, end):
    return EvidenceSpan(
        evidence_id=source.evidence_id, text_sha256=source.text_sha256, start=start, end=end
    )


def _source_check(name, unit):
    try:
        name = EvidenceText.model_validate_json(name.model_dump_json())
        unit = (
            EvidenceText.model_validate_json(unit.model_dump_json()) if unit is not None else None
        )
        if name.field != "raw.name" or name.status != "observed":
            raise ValueError("Observed raw name is required")
        if unit is not None and (
            unit.record != name.record
            or unit.field != "trusted_unit_name"
            or unit.evidence_id == name.evidence_id
        ):
            raise ValueError("Unit source is not bound to the record")
        return name, unit
    except (ValueError, TypeError, AttributeError):
        raise EvidenceValidationError("Extractor source verification failed") from None


def _fact(name, spans, sources):
    unique = tuple(dict.fromkeys(spans))
    if not unique:
        return AttributeFact(name=name, status="missing", value=None)
    quotes = {resolve_span(s, sources) for s in unique}
    if len(quotes) == 1 and not any(re.search(r"\d[.,]\d{3}(?!\d)", q) for q in quotes):
        return AttributeFact(name=name, status="observed", value=quotes.pop(), spans=(unique[0],))
    return AttributeFact(name=name, status="ambiguous", value=None, spans=unique)


def extract_attributes(name: EvidenceText, unit: EvidenceText | None, rules: AttributeRules):
    """Extract supported facts. No manufacturer/brand guessing or default pack=1."""
    name, unit = _source_check(name, unit)
    rules = AttributeRules.model_validate_json(rules.model_dump_json())
    sources = {s.evidence_id: s for s in (name, unit) if s is not None}
    found = {field: [] for field in FIELDS}
    ambiguous = set()
    pack_ranges = []
    for match in PACK.finditer(name.text):
        unit_config = rules.unit_factors.get(_key(match.group("unit")))
        prefix = _key(name.text[max(0, match.start() - 20) : match.start()])
        if unit_config is not None and unit_config[0] == "length":
            found["size"].append(_span(name, *match.span()))
            ambiguous.add("size")
            continue
        if not re.search(r"(?:hộp|hop|pack|bộ|bo|gói|goi|túi|tui)$", prefix):
            found["pack_count"].append(_span(name, *match.span()))
            ambiguous.add("pack_count")
            continue
        found["pack_count"].append(_span(name, *match.span("count")))
        found["per_unit_quantity"].append(_span(name, match.start("number"), match.end("unit")))
        pack_ranges.append(match.span())
    for match in PACK_COUNT.finditer(name.text):
        tail = name.text[match.end("count") :].lstrip()
        # 'túi 500 g' is a quantity, not 500 bags; never parse part of a model token.
        if re.match(rf"(?:{UNIT})\b|[\w.,]", tail, re.IGNORECASE) and not re.match(
            r"(?:cây|cay|cái|cai|chiếc|chiec|gói|goi|túi|tui)\b", tail, re.IGNORECASE
        ):
            continue
        if any(a <= match.start() < b for a, b in pack_ranges):
            continue
        found["pack_count"].append(_span(name, *match.span("count")))
        pack_ranges.append(match.span())
    quantities = [m for m in QUANTITY.finditer(name.text)]
    quantities.extend(PACK.finditer(name.text))
    for match in quantities:
        dimension = rules.unit_factors.get(_key(match.group("unit")))
        if dimension is None:
            continue
        attribute = dimension[0]
        if attribute == "length":
            prefix = _key(name.text[max(0, match.start("number") - 30) : match.start("number")])
            attribute = (
                "diameter"
                if re.search(r"(?:ngòi|ngoi|đường kính|duong kinh|phi|ø)\s*$", prefix)
                else "length"
                if re.search(r"(?:dài|dai|length)\s*$", prefix)
                else "size"
            )
        found[attribute].append(_span(name, match.start("number"), match.end("unit")))
        prefix = name.text[max(0, match.start("number") - 16) : match.start("number")]
        if re.search(r"\d+\s*[-–]\s*$", prefix) or (match.re is PACK and dimension[0] == "length"):
            ambiguous.add(attribute)
    explicit = list(EXPLICIT_MODEL.finditer(name.text))
    found["manufacturer_model"] = [_span(name, *m.span("code")) for m in explicit]
    facts = {field: _fact(field, spans, sources) for field, spans in found.items()}
    for field in ambiguous:
        if found[field]:
            facts[field] = AttributeFact(
                name=field,
                status="ambiguous",
                value=None,
                spans=tuple(dict.fromkeys(found[field])),
            )
    if not explicit:
        possible = [
            _span(name, *m.span())
            for m in MODEL_CANDIDATE.finditer(name.text)
            if not any(a <= m.start() < b for a, b in pack_ranges)
        ]
        if possible:
            facts["manufacturer_model"] = AttributeFact(
                name="manufacturer_model", status="ambiguous", value=None, spans=tuple(possible)
            )
    if unit is not None and unit.status == "observed":
        normalized = rules.unit_aliases.get(_key(unit.text))
        facts["unit"] = AttributeFact(
            name="unit",
            status="derived" if normalized else "ambiguous",
            value=normalized,
            spans=(_span(unit, 0, len(unit.text)),),
            transformation=rules.reference() if normalized else None,
        )
    return RecordAttributes(record=name.record, facts=tuple(facts.values()))


class ExtractionCache:
    """In-memory cache of validated JSON copies; no raw files or provider access."""

    def __init__(self):
        self._entries = {}

    def extract(self, name, unit, rules, policy: VersionedReference):
        name, unit = _source_check(name, unit)
        key = ExtractionCacheKey(
            record_sha256=name.record.record_sha256,
            name_text_sha256=name.text_sha256,
            unit_text_sha256=unit.text_sha256 if unit else None,
            unit_status=unit.status if unit else "missing",
            extractor=extractor_reference(),
            extractor_config_sha256=contract_sha256(rules),
            policy_sha256=policy.sha256,
        )
        # Record/scope binding is also explicit: identical raw hashes in another tenant
        # must never return the first tenant's RecordAttributes object.
        digest = text_sha256(
            key.digest()
            + contract_sha256(name.record)
            + json.dumps([name.evidence_id, unit.evidence_id if unit else None])
        )
        if digest not in self._entries:
            self._entries[digest] = extract_attributes(name, unit, rules).model_dump_json()
        return RecordAttributes.model_validate_json(self._entries[digest])


class QuantityComparison(AnnotationContract):
    relation: Literal["equal", "different", "not_comparable"]
    reason: Literal["converted", "count", "unit_alias", "unavailable", "incompatible"]
    dimension: Literal["mass", "length", "volume", "count", "unit"] | None = None
    left_canonical: str | None = Field(default=None, repr=False)
    right_canonical: str | None = Field(default=None, repr=False)


def _canonical(fact, sources, rules):
    if fact.status not in {"observed", "derived"} or len(fact.spans) != 1:
        return None
    quote = resolve_span(fact.spans[0], sources)
    if fact.status == "observed" and fact.value != quote:
        raise EvidenceValidationError("Attribute source verification failed")
    if fact.name == "unit":
        canonical = rules.unit_aliases.get(_key(quote))
        if fact.transformation != rules.reference() or canonical != fact.value:
            return None
        return "unit", canonical, "unit_alias"
    if fact.status != "observed":
        return None  # Other transforms are not implemented by these deterministic tools.
    if fact.name == "pack_count" and quote.isdecimal():
        return "count", str(int(quote)), "count"
    quantity = canonical_quantity(quote, rules)
    return (*quantity, "converted") if quantity is not None else None


def canonical_quantity(quote, rules):
    """Normalize one complete observed quantity without inferring its attribute role."""
    match = QUANTITY.fullmatch(quote)
    if match is None:
        return None
    if re.search(r"\d[.,]\d{3}(?!\d)", quote):
        return None  # Decimal vs thousands notation needs explicit locale policy.
    factor = rules.unit_factors.get(_key(match.group("unit")))
    if factor is None:
        return None
    dim, scale, base = factor
    amount = Decimal(match.group("number").replace(",", ".")) * scale
    return dim, format(amount.normalize(), "f") + " " + base


def compare_quantity_unit(left, right, evidence, rules):
    """Compare the same attribute role only; equal quantity is not an identity label."""
    sources = {e.evidence_id: e for e in evidence}
    if len(sources) != len(evidence):
        raise EvidenceValidationError("Duplicate evidence references")
    if left.name != right.name:
        return QuantityComparison(relation="not_comparable", reason="incompatible")
    a, b = _canonical(left, sources, rules), _canonical(right, sources, rules)
    if a is None or b is None:
        return QuantityComparison(relation="not_comparable", reason="unavailable")
    if a[0] != b[0]:
        return QuantityComparison(relation="not_comparable", reason="incompatible")
    return QuantityComparison(
        relation="equal" if a[1] == b[1] else "different",
        reason=a[2],
        dimension=a[0],
        left_canonical=a[1],
        right_canonical=b[1],
    )


def get_evidence(evidence, evidence_id):
    """Caller provides only the locked pair's evidence, never a global record lookup."""
    sources = {e.evidence_id: e for e in evidence}
    if len(sources) != len(evidence) or evidence_id not in sources:
        raise EvidenceValidationError("Evidence lookup denied")
    return EvidenceText.model_validate_json(sources[evidence_id].model_dump_json())


class ConsistencyPolicy(AnnotationContract):
    reference: VersionedReference
    discriminators: tuple[AttributeName, ...]
    required_for_match: tuple[AttributeName, ...]
    approval_reference: str | None = Field(default=None, repr=False)


class ValidationReport(AnnotationContract):
    level: Literal["pass", "technical_reject", "warning", "policy_block"]
    reason_codes: tuple[str, ...]
    label_truth_verified: Literal[False] = False


def validate_consistency(analysis: EvidenceAnalysis, evidence, rules, policy: ConsistencyPolicy):
    try:
        analysis = validate_analysis_sources(analysis, evidence)
        policy = ConsistencyPolicy.model_validate_json(policy.model_dump_json())
        if analysis.policy != policy.reference:
            raise EvidenceValidationError("Policy reference mismatch")
    except (ValueError, TypeError, AttributeError):
        return ValidationReport(
            level="technical_reject", reason_codes=("source_or_policy_invalid",)
        )
    left = {f.name: f for f in analysis.left.facts}
    right = {f.name: f for f in analysis.right.facts}
    warnings, conflicts = set(), set()
    declared = {c.attribute: c for c in analysis.comparisons}
    for attribute in sorted(set(declared) | set(policy.discriminators)):
        comparison = declared.get(attribute)
        a, b = left.get(attribute), right.get(attribute)
        if a is None or b is None:
            continue
        try:
            actual = compare_quantity_unit(a, b, evidence, rules)
        except EvidenceValidationError:
            return ValidationReport(level="technical_reject", reason_codes=("source_invalid",))
        if actual.relation == "not_comparable":
            if comparison is not None and comparison.relation != "not_comparable":
                warnings.add("comparison_not_verified")
        elif comparison is None:
            warnings.add("missing_attribute_comparison")
        elif actual.relation != comparison.relation:
            warnings.add("rule_model_disagreement")
        if (
            analysis.decision.label == "match"
            and actual.relation == "different"
            and attribute in policy.discriminators
        ):
            conflicts.add("discriminating_attribute_conflict")
    if analysis.decision.label == "match" and any(
        left.get(k) is None
        or right.get(k) is None
        or left[k].status in {"missing", "ambiguous"}
        or right[k].status in {"missing", "ambiguous"}
        for k in policy.required_for_match
    ):
        warnings.add("required_identity_evidence_missing")
    if conflicts and policy.approval_reference:
        return ValidationReport(
            level="policy_block", reason_codes=tuple(sorted(conflicts | warnings))
        )
    warnings |= conflicts
    return ValidationReport(
        level="warning" if warnings else "pass", reason_codes=tuple(sorted(warnings))
    )
