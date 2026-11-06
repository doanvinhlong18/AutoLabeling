"""Read a pinned development frame and sample from reproducible, disjoint lanes."""

import hashlib
import json
import random
from collections import Counter, defaultdict
from itertools import combinations

from entity_matching.annotation.attribute_tools import (
    EXPLICIT_MODEL,
    PACK_COUNT,
    QUANTITY,
    load_attribute_rules,
)
from entity_matching.annotation.calibration_packets import candidate_reference
from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
from entity_matching.annotation.labeling_runtime import encoded
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.contracts import PairBundle
from entity_matching.catalog.source import digest_file

from .tools import normal, similarity, tokens

ORDER = ("random", "tool", "hard_negative", "hard_positive")


def checked(path, digest):
    if digest_file(path) != digest:
        raise ValueError("Pilot source artifact digest mismatch")
    return path


def read_frame(workset, pin, expansion):
    if digest_file(workset / "manifest.json")["sha256"] != pin:
        raise ValueError("Pilot workset manifest pin mismatch")
    manifest = json.loads((workset / "manifest.json").read_bytes())
    expansion_pin = manifest["source_expansion_manifest_sha256"]
    expansion_path = expansion / "manifest.json"
    if digest_file(expansion_path)["sha256"] != expansion_pin:
        raise ValueError("Pilot expansion manifest pin mismatch")
    metadata = json.loads(expansion_path.read_bytes())
    plan = json.loads(
        checked(workset / "plan.json", manifest["artifacts"]["plan.json"]).read_bytes()
    )
    allowed = {}
    blocked = set()
    for assignment in plan["assignments"]:
        pair = assignment["pair"]["pair"]
        if assignment["purpose"] == "development" and not assignment["development_reserved"]:
            allowed[pair["pair_id"]] = (pair, assignment["group_sha256"])
        else:
            blocked.update(pair[side]["entity_id"] for side in ("left", "right"))
    items, groups = {}, {}
    path = checked(expansion / "pair_bundles.jsonl", metadata["artifacts"]["pair_bundles.jsonl"])
    read_hash = hashlib.sha256()
    with path.open("rb") as stream:
        for line in stream:
            read_hash.update(line)
            row = json.loads(line)
            assignment = allowed.get(row["pair"]["pair_id"])
            if assignment is None:
                continue
            bundle = PairBundle.model_validate(row)
            pair = candidate_reference(bundle.pair)
            if pair.model_dump(mode="json") != assignment[0] or pair.pair_id in items:
                raise ValueError("Pilot candidate lineage mismatch")
            evidence = []
            for side in ("left", "right"):
                ref, record = getattr(pair, side), getattr(bundle, side)
                if ref.entity_id in blocked:
                    raise ValueError("Pilot record overlaps protected split")
                previous = groups.setdefault(ref.entity_id, assignment[1])
                if previous != assignment[1]:
                    raise ValueError("Pilot group mismatch")
                for source in record.evidence:
                    if source.field not in {"raw.name", "trusted_unit_name"}:
                        continue
                    expected = (
                        record.name if source.field == "raw.name" else record.trusted_unit_name
                    )
                    if source.record_sha256 != ref.record_sha256 or source.value != expected:
                        raise ValueError("Pilot evidence lineage mismatch")
                    evidence.append(
                        EvidenceText(
                            evidence_id=source.evidence_id,
                            record=ref,
                            field=source.field,
                            status=source.status,
                            text=source.value,
                            text_sha256=text_sha256(source.value)
                            if source.value is not None
                            else None,
                        )
                    )
            items[pair.pair_id] = PreparedWorkItem(
                pair=pair,
                purpose="development",
                review_lane="blind_reference",
                evidence=tuple(evidence),
            )
    if (
        items.keys() != allowed.keys()
        or read_hash.hexdigest() != metadata["artifacts"][path.name]["sha256"]
    ):
        raise ValueError("Pilot frame incomplete")
    return items, groups, metadata["lock"]["source_snapshot"], expansion_pin


def _name(evidence):
    return next(source.text for source in evidence if source.field == "raw.name")


def _side(item, side):
    return tuple(source for source in item.evidence if source.record == getattr(item.pair, side))


def _code(name):
    match = EXPLICIT_MODEL.search(name)
    return match.group("code").casefold() if match else None


def _grams(name):
    key = " " + normal(name) + " "
    return {key[i : i + 3] for i in range(len(key) - 2)}


