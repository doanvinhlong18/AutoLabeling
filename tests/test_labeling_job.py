"""Fabricated multi-batch operations; no model accuracy or paid execution claims."""

import json
import sqlite3
import time

import pytest
from labeling_fixtures import fabricated_labeling_batch
from test_labeling_decision_runtime import DecisionFixture
from typer.testing import CliRunner

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_contracts import SourceLabelingConfig
from entity_matching.annotation.labeling_decision_policy import DECISION_POLICY_PIN
from entity_matching.annotation.labeling_job_contracts import ResilientJobConfig
from entity_matching.annotation.labeling_job_runtime import JobReservationGuard, run_labeling_job
from entity_matching.annotation.labeling_job_setup import load_labeling_job, write_labeling_job
from entity_matching.annotation.labeling_pipeline import LabelingPipelineError
from entity_matching.annotation.labeling_runtime import CallLedger, StopLabeling
from entity_matching.annotation.model_provider import HHTechProvider, ProviderError
from entity_matching.cli import app


def job_config(count=12, **changes):
    values = {
        "job_id": "fabricated-job",
        "provider_cooldown_seconds": 0,
        "expected_pairs": count,
        "seed": 314,
        "batch_size": 3,
        "workers": 2,
        "max_calls": 100,
        "max_total_tokens": 1000000,
        "max_retry_calls": 20,
        "max_processing_seconds": 300,
        "labeler": SourceLabelingConfig(
            provider="fixture",
            decision_policy_sha256=DECISION_POLICY_PIN,
            max_pairs=10,
            max_calls=20,
            max_total_tokens=300000,
        ),
    }
    return ResilientJobConfig(**(values | changes))


def prepare(tmp_path, config=None):
    config = config or job_config()
    batch = fabricated_labeling_batch(config.expected_pairs)
    root = tmp_path / "job"
    report = write_labeling_job(
        root, batch.items, batch.model_copy(update={"items": batch.items[:3]}), config
    )
    return root, report["manifest_sha256"], config


def test_multibatch_pause_resume_no_duplicate_calls(tmp_path):
    root, pin, config = prepare(tmp_path)
    provider = DecisionFixture()
    first = run_labeling_job(root, pin, provider=provider, max_new_pairs=5)
    assert first["states"] == {"review_ready": 5, "pending": 7}
    assert first["stop_reason"] == "operator_pair_limit"
    assert len(first["batches"]) == 4 and len(provider.requests) == 5
    final = run_labeling_job(root, pin, provider=provider)
    assert final["status"] == "MACHINE_PROCESSING_COMPLETE"
    assert final["role_usage"]["annotator"]["calls"] == config.expected_pairs
    assert final["role_usage"]["agent"]["calls"] == 0
    assert final["gold_pairs"] == 0 and final["cost_vnd"] is None
    run_labeling_job(root, pin, provider=provider)
    assert len(provider.requests) == 12
    assert all((root / "run" / b["file"]).exists() for b in final["batches"])


@pytest.mark.parametrize("workers", [1, 2, 4])
def test_global_calls_not_multiplied_by_batches_or_workers(tmp_path, workers):
    root, pin, _ = prepare(tmp_path, job_config(workers=workers, max_calls=5))
    provider = DecisionFixture()
    report = run_labeling_job(root, pin, provider=provider)
    assert report["status"] == "INCOMPLETE" and len(provider.requests) == 5
    assert report["role_usage"]["annotator"]["calls"] == 5
    assert report["labelled"] == 5
    assert report["stop_reason"] == "budget_exhausted"


def test_global_retry_cap_is_separate_from_pair_cap(tmp_path):
    root, pin, _ = prepare(tmp_path, job_config(workers=1, max_retry_calls=1))
    valid = {
        "label": "unknown",
        "reason_code": "insufficient_evidence",
        "evidence_ids": ["L0", "R0"],
        "unknown_cause": "missing_identity",
    }
    provider = DecisionFixture(["{}", valid, "{}", valid])
    report = run_labeling_job(root, pin, provider=provider)
    assert report["retry_calls"] == 1 and len(provider.requests) == 3
    assert report["labelled"] == 1 and report["stop_reason"] == "budget_exhausted"


