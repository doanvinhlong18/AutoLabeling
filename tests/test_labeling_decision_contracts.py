"""Fabricated SYS-01 probes: source identity is hard, semantic verification is separate."""

import json

import pytest
from pydantic import ValidationError
from test_labeling_compact import fixture_batch

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import EvidenceValidationError
from entity_matching.annotation.labeling_contracts import (
    SourceLabelingConfig,
    parse_labeling_config,
    parse_labeling_result,
)
from entity_matching.annotation.labeling_decision_contracts import (
    ReviewerAdvisory,
    SourceDecision,
    SourceLabelingResult,
)
from entity_matching.annotation.labeling_decision_policy import (
    DECISION_POLICY_PIN,
    POLICY_PATH,
    decision_policy_prompt,
    load_decision_policy,
    validate_decision_checkpoint,
    verify_source_decision,
)
from entity_matching.annotation.labeling_pipeline import LabelingPipelineError, write_labeling_setup


def decision(label="non_match", left="500 g", right="700 g", role="mass"):
    values = {
        "label": label,
        "reason_code": {
            "match": "identity_supported",
            "non_match": "identity_conflict",
            "unknown": "insufficient_evidence",
        }[label],
        "evidence_ids": ["L0", "R0"],
    }
    if label == "unknown":
        values["unknown_cause"] = "missing_identity"
    if label == "non_match":
        values["discriminator"] = [
            {"source": "L0", "role": role, "quote": left},
            {"source": "R0", "role": role, "quote": right},
        ]
    return SourceDecision.model_validate_json(json.dumps(values))


def completed(item, proposal, **changes):
    return SourceLabelingResult(
        item_sha256=contract_sha256(item),
        execution_status="complete",
        proposal=proposal,
        verification=verify_source_decision(proposal, item, DECISION_POLICY_PIN),
        chosen_machine_label=proposal.label,
        **changes,
    )


@pytest.mark.parametrize("label", ["match", "non_match", "unknown"])
def test_unverified_never_mutates_semantic_label_or_creates_agent(label):
    item = fixture_batch("🧪 ABC 500 g", "🧪 ABC 700 g").items[0]
    result = completed(item, decision(label))
    assert result.chosen_machine_label == label
    assert "profile_unsupported" in result.verification.unverified
    assert not result.verification.label_truth_verified
    assert result.reviewer is None and result.reviewer_status == "not_requested"
    assert result.human_review_status == "not_reviewed"
    assert not result.gold_approved and result.release_status == "not_released"
    assert parse_labeling_result(result.model_dump_json()) == result
    assert validate_decision_checkpoint(result, item, DECISION_POLICY_PIN) == result


@pytest.mark.parametrize(
    "a,b,role,contradictions",
    [
        ("500 g", "0,5 kg", "mass", ("equal_discriminator_values",)),
        ("0,5 mm", "0,7 mm", "tip_size", ()),
        ("AX500", "AX700", "manufacturer_model", ()),
        ("x6", "x12", "pack_count", ()),
        ("500 g", "700 ml", "mass", ("incompatible_quantity_dimension",)),
        ("ABC", "abc", "brand", ("equal_discriminator_values",)),
    ],
)
def test_arithmetic_flags_are_separate_from_source_and_truth(a, b, role, contradictions):
    item = fixture_batch("🧪 Item " + a, "🧪 Item " + b).items[0]
    result = completed(item, decision(left=a, right=b, role=role))
    assert result.verification.semantic_contradictions == contradictions
    assert result.chosen_machine_label == "non_match"
    assert all(not c.role_verified for c in result.verification.discriminator_claims)
    claim = result.verification.discriminator_claims[0]
    assert claim.span.start == len("🧪 Item ")  # Unicode code points, not UTF-8 bytes.


def test_non_match_only_serializes_two_relevant_claims():
    proposal = decision()
    assert "attributes" not in proposal.model_dump()
    assert "explanation" not in proposal.model_dump()
    assert "confidence" not in proposal.model_dump()
    assert len(proposal.discriminator) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"discriminator": None},
        {"reason_code": "identity_supported"},
        {"unknown_cause": "insufficient_evidence"},
        {"evidence_ids": ["L0", "L1"]},
        {"evidence_ids": ["L0", "R0", "R0"]},
        {"explanation": "forbidden prose"},
        {"confidence": 99},
    ],
)
def test_invalid_wire_shape_rejected(change):
    with pytest.raises(ValidationError):
        SourceDecision.model_validate(decision().model_dump() | change)


@pytest.mark.parametrize("bad", ["missing_identity", "verifier_gap", "unsupported_profile"])
def test_unknown_cause_is_model_reported_not_a_controller_gap(bad):
    data = decision("unknown").model_dump() | {"unknown_cause": bad}
    if bad == "missing_identity":
        assert SourceDecision.model_validate(data).unknown_cause == bad
    else:
        with pytest.raises(ValidationError):
            SourceDecision.model_validate(data)


