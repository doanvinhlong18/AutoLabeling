"""Fabricated fixtures: source integrity, protocol compatibility and bounded calls."""

import json
from dataclasses import replace

import pytest

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
from entity_matching.annotation.labeling_contracts import (
    OptimizedLabelingConfig,
    parse_labeling_result,
)
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    run_labeling_setup,
    write_labeling_setup,
)
from entity_matching.annotation.labeling_profiles import (
    PROFILE_PIN,
    load_profiles,
    resolve_profile,
    verified_pack_quote,
)
from entity_matching.annotation.labeling_review import parse_work_review_packet
from entity_matching.annotation.legacy.labeling_compact_contracts import CompactLabelingResult
from entity_matching.annotation.legacy.labeling_demo import fabricated_labeling_batch
from entity_matching.annotation.model_provider import ModelReply


def fixture_batch(left=None, right=None, unit=None):
    batch = fabricated_labeling_batch(1)
    item = batch.items[0]
    evidence = []
    for e in item.evidence:
        side = "left" if e.record == item.pair.left else "right"
        text = (left if side == "left" else right) if e.field == "raw.name" else unit
        if text is not None:
            e = EvidenceText.model_validate_json(
                json.dumps(
                    {
                        **e.model_dump(mode="json"),
                        "text": text,
                        "text_sha256": text_sha256(text),
                        "status": "observed",
                    }
                )
            )
        evidence.append(e)
    return batch.model_copy(
        update={"items": (item.model_copy(update={"evidence": tuple(evidence)}),)}
    )


def compact_config(**changes):
    values = {
        "provider": "fixture",
        "protocol": "compact_profile.v1",
        "profile_config_sha256": PROFILE_PIN,
        "max_tool_calls": 0,
        "max_agent_steps": 1,
        "max_pair_calls": 3,
        "max_output_tokens": 768,
        "annotator_output_tokens": 512,
        "agent_output_tokens": 768,
    }
    return OptimizedLabelingConfig(**(values | changes))


class CompactFixture:
    name = "fixture"

    def __init__(self, mutation=None, agent=None):
        self.requests = []
        self.mutation, self.agent = mutation, agent

    def complete_for_role(self, *, role, model, messages, max_tokens, timeout):
        self.requests.append(
            {"role": role, "model": model, "messages": messages, "max_tokens": max_tokens}
        )
        value = {
            "label": "unknown",
            "reason_code": "insufficient_evidence",
            "evidence_ids": ["L0", "R0"],
            "explanation": "Fabricated incomplete identity.",
        }
        if role == "agent":
            value = self.agent or {
                "action": "keep",
                "explanation": "Insufficient source identity remains.",
            }
        if self.mutation:
            value = self.mutation(role, value, messages, len(self.requests))
        return ModelReply(
            value if isinstance(value, str) else json.dumps(value),
            model,
            100,
            100,
            stop_reason="end_turn",
        )


def run(tmp_path, provider=None, batch=None, **changes):
    root = tmp_path / "setup"
    config = compact_config(**changes)
    batch = batch or fixture_batch()
    setup = write_labeling_setup(root, batch, config)
    provider = provider or CompactFixture()
    report = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    calls = json.loads((root / "run/calls.json").read_bytes())
    results = [
        parse_labeling_result(json.dumps(x))
        for x in json.loads((root / "run/results.json").read_bytes())
    ]
    return root, setup, provider, report, calls, results


@pytest.mark.parametrize(
    "llm,agent",
    [("claude-sonnet-5-5", "claude-opus-5-5"), ("claude-haiku-5-5", "claude-sonnet-5-5")],
)
def test_compact_two_roles_roundtrip_and_resume_no_paid_replay(tmp_path, llm, agent):
    root, setup, provider, report, calls, results = run(
        tmp_path, annotator_model=llm, agent_model=agent
    )
    assert report["states"] == {"review_ready": 1} and report["gold_pairs"] == 0
    assert isinstance(results[0], CompactLabelingResult)
    assert results[0].initial.decision.label == results[0].agent.decision.label == "unknown"
    assert [c["requested_model"] for c in calls] == [llm, agent]
    sent = json.dumps(provider.requests)
    assert (
        "response_schema" not in sent
        and "text_sha256" not in sent
        and "fabricated-scope" not in sent
    )
    again = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    assert len(provider.requests) == 2 and again["states"] == report["states"]
    packet_file = next((root / "run/review-packets").glob("*.json"))
    packet = parse_work_review_packet(packet_file.read_bytes())
    assert packet.schema_version == "candidate_review_packet.v2"
    assert contract_sha256(packet) == packet_file.stem


