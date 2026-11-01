"""Fabricated replies only; diagnostics must never serialize untrusted errors."""

import json
import sqlite3
from dataclasses import replace

import pytest

from entity_matching.annotation.labeling_contracts import LabelingConfig
from entity_matching.annotation.labeling_diagnostics import safe_finish_reason, safe_stop_reason
from entity_matching.annotation.labeling_pipeline import run_labeling_setup, write_labeling_setup
from entity_matching.annotation.labeling_runtime import CallLedger
from entity_matching.annotation.legacy.labeling_demo import (
    FixtureLabeler,
    fabricated_labeling_batch,
)


def run(tmp_path, provider, **changes):
    root = tmp_path / "setup"
    setup = write_labeling_setup(
        root, fabricated_labeling_batch(1), LabelingConfig(provider="fixture", **changes)
    )
    report = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    calls = json.loads((root / "run/calls.json").read_bytes())
    return report, calls


class BrokenOnce(FixtureLabeler):
    def __init__(self, mutation, *, role="annotator"):
        super().__init__()
        self.mutation, self.role, self.broken = mutation, role, False

    def complete(self, **kwargs):
        reply = replace(super().complete(**kwargs), stop_reason="end_turn")
        role = "annotator" if kwargs["model"] == "claude-sonnet-5-5" else "agent"
        if role != self.role or self.broken:
            return reply
        self.broken = True
        value = json.loads(reply.content)
        payload = json.loads(kwargs["messages"][1]["content"])
        value = self.mutation(value, payload)
        return replace(reply, content=value if isinstance(value, str) else json.dumps(value))


@pytest.mark.parametrize("role", ["annotator", "agent"])
def test_parse_failure_keeps_each_attempt_and_never_raw_output(tmp_path, role):
    report, calls = run(tmp_path, BrokenOnce(lambda v, p: "FABRICATED-PRIVATE-REPLY", role=role))
    assert report["states"] == {"review_ready": 1}
    stage = [c for c in calls if c["role"] == role]
    assert [c["turn_attempt"] for c in stage] == [1, 2]
    assert [c["stage_call_index"] for c in stage] == [1, 2]
    assert [c["retry_remaining_before"] for c in stage] == [1, 0]
    assert stage[0]["retry_disposition"] == "retry_scheduled"
    assert stage[0]["finish_reason"] == "stop" and stage[0]["stop_reason"] == "end_turn"
    errors = json.loads(stage[0]["validation_errors_json"])
    assert errors == [
        {
            "target": "response_schema",
            "family": "format",
            "validator_code": "json_invalid",
            "field_path": "$",
        }
    ]
    assert "FABRICATED-PRIVATE-REPLY" not in json.dumps(calls)
    assert stage[1]["code"] == "accepted" and stage[1]["validation_errors_json"] is None


def test_multiple_field_errors_strip_unknown_keys_and_inputs(tmp_path):
    def mutate(v, p):
        del v["decision"]["label"]
        v["decision"]["explanation"] = 123
        v["FABRICATED-PRIVATE-KEY"] = "FABRICATED-PRIVATE-VALUE"
        return v

    _, calls = run(tmp_path, BrokenOnce(mutate))
    errors = json.loads(calls[0]["validation_errors_json"])
    assert {(e["family"], e["field_path"]) for e in errors} == {
        ("required_field", "$.decision.label"),
        ("type", "$.decision.explanation"),
        ("contract", "$.*"),
    }
    assert "FABRICATED-PRIVATE" not in json.dumps(calls)


@pytest.mark.parametrize("role", ["annotator", "agent"])
def test_source_alias_failure_is_not_retryable_and_has_field(tmp_path, role):
    def mutate(v, p):
        proposal = v if role == "annotator" else v["proposal"]
        proposal["decision"]["evidence_ids"][0] = "FABRICATED-PRIVATE-ALIAS"
        return v

    report, calls = run(tmp_path, BrokenOnce(mutate, role=role))
    assert report["failure_reasons"] == {"source_invalid": 1}
    assert calls[-1]["retry_disposition"] == "not_retryable"
    error = json.loads(calls[-1]["validation_errors_json"])[0]
    assert error == {
        "target": "analysis_binding",
        "family": "alias",
        "validator_code": "source_alias",
        "field_path": "$.decision.evidence_ids[0]",
    }
    assert len([c for c in calls if c["role"] == role]) == 1
    assert "FABRICATED-PRIVATE-ALIAS" not in json.dumps(calls)


