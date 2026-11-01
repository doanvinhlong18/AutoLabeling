import json

import pytest

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_contracts import (
    LabelingConfig,
    OptimizedLabelingConfig,
    parse_labeling_config,
)
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    run_labeling_setup,
    write_labeling_setup,
)
from entity_matching.annotation.legacy.labeling_demo import fabricated_labeling_batch
from entity_matching.annotation.model_provider import HHTechProvider, ProviderError


@pytest.mark.parametrize(
    "llm,agent",
    [
        ("claude-sonnet-5-5", "claude-opus-5-5"),
        ("claude-haiku-5-5", "claude-sonnet-5-5"),
        ("claude-sonnet-5-5", "claude-sonnet-5-5"),
    ],
)
def test_v2_uses_role_keys_even_when_both_models_are_sonnet(tmp_path, monkeypatch, llm, agent):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-role-llm")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-role-agent")
    calls = []

    def transport(url, payload, timeout, **kwargs):
        assert url == HHTechProvider.endpoint
        calls.append(
            (payload["model"], kwargs["extra_headers"]["x-api-key"], payload["max_tokens"])
        )
        decision = {
            "left": [],
            "right": [],
            "comparisons": [],
            "decision": {
                "label": "unknown",
                "reason_codes": ["insufficient_evidence"],
                "evidence_ids": ["left:raw.name", "right:raw.name"],
                "explanation": "Fabricated role fixture.",
            },
        }
        value = decision if len(calls) == 1 else {"action": "final", "proposal": decision}
        return {
            "model": payload["model"],
            "content": [{"type": "text", "text": json.dumps(value)}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 100},
        }

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    config = OptimizedLabelingConfig(
        annotator_model=llm,
        agent_model=agent,
        max_output_tokens=768,
        annotator_output_tokens=512,
        agent_output_tokens=768,
    )
    setup = write_labeling_setup(tmp_path / "setup", fabricated_labeling_batch(1), config)
    report = run_labeling_setup(
        tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"], live=True
    )
    assert report["states"] == {"review_ready": 1}
    assert calls == [(llm, "fabricated-role-llm", 512), (agent, "fabricated-role-agent", 768)]
    assert "fabricated-role-llm" not in (tmp_path / "setup/run/calls.json").read_text()
    assert "fabricated-role-agent" not in (tmp_path / "setup/config.json").read_text()


def test_v1_serialization_and_explicit_parser_remain_distinct():
    config = LabelingConfig()
    assert (
        "protocol" not in config.model_dump()
        and "annotator_output_tokens" not in config.model_dump()
    )
    again = parse_labeling_config(config.model_dump_json())
    assert type(again) is LabelingConfig and contract_sha256(again) == contract_sha256(config)
    assert isinstance(
        parse_labeling_config(OptimizedLabelingConfig().model_dump_json()), OptimizedLabelingConfig
    )
    with pytest.raises(ValueError):
        parse_labeling_config('{"schema_version":"unsupported"}')
    with pytest.raises(ValueError):
        OptimizedLabelingConfig(annotator_model="invented-model")
    with pytest.raises(ValueError):
        OptimizedLabelingConfig(max_output_tokens=512, agent_output_tokens=768)


def test_v2_nonlive_rejects_before_credential_lookup(tmp_path, monkeypatch):
    config = OptimizedLabelingConfig(
        annotator_model="claude-haiku-5-5", agent_model="claude-sonnet-5-5"
    )
    setup = write_labeling_setup(tmp_path / "setup", fabricated_labeling_batch(1), config)
    monkeypatch.setattr(
        HHTechProvider, "role_credential_available", lambda role: pytest.fail("No key read")
    )
    with pytest.raises(LabelingPipelineError, match="explicit launch"):
        run_labeling_setup(tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"])


@pytest.mark.parametrize(
    "role,model", [("agent", "claude-haiku-5-5"), ("unknown", "claude-sonnet-5-5")]
)
def test_bad_role_model_rejected_before_network(monkeypatch, role, model):
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **kw: pytest.fail("No dispatch"),
    )
    with pytest.raises(ProviderError, match="binding"):
        HHTechProvider().complete_for_role(
            role=role, model=model, messages=[], max_tokens=128, timeout=1
        )