def test_quote_offsets_are_backend_owned_unicode_codepoints(tmp_path):
    def mutate(role, value, messages, index):
        if role == "annotator":
            value["attributes"] = [
                {"side": "left", "key": "brand", "source": "L0", "quote": "AX"},
                {"side": "right", "key": "brand", "source": "R0", "quote": "AX"},
            ]
        return value

    *_, results = run(
        tmp_path, CompactFixture(mutate), fixture_batch("🧪 Nước ngọt AX", "Nước ngọt AX")
    )
    fact = results[0].initial_profile.facts[0]
    assert fact.span.start == len("🧪 Nước ngọt ") and fact.value == "AX"
    assert fact.span.text_sha256 == text_sha256("🧪 Nước ngọt AX")


def test_short_quote_triplets_preserve_explicit_source_side(tmp_path):
    def mutate(role, value, messages, index):
        if role == "annotator":
            value["attributes"] = [
                ["L0", "manufacturer_model", "F0"],
                ["R0", "manufacturer_model", "F0"],
            ]
        return value

    *_, results = run(tmp_path, CompactFixture(mutate))
    facts = results[0].initial_profile.facts
    assert [f.side for f in facts] == ["left", "right"] and all(f.value == "F0" for f in facts)


@pytest.mark.parametrize(
    "kind,code",
    [
        ("wrong_side", "source_side"),
        ("absent_quote", "source_span"),
        ("repeated_quote", "source_span"),
        ("unknown_key", "source_alias"),
        ("unknown_fact", "source_alias"),
    ],
)
def test_bad_source_claim_fails_without_retry_or_raw_diagnostics(tmp_path, kind, code):
    def mutate(role, value, messages, index):
        if role != "annotator":
            return value
        claim = {"side": "left", "key": "brand", "source": "L0", "quote": "AX"}
        if kind == "wrong_side":
            claim["source"] = "R0"
        elif kind == "absent_quote":
            claim["quote"] = "FABRICATED-PRIVATE"
        elif kind == "unknown_key":
            claim["key"] = "FABRICATED-PRIVATE"
        elif kind == "unknown_fact":
            claim = {"side": "left", "key": "brand", "fact_id": "FAKE"}
        value["attributes"] = [claim]
        return value

    batch = fixture_batch(
        "Nước ngọt AX AX" if kind == "repeated_quote" else "Nước ngọt AX", "Nước ngọt AX"
    )
    _, _, provider, report, calls, _ = run(tmp_path, CompactFixture(mutate), batch)
    assert report["failure_reasons"] == {"source_invalid": 1} and len(provider.requests) == 1
    errors = json.loads(calls[0]["validation_errors_json"])
    assert errors[0]["validator_code"] == code and errors[0]["field_path"].startswith(
        "$.attributes[0]"
    )
    assert "FABRICATED-PRIVATE" not in json.dumps(calls)


def test_schema_retry_is_shared_and_truncation_remains_distinct(tmp_path):
    def mutate(role, value, messages, index):
        return "FABRICATED-PRIVATE" if index == 1 else value

    _, _, provider, report, calls, _ = run(tmp_path, CompactFixture(mutate))
    assert report["states"] == {"review_ready": 1} and len(provider.requests) == 3
    assert calls[0]["code"] == "schema_invalid" and calls[1]["turn_attempt"] == 2
    assert calls[-1]["role"] == "agent" and calls[-1]["retry_remaining_before"] == 0
    assert "FABRICATED-PRIVATE" not in json.dumps(provider.requests)
    repair = json.loads(provider.requests[1]["messages"][-1]["content"])
    assert repair["field_errors"] == [
        {"family": "format", "validator_code": "json_invalid", "field_path": "$"}
    ]


def test_compact_native_truncation_records_reason_and_shared_retry(tmp_path):
    class Truncated(CompactFixture):
        def complete_for_role(self, **kwargs):
            reply = super().complete_for_role(**kwargs)
            return (
                replace(reply, finish_reason="incomplete", stop_reason="max_tokens")
                if len(self.requests) == 1
                else reply
            )

    _, _, provider, report, calls, _ = run(tmp_path, Truncated())
    assert report["states"] == {"review_ready": 1} and len(provider.requests) == 3
    assert calls[0]["code"] == "output_truncated" and calls[0]["stop_reason"] == "max_tokens"
    assert calls[0]["retry_disposition"] == "retry_scheduled"


def test_compact_call_cap_counts_failed_pair_in_full_denominator(tmp_path):
    _, _, provider, report, _, results = run(tmp_path, max_calls=1)
    assert len(provider.requests) == 1 and results[0].status == "failed"
    assert report["end_to_end"]["denominator"] == 1 and report["end_to_end"]["not_completed"] == 1
    assert report["final_labels"] == {} and report["stop_reason"] == "batch_budget_exhausted"


