import json
import sqlite3

import pytest

from entity_matching.annotation.labeling_contracts import LabelingConfig
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    exclusive_run,
    run_labeling_setup,
    write_labeling_setup,
)
from entity_matching.annotation.legacy.labeling_demo import (
    FixtureLabeler,
    fabricated_labeling_batch,
)
from entity_matching.annotation.model_provider import ModelReply, ProviderError


def execute(tmp_path, provider=None, **changes):
    batch = fabricated_labeling_batch(2)
    config = LabelingConfig(provider="fixture", **changes)
    setup = write_labeling_setup(tmp_path / "setup", batch, config)
    provider = provider or FixtureLabeler()
    report = run_labeling_setup(
        tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    return batch, config, setup, provider, report


def test_offline_end_to_end_two_pages_no_paid_replay_and_separate_roles(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "urllib.request.OpenerDirector.open", lambda *a, **k: pytest.fail("No network in fixture")
    )
    _, _, setup, provider, report = execute(tmp_path)
    assert report["states"] == {"review_ready": 2}
    assert report["final_labels"] == {"unknown": 2}
    assert (
        report["role_usage"]["annotator"]["calls"] == 2
        and report["role_usage"]["agent"]["calls"] == 2
    )
    assert report["cost_usd"] is None and report["gold_pairs"] == 0
    root = tmp_path / "setup"
    assert (root / "run/reviewer-01.html").is_file() and (root / "run/reviewer-02.html").is_file()
    again = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    assert len(provider.requests) == 4 and again["states"] == report["states"]
    assert "fabricated-scope" not in json.dumps(provider.requests)
    assert "fabricated-pair" not in json.dumps(provider.requests)


class OnceBroken(FixtureLabeler):
    def complete(self, **kwargs):
        if not self.requests:
            self.requests.append(kwargs)
            return ModelReply("MALFORMED PRIVATE OUTPUT", kwargs["model"], 10, 10)
        return super().complete(**kwargs)


def test_schema_retry_once_and_unknown_not_retried(tmp_path):
    _, _, _, provider, report = execute(tmp_path, OnceBroken())
    assert len(provider.requests) == 5 and report["states"] == {"review_ready": 2}
    assert "MALFORMED PRIVATE OUTPUT" not in json.dumps(provider.requests[1:])
    calls = json.loads((tmp_path / "setup/run/calls.json").read_bytes())
    assert calls[0]["code"] == "schema_invalid" and calls[1]["code"] == "accepted"


def test_provider_error_stops_batch_without_semantic_unknown_or_secret_log(tmp_path):
    class Broken(FixtureLabeler):
        def complete(self, **kwargs):
            raise ProviderError("FABRICATED-PRIVATE-SECRET")

    _, _, _, _, report = execute(tmp_path, Broken())
    assert (
        report["states"] == {"failed": 1, "pending": 1}
        and report["stop_reason"] == "provider_error"
    )
    assert report["final_labels"] == {}
    assert "FABRICATED-PRIVATE-SECRET" not in (tmp_path / "setup/run/calls.json").read_text()
    assert report["role_usage"]["annotator"]["reserved_uncertain_tokens"] > 0


def test_persisted_budget_caps_stop_before_dispatch(tmp_path):
    _, _, setup, provider, report = execute(tmp_path, max_calls=1)
    assert len(provider.requests) == 1 and report["stop_reason"] == "batch_budget_exhausted"
    run_labeling_setup(
        tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    assert len(provider.requests) == 1


def test_uncertain_pair_after_crash_is_not_replayed(tmp_path):
    _, _, setup, provider, _ = execute(tmp_path)
    db = sqlite3.connect(tmp_path / "setup/run/ledger.sqlite3")
    db.execute(
        "UPDATE pairs SET status='in_flight',result=NULL WHERE item_sha256=(SELECT item_sha256 FROM pairs LIMIT 1)"
    )
    db.commit()
    db.close()
    report = run_labeling_setup(
        tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    assert report["states"] == {"interrupted": 1, "review_ready": 1} and len(provider.requests) == 4


def test_same_run_cannot_execute_concurrently(tmp_path):
    with (
        exclusive_run(tmp_path / "run"),
        pytest.raises(LabelingPipelineError),
        exclusive_run(tmp_path / "run"),
    ):
        pytest.fail("Second lock should fail")


def test_live_requires_explicit_launch_before_even_credential_read(tmp_path, monkeypatch):
    setup = write_labeling_setup(tmp_path / "setup", fabricated_labeling_batch(1), LabelingConfig())
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider.HHTechProvider.credential_available",
        lambda *a: pytest.fail("No credential read without --live"),
    )
    with pytest.raises(LabelingPipelineError):
        run_labeling_setup(tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"])


@pytest.mark.parametrize("kind", ["model", "usage", "incomplete", "source"])
def test_invalid_provider_results_are_not_human_labels_or_schema_retries(tmp_path, kind):
    class Invalid(FixtureLabeler):
        def complete(self, **kwargs):
            good = super().complete(**kwargs)
            if kind == "model":
                return ModelReply(good.content, "unrecognized-private-model", 100, 100)
            if kind == "usage":
                return ModelReply(good.content, good.model, None, None)
            if kind == "incomplete":
                return ModelReply(good.content, good.model, 100, 100, "incomplete")
            data = json.loads(good.content)
            data["decision"]["evidence_ids"][0] = "outside:raw.name"
            return ModelReply(json.dumps(data), good.model, 100, 100)

    _, _, _, provider, report = execute(tmp_path, Invalid())
    assert report["states"].get("review_ready", 0) == 0 and report["final_labels"] == {}
    assert all(r["model"] == "claude-sonnet-5-5" for r in provider.requests)
    assert len(provider.requests) <= 2  # Per pair at most one, never retried for these errors.


def test_agent_tools_and_independent_mode_do_not_receive_proposal(tmp_path):
    class ToolProvider(FixtureLabeler):
        def complete(self, **kwargs):
            if kwargs["model"] == "claude-opus-5-5":
                initial = json.loads(kwargs["messages"][1]["content"])
                assert "labeler_proposal" not in initial
                previous = [m for m in kwargs["messages"] if m["role"] == "assistant"]
                if not previous:
                    self.requests.append(kwargs)
                    return ModelReply(
                        json.dumps(
                            {"action": "tool", "tool": "compare_quantity_unit", "attribute": "mass"}
                        ),
                        kwargs["model"],
                        100,
                        100,
                    )
                tool_result = json.loads(kwargs["messages"][-2]["content"])["tool_result"]
                assert tool_result["relation"] == "equal"
            return super().complete(**kwargs)

    _, _, _, provider, report = execute(tmp_path, ToolProvider(), agent_mode="independent")
    assert report["states"] == {"review_ready": 2} and len(provider.requests) == 6
    assert report["tool_calls"] == {"compare_quantity_unit": 2}


def test_mocked_hhtech_transport_runs_exact_models_and_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-llm-secret")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-agent-secret")
    requests = []

    def transport(url, payload, timeout, **kwargs):
        model = payload["model"]
        proposal = {
            "left": [],
            "right": [],
            "comparisons": [],
            "decision": {
                "label": "unknown",
                "reason_codes": ["insufficient_evidence"],
                "evidence_ids": ["left:raw.name", "right:raw.name"],
                "explanation": "Fabricated transport.",
            },
        }
        value = (
            proposal if model == "claude-sonnet-5-5" else {"action": "final", "proposal": proposal}
        )
        requests.append((model, kwargs["extra_headers"]["x-api-key"]))
        return {
            "model": model,
            "content": [{"type": "text", "text": json.dumps(value)}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 100},
        }

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    setup = write_labeling_setup(tmp_path / "setup", fabricated_labeling_batch(1), LabelingConfig())
    report = run_labeling_setup(
        tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"], live=True
    )
    assert report["states"] == {"review_ready": 1}
    assert requests == [
        ("claude-sonnet-5-5", "fabricated-llm-secret"),
        ("claude-opus-5-5", "fabricated-agent-secret"),
    ]
    assert "fabricated-llm-secret" not in (tmp_path / "setup/run/calls.json").read_text()


def test_ui_export_restore_and_human_import_replay_with_reviewer_isolation(tmp_path):
    import shutil
    import subprocess
    from pathlib import Path

    from test_calibration_packets import Scripts

    from entity_matching.annotation.labeling_pipeline import import_labeling_review

    _, _, setup, _, _ = execute(tmp_path)
    root = tmp_path / "setup"
    parser = Scripts()
    parser.feed((root / "run/reviewer-01.html").read_text(encoding="utf-8"))
    fixture = tmp_path / "fixture.json"
    script = tmp_path / "ui.js"
    fixture.write_text(
        json.dumps(
            {
                "payload": json.loads(parser.scripts[0]["text"]),
                "ids": parser.ids,
                "mode": "assisted",
                "submission_schema": "candidate_review_submission.v1",
            }
        ),
        encoding="utf-8",
    )
    script.write_text(parser.scripts[1]["text"], encoding="utf-8")
    result = subprocess.run(
        [
            shutil.which("node"),
            str(Path("tests/review_session_harness.cjs")),
            str(fixture),
            str(script),
        ],
        capture_output=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    submission = json.loads(result.stdout)["submission"]
    path = tmp_path / "submission.json"
    path.write_text(json.dumps(submission), encoding="utf-8")
    imported = import_labeling_review(root, path, expected_manifest_sha256=setup["manifest_sha256"])
    assert imported["reviewed_by_at_least_one"] == 1 and imported["reviewed_by_both"] == 0
    assert (
        import_labeling_review(root, path, expected_manifest_sha256=setup["manifest_sha256"])
        == imported
    )
    submission["reviewer_id"] = "reviewer-02"
    path.write_text(json.dumps(submission), encoding="utf-8")
    with pytest.raises(LabelingPipelineError):
        import_labeling_review(root, path, expected_manifest_sha256=setup["manifest_sha256"])


def test_operator_five_pair_style_limit_can_resume_remaining_without_replay(tmp_path):
    batch = fabricated_labeling_batch(2)
    config = LabelingConfig(provider="fixture")
    setup = write_labeling_setup(tmp_path / "setup", batch, config)
    provider = FixtureLabeler()
    report = run_labeling_setup(
        tmp_path / "setup",
        expected_manifest_sha256=setup["manifest_sha256"],
        provider=provider,
        max_new_pairs=1,
    )
    assert report["states"] == {"review_ready": 1, "pending": 1}
    report = run_labeling_setup(
        tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    assert report["states"] == {"review_ready": 2} and len(provider.requests) == 4


def test_cli_offline_preflight_never_reads_credentials_or_starts_ledger(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from entity_matching.cli import app

    _, _, setup, _, _ = execute(tmp_path)
    launch = tmp_path / "launch.json"
    launch.write_text(
        json.dumps(
            {
                "schema_version": "candidate_labeling_launch.v1",
                "setup_directory": str(tmp_path / "setup"),
                "setup_manifest_sha256": setup["manifest_sha256"],
            }
        )
    )
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider.HHTechProvider.credential_available",
        lambda *a: pytest.fail("Offline means no key check"),
    )
    result = CliRunner().invoke(app, ["run-labeling", "--launch-config", str(launch)])
    assert result.exit_code == 0
    report = json.loads(result.stdout)
    assert report["api_calls"] == 0 and report["credentials"] == "NOT_TESTED_OFFLINE"


def test_tools_are_bounded_and_no_schema_repair_loop(tmp_path):
    class BadTools(FixtureLabeler):
        def complete(self, **kwargs):
            if kwargs["model"] == "claude-opus-5-5":
                self.requests.append(kwargs)
                return ModelReply(
                    json.dumps(
                        {"action": "tool", "tool": "get_evidence", "evidence_id": "outside"}
                    ),
                    kwargs["model"],
                    10,
                    10,
                )
            return super().complete(**kwargs)

    _, _, _, _, report = execute(tmp_path, BadTools())
    assert report["states"] == {"failed": 2} and report["failure_reasons"] == {"tool_denied": 2}


def test_second_bad_json_fails_without_converting_to_unknown(tmp_path):
    class BadJSON(FixtureLabeler):
        def complete(self, **kwargs):
            self.requests.append(kwargs)
            return ModelReply("bad-json", kwargs["model"], 10, 10)

    _, _, _, provider, report = execute(tmp_path, BadJSON())
    assert len(provider.requests) == 4 and report["final_labels"] == {}
    assert report["failure_reasons"] == {"schema_invalid": 2}


def test_four_workers_have_atomic_budgets_and_correct_call_receipts(tmp_path):
    batch = fabricated_labeling_batch(8)
    provider = FixtureLabeler()
    config = LabelingConfig(provider="fixture")
    setup = write_labeling_setup(tmp_path / "parallel", batch, config)
    report = run_labeling_setup(
        tmp_path / "parallel",
        expected_manifest_sha256=setup["manifest_sha256"],
        provider=provider,
        workers=4,
    )
    assert report["states"] == {"review_ready": 8} and len(provider.requests) == 16
    calls = json.loads((tmp_path / "parallel/run/calls.json").read_bytes())
    assert all(call["code"] == "accepted" for call in calls)
    config = config.model_copy(update={"max_calls": 3})
    setup = write_labeling_setup(tmp_path / "capped", batch, config)
    report = run_labeling_setup(
        tmp_path / "capped",
        expected_manifest_sha256=setup["manifest_sha256"],
        provider=FixtureLabeler(),
        workers=4,
    )
    assert sum(role["calls"] for role in report["role_usage"].values()) <= 3


def test_cached_usage_counts_toward_budget_without_guessing_usd(tmp_path):
    class Cached(FixtureLabeler):
        def complete(self, **kwargs):
            good = super().complete(**kwargs)
            return ModelReply(
                good.content,
                good.model,
                None,
                None,
                total_input_tokens=2009,
                reported_output_tokens=100,
                cache_creation_input_tokens=699,
                cache_read_input_tokens=0,
            )

    _, _, _, _, report = execute(tmp_path, Cached())
    assert report["states"] == {"review_ready": 2} and report["cost_usd"] is None
    assert report["role_usage"]["annotator"]["input_tokens"] == 4018


def test_checkpoint_upgrade_preserves_done_calls_and_old_database(tmp_path):
    from entity_matching.annotation.legacy.setup_upgrade import upgrade_labeling_setup
    from entity_matching.catalog.source import digest_file

    _, _, setup, _, _ = execute(tmp_path)
    before = digest_file(tmp_path / "setup/run/ledger.sqlite3")
    upgraded = upgrade_labeling_setup(
        tmp_path / "setup", tmp_path / "upgraded", previous_manifest_sha256=setup["manifest_sha256"]
    )
    provider = FixtureLabeler()
    report = run_labeling_setup(
        tmp_path / "upgraded",
        expected_manifest_sha256=upgraded["manifest_sha256"],
        provider=provider,
    )
    assert report["states"] == {"review_ready": 2} and provider.requests == []
    assert digest_file(tmp_path / "setup/run/ledger.sqlite3") == before
