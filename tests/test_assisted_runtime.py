import json
from decimal import Decimal

import pytest
from assisted_fixtures import decision, fake_config, fake_input, final, tool

from entity_matching.annotation.assisted_contracts import AssistedError, ExecutionPermit
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.legacy.assisted_runtime import run_assisted_pair
from entity_matching.annotation.model_provider import (
    DeepSeekProvider,
    ModelReply,
    OllamaProvider,
    ProviderError,
    ScriptedProvider,
    _NoRedirect,
)


def run(responses, **config):
    provider = ScriptedProvider(responses)
    return run_assisted_pair(fake_input(), fake_config(**config), provider), provider


def test_llm_then_agent_with_scoped_tool_and_correction():
    result, provider = run([decision("match"), tool(), final("non_match")])
    assert result.status == "review_ready"
    assert result.initial.label == "match"
    assert result.agent.label == "non_match"
    assert len(result.calls) == 3 and len(result.tools) == 1
    assert [r["model"] for r in provider.requests] == [
        "fabricated-annotator",
        "fabricated-agent",
        "fabricated-agent",
    ]
    sent = json.dumps(provider.requests)
    assert "fabricated-scope" not in sent and "fabricated-record" not in sent
    assert "Fabricated pen" in sent
    assert "expected_label" not in sent
    assert result.accounted_cost_usd == Decimal("0.000234")


def test_semantic_unknown_is_reviewable():
    result, _ = run([decision(), final()])
    assert result.status == "review_ready" and result.agent.label == "unknown"


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"label": "match"},
        final() | {"publish_gold": True},
        {"action": "tool", "tool": "shell", "evidence_id": None, "decision": None},
    ],
)
def test_invalid_agent_output_preserves_initial_without_final_label(bad):
    result, _ = run([decision("match"), bad])
    assert result.status == "failed" and result.reason == "invalid_output"
    assert result.initial.label == "match" and result.agent is None


def test_out_of_scope_tool_cannot_lookup_another_pair():
    result, _ = run([decision(), tool(evidence_id="outside-pair-private-id")])
    assert result.reason == "tool_denied" and result.tools == ()


def test_unit_tool_does_not_generate_identity_label():
    result, provider = run([decision(), tool("compare_units", None), final()])
    assert result.status == "review_ready"
    message = json.loads(provider.requests[-1]["messages"][-1]["content"])
    assert message["tool_result"] == {
        "comparison": "insufficient_trusted_units",
        "is_identity_label": False,
    }


@pytest.mark.parametrize(
    "config",
    [
        {"max_cost_usd": "0.00000001"},
        {"max_total_tokens": 128},
        {"max_request_bytes": 1024},
    ],
)
def test_preflight_budget_blocks_call(config):
    result, provider = run([decision()], **config)
    assert result.reason == "budget_exhausted" and provider.requests == []
    assert result.agent is None and result.initial is None


def test_tool_and_step_limits_are_enforced():
    result, provider = run([decision(), tool(), tool()], max_tool_calls=1)
    assert result.reason == "budget_exhausted" and len(provider.requests) == 3
    result, provider = run([decision(), tool()], max_agent_steps=1)
    assert result.reason == "step_limit" and len(provider.requests) == 2


def test_provider_failure_is_not_unknown_and_cost_not_zero():
    result, _ = run([ProviderError("secret-token raw-row contacts")])
    assert result.reason == "provider_error" and result.initial is None
    assert result.calls[0].input_tokens is None and result.calls[0].cost_usd is None
    assert result.accounted_cost_usd > 0
    assert "secret-token" not in result.model_dump_json()


def test_retry_is_bounded_and_keeps_uncertain_billing_reservation():
    result, provider = run([ProviderError("private"), decision(), final()], max_retries=1)
    assert result.status == "review_ready" and len(provider.requests) == 3
    assert result.accounted_cost_usd > sum(c.cost_usd or 0 for c in result.calls)


@pytest.mark.parametrize(
    "reply,reason",
    [
        (ModelReply("{}", "fake", 10, 5, "length"), "invalid_output"),
        (ModelReply(json.dumps(decision()), "fake", None, None), "step_limit"),
        (ModelReply(json.dumps(decision()), "fake", -1, 5), "usage_invalid"),
        (ModelReply(json.dumps(decision()), "fake", 10, 9000), "usage_invalid"),
    ],
)
def test_usage_and_truncation(reply, reason):
    responses = [reply, tool()]
    result, _ = run(responses, max_agent_steps=1)
    assert result.reason == reason


