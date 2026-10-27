import json

import pytest
from assisted_fixtures import decision, fake_config, fake_input, final, tool
from pydantic import ValidationError

from entity_matching.annotation.assisted_contracts import (
    AgentAction,
    AssistedError,
    AssistedInput,
    Decision,
    validate_decision,
)


def test_fabricated_input_and_explicit_config():
    item = fake_input()
    assert item.context.purpose == "development"
    assert list(item.aliases()) == ["E1", "E2", "E3"]
    assert fake_config().provider == "scripted"


@pytest.mark.parametrize("purpose", ["train", "held_out"])
def test_pilot_rejects_other_purposes(purpose):
    payload = fake_input().model_dump(mode="json")
    payload["context"]["purpose"] = purpose
    with pytest.raises(ValidationError):
        AssistedInput.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("mutation", ["hash", "missing", "extra", "untrusted_value", "lineage"])
def test_source_bindings(mutation):
    payload = fake_input().model_dump(mode="json")
    if mutation == "hash":
        payload["guideline"] += "changed"
    elif mutation == "missing":
        payload["evidence"].pop()
    elif mutation == "extra":
        payload["expected_label"] = "match"
    elif mutation == "lineage":
        payload["task"]["pair"]["candidate_snapshot_id"] = "different"
    else:
        payload["evidence"][-1]["value"] = "private-untrusted-value"
    with pytest.raises(ValidationError):
        AssistedInput.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("label", ["match", "non_match", "unknown"])
def test_explicit_decisions(label):
    validate_decision(fake_input(), Decision.model_validate_json(json.dumps(decision(label))))


@pytest.mark.parametrize("aliases", [["E1"], ["E1", "E99"], ["E1", "E2", "E3"]])
def test_resolved_label_requires_observed_evidence_of_both_sides(aliases):
    proposal = Decision.model_validate_json(json.dumps(decision("match", aliases)))
    with pytest.raises(AssistedError):
        validate_decision(fake_input(), proposal)


def test_unknown_may_cite_untrusted_reference_without_value():
    validate_decision(
        fake_input(),
        Decision.model_validate_json(json.dumps(decision("unknown", ["E1", "E2", "E3"]))),
    )


@pytest.mark.parametrize(
    "payload",
    [
        final() | {"tool": "get_evidence"},
        tool() | {"decision": decision()},
        tool("compare_units", "E1"),
        tool("shell", None),
        final() | {"approved_gold": True},
    ],
)
def test_agent_action_cannot_extend_tools_or_publish(payload):
    with pytest.raises(ValidationError):
        AgentAction.model_validate_json(json.dumps(payload))


def test_unknown_is_not_default_or_negative():
    payload = decision()
    del payload["label"]
    with pytest.raises(ValidationError):
        Decision.model_validate_json(json.dumps(payload))
    payload = decision("non_match") | {"reason_codes": ["insufficient_evidence"]}
    with pytest.raises(ValidationError):
        Decision.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    "field,value",
    [
        ("max_agent_steps", 0),
        ("max_retries", 3),
        ("max_cost_usd", "NaN"),
        ("input_usd_per_million", "-1"),
        ("max_output_tokens", 0),
    ],
)
def test_budget_config_is_explicit_and_bounded(field, value):
    with pytest.raises(ValidationError):
        fake_config(**{field: value})
