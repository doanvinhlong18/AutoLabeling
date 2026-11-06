"""Bounded, source-bound signals for development sampling and interventions."""

import re
import unicodedata

from entity_matching.annotation.attribute_tools import (
    ExtractionCache,
    compare_quantity_unit,
    load_attribute_rules,
)
from entity_matching.annotation.audit_profiles import resolve_profile
from entity_matching.annotation.evidence_contracts import resolve_span
from entity_matching.annotation.labeling_decision_contracts import (
    DiscriminatorClaim,
    SourceDecision,
)
from entity_matching.annotation.labeling_decision_policy import decision_sources

POLICY_GROUPS = {
    "beverage_packaged": "beverage",
    "writing_instrument": "writing_instrument",
    "pipe_fitting": "pipe",
}
COMPARABLE = ("mass", "volume", "length", "diameter", "pack_count", "unit")


def normal(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def tokens(text):
    return set(re.findall(r"[^\W_]+", normal(text)))


def similarity(a, b):
    return len(a & b) / max(1, len(a | b))


class ToolContext:
    def __init__(self, reference):
        self.rules = load_attribute_rules()
        self.cache = ExtractionCache()
        self.reference = reference

    def compare(self, item):
        sources = decision_sources(item)
        left, right = (
            {
                fact.name: fact
                for fact in self.cache.extract(
                    sources[side + "0"], sources[side + "1"], self.rules, self.reference
                ).facts
            }
            for side in ("L", "R")
        )
        by_id = {src.evidence_id: src for src in sources.values()}
        aliases = {src.evidence_id: alias for alias, src in sources.items()}
        comparisons = []
        for role in COMPARABLE:
            comparison = compare_quantity_unit(left[role], right[role], item.evidence, self.rules)
            if comparison.relation == "not_comparable":
                continue
            claims = [
                {
                    "source": aliases[fact.spans[0].evidence_id],
                    "role": role,
                    "quote": resolve_span(fact.spans[0], by_id),
                }
                for fact in (left[role], right[role])
            ]
            comparisons.append(
                {
                    "attribute": role,
                    **comparison.model_dump(mode="json"),
                    "sources": claims,
                }
            )
        left_name, right_name = (sources[side + "0"].text for side in ("L", "R"))
        a, b = resolve_profile(left_name), resolve_profile(right_name)
        group = POLICY_GROUPS.get(a[1]) if a == b and a[0] == "identified" else None
        return sources, comparisons, group


def intervention(sources, comparisons, group):
    """A narrow experimental rule for explicit same-line beverage volume conflicts."""
    if group != "beverage":
        return None
    for comparison in comparisons:
        claims = comparison["sources"]
        if comparison["attribute"] != "volume" or comparison["relation"] != "different":
            continue
        if [claim["source"] for claim in claims] != ["L0", "R0"]:
            continue
        names = [sources[alias].text for alias in ("L0", "R0")]
        quotes = [claim["quote"] for claim in claims]
        if any(name.count(quote) != 1 for name, quote in zip(names, quotes, strict=True)):
            continue
        stems = [
            normal(name.replace(quote, " ")) for name, quote in zip(names, quotes, strict=True)
        ]
        if (
            stems[0] == stems[1]
            and len(tokens(stems[0])) >= 2
            and re.search(r"\b(?:chai|lon)\b", stems[0])
            and not re.search(r"\b(?:hộp|bộ|thùng|lốc|combo|tặng|pack)\b|[x×]\s*\d", stems[0])
        ):
            return SourceDecision(
                label="non_match",
                reason_code="identity_conflict",
                evidence_ids=("L0", "R0"),
                discriminator=tuple(DiscriminatorClaim(**claim) for claim in claims),
            )
    return None
