import json

import pytest
from assisted_fixtures import decision, fake_config, fake_input, final, tool
from typer.testing import CliRunner

from entity_matching.annotation.assisted_contracts import AssistedError, ExecutionPermit
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.legacy.assisted_io import AssistedBatch, load_assisted_run
from entity_matching.annotation.legacy.assisted_runtime import run_assisted_pair, validate_execution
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


def gateway_config(**changes):
    return fake_config(
        provider="hhtech",
        annotator_model="claude-sonnet-5-5",
        agent_model="claude-opus-5-5",
        **changes,
    )


def permit(item, config):
    return ExecutionPermit(
        provider="hhtech",
        config_sha256=contract_sha256(config),
        context_sha256=contract_sha256(item.context),
        input_sha256=contract_sha256(item),
        allowed_fields=("raw.name", "trusted_unit_name"),
        approved_by="fabricated-coordinator",
        approval_reference="fabricated-test-only",
    )


def test_sonnet_annotates_opus_reviews_with_controller_tool(monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-credential")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus-credential")
    responses = iter([decision("match"), tool(), final("non_match")])
    models = []
    credentials = []

    def transport(url, payload, timeout, **kwargs):
        models.append(payload["model"])
        credentials.append(kwargs["extra_headers"]["x-api-key"])
        return envelope(json.dumps(next(responses)), model=payload["model"])

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    item, config = fake_input(), gateway_config()
    result = run_assisted_pair(item, config, HHTechProvider(), permit=permit(item, config))
    assert result.status == "review_ready"
    assert result.initial.label == "match" and result.agent.label == "non_match"
    assert len(result.tools) == 1
    assert models == ["claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5-5"]
    assert credentials == [
        "fabricated-credential",
        "fabricated-opus-credential",
        "fabricated-opus-credential",
    ]
    assert "fabricated-credential" not in result.model_dump_json()
    assert "fabricated-opus-credential" not in result.model_dump_json()


@pytest.mark.parametrize(
    "changes",
    [{"pricing_reference": "UNVERIFIED gateway"}, {"input_usd_per_million": "0"}],
)
def test_unverified_gateway_rates_block_batch(changes):
    item, config = fake_input(), gateway_config(**changes)
    with pytest.raises(AssistedError):
        validate_execution(item, config, HHTechProvider(), permit=permit(item, config))


def test_run_cli_publishes_and_reloads_gateway_lineage(monkeypatch, tmp_path):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-credential")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus-credential")
    responses = iter([decision(), final()])

    def transport(url, payload, timeout, **kwargs):
        return envelope(json.dumps(next(responses)), model=payload["model"])

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    item, config = fake_input(), gateway_config()
    files = {
        "inputs.json": AssistedBatch(inputs=(item,)).model_dump_json(),
        "config.json": config.model_dump_json(),
        "permits.json": json.dumps([permit(item, config).model_dump(mode="json")]),
    }
    for name, value in files.items():
        (tmp_path / name).write_text(value, encoding="utf-8")
    output = tmp_path / "new-run"
    result = CliRunner().invoke(
        app,
        [
            "run-assisted",
            "--inputs",
            str(tmp_path / "inputs.json"),
            "--config",
            str(tmp_path / "config.json"),
            "--permits",
            str(tmp_path / "permits.json"),
            "--output",
            str(output),
        ],
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    batch, loaded_config, results, _, _ = load_assisted_run(
        output, expected_manifest_sha256=report["manifest_sha256"]
    )
    assert batch.inputs == (item,) and loaded_config.provider == "hhtech"
    assert [c.requested_model for c in results[0].calls] == ["claude-sonnet-5-5", "claude-opus-5-5"]
    assert results[0].status == "review_ready"
    for path in output.rglob("*"):
        if path.is_file():
            assert b"fabricated-credential" not in path.read_bytes()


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


@pytest.mark.parametrize("missing", ["API_KEY_LLM", "API_KEY_AGENT"])
def test_missing_role_key_blocks_entire_pair_without_fallback(monkeypatch, missing):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-sonnet")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus")
    monkeypatch.setenv("HHTECH_API_KEY", "fabricated-shared-must-not-be-used")
    monkeypatch.delenv(missing, raising=False)
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **kw: pytest.fail("Missing key must block before first paid call"),
    )
    item, config = fake_input(), gateway_config()
    with pytest.raises(AssistedError):
        run_assisted_pair(item, config, HHTechProvider(), permit=permit(item, config))


def test_external_meter_pilot_preserves_tokens_without_claiming_zero_cost(monkeypatch):
    from entity_matching.annotation.legacy.assisted_evaluation import evaluate_assisted

    monkeypatch.setenv("API_KEY_LLM", "fabricated-sonnet")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-opus")
    responses = iter([decision(), final()])
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda url, payload, timeout, **kw: envelope(
            json.dumps(next(responses)), model=payload["model"]
        ),
    )
    item = fake_input()
    config = gateway_config(
        input_usd_per_million="0",
        output_usd_per_million="0",
        pricing_reference="EXTERNAL_METER_REQUEST_LIMITED:fabricated-operator",
        max_agent_steps=1,
        max_tool_calls=0,
        max_retries=0,
    )
    result = run_assisted_pair(item, config, HHTechProvider(), permit=permit(item, config))
    assert result.status == "review_ready" and len(result.calls) == 2
    assert all(c.input_tokens == 20 and c.cost_usd is None for c in result.calls)
    report = evaluate_assisted((item,), (result,))
    assert report["known_input_tokens"] == 40
    assert report["estimated_cost_usd_at_configured_rates"] is None
    assert report["accounted_cost_usd_including_reservations"] is None
    for changes in ({"max_agent_steps": 2}, {"max_retries": 1}, {"max_tool_calls": 1}):
        bad = config.model_copy(update=changes)
        with pytest.raises(AssistedError):
            validate_execution(item, bad, HHTechProvider(), permit=permit(item, bad))
