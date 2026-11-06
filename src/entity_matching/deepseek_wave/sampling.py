"""Build a pinned, fresh train candidate frame with explicit hard-pair signals."""

import hashlib
import json
import os
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from entity_matching.annotation.attribute_tools import (
    EXPLICIT_MODEL,
    PACK_COUNT,
    QUANTITY,
    load_attribute_rules,
)
from entity_matching.annotation.contracts import PairReference
from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.source import digest_file
from entity_matching.development_pilot.tools import normal, similarity, tokens
from entity_matching.lexical.contracts import ScopedRecordReference

SCHEMA = "deepseek_silver_candidate_frame.v1"
LANES = ("random", "hard_negative", "hard_positive", "strong_match")


def read(path):
    return json.loads(path.read_bytes())


def _pin(path, sha):
    if digest_file(path)["sha256"] != sha:
        raise ValueError("Candidate source pin mismatch")
    return read(path)


def _artifact(root, manifest, filename):
    path = (root / filename).resolve(strict=True)
    if path.parent != root.resolve() or digest_file(path) != manifest["artifacts"][filename]:
        raise ValueError("Candidate source artifact mismatch")
    return path


def _ends(pair):
    return tuple(sorted(pair[side]["entity_id"] for side in ("left", "right")))


def _prior_pairs(directory, sha):
    root = Path(directory).resolve()
    manifest = _pin(root / "manifest.json", sha)
    with _artifact(root, manifest, "items.jsonl").open("rb") as stream:
        return {
            _ends(PreparedWorkItem.model_validate_json(line).pair.model_dump()) for line in stream
        }


@dataclass(frozen=True)
class Features:
    name: str
    words: set
    anchors: dict
    stems: tuple
    unit_observed: bool


def _features(record, rules):
    raw = record["name"]
    anchors = defaultdict(set)
    spans = []
    for match in QUANTITY.finditer(raw):
        unit = rules.unit_factors.get(match.group("unit").casefold())
        value = match.group("number")
        # A thousands separator is ambiguous in this frame.
        decimal = value.replace(",", ".")
        if unit is None or len(decimal.partition(".")[2]) == 3:
            continue
        role, factor, _ = unit
        anchors[role].add(Decimal(decimal) * factor)
        spans.append((match.span(), role))
    for role, pattern, group in (
        ("model", EXPLICIT_MODEL, "code"),
        ("pack", PACK_COUNT, "count"),
    ):
        for match in pattern.finditer(raw):
            anchors[role].add(match.group(group).casefold())
            spans.append((match.span(group), role))
    unique = {role: next(iter(values)) for role, values in anchors.items() if len(values) == 1}
    stems = tuple(
        (role, normal(raw[:start] + " " + raw[end:]))
        for (start, end), role in spans
        if role in unique
    )
    return Features(
        name=normal(raw),
        words=tokens(raw),
        anchors=unique,
        stems=stems,
        unit_observed=any(
            row["field"] == "trusted_unit_name" and row["status"] == "observed"
            for row in record["evidence"]
        ),
    )


def _gate(a, b):
    return bool(
        a.anchors
        or b.anchors
        or a.unit_observed
        or b.unit_observed
        or max(len(a.words), len(b.words)) >= 3
    )


def _classify(a, b):
    common = a.anchors.keys() & b.anchors.keys()
    conflict = any(a.anchors[key] != b.anchors[key] for key in common)
    same_anchor = any(a.anchors[key] == b.anchors[key] for key in common)
    shared_words = sum(t.isalpha() and len(t) >= 3 for t in a.words & b.words)
    score = similarity(a.words, b.words)
    if a.name != b.name and score >= 0.45 and shared_words and conflict:
        return "hard_negative", "similar_names_explicit_variant_difference"
    if (
        a.name != b.name
        and 0.30 <= score < 0.85
        and shared_words >= 2
        and same_anchor
        and not conflict
    ):
        return "hard_positive", "different_names_shared_identity_signal"
    if (
        a.name == b.name
        and len(a.words) >= 3
        and (same_anchor or (len(a.words) >= 4 and a.unit_observed and b.unit_observed))
    ):
        return "strong_match", "same_specific_name_with_support"
    return None