def augment(items):
    """Add bounded code and character retrieval over development records only."""
    records, by_pair = {}, {}
    channels = defaultdict(set)
    for item in items.values():
        pair = item.pair
        for side in ("left", "right"):
            ref = getattr(pair, side)
            sources = tuple(sorted(_side(item, side), key=lambda s: s.field))
            if records.setdefault(ref.entity_id, sources) != sources:
                raise ValueError("Pilot record evidence differs across candidates")
        by_pair[pair.left.entity_id, pair.right.entity_id] = pair.pair_id
        channels[pair.pair_id].add("bm25_rrf")
    template = next(iter(items.values())).pair
    output = dict(items)

    def add(a, b, channel):
        key = tuple(sorted((a, b)))
        left, right = (records[record][0].record for record in key)
        if left.scope_id == right.scope_id:
            return
        pair_id = by_pair.get(key)
        if pair_id is None:
            pair_id = "pilot-" + text_sha256(encoded(key))
            by_pair[key] = pair_id
            output[pair_id] = PreparedWorkItem(
                pair=template.model_copy(update={"pair_id": pair_id, "left": left, "right": right}),
                purpose="development",
                review_lane="blind_reference",
                evidence=records[key[0]] + records[key[1]],
            )
        channels[pair_id].add(channel)

    names = {ref: _name(value) for ref, value in records.items()}
    codes, postings = defaultdict(list), defaultdict(list)
    grams = {ref: _grams(value) for ref, value in names.items()}
    for ref in sorted(names):
        code = _code(names[ref])
        if code is not None:
            codes[code].append(ref)
        for gram in grams[ref]:
            postings[gram].append(ref)
    for refs in codes.values():
        if 1 < len(refs) <= 30:
            for a, b in combinations(refs, 2):
                if len(tokens(names[a]) & tokens(names[b])) >= 2:
                    add(a, b, "manufacturer_model")
    for ref in sorted(names):
        hits = Counter(
            other
            for gram in grams[ref]
            if 1 < len(postings[gram]) <= 40
            for other in postings[gram]
            if records[ref][0].record.scope_id != records[other][0].record.scope_id
        )
        if hits:
            candidates = sorted(hits, key=lambda other: (-hits[other], other))[:8]
            other = min(candidates, key=lambda k: (-similarity(grams[ref], grams[k]), k))
            if similarity(grams[ref], grams[other]) >= 0.25 and normal(names[ref]) != normal(
                names[other]
            ):
                add(ref, other, "character_ngram")
    return output, channels


def eligibility(item, channels, rules):
    names = [_name(_side(item, side)) for side in ("left", "right")]
    overlap = similarity(*(tokens(name) for name in names))
    measurements = [tuple(QUANTITY.finditer(name)) for name in names]
    quantities = [tuple(m.group(0).casefold() for m in side) for side in measurements]
    packs = [tuple(m.group("count") for m in PACK_COUNT.finditer(name)) for name in names]
    code_a, code_b = (_code(name) for name in names)
    near = overlap >= 0.5
    if overlap >= 0.25 and all(measurements):
        units = [{m.group("unit").casefold() for m in side} for side in measurements]
        shared_dimension = {
            rules.unit_factors[u][0] for u in units[0] & rules.unit_factors.keys()
        } & {rules.unit_factors[u][0] for u in units[1] & rules.unit_factors.keys()}
        if units[0] != units[1] and shared_dimension:
            return "tool", "quantity_unit_surface_difference"
    unit_values = [
        next((e.text for e in _side(item, side) if e.field == "trusted_unit_name"), None)
        for side in ("left", "right")
    ]
    if near and all(unit_values):
        a, b = (normal(value) for value in unit_values)
        canonical = rules.unit_aliases.get(a)
        if a != b and canonical and canonical == rules.unit_aliases.get(b):
            return "tool", "unit_alias_surface_difference"
    if near and all(quantities) and quantities[0] != quantities[1]:
        return "hard_negative", "near_name_different_quantity"
    if near and all(packs) and packs[0] != packs[1]:
        return "hard_negative", "near_name_different_pack"
    if near and code_a and code_b and code_a != code_b:
        return "hard_negative", "near_name_different_model"
    if (
        normal(names[0]) != normal(names[1])
        and overlap < 0.85
        and ((code_a and code_a == code_b) or "character_ngram" in channels)
    ):
        return "hard_positive", "different_names_with_retrieval_anchor"
    return None


def sample(items, channels, groups, quotas, seed):
    def entry(pair_id, stratum, reason, population, size):
        pair = items[pair_id].pair
        return {
            "pair_id": pair_id,
            "stratum": stratum,
            "reason": reason,
            "population": population,
            "sample_size": size,
            "inclusion_probability": size / population,
            "channels": sorted(channels[pair_id]),
            "source_groups": sorted({groups[pair.left.entity_id], groups[pair.right.entity_id]}),
        }

    rng = random.Random(seed)
    population = sorted(items)
    first = rng.sample(population, min(len(population), quotas["random"]))
    result = [
        entry(key, "random", "uniform_before_filter", len(population), len(first)) for key in first
    ]
    eligible = defaultdict(list)
    rules = load_attribute_rules()
    for key in sorted(items.keys() - set(first)):
        signal = eligibility(items[key], channels[key], rules)
        if signal is not None:
            stratum, reason = signal
            eligible[stratum].append((key, reason))
    for stratum in ORDER[1:]:
        frame = eligible[stratum]
        size = min(len(frame), quotas[stratum])
        result.extend(
            entry(key, stratum, reason, len(frame), size) for key, reason in rng.sample(frame, size)
        )
    return result, {"random": len(population), **{key: len(eligible[key]) for key in ORDER[1:]}}
