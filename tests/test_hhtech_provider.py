import json

import pytest
from typer.testing import CliRunner

from entity_matching.annotation.model_provider import HHTechProvider, ModelReply, ProviderError
from entity_matching.cli import app


def envelope(content='{"ok":true}', **changes):
    return {
        "model": "claude-sonnet-5-5",
        "content": [{"type": "text", "text": content}],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 20, "output_tokens": 10},
        **changes,
    }


def call():
    return HHTechProvider().complete(
        model="claude-sonnet-5-5",
        messages=[
            {"role": "system", "content": "Fabricated policy"},
            {"role": "user", "content": "Fabricated pair"},
        ],
        max_tokens=128,
        timeout=5,
    )


def test_gateway_maps_system_auth_text_and_usage(monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-credential")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus-credential")
    requests = []

    def transport(url, payload, timeout, **kwargs):
        requests.append((url, payload, timeout, kwargs))
        return envelope()

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    reply = call()
    url, payload, timeout, kwargs = requests[0]
    assert url == "https://hhtechapi.net/v1/messages" and timeout == 5
    assert kwargs["extra_headers"] == {
        "x-api-key": "fabricated-credential",
        "anthropic-version": "2023-06-01",
    }
    assert payload["system"] == "Fabricated policy"
    assert payload["messages"] == [{"role": "user", "content": "Fabricated pair"}]
    assert "fabricated-credential" not in json.dumps(payload) + repr(reply)
    assert "temperature" not in payload and "response_format" not in payload
    assert reply.finish_reason == "stop" and reply.input_tokens == 20


@pytest.mark.parametrize("key", [None, "", "   "])
def test_missing_key_never_calls_network(monkeypatch, key):
    monkeypatch.delenv("API_KEY_LLM", raising=False)
    if key is not None:
        monkeypatch.setenv("API_KEY_LLM", key)
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **kw: pytest.fail("Network must not be called"),
    )
    with pytest.raises(ProviderError):
        call()


@pytest.mark.parametrize(
    "response",
    [
        {},
        envelope(content=[]),
        envelope(content=[{"type": "thinking", "thinking": "private-fabricated"}]),
        envelope(content=[{"type": "tool_use", "input": {}}]),
        envelope(content=[{"type": "text", "text": None}]),
        envelope(usage={"input_tokens": -1}),
        envelope(usage={"input_tokens": True}),
    ],
)
def test_malformed_response_is_sanitized(monkeypatch, response):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-credential")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus-credential")
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json", lambda *a, **kw: response
    )
    with pytest.raises(ProviderError) as error:
        call()
    assert str(error.value) == "Gateway response could not be read"


def test_stop_and_unknown_cache_accounting(monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-credential")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus-credential")
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **kw: envelope(
            stop_reason="max_tokens",
            usage={"input_tokens": 20, "output_tokens": 10, "cache_read_input_tokens": 30},
        ),
    )
    reply = call()
    assert reply.finish_reason == "incomplete"
    assert reply.input_tokens is reply.output_tokens is None


def test_offline_smoke_never_calls_provider(monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-credential")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus-credential")
    monkeypatch.setattr(HHTechProvider, "complete", lambda *a, **kw: pytest.fail("No calls"))
    result = CliRunner().invoke(app, ["smoke-hhtech"])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "mode": "offline",
        "credential_available": True,
        "calls": 0,
    }
    assert "fabricated-credential" not in result.output


@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "claude-opus-5-5"])
def test_live_smoke_one_call_without_raw_output(monkeypatch, model):
    calls = []

    def complete(self, **kwargs):
        calls.append(kwargs)
        return ModelReply('{"ok":true}', model, 10, 5)

    monkeypatch.setattr(HHTechProvider, "complete", complete)
    result = CliRunner().invoke(app, ["smoke-hhtech", "--live", "--model", model])
    assert result.exit_code == 0 and len(calls) == 1
    assert calls[0]["model"] == model and calls[0]["max_tokens"] == 128
    assert json.loads(result.stdout)["matching_quality"] == "NOT_EVALUATED"
    assert '{"ok":true}' not in result.stdout


def test_smoke_failure_does_not_echo_response_or_retry(monkeypatch):
    calls = []

    def complete(self, **kwargs):
        calls.append(kwargs)
        raise ProviderError("fabricated-secret-and-raw-response")

    monkeypatch.setattr(HHTechProvider, "complete", complete)
    result = CliRunner().invoke(app, ["smoke-hhtech", "--live"])
    assert result.exit_code == 1 and len(calls) == 1
    assert "fabricated-secret-and-raw-response" not in result.output


def test_unlisted_model_is_rejected_before_network(monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-credential")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus-credential")
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **kw: pytest.fail("No request for unlisted model"),
    )
    with pytest.raises(ProviderError):
        HHTechProvider().complete(model="unlisted", messages=[], max_tokens=128, timeout=5)


def test_smoke_only_exposes_numeric_http_status(monkeypatch):
    def complete(self, **kwargs):
        raise ProviderError("fabricated-private-response", status_code=401)

    monkeypatch.setattr(HHTechProvider, "complete", complete)
    result = CliRunner().invoke(app, ["smoke-hhtech", "--live"])
    assert result.exit_code == 1 and "HTTP status: 401" in result.output
    assert "fabricated-private-response" not in result.output
