"""Fabricated evidence/patch/scope probes; never business data or paid providers."""

import json
import sqlite3

import pytest
from test_labeling_compact import fixture_batch

from entity_matching.annotation.labeling_contracts import (
    MinimalLabelingConfig,
    parse_labeling_result,
)
from entity_matching.annotation.labeling_pipeline import run_labeling_setup, write_labeling_setup
from entity_matching.annotation.labeling_profiles import PROFILE_PIN
from entity_matching.annotation.legacy.labeling_minimal_contracts import MinimalAgentTurn
from entity_matching.annotation.legacy.labeling_minimal_policy import (
    MINIMAL_POLICY_PIN,
    shadow_reference_metrics,
)
from entity_matching.annotation.model_provider import ModelReply


class MinimalFixture:
    name = "fixture"

    def __init__(self, proposal=None, action=None):
        self.proposal = proposal or {
            "label": "unknown",
            "reason_code": "insufficient_evidence",
            "evidence_ids": ["L0", "R0"],
            "unknown_cause": "missing_identity",
        }
        self.action = action or {"action": "keep"}
        self.requests = []

    def complete_for_role(self, *, role, model, messages, max_tokens, timeout):
        self.requests.append({"role": role, "messages": messages})
        return ModelReply(
            json.dumps(self.proposal if role == "annotator" else self.action),
            model,
            100,
            50,
            stop_reason="end_turn",
        )


def run_minimal(tmp_path, proposal=None, action=None, left=None, right=None, **changes):
    batch = fixture_batch(left or "Bút bi AX", right or "Bút bi AX")
    config = MinimalLabelingConfig(
        provider="fixture",
        profile_config_sha256=PROFILE_PIN,
        minimal_policy_sha256=MINIMAL_POLICY_PIN,
        max_agent_steps=1,
        max_tool_calls=0,
        **changes,
    )
    root = tmp_path / "minimal"
    setup = write_labeling_setup(root, batch, config)
    provider = MinimalFixture(proposal, action)
    report = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    result = parse_labeling_result(
        json.dumps(json.loads((root / "run/results.json").read_bytes())[0])
    )
    return root, setup, provider, report, result


def mass_proposal(a="500 g", b="700 g", key="mass"):
    return {
        "label": "non_match",
        "reason_code": "identity_conflict",
        "evidence_ids": ["L0", "R0"],
        "attributes": [["L0", key, a], ["R0", key, b]],
        "discriminator": ["C0", "C1"],
    }


def test_minimal_keep_shadow_runs_even_when_would_not_route(tmp_path):
    root, setup, provider, report, result = run_minimal(tmp_path)
    assert (
        result.status == "review_ready" and result.schema_version == "candidate_labeling_result.v4"
    )
    assert not result.shadow_route.would_route and len(provider.requests) == 2
    assert result.agent_gate.accepted and result.patch_audit.action == "keep"
    assert report["shadow_router"]["would_not_route"] == 1
    assert (
        report["shadow_router"]["human_reference"]["reference_status"]
        == "NOT_EVALUATED_NO_HUMAN_REFERENCE"
    )
    assert not report["shadow_router"]["selective_calls_enabled"]
    run_labeling_setup(root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider)
    assert len(provider.requests) == 2
    assert "proposal-visible review mode" in provider.requests[1]["messages"][0]["content"]
    page = (root / "run/reviewer-01.html").read_text(encoding="utf-8")
    assert "Xem giải thích của LLM" not in page and "Controller gate" in page


def test_non_match_without_discriminator_is_policy_hold_not_technical_error(tmp_path):
    proposal = {
        "label": "non_match",
        "reason_code": "identity_conflict",
        "evidence_ids": ["L0", "R0"],
    }
    *_, report, result = run_minimal(tmp_path, proposal)
    assert report["states"] == {"review_ready": 1}
    assert (
        not result.agent_gate.accepted and "discriminator_missing" in result.agent_gate.issue_codes
    )
    assert result.routing == "policy_review" and report["controller_gate_passed_labels"] == {}


