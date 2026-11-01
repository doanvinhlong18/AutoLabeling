"""Fabricated fixtures for explanation-free provider contracts and review provenance."""

import json

import pytest
from test_labeling_compact import fixture_batch

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_contracts import (
    NoExplanationLabelingConfig,
    parse_labeling_result,
)
from entity_matching.annotation.labeling_pipeline import run_labeling_setup, write_labeling_setup
from entity_matching.annotation.labeling_profiles import PROFILE_PIN
from entity_matching.annotation.labeling_review import parse_work_review_packet
from entity_matching.annotation.legacy.labeling_compact_contracts import NoExplanationDecision
from entity_matching.annotation.model_provider import ModelReply


class NoExplanationFixture:
    name = "fixture"

    def __init__(self, mutation=None):
        self.requests = []
        self.mutation = mutation

    def complete_for_role(self, *, role, model, messages, max_tokens, timeout):
        self.requests.append({"role": role, "messages": messages})
        value = (
            {
                "label": "unknown",
                "reason_code": "insufficient_evidence",
                "evidence_ids": ["L0", "R0"],
            }
            if role == "annotator"
            else {"action": "keep"}
        )
        if self.mutation:
            value = self.mutation(role, value, len(self.requests))
        return ModelReply(json.dumps(value), model, 100, 50, stop_reason="end_turn")


def run_free(tmp_path, mutation=None, **changes):
    config = NoExplanationLabelingConfig(
        provider="fixture",
        profile_config_sha256=PROFILE_PIN,
        max_tool_calls=0,
        max_agent_steps=1,
        **changes,
    )
    batch = fixture_batch("Bút AX xanh", "Bút AX đỏ")
    root = tmp_path / "new-run"
    setup = write_labeling_setup(root, batch, config)
    provider = NoExplanationFixture(mutation)
    report = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    result = parse_labeling_result(
        json.dumps(json.loads((root / "run/results.json").read_bytes())[0])
    )
    return root, setup, provider, report, result


@pytest.mark.parametrize(
    "llm,agent",
    [("claude-sonnet-5-5", "claude-opus-5-5"), ("claude-haiku-5-5", "claude-sonnet-5-5")],
)
def test_explanation_free_keep_export_review_and_resume(tmp_path, llm, agent):
    root, setup, provider, report, result = run_free(
        tmp_path, annotator_model=llm, agent_model=agent
    )
    assert report["states"] == {"review_ready": 1}
    assert report["explanation_requested"] is False and report["gold_pairs"] == 0
    assert result.schema_version == "candidate_labeling_result.v3"
    assert result.explanation_origin == "not_requested"
    assert result.initial.decision.explanation == result.agent.decision.explanation == ""
    user_payload = json.loads(provider.requests[1]["messages"][1]["content"])
    assert "explanation" not in user_payload["proposal"]
    assert '"action":"keep"' in provider.requests[1]["messages"][0]["content"]
    packet_file = next((root / "run/review-packets").glob("*.json"))
    packet = parse_work_review_packet(packet_file.read_bytes())
    assert packet.schema_version == "candidate_review_packet.v3"
    assert contract_sha256(packet) == packet_file.stem
    page = (root / "run/reviewer-01.html").read_text(encoding="utf-8")
    assert "Xem giải thích của LLM" not in page
    assert "Không yêu cầu model sinh giải thích" in page
    run_labeling_setup(root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider)
    assert len(provider.requests) == 2


def test_explanation_free_agent_revise_preserves_source_facts(tmp_path):
    def mutate(role, value, index):
        if role == "agent":
            return {
                "action": "revise",
                "proposal": {
                    "label": "non_match",
                    "reason_code": "identity_conflict",
                    "evidence_ids": ["L0", "R0"],
                    "attributes": [["L0", "color", "xanh"], ["R0", "color", "đỏ"]],
                },
            }
        return value

    *_, report, result = run_free(tmp_path, mutate)
    assert report["agent_label_changes"] == 1
    assert result.agent.decision.label == "non_match"
    assert result.agent.decision.explanation == ""
    assert {f.value for f in result.agent_profile.facts} >= {"xanh", "đỏ"}


def test_explanation_free_still_rejects_fabricated_fact_reference_without_retry(tmp_path):
    def mutate(role, value, index):
        value["attributes"] = [{"side": "left", "key": "brand", "fact_id": "NO_SUCH_FACT"}]
        return value

    _, _, provider, report, result = run_free(tmp_path, mutate)
    assert len(provider.requests) == 1
    assert result.reason == "source_invalid"
    assert report["stage_metrics"]["agent"]["entered_pairs"] == 0
    assert result.initial is None and result.agent is None


