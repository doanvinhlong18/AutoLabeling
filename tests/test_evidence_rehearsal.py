import json

import pytest

from entity_matching.annotation.attribute_tools import ConsistencyPolicy
from entity_matching.annotation.contracts import VersionedReference
from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
from entity_matching.annotation.evidence_rehearsal import (
    FixtureReply,
    FixtureTape,
    RehearsalLimits,
    rehearse_labeler,
)
from entity_matching.lexical.contracts import ScopedRecordReference

GUIDELINE = "Fabricated policy: insufficient identity evidence requires unknown."


def setup():
    evidence = tuple(
        EvidenceText(
            evidence_id="private-source-" + side,
            record=ScopedRecordReference(
                entity_id="fabricated-private-record-" + side,
                scope_id="fabricated-private-company-" + side,
                record_sha256=side * 64,
            ),
            field="raw.name",
            status="observed",
            text="🧪 mẫu 500 g",
            text_sha256=text_sha256("🧪 mẫu 500 g"),
        )
        for side in ("a", "b")
    )
    policy = ConsistencyPolicy(
        reference=VersionedReference(version="fabricated-policy.v1", sha256=text_sha256(GUIDELINE)),
        discriminators=("mass",),
        required_for_match=("manufacturer_model",),
    )
    proposal = {
        "left": [],
        "right": [],
        "comparisons": [],
        "decision": {
            "label": "unknown",
            "reason_codes": ["insufficient_evidence"],
            "evidence_ids": ["left:raw.name", "right:raw.name"],
            "explanation": "Fabricated example lacks identity evidence.",
        },
    }
    return evidence, policy, proposal


def reply(content, **kwargs):
    return FixtureReply(
        content=content if isinstance(content, str) else json.dumps(content),
        input_tokens=20,
        output_tokens=30,
        **kwargs,
    )


def run(tape, **kwargs):
    evidence, policy, _ = setup()
    return rehearse_labeler(evidence, policy, tape, policy_text=GUIDELINE, **kwargs)


def test_unknown_is_complete_once_and_never_gold_or_retry():
    evidence, _, proposal = setup()
    tape = FixtureTape((reply(proposal), reply(proposal)))
    result = run(tape)
    assert result.status == "complete"
    assert result.analysis.decision.label == "unknown"
    assert result.analysis.decision.evidence_ids == tuple(e.evidence_id for e in evidence)
    assert len(tape.requests) == len(result.attempts) == 1
    assert result.cost_usd is None and result.label_truth_verified is False
    payload = json.loads(tape.requests[0])
    assert payload["guideline"] == GUIDELINE
    assert payload["deterministic_facts"]["left"]
    assert "private-company" not in tape.requests[0]
    assert "private-record" not in tape.requests[0]
    assert "private-source" not in tape.requests[0]


@pytest.mark.parametrize("first", ["secret invalid raw output", '{"left":42}'])
def test_schema_repair_has_fixed_diagnostic_and_separate_hashes(first):
    _, _, proposal = setup()
    tape = FixtureTape((reply(first), reply(proposal)))
    result = run(tape)
    assert result.status == "complete"
    assert [a.outcome for a in result.attempts] == ["schema_invalid", "accepted"]
    assert first not in tape.requests[1]
    assert json.loads(tape.requests[1])["repair_code"] == "schema_invalid"
    assert first not in result.model_dump_json()
    assert result.attempts[0].response_sha256 != result.attempts[1].response_sha256


def test_repeated_invalid_output_fails_without_semantic_unknown():
    tape = FixtureTape((reply("bad"), reply("bad"), reply("bad")))
    result = run(tape)
    assert result.status == "failed" and result.reason == "repair_exhausted"
    assert result.analysis is None and len(tape.requests) == 2


def test_truncation_consumes_same_repair_allowance():
    _, _, proposal = setup()
    tape = FixtureTape((reply("{}", finish_reason="length"), reply(proposal)))
    result = run(tape)
    assert result.status == "complete"
    assert result.attempts[0].outcome == "output_truncated"


@pytest.mark.parametrize("change", ["unknown_alias", "wrong_span", "wrong_hash"])
def test_source_violation_is_blocked_without_retry(change):
    evidence, _, proposal = setup()
    if change == "unknown_alias":
        proposal["decision"]["evidence_ids"][0] = "other:raw.name"
    else:
        proposal["left"] = [
            {
                "name": "mass",
                "status": "observed",
                "value": "500 g",
                "spans": [
                    {
                        "evidence_id": "left:raw.name",
                        "text_sha256": "c" * 64
                        if change == "wrong_hash"
                        else evidence[0].text_sha256,
                        "start": 0 if change == "wrong_span" else 6,
                        "end": 11,
                    }
                ],
            }
        ]
    tape = FixtureTape((reply(proposal), reply(proposal)))
    result = run(tape)
    assert result.status == "blocked" and result.reason == "source_invalid"
    assert len(tape.requests) == 1 and result.analysis is None