def _load_sources(launch):
    workset = Path(launch["workset"]).resolve()
    wm = _pin(workset / "manifest.json", launch["workset_sha256"])
    plan = read(_artifact(workset, wm, "plan.json"))
    expansion = Path(launch["expansion"]).resolve()
    em = _pin(expansion / "manifest.json", wm["source_expansion_manifest_sha256"])
    prior = _prior_pairs(launch["prior_wave_source"], launch["prior_wave_sha256"])
    if "previous_deepseek_source" in launch:
        prior.update(
            _prior_pairs(launch["previous_deepseek_source"], launch["previous_deepseek_sha256"])
        )
    train, groups, blocked, known, bm25 = {}, {}, set(), set(), {}
    for assignment in plan["assignments"]:
        pair = assignment["pair"]["pair"]
        ends = _ends(pair)
        known.add(ends)
        if assignment["purpose"] != "train":
            blocked.update(ends)
            continue
        for side in ("left", "right"):
            ref = pair[side]
            key = ref["entity_id"]
            if (
                train.setdefault(key, ref) != ref
                or groups.setdefault(key, assignment["group_sha256"]) != assignment["group_sha256"]
            ):
                raise ValueError("Train reference or grouping drift")
        if assignment["selected"]:
            prior.add(ends)
        else:
            bm25[ends] = pair
    if train.keys() & blocked:
        raise ValueError("Train frame overlaps a protected split")
    bm25 = {ends: pair for ends, pair in bm25.items() if ends not in prior}
    source = expansion / "pair_bundles.jsonl"
    actual = hashlib.sha256()
    records = {}
    with source.open("rb") as stream:
        for line in stream:
            actual.update(line)
            bundle = json.loads(line)
            for side in ("left", "right"):
                row = bundle[side]
                key = row["entity_id"]
                if key in train:
                    if row["record_sha256"] != train[key]["record_sha256"]:
                        raise ValueError("Train record source mismatch")
                    if records.setdefault(key, row) != row:
                        raise ValueError("Train record evidence drift")
    if (
        actual.hexdigest() != em["artifacts"][source.name]["sha256"]
        or train.keys() != records.keys()
    ):
        raise ValueError("Train records do not match source")
    return train, groups, records, bm25, known | prior, prior, wm


def _extra_pairs(features, train, excluded):
    """Use bounded exact-name, role-stripped and rare-token blocks on train records."""
    blocks = defaultdict(list)
    word_frequency = Counter(word for f in features.values() for word in f.words if word.isalpha())
    for key in sorted(features):
        f = features[key]
        blocks[("name", f.name)].append(key)
        for role, stem in f.stems:
            if len(tokens(stem)) >= 2:
                blocks[("stem", role, stem)].append(key)
        rare = sorted(
            (
                word
                for word in f.words
                if word.isalpha() and len(word) >= 3 and 2 <= word_frequency[word] <= 120
            ),
            key=lambda word: (word_frequency[word], word),
        )[:4]
        if f.anchors:
            for word in rare:
                blocks[("rare", word)].append(key)
            for role, value in f.anchors.items():
                for word in rare:
                    blocks[("anchor", role, str(value), word)].append(key)
    seen = set()
    for block, keys in sorted(blocks.items()):
        if len(keys) < 2:
            continue
        keys = sorted(set(keys), key=lambda key: text_sha256(str(block) + key))[:36]
        for left, right in combinations(sorted(keys), 2):
            ends = (left, right)
            if (
                ends in excluded
                or ends in seen
                or train[left]["scope_id"] == train[right]["scope_id"]
            ):
                continue
            seen.add(ends)
            yield ends


def _make_item(ends, pair, train, records, *, anchor_snapshot_id):
    if pair is None:
        pair = PairReference(
            pair_id="deepseek-anchor-" + text_sha256(json.dumps(ends)),
            candidate_snapshot_id=anchor_snapshot_id,
            retrieval_policy_version="catalog_wave_offline_anchors.v1",
            left=ScopedRecordReference.model_validate(train[ends[0]]),
            right=ScopedRecordReference.model_validate(train[ends[1]]),
        )
    else:
        pair = PairReference.model_validate(pair)
    evidence = []
    for ref in (pair.left, pair.right):
        record = records[ref.entity_id]
        for src in record["evidence"]:
            field = src["field"]
            if field not in {"raw.name", "trusted_unit_name"}:
                continue
            value = src["value"]
            if src["record_sha256"] != ref.record_sha256 or value != (
                record["name"] if field == "raw.name" else record["trusted_unit_name"]
            ):
                raise ValueError("Candidate evidence differs from source")
            evidence.append(
                EvidenceText(
                    evidence_id=src["evidence_id"],
                    record=ref,
                    field=field,
                    status=src["status"],
                    text=value,
                    text_sha256=text_sha256(value) if value else None,
                )
            )
    return PreparedWorkItem(
        pair=pair, purpose="train", review_lane="assisted_review", evidence=tuple(evidence)
    )