def test_role_output_usage_cannot_exceed_actual_role_cap(tmp_path):
    class OverLimit(CompactFixture):
        def complete_for_role(self, **kwargs):
            reply = super().complete_for_role(**kwargs)
            return replace(reply, output_tokens=kwargs["max_tokens"] + 1)

    _, _, provider, report, _, _ = run(tmp_path, OverLimit())
    assert len(provider.requests) == 1 and report["stop_reason"] == "usage_unavailable_or_invalid"
    assert report["final_labels"] == {}


def test_mocked_hhtech_compact_wire_keeps_keys_and_cache_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-llm")
    monkeypatch.setenv("API_KEY_AGENT", "fabricated-agent")
    requests = []

    def transport(url, payload, timeout, **kwargs):
        requests.append((kwargs["extra_headers"]["x-api-key"], payload["max_tokens"]))
        value = (
            {
                "label": "unknown",
                "reason_code": "insufficient_evidence",
                "evidence_ids": ["L0", "R0"],
                "explanation": "Fabricated.",
            }
            if len(requests) == 1
            else {"action": "keep"}
        )
        assert "response_schema" not in json.dumps(payload)
        return {
            "model": payload["model"],
            "content": [{"type": "text", "text": json.dumps(value)}],
            "stop_reason": "end_turn",
            "usage": {
                "input_tokens": 100,
                "output_tokens": 20,
                "cache_creation_input_tokens": 11,
                "cache_read_input_tokens": 80,
            },
        }

    monkeypatch.setattr("entity_matching.annotation.model_provider._http_json", transport)
    setup = write_labeling_setup(
        tmp_path / "setup", fixture_batch(), compact_config(provider="hhtech")
    )
    report = run_labeling_setup(
        tmp_path / "setup", expected_manifest_sha256=setup["manifest_sha256"], live=True
    )
    assert report["states"] == {"review_ready": 1} and requests == [
        ("fabricated-llm", 512),
        ("fabricated-agent", 768),
    ]
    assert report["role_usage"]["annotator"]["input_tokens"] == 191 and report["cost_usd"] is None
    assert report["role_usage"]["annotator"]["uncached_input_tokens"] == 100
    assert report["role_usage"]["agent"]["cache_read_input_tokens"] == 80


def test_compact_parallel_workers_share_call_budget(tmp_path):
    config = compact_config(max_calls=4)
    setup = write_labeling_setup(tmp_path / "setup", fabricated_labeling_batch(5), config)
    provider = CompactFixture()
    report = run_labeling_setup(
        tmp_path / "setup",
        expected_manifest_sha256=setup["manifest_sha256"],
        provider=provider,
        workers=4,
    )
    assert len(provider.requests) <= 4 and report["end_to_end"]["denominator"] == 5
    assert report["end_to_end"]["not_completed"] >= 1 and report["gold_pairs"] == 0


def test_match_without_profile_coverage_routes_policy_without_faking_unknown(tmp_path):
    def mutate(role, value, messages, index):
        if role == "annotator":
            value.update(label="match", reason_code="identity_supported")
        return value

    _, _, _, report, _, results = run(tmp_path, CompactFixture(mutate))
    assert report["final_labels"] == {"match": 1}
    assert (
        results[0].routing == "policy_review"
        and not results[0].agent_profile.identity_coverage_complete
    )
    assert results[0].validation.level == "warning" and not results[0].gold_approved


def test_composite_unit_quantity_offered_with_source_and_conflict_flag(tmp_path):
    root, _, provider, _, _, results = run(
        tmp_path, batch=fixture_batch("Nước ngọt AX 1.5 L", "Nước ngọt AX 1.5 L", "chai 330 ml")
    )
    payload = json.loads(provider.requests[0]["messages"][1]["content"])
    assert "possible_internal_quantity_conflict" in payload["evidence_flags"]
    assert any(
        f["key"] == "quantity_in_unit" and f["value"] == "330 ml" and f["source"] == "L1"
        for f in payload["facts"]
    )
    assert "possible_internal_quantity_conflict" in results[0].agent_profile.issues
    assert (root / "run/reviewer-01.html").exists()


def test_profile_drift_rejected_before_dispatch(tmp_path):
    with pytest.raises(LabelingPipelineError):
        write_labeling_setup(
            tmp_path / "bad", fixture_batch(), compact_config(profile_config_sha256="f" * 64)
        )


