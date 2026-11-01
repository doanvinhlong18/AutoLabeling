import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from test_labeling_compact import CompactFixture, compact_config
from test_labeling_compact import run as run_compact

from entity_matching.annotation.attribute_tools import load_attribute_rules
from entity_matching.annotation.labeling_contracts import LabelingConfig
from entity_matching.annotation.labeling_observability import (
    SharedExtractionCache,
    distribution,
    execution_phase,
    observation_report,
    observe_pair,
)
from entity_matching.annotation.labeling_pipeline import run_labeling_setup, write_labeling_setup
from entity_matching.annotation.labeling_runtime import CallLedger
from entity_matching.annotation.legacy.labeling_demo import fabricated_labeling_batch


def test_pair_latency_math_and_legacy_missing_not_backfilled():
    db = sqlite3.connect(":memory:")
    CallLedger(db, LabelingConfig(provider="fixture"))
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
    CallLedger(db, LabelingConfig(provider="fixture"))
    with pytest.raises(RuntimeError), execution_phase(db, workers=2, cache=SharedExtractionCache()):
        raise RuntimeError("fabricated phase failure")
    report = observation_report(db)
    assert report["phase_count"] == report["interrupted_phases"] == 1
    assert report["processing_wall_seconds_sum"] >= 0
    assert report["pair"]["wall_seconds"]["observations"] == 0


def test_partial_resume_preserves_observations_and_excludes_nocall_phase_from_api_time(tmp_path):
    root = tmp_path / "setup"
    provider = CompactFixture()
    setup = write_labeling_setup(root, fabricated_labeling_batch(3), compact_config())
    first = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider, max_new_pairs=1
    )
    assert first["timing"]["pair"]["wall_seconds"]["observations"] == 1
    second = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider, workers=3
    )
    assert (
        second["timing"]["pair"]["wall_seconds"]["observations"] == 3
        and len(provider.requests) == 6
    )
    third = run_labeling_setup(
        root, expected_manifest_sha256=setup["manifest_sha256"], provider=provider
    )
    assert third["timing"]["phase_count"] == 3 and third["timing"]["workers_seen"] == [1, 3]
    assert (
        len(provider.requests) == 6 and third["timing"]["pair"]["wall_seconds"]["observations"] == 3
    )
    assert (
        third["timing"]["phases_with_calls_processing_wall_seconds_sum"]
        == second["timing"]["phases_with_calls_processing_wall_seconds_sum"]
    )
    assert third["agent_action_counts"] == {"keep": 3}
    assert third["timing"]["extraction_cache"]["requests"] == 6


def test_stage_metrics_keep_fixed_denominator_and_retry_attribution(tmp_path):
    def mutate(role, value, messages, index):
        return "fabricated bad JSON" if index == 1 else value

    *_, report, calls, _results = run_compact(tmp_path, CompactFixture(mutate))
    labeler = report["stage_metrics"]["annotator"]
    agent = report["stage_metrics"]["agent"]
    assert labeler["fixed_denominator"] == agent["fixed_denominator"] == 1
    assert labeler["first_pass_accepted"] == 0 and labeler["final_accepted_pairs"] == 1
    assert (
        labeler["first_pass_failure_codes"] == {"schema_invalid": 1} and labeler["retry_calls"] == 1
    )
    assert agent["first_pass_accepted"] == agent["entered_pairs"] == 1
    assert [c["output_token_limit"] for c in calls] == [512, 512, 768]


def test_invalid_cache_metadata_is_not_persisted_as_raw_content(tmp_path):
    import json
    from dataclasses import replace

    class BadCache(CompactFixture):
        def complete_for_role(self, **kwargs):
            return replace(
                super().complete_for_role(**kwargs),
                cache_creation_input_tokens="FABRICATED-PRIVATE",
                cache_read_input_tokens=0,
            )

    *_, report, calls, _results = run_compact(tmp_path, BadCache())
    assert report["stop_reason"] == "usage_unavailable_or_invalid"
    assert calls[0][
        "cache_creation_input_tokens"
    ] is None and "FABRICATED-PRIVATE" not in json.dumps(calls)