def prepare(launch):
    root = Path(launch["source"]).resolve()
    partial = root.with_name(root.name + ".partial")
    if root.exists() or partial.exists():
        raise ValueError("Candidate output must be fresh")
    train, groups, records, bm25, excluded, prior, source = _load_sources(launch)
    rules = load_attribute_rules()
    features = {key: _features(value, rules) for key, value in records.items()}
    rng = random.Random(launch["seed"])
    quotas = launch["quotas"]
    anchor_snapshot_id = f"deepseek-silver-{sum(quotas.values())}-offline-anchors.v1"
    random_ends = set(rng.sample(sorted(bm25), quotas["random"]))
    frames = {key: [] for key in LANES}
    for ends in sorted(bm25):
        a, b = (features[key] for key in ends)
        if ends in random_ends:
            frames["random"].append((ends, "uniform_bm25_before_filter", "bm25_rrf"))
        elif (signal := _classify(a, b)) is not None:
            lane, reason = signal
            frames[lane].append((ends, reason, "bm25_rrf"))
    for ends in _extra_pairs(features, train, excluded):
        if (signal := _classify(*(features[key] for key in ends))) is not None:
            lane, reason = signal
            frames[lane].append((ends, reason, "offline_identity_anchor"))
    shortfall = {key: max(0, quotas[key] - len(frames[key])) for key in LANES}
    if any(shortfall.values()):
        print(
            json.dumps(
                {
                    "frame_population": {key: len(frames[key]) for key in LANES},
                    "shortfall": shortfall,
                }
            )
        )
        raise ValueError("Candidate frame lacks enough qualified hard pairs")
    selected = []
    for lane in LANES:
        candidates = frames[lane] if lane == "random" else rng.sample(frames[lane], quotas[lane])
        for ends, reason, channel in candidates:
            selected.append((lane, ends, reason, channel))
    rng.shuffle(selected)
    if len({ends for _, ends, _, _ in selected}) != sum(quotas.values()):
        raise ValueError("Candidate frame repeated an unordered pair")
    partial.mkdir(parents=True)
    selection = []
    with (partial / "items.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for lane, ends, reason, channel in selected:
            if ends in prior:
                raise ValueError("Candidate pair was previously assigned")
            item = _make_item(
                ends, bm25.get(ends), train, records, anchor_snapshot_id=anchor_snapshot_id
            )
            stream.write(item.model_dump_json() + "\n")
            population = len(bm25) if lane == "random" else len(frames[lane])
            selection.append(
                {
                    "pair_id": item.pair.pair_id,
                    "stratum": lane,
                    "reason": reason,
                    "retrieval_channel": channel,
                    "N": population,
                    "n": quotas[lane],
                    "inclusion_probability": quotas[lane] / population,
                    "passes_evidence_gate": _gate(*(features[key] for key in ends)),
                    "source_groups": sorted({groups[key] for key in ends}),
                }
            )
    atomic_json(partial / "selection.json", selection)
    with (partial / "targeted-frames.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for lane in LANES[1:]:
            for ends, reason, channel in frames[lane]:
                stream.write(
                    json.dumps([lane, ends, reason, channel], separators=(",", ":")) + "\n"
                )
    summary = {
        "schema_version": SCHEMA,
        "launch": launch,
        "source_expansion_sha256": source["source_expansion_manifest_sha256"],
        "prepared": len(selection),
        "stratum_selected": dict(Counter(row["stratum"] for row in selection)),
        "retrieval_channels": dict(Counter(row["retrieval_channel"] for row in selection)),
        "frame_population": {
            key: len(bm25) if key == "random" else len(frames[key]) for key in LANES
        },
        "filtered_before_api": sum(not row["passes_evidence_gate"] for row in selection),
        "first_500_strata": dict(Counter(row["stratum"] for row in selection[:500])),
        "previous_pair_overlap": 0,
        "protected_record_overlap": 0,
        "random_scope": "eligible_bm25_train_pairs_before_gate",
        "api_calls": 0,
        "artifacts": {path.name: digest_file(path) for path in partial.iterdir() if path.is_file()},
    }
    atomic_json(partial / "manifest.json", summary)
    os.rename(partial, root)
    return summary