@pytest.mark.parametrize("setting", [{"max_calls": 1}, {"max_retries": 0}])
def test_call_limit_also_applies_to_repair(setting):
    tape = FixtureTape((reply("bad"), reply("bad")))
    result = run(tape, limits=RehearsalLimits(**setting))
    assert result.reason == "repair_exhausted" and len(tape.requests) == 1


@pytest.mark.parametrize("setting", [{"max_total_tokens": 1}, {"max_request_bytes": 1}])
def test_budget_blocks_before_consuming_reply(setting):
    tape = FixtureTape((reply("bad"),))
    result = run(tape, limits=RehearsalLimits(**setting))
    assert result.reason == "budget_exhausted" and not tape.requests


def test_usage_and_deadline_fail_without_retry():
    tape = FixtureTape((FixtureReply(content="bad", input_tokens=999999, output_tokens=2),))
    assert run(tape).reason == "usage_invalid"
    assert len(tape.requests) == 1
    ticks = iter([0, 0, 31])
    tape = FixtureTape((reply("bad"),))
    result = run(tape, clock=lambda: next(ticks))
    assert result.reason == "deadline_exceeded" and len(tape.requests) == 1


def test_boundary_rejects_provider_business_scope_and_policy_hash_before_requests():
    assert run(object()).reason == "fixture_tape_required"
    evidence, policy, _ = setup()
    bad = evidence[0].model_copy(update={"text_sha256": "f" * 64})
    tape = FixtureTape(())
    result = rehearse_labeler((bad, evidence[1]), policy, tape, policy_text=GUIDELINE)
    assert result.reason == "preflight_invalid"
    altered = evidence[0].model_copy(
        update={"record": evidence[0].record.model_copy(update={"scope_id": "business-scope"})}
    )
    result = rehearse_labeler((altered, evidence[1]), policy, tape, policy_text=GUIDELINE)
    assert result.reason == "preflight_invalid"
    result = rehearse_labeler(evidence, policy, tape, policy_text="wrong policy")
    assert result.reason == "preflight_invalid" and not tape.requests


def mass_proposal(evidence, proposal):
    for side, source in zip(("left", "right"), evidence, strict=True):
        start = source.text.index(" g") - 3
        proposal[side] = [
            {
                "name": "mass",
                "status": "observed",
                "value": "500 g",
                "spans": [
                    {
                        "evidence_id": side + ":raw.name",
                        "text_sha256": source.text_sha256,
                        "start": start,
                        "end": start + 5,
                    }
                ],
            }
        ]
    proposal["comparisons"] = [{"attribute": "mass", "relation": "equal"}]
    return proposal


def test_exact_unicode_span_and_deterministic_validation_survive_alias_binding():
    evidence, _, proposal = setup()
    tape = FixtureTape((reply(mass_proposal(evidence, proposal)),))
    result = run(tape)
    assert result.status == "complete" and result.validation.level == "pass"
    fact = result.analysis.left.facts[0]
    assert fact.spans[0].start == 6  # Emoji is one code point, not UTF-16 units.
    assert fact.spans[0].evidence_id == evidence[0].evidence_id
    assert result.validation.label_truth_verified is False
    assert run(tape).reason == "fixture_already_consumed"


def test_policy_conflict_is_not_repaired_or_silently_relabelled():
    evidence, policy, proposal = setup()
    text = "🧪 mẫu 600 g"
    evidence = (
        evidence[0],
        evidence[1].model_copy(update={"text": text, "text_sha256": text_sha256(text)}),
    )
    mass_proposal(evidence, proposal)
    proposal["right"][0]["value"] = "600 g"
    proposal["decision"]["label"] = "match"
    proposal["decision"]["reason_codes"] = ["identity_supported"]
    policy = policy.model_copy(update={"approval_reference": "fabricated-backend-approval"})
    tape = FixtureTape((reply(proposal),))
    result = rehearse_labeler(evidence, policy, tape, policy_text=GUIDELINE)
    assert result.reason == "policy_review_required"
    assert result.status == "blocked" and result.analysis.decision.label == "match"
    assert result.validation.level == "policy_block" and len(tape.requests) == 1


def test_shared_token_budget_can_block_repair_after_first_attempt():
    first_tape = FixtureTape((reply("bad"),))
    run(first_tape, limits=RehearsalLimits(max_calls=1))
    reservation = len(first_tape.requests[0].encode("utf-8")) + 512 + 4000
    tape = FixtureTape((reply("bad"), reply("bad")))
    result = run(tape, limits=RehearsalLimits(max_total_tokens=reservation))
    assert result.reason == "budget_exhausted" and len(tape.requests) == 1
    assert len(result.attempts) == 1