def test_provider_failure_is_retained_not_replayed_on_resume(tmp_path):
    root, pin, _ = prepare(tmp_path, job_config(workers=1, max_provider_errors=1))
    failure = run_labeling_job(root, pin, provider=DecisionFixture([ProviderError("PRIVATE BODY")]))
    assert failure["states"] == {"failed": 1, "pending": 11}
    assert failure["role_usage"]["annotator"]["reserved_uncertain_tokens"] > 0
    resumed_provider = DecisionFixture()
    resumed = run_labeling_job(root, pin, provider=resumed_provider)
    assert len(resumed_provider.requests) == 11
    assert resumed["states"] == {"failed": 1, "review_ready": 11}
    assert resumed["status"] == "INCOMPLETE"
    assert "PRIVATE" not in (root / "run/report.json").read_text()


def test_uncertain_dispatch_recovery_and_no_replay(tmp_path):
    root, pin, _ = prepare(tmp_path, job_config(workers=1))
    provider = DecisionFixture()
    run_labeling_job(root, pin, provider=provider, max_new_pairs=1)
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        sha = db.execute("SELECT item_sha256 FROM pairs WHERE status='pending' LIMIT 1").fetchone()[
            0
        ]
        db.execute("UPDATE pairs SET status='in_flight' WHERE item_sha256=?", (sha,))
    report = run_labeling_job(root, pin, provider=provider)
    assert len(provider.requests) == 11
    assert report["states"] == {"review_ready": 11, "interrupted": 1}
    assert report["failure_reasons"] == {"ambiguous_dispatch": 1}


def test_stop_marker_requires_explicit_clear_and_cli_never_calls_model(tmp_path, monkeypatch):
    root, pin, _ = prepare(tmp_path)
    monkeypatch.setattr(
        HHTechProvider, "role_credential_available", lambda role: pytest.fail("No key read")
    )
    cli = CliRunner()
    args = ["--job", str(root), "--manifest-pin", pin]
    status = cli.invoke(app, ["run-labeling-job", *args])
    assert status.exit_code == 0 and json.loads(status.stdout)["api_calls_this_command"] == 0
    assert cli.invoke(app, ["stop-labeling-job", *args]).exit_code == 0
    provider = DecisionFixture()
    stopped = run_labeling_job(root, pin, provider=provider)
    assert not provider.requests and stopped["stop_reason"] == "operator_stop"
    resumed = run_labeling_job(root, pin, provider=provider, clear_stop=True)
    assert resumed["status"] == "MACHINE_PROCESSING_COMPLETE"


@pytest.mark.parametrize("case", ["config", "batch", "manifest"])
def test_setup_tamper_rejected_before_dispatch(tmp_path, case):
    root, pin, _ = prepare(tmp_path)
    path = {
        "config": root / "config.json",
        "batch": root / "batches/batch-00000.json",
        "manifest": root / "manifest.json",
    }[case]
    path.write_bytes(path.read_bytes() + b" ")
    provider = DecisionFixture()
    with pytest.raises(LabelingPipelineError, match="job validation failed"):
        run_labeling_job(root, pin, provider=provider)
    assert not provider.requests


def test_checkpoint_state_tamper_is_rejected(tmp_path):
    root, pin, _ = prepare(tmp_path)
    run_labeling_job(root, pin, provider=DecisionFixture(), max_new_pairs=1)
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        db.execute("UPDATE pairs SET status='review_ready' WHERE result IS NULL")
    with pytest.raises(LabelingPipelineError, match="Missing committed job result"):
        run_labeling_job(root, pin, provider=DecisionFixture())


