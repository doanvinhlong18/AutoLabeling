import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from labeling_fixtures import fabricated_labeling_batch
from test_labeling_decision_runtime import DecisionFixture

from entity_matching.annotation.attribute_tools import load_attribute_rules
from entity_matching.annotation.labeling_contracts import SourceLabelingConfig
from entity_matching.annotation.labeling_decision_policy import DECISION_POLICY_PIN, decision_batch
from entity_matching.annotation.labeling_observability import (
    SharedExtractionCache,
    distribution,
    execution_phase,
    observation_report,
    observe_pair,
)
from entity_matching.annotation.labeling_pipeline import run_labeling_setup, write_labeling_setup
from entity_matching.annotation.labeling_runtime import CallLedger


def test_pair_latency_math_and_legacy_missing_not_backfilled():
    db = sqlite3.connect(":memory:")
    CallLedger(
        db, SourceLabelingConfig(provider="fixture", decision_policy_sha256=DECISION_POLICY_PIN)
    )
    db.execute("INSERT INTO calls(item_sha256,role,elapsed_seconds) VALUES('fake','annotator',2)")
    before = observation_report(db)
    assert before["pair"]["wall_seconds"] == {"observations": 0, "p50": None, "p95": None}
    observe_pair(db, "fake", 10, 11, 16)
    after = observation_report(db)
    assert after["pair"]["queue_seconds"]["p50"] == 1
    assert after["pair"]["wall_seconds"]["p50"] == 5
    assert after["pair"]["call_seconds"]["p50"] == 2
    assert after["pair"]["controller_seconds"]["p50"] == 3
    assert after["time_to_first_token"] is None
    assert distribution(list(range(1, 21)))["p95"] == 19


def test_shared_cache_thread_safety_and_cross_scope_isolation():
    batch = fabricated_labeling_batch(1)
    item = batch.items[0]
    cache = SharedExtractionCache()
    rules = load_attribute_rules()

    def extract(side):
        fields = {e.field: e for e in item.evidence if e.record == getattr(item.pair, side)}
        return cache.extract(
            fields["raw.name"], fields["trusted_unit_name"], rules, batch.policy.reference
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(extract, ["left"] * 8))
    assert all(r.record == item.pair.left for r in records)
    assert extract("right").record == item.pair.right
    assert extract("right").record == item.pair.right
    assert cache.metrics() == (10, 8, 2, 0, 2)


def test_phase_exception_is_measured_without_inventing_pair_outcomes():
    db = sqlite3.connect(":memory:")
    CallLedger(
        db, SourceLabelingConfig(provider="fixture", decision_policy_sha256=DECISION_POLICY_PIN)
    )
    with pytest.raises(RuntimeError), execution_phase(db, workers=2, cache=SharedExtractionCache()):
        raise RuntimeError("fabricated phase failure")
    report = observation_report(db)
    assert report["phase_count"] == report["interrupted_phases"] == 1
    assert report["processing_wall_seconds_sum"] >= 0
    assert report["pair"]["wall_seconds"]["observations"] == 0


def test_partial_resume_preserves_observations_and_excludes_nocall_phase_from_api_time(tmp_path):
    root = tmp_path / "setup"
    provider = DecisionFixture()
    config = SourceLabelingConfig(provider="fixture", decision_policy_sha256=DECISION_POLICY_PIN)
    setup = write_labeling_setup(root, decision_batch(fabricated_labeling_batch(3), config), config)
    first = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider, max_new_pairs=1
    )
    assert first["timing"]["pair"]["wall_seconds"]["observations"] == 1
    second = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider, workers=3
    )
    assert (
        second["timing"]["pair"]["wall_seconds"]["observations"] == 3
        and len(provider.requests) == 3
    )
    third = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    assert third["timing"]["phase_count"] == 3 and third["timing"]["workers_seen"] == [1, 3]
    assert (
        len(provider.requests) == 3 and third["timing"]["pair"]["wall_seconds"]["observations"] == 3
    )
    assert (
        third["timing"]["phases_with_calls_processing_wall_seconds_sum"]
        == second["timing"]["phases_with_calls_processing_wall_seconds_sum"]
    )
    assert third["role_usage"]["agent"]["calls"] == 0
    assert third["timing"]["extraction_cache"]["requests"] == 6