@pytest.mark.parametrize(
    "right,accepted,issue",
    [("700 g", True, None), ("0,5 kg", False, "discriminator_not_different")],
)
def test_discriminator_compares_roles_and_normalized_values(tmp_path, right, accepted, issue):
    *_, result = run_minimal(
        tmp_path,
        mass_proposal(b=right),
        left="Bút bi AX khối lượng 500 g",
        right="Bút bi AX khối lượng " + right,
    )
    assert result.agent_gate.accepted == accepted
    if issue:
        assert issue in result.agent_gate.issue_codes
    assert result.agent_gate.discriminator_verified == accepted


def test_source_valid_mass_cannot_become_brand_discriminator(tmp_path):
    *_, result = run_minimal(
        tmp_path,
        mass_proposal(key="brand"),
        left="Bút bi AX khối lượng 500 g",
        right="Bút bi AX khối lượng 700 g",
    )
    proof = next(p for p in result.agent_gate.role_proofs if p.ref == "C0")
    assert proof.source_valid and not proof.role_verified
    assert "discriminator_role_unverified" in result.agent_gate.issue_codes


def test_agent_patch_cannot_upgrade_unknown_to_match(tmp_path):
    *_, result = run_minimal(
        tmp_path, action={"action": "revise", "label": "match", "issue_code": "missing_identity"}
    )
    assert (
        not result.patch_audit.applied and "match_upgrade_denied" in result.patch_audit.block_codes
    )
    assert result.agent.decision.label == "unknown" and result.routing == "policy_review"


def test_lowering_match_to_non_match_still_needs_proof(tmp_path):
    proposal = {"label": "match", "reason_code": "identity_supported", "evidence_ids": ["L0", "R0"]}
    *_, result = run_minimal(
        tmp_path,
        proposal,
        {"action": "revise", "label": "non_match", "issue_code": "unsupported_discriminator"},
    )
    assert (
        not result.patch_audit.applied
        and "patch_discriminator_required" in result.patch_audit.block_codes
    )
    assert result.agent.decision.label == "match" and not result.agent_gate.accepted


def test_patch_to_unknown_keeps_claims_immutable(tmp_path):
    *_, result = run_minimal(
        tmp_path,
        mass_proposal(),
        {"action": "revise", "label": "unknown", "issue_code": "role_issue", "refs": ["C0"]},
        left="Bút bi AX 500 g",
        right="Bút bi AX 700 g",
    )
    assert result.patch_audit.applied and result.agent.decision.label == "unknown"
    assert result.agent_profile.facts == result.initial_profile.facts
    assert result.agent_proposal.attributes == result.initial_proposal.attributes


def test_extractor_gap_is_ticket_not_new_fact(tmp_path):
    *_, report, result = run_minimal(
        tmp_path,
        action={
            "action": "revise",
            "label": "unknown",
            "issue_code": "extractor_gap",
            "field": "brand",
            "refs": ["L0"],
        },
    )
    assert result.patch_audit.applied and not result.agent_profile.facts
    assert (
        result.agent_proposal.unknown_cause == "extractor_gap"
        and report["extractor_gap_pairs"] == 1
    )


@pytest.mark.parametrize(
    "extra", [{"attributes": []}, {"value": "invented"}, {"proposal": {}}, {"explanation": "x"}]
)
def test_agent_cannot_create_claims_or_replacement(extra):
    with pytest.raises(ValueError):
        MinimalAgentTurn.model_validate_json(
            json.dumps({"action": "revise", "label": "unknown", "issue_code": "role_issue"} | extra)
        )


def test_scope_enforce_excludes_without_any_model_call(tmp_path):
    _, _, provider, report, result = run_minimal(
        tmp_path, left="Phí dịch vụ ngân hàng", right="Phí dịch vụ ngân hàng", scope_mode="enforce"
    )
    assert len(provider.requests) == 0 and result.status == "excluded" and result.initial is None
    assert report["excluded_pairs"] == 1 and report["eligible_pairs"] == 0
    assert report["failure_reasons"] == {} and report["end_to_end"]["not_completed"] == 0
    assert report["gold_pairs"] == 0