def test_dedup_uses_pair_endpoints_not_just_pair_id(tmp_path):
    batch = fabricated_labeling_batch(2)
    first = batch.items[0]
    repeated = first.model_copy(
        update={"pair": first.pair.model_copy(update={"pair_id": "fabricated-another-id"})}
    )
    with pytest.raises(LabelingPipelineError, match="job preparation failed"):
        write_labeling_job(tmp_path / "bad", (first, repeated), batch, job_config(count=2))
    assert not (tmp_path / "bad").exists()


def test_locked_order_replays_and_is_not_source_file_order(tmp_path):
    left, pin, _ = prepare(tmp_path / "a")
    right, pin2, _ = prepare(tmp_path / "b")
    _, a, _ = load_labeling_job(left, pin)
    _, b, _ = load_labeling_job(right, pin2)
    hashes_a = [contract_sha256(i) for batch in a for i in batch.items]
    hashes_b = [contract_sha256(i) for batch in b for i in batch.items]
    assert hashes_a == hashes_b
    assert hashes_a != [contract_sha256(i) for i in fabricated_labeling_batch(12).items]


def test_reservation_time_cap_precedes_dispatch(tmp_path):
    config = job_config()
    with sqlite3.connect(":memory:") as db:
        guard = JobReservationGuard(tmp_path, config, deadline=time.monotonic() - 1)
        ledger = CallLedger(db, config.labeler, reservation_guard=guard)
        provider = DecisionFixture()
        with pytest.raises(StopLabeling) as error:
            ledger.dispatch("0" * 64, "annotator", [], provider, 60)
        assert error.value.code == "job_time_cap"
        assert db.execute("SELECT COUNT(*) FROM calls").fetchone()[0] == 0
        assert not provider.requests


def test_batch_caps_still_apply_inside_global_job(tmp_path):
    config = job_config(workers=1)
    config = config.model_copy(
        update={"labeler": config.labeler.model_copy(update={"max_calls": 1})}
    )
    root, pin, _ = prepare(tmp_path, config)
    provider = DecisionFixture()
    report = run_labeling_job(root, pin, provider=provider)
    assert len(provider.requests) == 1 and report["status"] == "INCOMPLETE"


def test_stop_during_dispatch_preserves_undispatched_pending_pairs(tmp_path):
    root, pin, _ = prepare(tmp_path, job_config(workers=1))

    class StopAfterFirst(DecisionFixture):
        def complete_for_role(self, **kwargs):
            reply = super().complete_for_role(**kwargs)
            (root / "run/STOP").write_text("operator_stop", encoding="utf-8")
            return reply

    provider = StopAfterFirst()
    report = run_labeling_job(root, pin, provider=provider)
    assert report["stop_reason"] == "operator_stop"
    assert report["states"] == {"review_ready": 1, "pending": 11}
    assert len(provider.requests) == 1 and report["failure_reasons"] == {}


def test_global_token_reservations_never_exceed_cap_under_contention(tmp_path):
    root, pin, config = prepare(tmp_path, job_config(workers=4, max_total_tokens=15000))

    class InspectReservations(DecisionFixture):
        def complete_for_role(self, **kwargs):
            with sqlite3.connect(root / "run/ledger.sqlite3") as db:
                reserved = db.execute(
                    "SELECT SUM(reserved_tokens+charged_tokens) FROM calls"
                ).fetchone()[0]
            assert reserved <= config.max_total_tokens
            time.sleep(0.02)
            return super().complete_for_role(**kwargs)

    provider = InspectReservations()
    report = run_labeling_job(root, pin, provider=provider)
    usage = report["role_usage"]["annotator"]
    assert usage["accounted_tokens"] + usage["reserved_uncertain_tokens"] <= config.max_total_tokens
    assert report["stop_reason"] == "budget_exhausted" and 0 < len(provider.requests) < 12


