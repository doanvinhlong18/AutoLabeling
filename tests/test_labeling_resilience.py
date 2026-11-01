"""Fabricated outage/recovery probes. No real credentials, business rows or HTTP calls."""

import json
import sqlite3
import urllib.error

import pytest
from test_labeling_decision_review import submission
from test_labeling_decision_runtime import DecisionFixture
from test_labeling_job import job_config, prepare

from entity_matching.annotation.labeling_job_contracts import ResilientJobConfig
from entity_matching.annotation.labeling_job_recovery import (
    capture_job_snapshot,
    prepare_job_continuation,
)
from entity_matching.annotation.labeling_job_review import import_job_review
from entity_matching.annotation.labeling_job_runtime import JobReservationGuard, run_labeling_job
from entity_matching.annotation.labeling_job_setup import load_labeling_job
from entity_matching.annotation.labeling_review import parse_work_review_packet
from entity_matching.annotation.labeling_runtime import StopLabeling
from entity_matching.annotation.model_provider import HHTechProvider, ProviderError, _http_json

VALID = {
    "label": "unknown",
    "reason_code": "insufficient_evidence",
    "evidence_ids": ["L0", "R0"],
    "unknown_cause": "missing_identity",
}


def resilient(**changes):
    original = job_config(workers=1)
    return ResilientJobConfig.model_validate_json(
        json.dumps(
            original.model_dump(mode="json")
            | {"schema_version": "candidate_labeling_job_config.v2", "provider_cooldown_seconds": 0}
            | changes
        )
    )


def test_isolated_error_does_not_stop_pending_and_is_not_silently_replayed(tmp_path):
    root, pin, _ = prepare(tmp_path, resilient())
    provider = DecisionFixture([ProviderError("PRIVATE", kind="connection_error"), VALID])
    result = run_labeling_job(root, pin, provider=provider)
    assert len(provider.requests) == 12 and result["states"] == {"failed": 1, "review_ready": 11}
    assert result["stop_reason"] is None and result["status"] == "INCOMPLETE"
    assert result["provider_error_kinds"] == {"connection_error": 1}
    assert result["role_usage"]["annotator"]["reserved_uncertain_tokens"] > 0
    assert "PRIVATE" not in (root / "run/report.json").read_text()


def test_explicit_recovery_during_same_run_is_bounded_and_charged_to_global_retry_budget(tmp_path):
    root, pin, _ = prepare(tmp_path, resilient())
    provider = DecisionFixture([ProviderError("PRIVATE"), VALID])
    result = run_labeling_job(root, pin, provider=provider, recover_provider_failures=True)
    assert len(provider.requests) == 13 and result["states"] == {"review_ready": 12}
    assert result["retry_calls"] == 1 and result["status"] == "MACHINE_PROCESSING_COMPLETE"
    assert result["role_usage"]["annotator"]["reserved_uncertain_tokens"] > 0
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM provider_recoveries").fetchone()[0] == 1
        previous = json.loads(
            db.execute("SELECT previous_result FROM provider_recoveries").fetchone()[0]
        )
        assert previous["error_code"] == "provider_error"
    run_labeling_job(root, pin, provider=provider, recover_provider_failures=True)
    assert len(provider.requests) == 13


@pytest.mark.parametrize(
    "status,kind",
    [
        (401, "http_error"),
        (402, "http_error"),
        (403, "http_error"),
        (400, "http_error"),
        (None, "authentication"),
        (None, "billing"),
        (None, "redirect"),
    ],
)
def test_credentials_billing_and_protocol_blocks_halt_immediately(tmp_path, status, kind):
    root, pin, _ = prepare(tmp_path, resilient())
    provider = DecisionFixture([ProviderError("PRIVATE", status_code=status, kind=kind)])
    result = run_labeling_job(root, pin, provider=provider)
    assert len(provider.requests) == 1 and result["states"] == {"failed": 1, "pending": 11}
    assert result["stop_reason"].startswith("provider_")


def test_circuit_survives_batch_boundary_and_limits_outage_cost(tmp_path):
    root, pin, _ = prepare(tmp_path, resilient(max_consecutive_provider_errors=5))
    provider = DecisionFixture([ProviderError("PRIVATE", kind="timeout")])
    result = run_labeling_job(root, pin, provider=provider, recover_provider_failures=True)
    assert len(provider.requests) == 5
    assert result["stop_reason"] == "provider_error_circuit_open"
    assert result["states"] == {"failed": 5, "pending": 7}


def test_total_provider_cap_and_retry_cap_are_enforced(tmp_path):
    root, pin, _ = prepare(tmp_path / "errors", resilient(max_provider_errors=2))
    provider = DecisionFixture([ProviderError("PRIVATE"), VALID, ProviderError("PRIVATE")])
    result = run_labeling_job(root, pin, provider=provider)
    assert len(provider.requests) == 3 and result["stop_reason"] == "provider_error_total_cap"
    root, pin, _ = prepare(tmp_path / "retry", resilient(max_retry_calls=0))
    provider = DecisionFixture([ProviderError("PRIVATE"), VALID])
    result = run_labeling_job(root, pin, provider=provider, recover_provider_failures=True)
    assert len(provider.requests) == 12 and result["retry_calls"] == 0
    assert result["stop_reason"] == "budget_exhausted"


