"""Offline V5 E2E and fake HTTP; all source records and credentials are fabricated."""

import json
import sqlite3
from pathlib import Path

import pytest
from test_labeling_compact import fixture_batch
from test_labeling_decision_contracts import decision
from typer.testing import CliRunner

from entity_matching.annotation.labeling_contracts import (
    SourceLabelingConfig,
    parse_labeling_config,
)
from entity_matching.annotation.labeling_decision_policy import DECISION_POLICY_PIN, decision_batch
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    run_labeling_setup,
    write_labeling_setup,
)
from entity_matching.annotation.legacy.labeling_demo import fabricated_labeling_batch
from entity_matching.annotation.model_provider import HHTechProvider, ModelReply, ProviderError
from entity_matching.cli import app


class DecisionFixture:
    name = "fixture"

    def __init__(self, values=None):
        self.values = list(values or [decision("unknown").model_dump(mode="json")])
        self.requests = []

    def complete_for_role(self, *, role, model, messages, max_tokens, timeout):
        assert role == "annotator"
        self.requests.append(
            {"role": role, "model": model, "messages": messages, "cap": max_tokens}
        )
        value = self.values[min(len(self.requests) - 1, len(self.values) - 1)]
        if isinstance(value, Exception):
            raise value
        if isinstance(value, ModelReply):
            return value
        return ModelReply(
            value if isinstance(value, str) else json.dumps(value),
            model,
            100,
            50,
            stop_reason="end_turn",
        )


def setup(tmp_path, batch=None, **changes):
    config = SourceLabelingConfig(
        **({"provider": "fixture", "decision_policy_sha256": DECISION_POLICY_PIN} | changes)
    )
    batch = decision_batch(batch or fabricated_labeling_batch(2), config)
    root = tmp_path / "v5"
    prepared = write_labeling_setup(root, batch, config)
    return root, prepared["manifest_sha256"], batch, config


@pytest.mark.parametrize("label", ["match", "non_match", "unknown"])
@pytest.mark.parametrize("workers", [1, 2])
def test_labeler_only_preserves_decision_and_resume_without_agent(tmp_path, label, workers):
    root, pin, batch, _ = setup(tmp_path, fixture_batch("Item 500 g", "Item 700 g"))
    provider = DecisionFixture([decision(label).model_dump(mode="json")])
    report = run_labeling_setup(
        root, expected_manifest_sha256=pin, provider=provider, workers=workers
    )
    assert report["final_labels"] == {label: 1}
    assert report["states"] == {"review_ready": 1}
    assert report["role_usage"]["agent"]["calls"] == 0
    assert report["models"]["agent"] is None
    assert report["verification_unverified"]["profile_unsupported"] == 1
    raw = json.loads((root / "run/results.json").read_bytes())[0]
    assert raw["reviewer"] is None and raw["reviewer_status"] == "not_requested"
    assert raw["item_sha256"] and raw["human_review_status"] == "not_reviewed"
    assert report["review_export_status"] == "V5_ASSISTED_PACKETS_EXPORTED"
    payload = json.loads(provider.requests[0]["messages"][1]["content"])
    assert set(payload) == {"evidence"}
    assert len(payload["evidence"]) == 4
    assert "deterministic_facts" not in payload
    assert provider.requests[0]["messages"][0]["content"].startswith(batch.guideline)
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert len(provider.requests) == 1


def test_schema_retry_has_safe_field_diagnostics_and_no_unknown_retry(tmp_path):
    root, pin, *_ = setup(tmp_path, fabricated_labeling_batch(1))
    provider = DecisionFixture(
        ["not JSON PRIVATE_BODY", decision("unknown").model_dump(mode="json")]
    )
    report = run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    calls = json.loads((root / "run/calls.json").read_bytes())
    assert [c["code"] for c in calls] == ["schema_invalid", "accepted"]
    assert report["stage_metrics"]["annotator"]["first_pass_accepted"] == 0
    assert report["stage_metrics"]["annotator"]["retry_calls"] == 1
    assert "PRIVATE_BODY" not in (root / "run/calls.json").read_text()
    assert calls[0]["validation_errors_json"]
    assert len(provider.requests) == 2