def test_explanation_free_extra_fields_repair_is_bounded(tmp_path):
    def mutate(role, value, index):
        if index == 1:
            value["explanation"] = "x" * 1000
        return value

    _, _, provider, report, result = run_free(tmp_path, mutate)
    assert len(provider.requests) == 3 and result.status == "review_ready"
    assert report["stage_metrics"]["annotator"]["retry_calls"] == 1
    assert result.initial.decision.explanation == ""


@pytest.mark.parametrize(
    "field,value",
    [
        ("explanation", "x"),
        ("rationale", "x"),
        ("reason_code", "identity_supported"),
        ("evidence_ids", ["L0", "L0"]),
    ],
)
def test_free_contract_does_not_relax_decision_or_extra_field_checks(field, value):
    data = {
        "label": "unknown",
        "reason_code": "insufficient_evidence",
        "evidence_ids": ["L0", "R0"],
    }
    data[field] = value
    with pytest.raises(ValueError):
        NoExplanationDecision.model_validate(data)


def test_prepare_free_comparison_has_fresh_versioned_roots_and_no_env(tmp_path, monkeypatch):
    from test_labeling_optimized_setup import frozen_fixture

    from entity_matching.annotation.legacy.labeling_optimized_setup import (
        JOBS,
        prepare_optimized_comparison,
        resolve_optimized_job,
    )

    def forbidden(*args, **kwargs):
        pytest.fail("Offline preparation must not access provider or credentials")

    monkeypatch.setattr(
        "entity_matching.annotation.model_provider.HHTechProvider.role_credential_available",
        forbidden,
    )
    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", forbidden)
    source, source_pin = frozen_fixture(tmp_path)
    output, index = tmp_path / "free-comparison", tmp_path / "free-index.json"
    report = prepare_optimized_comparison(
        output,
        index,
        selection=source,
        selection_pin=source_pin,
        fixture=True,
        no_explanations=True,
    )
    assert report["api_calls"] == 0 and report["jobs"] == 6
    assert json.loads(index.read_bytes())["schema_version"] == "optimized_comparison_index.v2"
    for job in JOBS:
        root, _, config, count = resolve_optimized_job(index, job)
        assert config.schema_version == "candidate_labeling_config.v3"
        assert config.protocol == "compact_profile.no_explanation.v1"
        assert count == (2 if job.endswith("-smoke") else 40)
        assert not (root / "run/ledger.sqlite3").exists()
    root, pin, _, _ = resolve_optimized_job(index, "haiku-sonnet-smoke")
    provider = NoExplanationFixture()
    result = run_labeling_setup(root, expected_manifest_sha256=pin, provider=provider)
    assert result["states"] == {"review_ready": 2}
    assert len(provider.requests) == 4


def test_free_packet_human_import_still_requires_explicit_submission(tmp_path):
    from datetime import timedelta

    from entity_matching.annotation.labeling_pipeline import import_labeling_review

    root, setup, _, report, result = run_free(tmp_path)
    assert report["human_review"]["reviewed_by_at_least_one"] == 0
    packet_file = next((root / "run/review-packets").glob("*.json"))
    packet = parse_work_review_packet(packet_file.read_bytes())
    submission = {
        "schema_version": "candidate_review_submission.v1",
        "packet_sha256": contract_sha256(packet),
        "reviewer_id": packet.reviewer_id,
        "submitted_at": (packet.created_at + timedelta(seconds=1)).isoformat(),
        "reviews": [
            {
                "result_sha256": contract_sha256(result),
                "judgment": {
                    "task_id": packet.items[0].pair.pair_id,
                    "label": "unknown",
                    "reason_codes": ["insufficient_evidence"],
                    "evidence_ids": [
                        e.evidence_id for e in packet.items[0].evidence if e.field == "raw.name"
                    ],
                },
            }
        ],
    }
    file = tmp_path / "fabricated-submission.json"
    file.write_text(json.dumps(submission), encoding="utf-8")
    import_labeling_review(root, file, expected_manifest_sha256=setup["manifest_sha256"])
    after = json.loads((root / "run/report.json").read_bytes())
    assert after["human_review"]["reviewed_by_at_least_one"] == 1
    assert after["gold_pairs"] == 0


def test_free_result_cannot_claim_model_generated_explanation(tmp_path):
    *_, result = run_free(tmp_path)
    data = result.model_dump(mode="json")
    data["agent"]["decision"]["explanation"] = "Invented rationale"
    with pytest.raises(ValueError):
        parse_labeling_result(json.dumps(data))