def test_10k_frame_prepares_chunks_and_executes_only_requested_one(tmp_path):
    base = fabricated_labeling_batch(1)
    item = base.items[0]
    items = []
    for number in range(10000):
        left = item.pair.left.model_copy(update={"entity_id": f"fabricated-load-{number:05d}-a"})
        right = item.pair.right.model_copy(update={"entity_id": f"fabricated-load-{number:05d}-b"})
        pair = item.pair.model_copy(
            update={"left": left, "right": right, "pair_id": f"fabricated-load-{number:05d}"}
        )
        evidence = tuple(
            e.model_copy(
                update={
                    "record": left if e.record == item.pair.left else right,
                    "evidence_id": f"fabricated-load-{number:05d}-{j}",
                }
            )
            for j, e in enumerate(item.evidence)
        )
        items.append(item.model_copy(update={"pair": pair, "evidence": evidence}))
    config = job_config(
        count=10000,
        batch_size=50,
        max_calls=1,
        labeler=job_config().labeler.model_copy(update={"max_pairs": 50}),
    )
    root = tmp_path / "scale"
    written = write_labeling_job(root, items, base, config)
    assert written["pairs"] == 10000 and written["batches"] == 200
    provider = DecisionFixture()
    report = run_labeling_job(root, written["manifest_sha256"], provider=provider, max_new_pairs=1)
    assert report["states"] == {"review_ready": 1, "pending": 9999}
    assert len(provider.requests) == 1 and report["input_pairs"] == 10000
    assert len(report["batches"]) == 200
    assert all(sum(b["states"].values()) == 50 for b in report["batches"])

    # Populate SOFTWARE_FIXTURE_ONLY results offline to exercise the FULL review
    # surface at 10k, without pretending we evaluated 10k real model predictions.
    from test_labeling_decision_contracts import decision
    from test_labeling_decision_review import submission

    from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult
    from entity_matching.annotation.labeling_decision_policy import verify_source_decision
    from entity_matching.annotation.labeling_job_review import export_job_review, import_job_review
    from entity_matching.annotation.labeling_review import parse_work_review_packet

    proposal = decision("unknown")
    with sqlite3.connect(root / "run/ledger.sqlite3") as db:
        for item in items:
            sha = contract_sha256(item)
            if (
                db.execute("SELECT status FROM pairs WHERE item_sha256=?", (sha,)).fetchone()[0]
                == "review_ready"
            ):
                continue
            result = SourceLabelingResult(
                item_sha256=sha,
                execution_status="complete",
                proposal=proposal,
                chosen_machine_label="unknown",
                verification=verify_source_decision(proposal, item, DECISION_POLICY_PIN),
            )
            db.execute(
                "UPDATE pairs SET status='review_ready',result=? WHERE item_sha256=?",
                (result.model_dump_json(), sha),
            )
    exported = export_job_review(root, written["manifest_sha256"])
    assert exported["ready"] == 10000
    index = json.loads((root / "run/review/index.json").read_bytes())
    assert index["ready"] == 10000 and index["data_kind"] == "fabricated"
    assert len(index["batches"]) == 200
    assert len(list((root / "run/review").glob("batch-*/reviewer-01.html"))) == 200
    last_folder = root / "run/review/batch-00199"
    packet = next(
        parse_work_review_packet(p.read_bytes())
        for p in (last_folder / "review-packets").glob("*.json")
        if parse_work_review_packet(p.read_bytes()).reviewer_id == "reviewer-01"
    )
    assert len(packet.items) == 50
    human = tmp_path / "synthetic-review.json"
    human.write_text(json.dumps(submission(packet)), encoding="utf-8")
    assert (
        import_job_review(root, written["manifest_sha256"], human)["reviewed_by_at_least_one"] == 50
    )
    assert (
        import_job_review(root, written["manifest_sha256"], human)["reviewed_by_at_least_one"] == 50
    )
    assert len(provider.requests) == 1