def test_semantic_equivalence_flag_is_not_a_retry_or_label_change(tmp_path):
    root, pin, *_ = setup(tmp_path, fixture_batch("Item 500 g", "Item 0,5 kg"))
    provider = DecisionFixture([decision(right="0,5 kg").model_dump(mode="json")])
    report = run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert report["semantic_contradictions"] == {"equal_discriminator_values": 1}
    assert report["final_labels"] == {"non_match": 1} and len(provider.requests) == 1


def test_bad_quote_fails_without_retry_or_agent(tmp_path):
    root, pin, *_ = setup(tmp_path, fixture_batch("Item 500 g", "Item 700 g"))
    provider = DecisionFixture([decision(left="999 g").model_dump(mode="json")])
    report = run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert report["failure_reasons"] == {"source_invalid": 1}
    assert report["final_labels"] == {} and len(provider.requests) == 1
    assert report["role_usage"]["agent"]["calls"] == 0


def test_real_provider_adapter_uses_only_llm_role_key_with_fake_transport(tmp_path, monkeypatch):
    root, pin, *_ = setup(tmp_path, fabricated_labeling_batch(1), provider="hhtech")
    monkeypatch.setenv("API_KEY_LLM", "fabricated-llm-key")
    monkeypatch.delenv("API_KEY_AGENT", raising=False)
    sent = []

    def transport(url, payload, timeout, **kwargs):
        assert kwargs["extra_headers"]["x-api-key"] == "fabricated-llm-key"
        sent.append(payload)
        return {
            "model": payload["model"],
            "content": [{"type": "text", "text": decision("unknown").model_dump_json()}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    report = run_labeling_setup(root, expected_manifest_sha256=pin, live=True)
    assert len(sent) == 1 and sent[0]["model"] == "claude-sonnet-5-5"
    assert report["role_usage"]["agent"]["calls"] == 0
    assert "fabricated-llm-key" not in (root / "run/calls.json").read_text()


def test_nonlive_preflight_never_reads_keys_and_marks_agent_off(tmp_path, monkeypatch):
    root, pin, *_ = setup(tmp_path, provider="hhtech")
    monkeypatch.setattr(
        HHTechProvider, "role_credential_available", lambda role: pytest.fail("Key read")
    )
    launch = tmp_path / "launch.json"
    launch.write_text(
        json.dumps(
            {
                "schema_version": "candidate_labeling_launch.v1",
                "setup_directory": str(root),
                "setup_manifest_sha256": pin,
            }
        )
    )
    result = CliRunner().invoke(app, ["run-labeling", "--launch-config", str(launch)])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["required_roles"] == ["annotator"]
    with pytest.raises(LabelingPipelineError, match="explicit launch"):
        run_labeling_setup(root, expected_manifest_sha256=pin)
    assert not (root / "run").exists()


def test_pause_resume_and_uncertain_dispatch_not_replayed(tmp_path):
    root, pin, *_ = setup(tmp_path)
    provider = DecisionFixture()
    first = run_labeling_setup(
        root, expected_manifest_sha256=pin, provider=provider, max_new_pairs=1
    )
    assert first["stop_reason"] == "operator_pair_limit"
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        db.execute("UPDATE pairs SET status='in_flight' WHERE status='pending'")
    resumed = run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert resumed["states"] == {"review_ready": 1, "interrupted": 1}
    assert len(provider.requests) == 1
    assert resumed["failure_reasons"] == {"ambiguous_dispatch": 1}


def test_budget_and_provider_failure_preserve_accounting(tmp_path):
    root, pin, *_ = setup(tmp_path, max_calls=1)
    provider = DecisionFixture([ProviderError("PRIVATE provider body")])
    report = run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert report["states"] == {"failed": 1, "pending": 1}
    assert report["role_usage"]["annotator"]["reserved_uncertain_tokens"] > 0
    assert report["final_labels"] == {} and report["stop_reason"] == "provider_error"
    assert "PRIVATE" not in (root / "run/calls.json").read_text()


def test_checkpoint_verification_tamper_rejected_before_new_call(tmp_path):
    root, pin, *_ = setup(tmp_path, fixture_batch("Item 500 g", "Item 0,5 kg"))
    provider = DecisionFixture([decision(right="0,5 kg").model_dump(mode="json")])
    run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        value = json.loads(db.execute("SELECT result FROM pairs").fetchone()[0])
        value["verification"]["semantic_contradictions"] = []
        db.execute("UPDATE pairs SET result=?", (json.dumps(value),))
    with pytest.raises(ValueError, match="checkpoint verification failed"):
        run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert len(provider.requests) == 1


def test_advisory_and_wrong_guideline_cannot_silently_launch(tmp_path):
    with pytest.raises(LabelingPipelineError):
        setup(tmp_path, reviewer_mode="advisory")
    assert not (tmp_path / "v5").exists()


def test_checked_in_config_is_explicit_labeler_only():
    config = parse_labeling_config(
        Path("configs/annotation/sonnet_labeler_only.v5.json").read_bytes()
    )
    assert config.reviewer_mode == "off" and config.max_tool_calls == 0


def test_schema_retry_exhaustion_stays_technical_failure(tmp_path):
    root, pin, *_ = setup(tmp_path, fabricated_labeling_batch(1))
    provider = DecisionFixture(["{}"])
    report = run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert report["failure_reasons"] == {"schema_invalid": 1}
    assert report["final_labels"] == {} and len(provider.requests) == 2
    assert report["role_usage"]["agent"]["calls"] == 0


@pytest.mark.parametrize("workers", [1, 2])
def test_existing_transactional_budget_applies_to_v5(tmp_path, workers):
    root, pin, *_ = setup(tmp_path, fabricated_labeling_batch(3), max_calls=1)
    provider = DecisionFixture()
    report = run_labeling_setup(
        root, expected_manifest_sha256=pin, provider=provider, workers=workers
    )
    assert len(provider.requests) == 1
    assert report["role_usage"]["annotator"]["calls"] == 1
    assert report["stop_reason"] == "budget_exhausted"
    assert report["end_to_end"]["not_completed"] == 2


@pytest.mark.parametrize("case", ["usage", "model", "truncation"])
def test_provider_metadata_failure_never_becomes_semantic_unknown(tmp_path, case):
    root, pin, *_ = setup(tmp_path, fabricated_labeling_batch(1), max_technical_retries=0)
    response = ModelReply(
        decision("unknown").model_dump_json(),
        "claude-opus-5-5" if case == "model" else "claude-sonnet-5-5",
        None if case == "usage" else 100,
        50,
        finish_reason="length" if case == "truncation" else "stop",
        stop_reason="max_tokens" if case == "truncation" else "end_turn",
    )
    report = run_labeling_setup(
        root, expected_manifest_sha256=pin, provider=DecisionFixture([response])
    )
    expected = {
        "usage": "usage_unavailable_or_invalid",
        "model": "model_mismatch",
        "truncation": "output_truncated",
    }[case]
    assert report["failure_reasons"] == {expected: 1} and report["final_labels"] == {}
    if case == "usage":
        assert report["role_usage"]["annotator"]["reserved_uncertain_tokens"] > 0


def test_record_cache_reuses_same_scoped_record_between_pairs(tmp_path):
    batch = fabricated_labeling_batch(2)
    first, second = batch.items
    second = second.model_copy(
        update={
            "pair": second.pair.model_copy(update={"left": first.pair.left}),
            "evidence": tuple(e for e in first.evidence if e.record == first.pair.left)
            + tuple(e for e in second.evidence if e.record == second.pair.right),
        }
    )
    batch = batch.model_copy(update={"items": (first, second)})
    root, pin, *_ = setup(tmp_path, batch)
    report = run_labeling_setup(root, expected_manifest_sha256=pin, provider=DecisionFixture())
    cache = report["timing"]["extraction_cache"]
    assert cache["requests"] == 4 and cache["hits"] == 1 and cache["misses"] == 3