def test_scope_shadow_keeps_original_benchmark_denominator(tmp_path):
    _, _, provider, report, result = run_minimal(
        tmp_path, left="Phí dịch vụ ngân hàng", right="Phí dịch vụ ngân hàng"
    )
    assert (
        len(provider.requests) == 2 and report["input_pairs"] == 1 and report["excluded_pairs"] == 0
    )
    assert result.scope.eligibility == "out_of_scope" and result.routing == "policy_review"


def test_ticket_printer_is_not_excluded_by_keyword(tmp_path):
    *_, result = run_minimal(tmp_path, left="Máy in vé AX", right="Máy in vé AX")
    assert result.scope.eligibility == "scope_review" and result.status == "review_ready"


def test_common_fallback_floor_is_not_empty(tmp_path):
    *_, result = run_minimal(tmp_path, left="Vật liệu thử AX", right="Vật liệu thử AX")
    assert {"product_type", "sellable_unit", "pack_structure"} <= set(
        result.initial_gate.requirements["left"]
    )


def test_replay_rejects_tampered_gate(tmp_path):
    root, setup, provider, _, _ = run_minimal(tmp_path)
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        value = json.loads(db.execute("SELECT result FROM pairs").fetchone()[0])
        value["agent_gate"]["accepted"] = False
        db.execute("UPDATE pairs SET result=?", (json.dumps(value),))
    with pytest.raises(ValueError):
        run_labeling_setup(
            root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
        )


def test_shadow_reference_metric_can_measure_missed_errors_without_tuning(tmp_path):
    *_, result = run_minimal(tmp_path)
    report = shadow_reference_metrics([result], {result.item_sha256: "non_match"})
    assert report["outside_router_reference_pairs"] == report["initial_errors_outside_router"] == 1
    assert report["not_a_gold_release"]


def test_minimal_prepare_pins_six_independent_jobs_without_provider(tmp_path, monkeypatch):
    from test_labeling_optimized_setup import frozen_fixture

    from entity_matching.annotation.legacy.labeling_optimized_setup import (
        JOBS,
        prepare_optimized_comparison,
        resolve_optimized_job,
    )

    def forbidden(*args, **kwargs):
        pytest.fail("Offline prepare must not contact provider")

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", forbidden)
    source, pin = frozen_fixture(tmp_path)
    root, index = tmp_path / "comparison", tmp_path / "index.json"
    prepare_optimized_comparison(
        root, index, selection=source, selection_pin=pin, fixture=True, minimal_review=True
    )
    assert json.loads(index.read_bytes())["schema_version"] == "optimized_comparison_index.v3"
    ids = []
    for job in JOBS:
        directory, _, config, count = resolve_optimized_job(index, job)
        assert count == (2 if job.endswith("-smoke") else 40)
        assert config.protocol == "compact_profile.minimal_review.v1"
        assert config.router_mode == config.scope_mode == "shadow"
        assert not (directory / "run/ledger.sqlite3").exists()
        ids.append(config.execution_id)
    assert len(set(ids)) == 6


def test_retyped_fact_keeps_original_extractor_key(tmp_path):
    provider = MinimalFixture()

    def response(*, role, model, messages, max_tokens, timeout):
        provider.requests.append({"role": role, "messages": messages})
        if role == "annotator":
            payload = json.loads(messages[1]["content"])
            mass = next(f for f in payload["facts"] if f["side"] == "left" and f["key"] == "mass")
            value = {
                "label": "unknown",
                "reason_code": "insufficient_evidence",
                "unknown_cause": "ambiguous_role",
                "evidence_ids": ["L0", "R0"],
                "attributes": [{"side": "left", "key": "brand", "fact_id": mass["id"]}],
            }
        else:
            value = {"action": "keep"}
        return ModelReply(json.dumps(value), model, 100, 50)

    provider.complete_for_role = response
    batch = fixture_batch("Bút bi AX khối lượng 500 g", "Bút bi AX khối lượng 500 g")
    config = MinimalLabelingConfig(
        provider="fixture",
        profile_config_sha256=PROFILE_PIN,
        minimal_policy_sha256=MINIMAL_POLICY_PIN,
        max_agent_steps=1,
        max_tool_calls=0,
    )
    root = tmp_path / "retyped"
    setup = write_labeling_setup(root, batch, config)
    run_labeling_setup(root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider)
    r = parse_labeling_result(json.dumps(json.loads((root / "run/results.json").read_bytes())[0]))
    p = next(p for p in r.initial_gate.role_proofs if p.ref == "C0")
    assert (
        p.original_key == "mass"
        and p.claimed_key == "brand"
        and p.source_valid
        and not p.role_verified
    )