def test_complete_ssd_match_uses_name_pack_even_when_unit_column_missing(tmp_path):
    name = "SSD AX model S1 capacity 8 GB form M.2 protocol NVMe variant V1 1 chiếc"
    attributes = {
        "product_type": "SSD",
        "brand": "AX",
        "manufacturer_model": "S1",
        "capacity_per_module": "8 GB",
        "form_factor": "M.2",
        "interface_and_protocol": "NVMe",
        "ssd_variant": "V1",
        "sellable_unit": "chiếc",
        "pack_structure": "1 chiếc",
    }

    def mutate(role, value, messages, index):
        if role == "annotator":
            value.update(
                label="match",
                reason_code="identity_supported",
                attributes=[
                    {"side": side, "key": key, "source": source, "quote": quote}
                    for side, source in [("left", "L0"), ("right", "R0")]
                    for key, quote in attributes.items()
                ],
            )
        return value

    _, _, _, report, _, results = run(tmp_path, CompactFixture(mutate), fixture_batch(name, name))
    result = results[0]
    assert report["states"] == {"review_ready": 1} and report["policy_review_pairs"] == 0
    assert result.agent_profile.identity_coverage_complete and result.routing == "human_review"
    assert not result.agent_profile.label_truth_verified and not result.gold_approved


def test_agent_can_revise_with_new_source_quotes(tmp_path):
    agent = {
        "action": "revise",
        "proposal": {
            "label": "non_match",
            "reason_code": "identity_conflict",
            "evidence_ids": ["L0", "R0"],
            "explanation": "Different stated volumes.",
            "attributes": [
                {
                    "side": "left",
                    "key": "net_content_per_base_item",
                    "source": "L0",
                    "quote": "1.5 L",
                },
                {
                    "side": "right",
                    "key": "net_content_per_base_item",
                    "source": "R0",
                    "quote": "2 L",
                },
            ],
        },
    }
    _, _, _, report, _, results = run(
        tmp_path,
        CompactFixture(agent=agent),
        fixture_batch("Nước ngọt AX 1.5 L", "Nước ngọt AX 2 L"),
    )
    assert report["agent_label_changes"] == 1 and results[0].review_action == "revise"
    assert (
        results[0].initial.decision.label == "unknown"
        and results[0].agent.decision.label == "non_match"
    )


def test_existing_fact_reference_preserves_exact_source(tmp_path):
    def mutate(role, value, messages, index):
        if role == "annotator":
            payload = json.loads(messages[1]["content"])
            fact = next(
                f
                for f in payload["facts"]
                if f["side"] == "left" and f["key"] == "manufacturer_model"
            )
            value["attributes"] = [
                {"side": "left", "key": "manufacturer_model", "fact_id": fact["id"]}
            ]
        return value

    *_, results = run(tmp_path, CompactFixture(mutate))
    assert results[0].initial_profile.facts[0].value == "F0"


def test_modified_profile_quote_is_rejected_before_resume(tmp_path):
    import sqlite3

    def mutate(role, value, messages, index):
        if role == "annotator":
            value["attributes"] = [
                {"side": "left", "key": "manufacturer_model", "source": "L0", "quote": "F0"}
            ]
        return value

    root, setup, provider, _, _, _ = run(tmp_path, CompactFixture(mutate))
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        row = json.loads(db.execute("SELECT result FROM pairs").fetchone()[0])
        row["agent_profile"]["facts"][0]["value"] = "FABRICATED-PRIVATE-TAMPER"
        db.execute("UPDATE pairs SET result=?", (json.dumps(row),))
    with pytest.raises(ValueError, match="binding failed"):
        run_labeling_setup(
            root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
        )
    assert len(provider.requests) == 2


@pytest.mark.parametrize(
    "name,profile",
    [
        ("Nước ngọt AX", "beverage_packaged"),
        ("Bánh quy AX", "food_packaged"),
        ("Thép tấm AX", "steel_sheet_bar"),
        ("Ống PVC AX", "pipe_fitting"),
        ("Bu lông AX", "fastener"),
        ("RAM AX DDR4 8 GB", "electronics_ssd_ram"),
        ("Bút bi AX", "writing_instrument"),
    ],
)
def test_conservative_profile_resolution(name, profile):
    assert resolve_profile(name)[:2] == ("identified", profile)
    assert len(load_profiles(PROFILE_PIN)["profiles"]) == 7


@pytest.mark.parametrize("name", ["Bìa hồ sơ", "Ống hút", "Tên chung", "Bút bi AX và SSD BX"])
def test_no_keyword_shortcuts_for_ambiguous_or_unsupported_products(name):
    assert resolve_profile(name)[0] in {"ambiguous", "unsupported"}


@pytest.mark.parametrize(
    "quote,expected",
    [
        ("hộp 500 g", False),
        ("chai", False),
        ("x12", False),
        ("hộp 12 cây", True),
        ("1 chai", True),
        ("hộp 2x500g", True),
    ],
)
def test_pack_not_inferred_from_measurement_or_unit_alone(quote, expected):
    assert verified_pack_quote(quote) is expected
