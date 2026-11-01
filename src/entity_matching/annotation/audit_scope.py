"""Scope features for offline audit strata; never a machine label gate."""

import json
import re
import unicodedata
from pathlib import Path
from typing import Literal

from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.lexical.contracts import Sha256

AUDIT_SCOPE_PIN = "2fbf070780ad239a172f7778f0d4b62ba1aa2ee4ab0720b618afad8652da9712"
POLICY_PATH = Path("configs/annotation/audit_scope.v1.json")


def load_audit_scope_policy():
    data = json.loads(POLICY_PATH.read_bytes())
    if (
        data.get("schema_version") != "audit_scope_policy.v1"
        or text_sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        != AUDIT_SCOPE_PIN
    ):
        raise ValueError("Audit scope policy drift")
    return data


class ScopeAssessment(AnnotationContract):
    eligibility: Literal["in_scope", "out_of_scope", "scope_review"]
    side_states: dict[Literal["left", "right"], str]
    rule_ids: tuple[str, ...]
    policy_sha256: Sha256


def norm(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value).strip().casefold())


def assess_scope(item, policy, pin):
    states = {}
    ids = []
    for side in ("left", "right"):
        name = norm(
            next(
                e.text
                for e in item.evidence
                if e.record == getattr(item.pair, side) and e.field == "raw.name"
            )
        )
        goods = any(re.search(p, name) for p in policy["goods_context_patterns"])
        if name in policy["scope_exact_services"] and not goods:
            state = "out_of_scope"
            rule = "scope_exact_service.v1"
        elif any(re.search(p, name) for p in policy["scope_review_patterns"]):
            state = "scope_review"
            rule = "scope_ambiguous_context.v1"
        elif goods:
            state = "in_scope"
            rule = "scope_goods_context.v1"
        else:
            state = "scope_review"
            rule = "scope_not_established.v1"
        states[side] = state
        ids.append(rule)
    eligibility = (
        "out_of_scope"
        if "out_of_scope" in states.values()
        else "scope_review"
        if "scope_review" in states.values()
        else "in_scope"
    )
    return ScopeAssessment(
        eligibility=eligibility, side_states=states, rule_ids=tuple(ids), policy_sha256=pin
    )
