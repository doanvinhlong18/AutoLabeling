"""Same model, separate bounded roles; fixtures only, never live credentials."""

import json

from test_labeling_minimal import MinimalFixture
from test_labeling_optimized_setup import frozen_fixture
from typer.testing import CliRunner

from entity_matching.annotation.labeling_contracts import LabelingConfig, MinimalLabelingConfig
from entity_matching.annotation.labeling_pipeline import run_labeling_setup
from entity_matching.annotation.labeling_profiles import PROFILE_PIN
from entity_matching.annotation.legacy.labeling_minimal_policy import MINIMAL_POLICY_PIN
from entity_matching.annotation.legacy.labeling_optimized_setup import (
    SONNET_DEFAULT_JOBS,
    prepare_optimized_comparison,
    resolve_optimized_job,
)
from entity_matching.annotation.model_provider import HHTechProvider
from entity_matching.cli import app


def test_only_current_minimal_defaults_to_sonnet_both_roles():
    cfg = MinimalLabelingConfig(
        profile_config_sha256=PROFILE_PIN,
        minimal_policy_sha256=MINIMAL_POLICY_PIN,
        max_tool_calls=0,
        max_agent_steps=1,
    )
    assert cfg.annotator_model == cfg.agent_model == "claude-sonnet-5-5"
    assert LabelingConfig().agent_model == "claude-opus-5-5"


def test_single_model_preset_creates_three_distinct_offline_jobs(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Offline preparation must not read keys or dispatch")

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", forbidden)
    monkeypatch.setattr(HHTechProvider, "role_credential_available", forbidden)
    source, pin = frozen_fixture(tmp_path)
    root, index = tmp_path / "default", tmp_path / "index.json"
    report = prepare_optimized_comparison(
        root, index, selection=source, selection_pin=pin, fixture=True, sonnet_default=True
    )
    assert report["jobs"] == 3 and report["api_calls"] == 0
    assert json.loads(index.read_bytes())["schema_version"] == "optimized_comparison_index.v4"
    ids = []
    for job in SONNET_DEFAULT_JOBS:
        directory, _, cfg, count = resolve_optimized_job(index, job)
        assert cfg.annotator_model == cfg.agent_model == "claude-sonnet-5-5"
        assert cfg.router_mode == cfg.scope_mode == "shadow"
        assert count == (2 if job.endswith("-smoke") else 40)
        assert not (directory / "run/ledger.sqlite3").exists()
        ids.append(cfg.execution_id)
    assert len(set(ids)) == 3
    command = CliRunner().invoke(
        app, ["optimized-preflight", "--index", str(index), "--run-id", "sonnet-sonnet-r1"]
    )
    assert command.exit_code == 0 and json.loads(command.stdout)["api_calls_this_command"] == 0
    directory, setup_pin, _, _ = resolve_optimized_job(index, "sonnet-sonnet-smoke")
    provider = MinimalFixture()
    result = run_labeling_setup(directory, expected_manifest_sha256=setup_pin, provider=provider)
    assert result["states"] == {"review_ready": 2}
    assert [r["role"] for r in provider.requests] == ["annotator", "agent", "annotator", "agent"]


def test_same_model_uses_distinct_role_credentials(monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fixture_llm_role")
    monkeypatch.setenv("API_KEY_AGENT", "fixture_agent_role")
    received = []

    def fake_http(url, payload, timeout, *, extra_headers):
        received.append((payload["model"], extra_headers["x-api-key"]))
        return {
            "model": payload["model"],
            "content": [{"type": "text", "text": "{}"}],
            "usage": {"input_tokens": 20, "output_tokens": 2},
            "stop_reason": "end_turn",
        }

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", fake_http)
    provider = HHTechProvider()
    for role in ["annotator", "agent"]:
        provider.complete_for_role(
            role=role,
            model="claude-sonnet-5-5",
            messages=[{"role": "user", "content": "fabricated"}],
            max_tokens=128,
            timeout=1,
        )
    assert received == [
        ("claude-sonnet-5-5", "fixture_llm_role"),
        ("claude-sonnet-5-5", "fixture_agent_role"),
    ]