def test_shadow_mode_cannot_be_switched_to_selective_without_new_contract():
    with pytest.raises(ValueError):
        MinimalLabelingConfig(
            profile_config_sha256=PROFILE_PIN,
            minimal_policy_sha256=MINIMAL_POLICY_PIN,
            max_agent_steps=1,
            max_tool_calls=0,
            router_mode="selective",
        )


def test_complete_positive_can_pass_role_and_coverage_gate(tmp_path):
    text = "Loại hàng bút bi; thương hiệu AX; dòng sản phẩm S1; công nghệ viết mực dầu; ngòi 0.5 mm; màu mực đỏ; đơn vị bán chiếc; quy cách bán hộp 12 cây"
    values = {
        "product_type": "bút bi",
        "brand": "AX",
        "product_line": "S1",
        "writing_medium": "mực dầu",
        "tip_size": "0.5 mm",
        "ink_color": "đỏ",
        "sellable_unit": "chiếc",
        "pack_structure": "hộp 12 cây",
    }
    proposal = {
        "label": "match",
        "reason_code": "identity_supported",
        "evidence_ids": ["L0", "R0"],
        "attributes": [
            [source, key, value] for source in ["L0", "R0"] for key, value in values.items()
        ],
    }
    *_, result = run_minimal(
        tmp_path,
        proposal,
        left=text,
        right=text,
        max_request_bytes=12000,
        max_output_tokens=768,
        annotator_output_tokens=512,
        agent_output_tokens=768,
    )
    assert result.status == "review_ready" and result.agent_gate.accepted
    assert result.agent_gate.coverage.identity_coverage_complete
    assert result.routing == "human_review" and not result.gold_approved


def test_different_brand_strings_are_not_proof_without_alias_registry(tmp_path):
    proposal = {
        "label": "non_match",
        "reason_code": "identity_conflict",
        "evidence_ids": ["L0", "R0"],
        "attributes": [["L0", "brand", "AX"], ["R0", "brand", "BY"]],
        "discriminator": ["C0", "C1"],
    }
    *_, result = run_minimal(
        tmp_path, proposal, left="Bút bi thương hiệu AX", right="Bút bi thương hiệu BY"
    )
    assert not result.agent_gate.accepted
    assert "discriminator_comparator_unverified" in result.agent_gate.issue_codes


@pytest.mark.parametrize("workers", [1, 4])
def test_excluded_batch_does_not_trip_failure_halt_and_resumes(tmp_path, workers):
    from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
    from entity_matching.annotation.legacy.labeling_demo import fabricated_labeling_batch

    batch = fabricated_labeling_batch(4)
    items = []
    for item in batch.items:
        evidence = tuple(
            EvidenceText.model_validate(
                e.model_dump()
                | {
                    "text": "Phí dịch vụ ngân hàng",
                    "text_sha256": text_sha256("Phí dịch vụ ngân hàng"),
                    "status": "observed",
                }
            )
            if e.field == "raw.name"
            else e
            for e in item.evidence
        )
        items.append(item.model_copy(update={"evidence": evidence}))
    batch = batch.model_copy(update={"items": tuple(items)})
    config = MinimalLabelingConfig(
        provider="fixture",
        profile_config_sha256=PROFILE_PIN,
        minimal_policy_sha256=MINIMAL_POLICY_PIN,
        max_agent_steps=1,
        max_tool_calls=0,
        scope_mode="enforce",
        max_consecutive_failures=1,
    )
    root = tmp_path / "excluded"
    setup = write_labeling_setup(root, batch, config)
    provider = MinimalFixture()
    report = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider, workers=workers
    )
    assert report["states"] == {"excluded": 4} and report["stop_reason"] is None
    assert not provider.requests and report["end_to_end"]["not_completed"] == 0
    again = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider, workers=workers
    )
    assert again["states"] == report["states"] and not provider.requests