@pytest.mark.parametrize(
    "case", ["missing_quote", "repeated_quote", "source_hash", "tenant", "unit_status"]
)
def test_source_tampering_is_hard_error_without_leaking_payload(case):
    item = fixture_batch("PRIVATE SAMPLE 500 g", "PRIVATE SAMPLE 700 g").items[0]
    proposal = decision()
    if case == "missing_quote":
        proposal = decision(left="999 g")
    elif case == "repeated_quote":
        item = fixture_batch("PRIVATE SAMPLE 500 g 500 g", "PRIVATE SAMPLE 700 g").items[0]
    else:
        evidence = list(item.evidence)
        if case == "source_hash":
            evidence[0] = evidence[0].model_copy(update={"text_sha256": "0" * 64})
        elif case == "tenant":
            evidence[0] = evidence[0].model_copy(update={"record": item.pair.right})
        else:
            unit_index = next(i for i, e in enumerate(evidence) if e.field == "trusted_unit_name")
            evidence[unit_index] = evidence[unit_index].model_copy(
                update={"status": "missing", "text": None, "text_sha256": None}
            )
            proposal = SourceDecision.model_validate(
                proposal.model_dump() | {"evidence_ids": ("L0", "R0", "L1")}
            )
        item = item.model_copy(update={"evidence": tuple(evidence)})
    with pytest.raises(EvidenceValidationError) as error:
        verify_source_decision(proposal, item, DECISION_POLICY_PIN)
    assert "PRIVATE" not in str(error.value) and "999" not in str(error.value)


@pytest.mark.parametrize(
    "change",
    [
        {"chosen_machine_label": "unknown"},
        {"gold_approved": True},
        {"human_review_status": "reviewed"},
        {"release_status": "released"},
        {"reviewer_status": "completed"},
        {"error_code": "source_invalid"},
    ],
)
def test_result_cannot_invent_review_or_change_label(change):
    item = fixture_batch("X500 g", "X700 g").items[0]
    with pytest.raises(ValidationError):
        SourceLabelingResult.model_validate(completed(item, decision()).model_dump() | change)


def test_agent_challenge_is_advisory_not_a_replacement_label():
    item = fixture_batch("500 g", "700 g").items[0]
    result = completed(
        item,
        decision(),
        reviewer_status="completed",
        reviewer=ReviewerAdvisory(
            action="challenge",
            suggested_label="unknown",
            issue_code="discriminator_issue",
            refs=("L0", "R0"),
        ),
    )
    assert (
        result.chosen_machine_label == "non_match" and result.reviewer.suggested_label == "unknown"
    )
    assert validate_decision_checkpoint(result, item, DECISION_POLICY_PIN) == result
    with pytest.raises(ValidationError):
        ReviewerAdvisory(action="keep", suggested_label="match")


def test_resume_recomputes_checks_not_just_embedded_hashes():
    item = fixture_batch("500 g", "0,5 kg").items[0]
    result = completed(item, decision(right="0,5 kg"))
    edited = result.model_copy(
        update={
            "verification": result.verification.model_copy(update={"semantic_contradictions": ()})
        }
    )
    with pytest.raises(EvidenceValidationError, match="checkpoint verification failed"):
        validate_decision_checkpoint(edited, item, DECISION_POLICY_PIN)
    with pytest.raises(EvidenceValidationError):
        validate_decision_checkpoint(
            result, item.model_copy(update={"purpose": "held_out"}), DECISION_POLICY_PIN
        )


def test_policy_pins_are_portable_and_tampering_is_rejected(tmp_path):
    policy = load_decision_policy(DECISION_POLICY_PIN)
    path = tmp_path / "policy.json"
    path.write_bytes(POLICY_PATH.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert load_decision_policy(DECISION_POLICY_PIN, path) == policy
    path.write_text(json.dumps(policy | {"identity_level": "family"}), encoding="utf-8")
    with pytest.raises(ValueError, match="policy binding failed"):
        load_decision_policy(DECISION_POLICY_PIN, path)
    assert decision_policy_prompt(policy, "unsupported") == decision_policy_prompt(policy)
    assert "Thread system" in decision_policy_prompt(policy, "pipe")
    assert "Thread system" not in decision_policy_prompt(policy, "beverage")


def test_v5_parse_does_not_silently_dispatch_through_legacy_runtime(tmp_path):
    config = SourceLabelingConfig(provider="fixture", decision_policy_sha256=DECISION_POLICY_PIN)
    assert parse_labeling_config(config.model_dump_json()) == config
    assert config.reviewer_mode == "off" and config.agent_model == config.annotator_model
    with pytest.raises(LabelingPipelineError):
        write_labeling_setup(tmp_path / "must-not-launch", fixture_batch(), config)
    assert not (tmp_path / "must-not-launch").exists()