def test_continuation_preserves_paid_outputs_usage_and_human_bindings(tmp_path, monkeypatch):
    parent, pin, _ = prepare(tmp_path / "parent", job_config(workers=1, max_provider_errors=1))
    first = DecisionFixture([VALID] * 5 + [ProviderError("PRIVATE")])
    run_labeling_job(parent, pin, provider=first)
    packet = next(
        parse_work_review_packet(p.read_bytes())
        for p in (parent / "run/review/batch-00000/review-packets").glob("*.json")
        if parse_work_review_packet(p.read_bytes()).reviewer_id == "reviewer-01"
    )
    human = tmp_path / "human.json"
    human.write_text(json.dumps(submission(packet)), encoding="utf-8")
    import_job_review(parent, pin, human)
    snapshot = tmp_path / "snapshot"
    snapshot_pin = capture_job_snapshot(parent, pin, snapshot)
    with sqlite3.connect(parent / "run/ledger.sqlite3") as db:
        saved = dict(db.execute("SELECT item_sha256,result FROM pairs WHERE status='review_ready'"))
        usage = db.execute("SELECT SUM(charged_tokens),SUM(reserved_tokens) FROM calls").fetchone()
    monkeypatch.setattr(
        "entity_matching.annotation.labeling_job_setup.implementation_sha256", lambda: "f" * 64
    )
    monkeypatch.setattr(
        "entity_matching.annotation.labeling_job_recovery.implementation_sha256", lambda: "f" * 64
    )
    with pytest.raises(ValueError):
        load_labeling_job(parent, pin)
    child = tmp_path / "continuation"
    prepared = prepare_job_continuation(
        snapshot, snapshot_pin, child, workers=1, cooldown_seconds=0
    )
    new_pin = prepared["manifest_sha256"]
    assert prepared["inherited_calls"] == 6 and prepared["states"] == {
        "review_ready": 5,
        "failed": 1,
        "pending": 6,
    }
    with sqlite3.connect(child / "run/ledger.sqlite3") as db:
        assert (
            dict(db.execute("SELECT item_sha256,result FROM pairs WHERE status='review_ready'"))
            == saved
        )
        assert (
            db.execute("SELECT SUM(charged_tokens),SUM(reserved_tokens) FROM calls").fetchone()
            == usage
        )
    assert import_job_review(child, new_pin, human)["reviewed_by_at_least_one"] == 3
    provider = DecisionFixture()
    result = run_labeling_job(child, new_pin, provider=provider, recover_provider_failures=True)
    assert len(provider.requests) == 7 and result["labelled"] == 12
    assert result["human_reviewed_pairs"] == 3 and result["role_usage"]["annotator"]["calls"] == 13
    with sqlite3.connect(parent / "run/ledger.sqlite3") as db:
        assert db.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 6
        assert (
            dict(db.execute("SELECT item_sha256,result FROM pairs WHERE status='review_ready'"))
            == saved
        )


def test_snapshot_or_parent_drift_rejected(tmp_path):
    root, pin, _ = prepare(tmp_path)
    run_labeling_job(root, pin, provider=DecisionFixture(), max_new_pairs=1)
    snapshot = tmp_path / "snapshot"
    snapshot_pin = capture_job_snapshot(root, pin, snapshot)
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        db.execute("INSERT INTO meta VALUES('operator_note','fabricated')")
    with pytest.raises(ValueError, match="Parent changed"):
        prepare_job_continuation(snapshot, snapshot_pin, tmp_path / "child")
    assert not (tmp_path / "child").exists()


