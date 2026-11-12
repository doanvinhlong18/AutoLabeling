"""Deterministic, label-free pair hardness signals from immutable catalog records."""

import hashlib
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from entity_matching.annotation.attribute_tools import (
    EXPLICIT_MODEL,
    MODEL_CANDIDATE,
    PACK,
    PACK_COUNT,
    QUANTITY,
)

FEATURE_VERSION = "candidate_hardness_features.v1"
CHANNELS = ("accent_preserving", "accent_folded", "semantic")


def folded(text: str) -> str:
    text = text.lower().replace("đ", "d")
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(character)
    )


def tokens(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+", folded(text)))


def similarity(left: set, right: set) -> float:
    return len(left & right) / len(left | right) if left or right else 0.0


def signature(name: str, unit: str | None, rules) -> dict:
    normalized = " ".join(tokens(name))
    quantities = set()
    for match in QUANTITY.finditer(name):
        factor = rules.unit_factors.get(folded(match.group("unit")))
        if factor:
            try:
                number = Decimal(match.group("number").replace(",", ".")) * factor[1]
                quantities.add((factor[0], str(number.normalize()), factor[2]))
            except InvalidOperation:
                pass
    models = {folded(match.group("code")) for match in EXPLICIT_MODEL.finditer(name)}
    candidates = {match.group() for match in MODEL_CANDIDATE.finditer(name)}
    packs = {int(match.group("count")) for match in PACK.finditer(name)}
    packs.update(int(match.group("count")) for match in PACK_COUNT.finditer(name))
    trusted_unit = (
        rules.unit_aliases.get(unicodedata.normalize("NFC", unit).strip().casefold())
        if unit
        else None
    )
    quantity = next(iter(quantities)) if len(quantities) == 1 else None
    model = (
        next(iter(models))
        if len(models) == 1 and not candidates - {model.upper() for model in models}
        else None
    )
    pack = next(iter(packs)) if len(packs) == 1 else None
    return {
        "name": normalized,
        "tokens": tokens(name),
        "quantity": quantity,
        "model": model,
        "pack": pack,
        "unit": trusted_unit,
        "quantity_ambiguous": len(quantities) > 1,
        "model_ambiguous": len(models) > 1
        or bool(candidates - {value.upper() for value in models}),
        "pack_ambiguous": len(packs) > 1,
    }


def relation(left, right, ambiguous=False) -> str:
    if ambiguous or left is None or right is None:
        return "unavailable"
    return "equal" if left == right else "conflict"


def pair_features(left: dict, right: dict, directions: list[dict]) -> tuple[str, dict, str | None]:
    left_tokens, right_tokens = set(left["tokens"]), set(right["tokens"])
    jaccard = similarity(left_tokens, right_tokens)

    def trigrams(value):
        return {value[index : index + 3] for index in range(max(0, len(value) - 2))}

    char_similarity = similarity(trigrams(left["name"]), trigrams(right["name"]))
    relations = {
        key: relation(
            left[key],
            right[key],
            left.get(key + "_ambiguous", False) or right.get(key + "_ambiguous", False),
        )
        for key in ("quantity", "model", "pack", "unit")
    }
    ranks = {
        channel: min(
            (
                direction["channels"][channel]["rank"]
                for direction in directions
                if channel in direction["channels"]
            ),
            default=None,
        )
        for channel in CHANNELS
    }
    rrf_rank = min(direction["raw_rank"] for direction in directions)
    anchored = left["unit"] is not None or any(
        left[key] is not None for key in ("quantity", "model", "pack")
    )
    strict = (
        left["name"] == right["name"]
        and len(left["tokens"]) >= 3
        and anchored
        and all(left[key] == right[key] for key in ("quantity", "model", "pack", "unit"))
        and not any(
            left.get(key + "_ambiguous", False) or right.get(key + "_ambiguous", False)
            for key in ("quantity", "model", "pack")
        )
    )
    cluster = (
        hashlib.sha256(
            json.dumps(
                [left[key] for key in ("name", "quantity", "model", "pack", "unit")],
                sort_keys=True,
                ensure_ascii=True,
            ).encode()
        ).hexdigest()
        if strict
        else None
    )
    conflict = any(value == "conflict" for value in relations.values())
    if strict:
        bucket = "exact_signature_control"
    elif (jaccard >= 0.75 or char_similarity >= 0.85) and conflict:
        bucket = "lexical_collision"
    elif ranks["semantic"] is not None and ranks["semantic"] <= 30 and jaccard < 0.50:
        bucket = "semantic_bridge"
    elif any(
        rank is not None
        and rank <= 20
        and any(
            ranks[other] is None or ranks[other] > 100 for other in CHANNELS if other != channel
        )
        for channel, rank in ranks.items()
    ):
        bucket = "channel_disagreement"
    elif (
        left["name"] != right["name"]
        and sum(rank is not None for rank in ranks.values()) >= 2
        and 0.40 <= jaccard < 0.80
    ):
        bucket = "hybrid_consensus_nonexact"
    elif 30 <= rrf_rank <= 150 or any(
        rank is not None and 30 <= rank <= 100 for rank in ranks.values()
    ):
        bucket = "mid_rank_boundary"
    else:
        bucket = "coverage_control"
    features = {
        "token_jaccard_band": int(jaccard * 10),
        "char_trigram_band": int(char_similarity * 10),
        "exact_normalized_name": left["name"] == right["name"],
        "relations": relations,
        "channel_presence": {channel: ranks[channel] is not None for channel in CHANNELS},
        "raw_rank_bands": {
            channel: (rank // 10 if rank is not None else None) for channel, rank in ranks.items()
        },
        "rrf_rank_band": rrf_rank // 10,
        "rrf_score": round(max(-direction.get("score", 0.0) for direction in directions), 8),
        "rank_gap_band": (
            max(rank for rank in ranks.values() if rank is not None)
            - min(rank for rank in ranks.values() if rank is not None)
        )
        // 10,
    }
    return bucket, features, cluster