def test_missing_usage_remains_null():
    result, _ = run([ModelReply(json.dumps(decision()), "fake", None, None), final()])
    assert result.status == "review_ready"
    assert result.calls[0].cost_usd is None
    assert result.accounted_cost_usd > Decimal("0.000078")


def test_invalid_initial_evidence_does_not_reach_agent():
    result, provider = run([decision("match", ["E1"]), final()])
    assert result.reason == "invalid_output" and len(provider.requests) == 1
    assert result.initial is None


def test_business_cannot_use_fabricated_replay():
    item = fake_input().model_copy(update={"data_kind": "business"})
    provider = ScriptedProvider([decision()])
    with pytest.raises(AssistedError, match="permission is invalid"):
        run_assisted_pair(item, fake_config(), provider)
    assert not provider.requests


def test_purpose_and_permission_guard_before_any_model_call():
    item = fake_input()
    config = fake_config(
        provider="deepseek", annotator_model="deepseek-flash", agent_model="deepseek-flash"
    )
    provider = ScriptedProvider([])
    provider.name = "deepseek"
    with pytest.raises(AssistedError):
        run_assisted_pair(item, config, provider)
    permit = ExecutionPermit(
        config_sha256=contract_sha256(config),
        context_sha256=contract_sha256(item.context),
        input_sha256="0" * 64,
        provider="deepseek",
        allowed_fields=("raw.name", "trusted_unit_name"),
        approved_by="fabricated",
        approval_reference="fabricated-only",
    )
    with pytest.raises(AssistedError):
        run_assisted_pair(item, config, provider, permit=permit)
    assert not provider.requests


def test_elapsed_budget_stops_after_slow_provider():
    elapsed = [0]
    provider = ScriptedProvider([decision(), final()])
    original = provider.complete

    def slow(**kwargs):
        elapsed[0] += 200
        return original(**kwargs)

    provider.complete = slow
    result = run_assisted_pair(fake_input(), fake_config(), provider, clock=lambda: elapsed[0])
    assert result.reason == "deadline_exceeded" and len(provider.requests) == 1


def test_deepseek_transport_uses_json_non_thinking_and_never_saves_key(monkeypatch):
    requests = []
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fabricated-secret-not-a-real-key")

    def transport(url, payload, timeout, **kwargs):
        requests.append((url, payload, kwargs))
        return {
            "model": "deepseek-flash",
            "choices": [
                {
                    "message": {"content": "{}", "reasoning_content": "DO-NOT-STORE"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10},
        }

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    reply = DeepSeekProvider().complete(
        model="deepseek-flash", messages=[], max_tokens=128, timeout=5
    )
    assert reply.input_tokens == 20
    assert requests[0][0] == "https://api.deepseek.com/chat/completions"
    assert requests[0][1]["thinking"] == {"type": "disabled"}
    assert requests[0][1]["response_format"] == {"type": "json_object"}
    assert "DO-NOT-STORE" not in repr(reply)


def test_provider_errors_do_not_expose_keys_or_response(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(ProviderError):
        DeepSeekProvider().complete(model="deepseek-flash", messages=[], max_tokens=128, timeout=5)
    with pytest.raises(ProviderError):
        _NoRedirect().redirect_request(None, None, 302, None, None, "https://private.invalid")


def test_ollama_is_loopback_json_and_reports_usage(monkeypatch):
    requests = []

    def transport(url, payload, timeout, **kwargs):
        requests.append((url, payload))
        return {
            "model": "qwen3:4b",
            "message": {"content": "{}"},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 12,
            "eval_count": 5,
        }

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    reply = OllamaProvider().complete(model="qwen3:4b", messages=[], max_tokens=128, timeout=5)
    assert requests[0][0] == "http://127.0.0.1:11434/api/chat"
    assert requests[0][1]["stream"] is False
    assert reply.output_tokens == 5
    with pytest.raises(ProviderError):
        OllamaProvider().complete(model="fake:cloud", messages=[], max_tokens=128, timeout=5)