@pytest.mark.parametrize(
    "kind,path",
    [("hash", "text_sha256"), ("span", "end"), ("side", "evidence_id"), ("value", "value")],
)
def test_source_failure_reason_and_exact_field(tmp_path, kind, path):
    def mutate(v, p):
        row = next(e for e in p["evidence"] if e["evidence_id"] == "left:raw.name")
        span = {
            "evidence_id": row["evidence_id"],
            "text_sha256": row["text_sha256"],
            "start": 0,
            "end": 1,
        }
        if kind == "hash":
            span["text_sha256"] = "f" * 64
        elif kind == "span":
            span["end"] = 10000
        elif kind == "side":
            span["evidence_id"] = "right:raw.name"
        v["left"] = [
            {
                "name": "brand",
                "status": "observed",
                "value": "FABRICATED-PRIVATE-VALUE" if kind == "value" else row["text"][:1],
                "spans": [span],
            }
        ]
        return v

    report, calls = run(tmp_path, BrokenOnce(mutate))
    assert report["failure_reasons"] == {"source_invalid": 1}
    error = json.loads(calls[0]["validation_errors_json"])[0]
    # Both fixture names are the same, so side mismatch reaches the side check.
    assert error["validator_code"] == "source_" + kind
    assert error["field_path"] == (
        "$.left.facts[0].value" if kind == "value" else "$.left.facts[0].spans[0]." + path
    )
    assert "FABRICATED-PRIVATE-VALUE" not in json.dumps(calls)


def test_truncation_is_recorded_separately_before_retry(tmp_path):
    class Truncated(FixtureLabeler):
        def complete(self, **kwargs):
            first = not self.requests
            reply = super().complete(**kwargs)
            return (
                replace(reply, finish_reason="incomplete", stop_reason="max_tokens")
                if first
                else reply
            )

    report, calls = run(tmp_path, Truncated())
    assert report["states"] == {"review_ready": 1}
    assert calls[0]["code"] == "output_truncated"
    assert calls[0]["finish_reason"] == "incomplete" and calls[0]["stop_reason"] == "max_tokens"
    assert calls[0]["retry_disposition"] == "retry_scheduled"
    assert calls[0]["validation_errors_json"] is None


def test_shared_retry_exhaustion_is_explicit_at_agent(tmp_path):
    class BothBroken(FixtureLabeler):
        def __init__(self):
            super().__init__()
            self.seen = set()

        def complete(self, **kwargs):
            reply = super().complete(**kwargs)
            if kwargs["model"] not in self.seen:
                self.seen.add(kwargs["model"])
                return replace(reply, content="FABRICATED-PRIVATE-REPLY")
            return reply

    report, calls = run(tmp_path, BothBroken())
    assert report["failure_reasons"] == {"schema_invalid": 1}
    assert len(calls) == 3 and calls[-1]["role"] == "agent"
    assert calls[-1]["turn_attempt"] == 1 and calls[-1]["retry_remaining_before"] == 0
    assert calls[-1]["retry_budget_scope"] == "shared_pair"
    assert calls[-1]["retry_disposition"] == "retry_budget_exhausted"


def test_legacy_rows_do_not_acquire_fabricated_stop_reasons():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE calls(seq INTEGER PRIMARY KEY,code TEXT)")
    db.execute("INSERT INTO calls VALUES(1,'accepted')")
    CallLedger(db, LabelingConfig(provider="fixture"))
    assert db.execute("SELECT stop_reason,finish_reason,turn_attempt FROM calls").fetchone() == (
        None,
        None,
        None,
    )


@pytest.mark.parametrize("value", ["FABRICATED-PRIVATE", [], {}])
def test_finish_diagnostics_allowlist_untrusted_values(value):
    assert safe_finish_reason(value) == "other" and safe_stop_reason(value) == "other"