def test_layout_continuation_preserves_config_review_origin_and_prior_submission(
    tmp_path, monkeypatch
):
    parent, pin, _ = prepare(tmp_path / "parent", job_config(workers=1))
    run_labeling_job(parent, pin, provider=DecisionFixture(), max_new_pairs=3)
    packet = next(
        parse_work_review_packet(p.read_bytes())
        for p in (parent / "run/review/batch-00000/review-packets").glob("*.json")
        if parse_work_review_packet(p.read_bytes()).reviewer_id == "reviewer-01"
    )
    human = tmp_path / "human.json"
    human.write_text(json.dumps(submission(packet)), encoding="utf-8")
    import_job_review(parent, pin, human)
    first_snapshot = tmp_path / "snapshot1"
    snapshot_pin = capture_job_snapshot(parent, pin, first_snapshot)
    first = tmp_path / "first"
    prepared = prepare_job_continuation(
        first_snapshot, snapshot_pin, first, workers=1, cooldown_seconds=0
    )
    first_pin = prepared["manifest_sha256"]
    config_before, _, _ = load_labeling_job(first, first_pin)
    snapshot = tmp_path / "snapshot2"
    snapshot_pin = capture_job_snapshot(
        first, first_pin, snapshot, compatibility_id="annotation-layout.v1"
    )
    monkeypatch.setattr(
        "entity_matching.annotation.labeling_job_setup.implementation_sha256", lambda: "f" * 64
    )
    monkeypatch.setattr(
        "entity_matching.annotation.labeling_job_recovery.implementation_sha256", lambda: "f" * 64
    )
    with pytest.raises(ValueError, match="cannot change configuration"):
        prepare_job_continuation(snapshot, snapshot_pin, tmp_path / "invalid", workers=2)
    child = tmp_path / "second"
    result = prepare_job_continuation(snapshot, snapshot_pin, child)
    config_after, _, manifest = load_labeling_job(child, result["manifest_sha256"])
    assert config_after == config_before and manifest["review_origin_sha256"] == pin
    assert result["inherited_calls"] == 3 and result["api_calls"] == 0
    assert (
        import_job_review(child, result["manifest_sha256"], human)["reviewed_by_at_least_one"] == 3
    )
    with sqlite3.connect(child / "run/ledger.sqlite3") as db:
        ancestors = json.loads(
            db.execute("SELECT value FROM meta WHERE key='ancestor_job_manifests'").fetchone()[0]
        )
        assert ancestors == [pin, first_pin]
        assert db.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 3
    with pytest.raises(ValueError):
        load_labeling_job(first, first_pin)


@pytest.mark.parametrize(
    "exception,expected",
    [
        (TimeoutError("PRIVATE"), "timeout"),
        (urllib.error.URLError("PRIVATE"), "connection_error"),
        (urllib.error.HTTPError("https://invalid", 429, "PRIVATE", {}, None), "http_error"),
    ],
)
def test_transport_diagnostics_never_echo_body_or_credentials(monkeypatch, exception, expected):
    class Opener:
        def open(self, *args, **kwargs):
            raise exception

    monkeypatch.setattr("urllib.request.build_opener", lambda *a: Opener())
    with pytest.raises(ProviderError) as error:
        _http_json("https://invalid", {}, 1, key="PRIVATE")
    assert error.value.kind == expected and "PRIVATE" not in str(error.value)


def test_gateway_envelope_diagnostic(monkeypatch):
    monkeypatch.setenv("API_KEY_LLM", "fabricated-key")
    monkeypatch.setattr(
        "entity_matching.annotation.model_provider._http_json",
        lambda *a, **k: {"error": {"type": "billing_error", "message": "PRIVATE"}},
    )
    with pytest.raises(ProviderError) as error:
        HHTechProvider().complete_for_role(
            role="annotator",
            model="claude-sonnet-5-5",
            messages=[{"role": "user", "content": "fabricated"}],
            max_tokens=128,
            timeout=1,
        )
    assert error.value.kind == "billing" and "PRIVATE" not in str(error.value)


def test_provider_recovery_exhausted_does_not_loop_or_hide_failure(tmp_path):
    root, pin, _ = prepare(tmp_path, resilient())

    class OneBadPair(DecisionFixture):
        def __init__(self):
            super().__init__()
            self.bad = None
            self.count = 0

        def complete_for_role(self, **kwargs):
            self.count += 1
            payload = kwargs["messages"][1]["content"]
            self.bad = self.bad or payload
            if payload == self.bad:
                raise ProviderError("PRIVATE", kind="connection_error")
            return super().complete_for_role(**kwargs)

    provider = OneBadPair()
    result = run_labeling_job(root, pin, provider=provider, recover_provider_failures=True)
    assert provider.count == 13 and result["states"] == {"failed": 1, "review_ready": 11}
    assert result["status"] == "INCOMPLETE" and result["provider_recovery_attempts"] == 1
    run_labeling_job(root, pin, provider=provider, recover_provider_failures=True)
    assert provider.count == 13


def test_cooldown_checks_stop_without_holding_sqlite_lock(tmp_path):
    import threading
    import time

    guard = JobReservationGuard(tmp_path, resilient(), deadline=time.monotonic() + 10)
    guard.cooldown_until = time.monotonic() + 5
    stopped = threading.Event()
    stopped.set()
    with pytest.raises(StopLabeling) as error:
        guard.before_dispatch(stopped)
    assert error.value.code == "batch_stopped"


def test_response_decode_error_preserves_kind_and_status(monkeypatch):
    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, *args):
            return b"PRIVATE invalid JSON"

    class Opener:
        def open(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr("urllib.request.build_opener", lambda *a: Opener())
    with pytest.raises(ProviderError) as error:
        _http_json("https://invalid", {}, 1)
    assert error.value.kind == "response_decode" and error.value.status_code == 200
    assert "PRIVATE" not in str(error.value)
