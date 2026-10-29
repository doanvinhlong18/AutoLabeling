"""Tests for entity_matching.lexical.report (LEX05).

All fixtures are fabricated.  No raw business data, real entity identifiers,
company names or real snapshot paths are used.  Tests cover:

- Operational report fields and schema version.
- Prefix comparisons with and without a v0 baseline.
- Per-stratum counts.
- Channel coverage.
- Quality evaluation with valid fabricated gold (COMPLETED).
- Quality evaluation without gold (NOT_RUN / gold_missing).
- Graceful handling of a missing v0 candidate_pairs.jsonl.
- v0 baseline with a missing pilot query entry (treated as empty set).
- LexicalRunError propagation when run_dir is invalid.
- No record identifiers, scope IDs or raw names in the report JSON.
"""

import json
import shutil

import pytest
from catalog_fixtures import make_catalog

from entity_matching.catalog.contracts import BaselineConfig
from entity_matching.catalog.pipeline import build_baseline
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.pipeline import (
    LexicalRunError,
    build_lexical_run,
)
from entity_matching.lexical.report import (
    PilotReport,
    build_pilot_report,
)
from entity_matching.schemas import DomainPolicy

# ---------------------------------------------------------------------------
# Shared fabricated fixtures
# ---------------------------------------------------------------------------


def policy():
    return DomainPolicy(
        policy_version="fabricated.provisional.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=True,
    )


@pytest.fixture(scope="session")
def published_snapshot(tmp_path_factory):
    base = tmp_path_factory.mktemp("lex05-source")
    source = make_catalog(base / "source")
    output = base / "published"
    build_baseline(source, output, BaselineConfig(top_k=2), policy())
    return output


@pytest.fixture
def snapshot(published_snapshot, tmp_path):
    target = tmp_path / "snapshot"
    shutil.copytree(published_snapshot, target)
    return target


@pytest.fixture
def config(repository_root):
    path = repository_root / "configs/experiments/catalog_lexical_v2.json"
    return LexicalExperimentConfig.model_validate_json(path.read_bytes())


@pytest.fixture
def root(tmp_path):
    return tmp_path / "experiments"


def _run_dir(root, run_id="lex05-run"):
    return root / "catalog_lexical_v2" / run_id


def _complete_run(snapshot, root, config, run_id="lex05-run"):
    build_lexical_run(snapshot, root, run_id, config, policy())
    return _run_dir(root, run_id)


def _make_gold(run_dir, snapshot, destination, label="match"):
    """Minimal fabricated development gold bound to the run lock."""
    import sqlite3
    from contextlib import closing

    lock = json.loads((run_dir / "lock.json").read_bytes())
    retrievals = [
        json.loads(line)
        for line in (run_dir / "lexical_retrievals.jsonl").read_bytes().splitlines()
    ]
    first = next((item for item in retrievals if item["candidates"]), None)
    if first is None:
        return None

    query_id = first["query_entity_id"]
    target_id = first["candidates"][0]["entity_id"]
    with closing(sqlite3.connect(snapshot / "catalog.sqlite3")) as catalog:
        rows = {
            eid: (sid, sha)
            for eid, sid, sha in catalog.execute(
                "SELECT entity_id,scope_id,record_sha256 FROM records WHERE entity_id IN (?,?)",
                (query_id, target_id),
            )
        }

    def ref(eid):
        return {"entity_id": eid, "scope_id": rows[eid][0], "record_sha256": rows[eid][1]}

    payload = {
        "schema_version": "lexical_development_gold.v1",
        "purpose": "development",
        "origin": "human_review",
        "gold_id": "fabricated-lex05-gold",
        "source_snapshot": lock["source_snapshot"],
        "policy": {
            "policy_version": lock["policy_version"],
            "policy_sha256": lock["policy_sha256"],
            "domain": "material_goods",
            "task_type": "identity_matching",
            "identity_level": "sellable_sku",
            "provisional": False,
            "approved_by": "fabricated-lex05-reviewer",
            "approval_reference": "fabricated-lex05-approval",
        },
        "judgments": [
            {
                "query": ref(query_id),
                "target": ref(target_id),
                "label": label,
                "review": {
                    "reviewer_id": "fabricated-reviewer",
                    "review_reference": "fabricated-review",
                    "reviewed_at": "2026-10-25T10:00:00+07:00",
                },
            }
        ],
    }
    destination.write_text(json.dumps(payload), encoding="utf-8")
    return destination


# ---------------------------------------------------------------------------
# Schema and operational count tests
# ---------------------------------------------------------------------------


def test_report_has_correct_schema_version_and_method(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    assert report.schema_version == "lexical_pilot_report.v2"
    assert report.retrieval_method == "bm25_dual_channel_rrf"
    assert report.retrieval_version == "catalog_lexical_v2"
    assert report.scope_statement == "operational_counts_only_not_matching_quality"


def test_report_pilot_counts_match_run_manifest(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)
    manifest = json.loads((run_dir / "manifest.json").read_bytes())

    report = build_pilot_report(run_dir)

    assert report.pilot_queries == manifest["summary"]["queries"]
    assert report.pilot_unique_pairs == manifest["summary"]["unique_pairs"]
    assert report.pilot_directed_hits == manifest["summary"]["directed_hits"]
    assert report.pilot_no_hit_queries == manifest["summary"]["no_hit_queries"]


def test_report_no_hit_rate_is_within_bounds(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    assert 0.0 <= report.pilot_no_hit_rate <= 1.0


def test_report_is_a_valid_pydantic_model(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    assert isinstance(report, PilotReport)
    # Round-trip through JSON preserves schema version
    dumped = report.model_dump_json()
    parsed = json.loads(dumped)
    assert parsed["schema_version"] == "lexical_pilot_report.v2"


# ---------------------------------------------------------------------------
# Prefix comparison tests
# ---------------------------------------------------------------------------


def test_prefix_comparisons_cover_all_three_ks(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    assert [c.k for c in report.prefix_comparisons] == [10, 20, 50]


def test_prefix_comparisons_without_baseline_have_no_v0_fields(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    assert not report.v0_baseline_compared
    for comp in report.prefix_comparisons:
        assert comp.v0_queries_with_candidates is None
        assert comp.v0_no_hit_queries is None
        assert comp.v0_total_candidates is None
        assert comp.shared_candidates is None
        assert comp.v2_only_candidates is None
        assert comp.v0_only_candidates is None
        assert comp.overlap_rate is None


def test_prefix_comparisons_with_baseline_have_all_v0_fields(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir, snapshot_dir=snapshot)

    assert report.v0_baseline_compared
    for comp in report.prefix_comparisons:
        assert comp.v0_queries_with_candidates is not None
        assert comp.v0_no_hit_queries is not None
        assert comp.v0_total_candidates is not None
        assert comp.shared_candidates is not None
        assert comp.v2_only_candidates is not None
        assert comp.v0_only_candidates is not None
        # Overlap rate may be None only if both union totals are zero
        # (impossible in practice, but we allow None for the zero-candidates edge case)


def test_prefix_v2_counts_are_consistent(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    for comp in report.prefix_comparisons:
        assert comp.v2_queries_with_candidates + comp.v2_no_hit_queries == report.pilot_queries
        assert comp.v2_total_candidates >= 0


def test_baseline_overlap_rate_is_between_zero_and_one(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir, snapshot_dir=snapshot)

    for comp in report.prefix_comparisons:
        if comp.overlap_rate is not None:
            assert 0.0 <= comp.overlap_rate <= 1.0


def test_shared_plus_exclusive_equals_union(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir, snapshot_dir=snapshot)

    for comp in report.prefix_comparisons:
        if comp.shared_candidates is not None:
            union = (
                comp.v2_total_candidates + (comp.v0_total_candidates or 0) - comp.shared_candidates
            )
            assert comp.v2_only_candidates == comp.v2_total_candidates - comp.shared_candidates
            assert (
                comp.v0_only_candidates == (comp.v0_total_candidates or 0) - comp.shared_candidates
            )
            assert union >= 0


# ---------------------------------------------------------------------------
# Stratum summary tests
# ---------------------------------------------------------------------------


def test_strata_total_query_count_matches_pilot(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    total = sum(s.v2_queries for s in report.strata)
    assert total == report.pilot_queries


def test_strata_directed_hits_total_matches_report(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    total_hits = sum(s.v2_directed_hits for s in report.strata)
    assert total_hits == report.pilot_directed_hits


def test_strata_queries_with_candidates_leq_total_queries(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    for stratum in report.strata:
        assert stratum.v2_queries_with_candidates <= stratum.v2_queries


# ---------------------------------------------------------------------------
# Channel coverage tests
# ---------------------------------------------------------------------------


def test_channel_coverage_lists_both_channels(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    channels = {c.channel for c in report.channel_coverage}
    assert "accent_preserving" in channels
    assert "accent_folded" in channels


def test_channel_queries_with_hits_leq_pilot_queries(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    for cov in report.channel_coverage:
        assert cov.queries_with_hits <= report.pilot_queries
        assert cov.total_hits >= 0


# ---------------------------------------------------------------------------
# Evaluation tests
# ---------------------------------------------------------------------------


def test_evaluation_is_not_run_without_gold(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)

    report = build_pilot_report(run_dir)

    assert report.evaluation is not None
    assert report.evaluation.status == "NOT_RUN"
    assert report.evaluation.reason == "gold_missing"
    assert report.evaluation.metrics is None


def test_evaluation_is_completed_with_valid_gold(snapshot, root, config, tmp_path):
    run_dir = _complete_run(snapshot, root, config)
    gold = _make_gold(run_dir, snapshot, tmp_path / "gold.json")
    if gold is None:
        pytest.skip("Fabricated catalog produced no retrievals with candidates")

    report = build_pilot_report(run_dir, gold_path=gold)

    assert report.evaluation is not None
    assert report.evaluation.status == "COMPLETED"
    assert report.evaluation.approved_positive_pairs == 1
    assert report.evaluation.metrics is not None
    by_k = {m.k: m for m in report.evaluation.metrics}
    assert by_k[50].positives_retrieved >= 0


def test_evaluation_is_not_run_with_unknown_label_gold(snapshot, root, config, tmp_path):
    run_dir = _complete_run(snapshot, root, config)
    gold = _make_gold(run_dir, snapshot, tmp_path / "gold.json", label="unknown")
    if gold is None:
        pytest.skip("Fabricated catalog produced no retrievals with candidates")

    report = build_pilot_report(run_dir, gold_path=gold)

    assert report.evaluation.status == "NOT_RUN"
    assert report.evaluation.reason == "no_approved_positives"


def test_evaluation_is_not_run_with_broken_gold(snapshot, root, config, tmp_path):
    run_dir = _complete_run(snapshot, root, config)
    broken = tmp_path / "broken.json"
    broken.write_text("not json", encoding="utf-8")

    report = build_pilot_report(run_dir, gold_path=broken)

    assert report.evaluation.status == "NOT_RUN"
    assert report.evaluation.reason == "gold_invalid"


# ---------------------------------------------------------------------------
# Error handling tests
# ---------------------------------------------------------------------------


def test_report_raises_for_missing_run_dir(tmp_path):
    with pytest.raises(LexicalRunError):
        build_pilot_report(tmp_path / "missing-run")


def test_report_raises_for_partial_run(snapshot, root, config):
    build_lexical_run(snapshot, root, "lex05-run", config, policy(), stop_after_queries=1)
    partial = _run_dir(root).with_name("lex05-run.partial")

    with pytest.raises(LexicalRunError):
        build_pilot_report(partial)


def test_report_raises_for_tampered_artifact(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)
    with (run_dir / "lexical_retrievals.jsonl").open("ab") as stream:
        stream.write(b" ")

    with pytest.raises(LexicalRunError):
        build_pilot_report(run_dir)


# ---------------------------------------------------------------------------
# Privacy / output safety tests
# ---------------------------------------------------------------------------


def test_report_json_contains_no_entity_ids(snapshot, root, config, tmp_path):
    """No entity IDs, scope IDs or record hashes appear in the report JSON."""
    import sqlite3
    from contextlib import closing

    run_dir = _complete_run(snapshot, root, config)
    report = build_pilot_report(run_dir, snapshot_dir=snapshot)
    report_json = report.model_dump_json()

    with closing(sqlite3.connect(snapshot / "catalog.sqlite3")) as catalog:
        entity_ids = [row[0] for row in catalog.execute("SELECT entity_id FROM records LIMIT 20")]

    for eid in entity_ids:
        assert eid not in report_json, f"Entity ID {eid!r} found in report JSON"


def test_report_json_contains_no_scope_ids(snapshot, root, config, tmp_path):
    """Scope IDs (company identifiers) must not appear in the report JSON."""
    import sqlite3
    from contextlib import closing

    run_dir = _complete_run(snapshot, root, config)
    report = build_pilot_report(run_dir, snapshot_dir=snapshot)
    report_json = report.model_dump_json()

    with closing(sqlite3.connect(snapshot / "catalog.sqlite3")) as catalog:
        scope_ids = [
            row[0] for row in catalog.execute("SELECT DISTINCT scope_id FROM records LIMIT 20")
        ]

    for sid in scope_ids:
        assert sid not in report_json, f"Scope ID {sid!r} found in report JSON"


def test_report_with_gold_contains_no_entity_ids(snapshot, root, config, tmp_path):
    """With gold, still no entity IDs leak through the evaluation section."""
    import sqlite3
    from contextlib import closing

    run_dir = _complete_run(snapshot, root, config)
    gold = _make_gold(run_dir, snapshot, tmp_path / "gold.json")
    if gold is None:
        pytest.skip("Fabricated catalog produced no retrievals with candidates")

    report = build_pilot_report(run_dir, gold_path=gold)
    report_json = report.model_dump_json()

    with closing(sqlite3.connect(snapshot / "catalog.sqlite3")) as catalog:
        entity_ids = [row[0] for row in catalog.execute("SELECT entity_id FROM records LIMIT 20")]

    for eid in entity_ids:
        assert eid not in report_json


# ---------------------------------------------------------------------------
# Missing v0 baseline edge cases
# ---------------------------------------------------------------------------


def test_supplied_missing_v0_baseline_is_rejected(snapshot, root, config, tmp_path):
    run_dir = _complete_run(snapshot, root, config)
    empty_dir = tmp_path / "empty-snapshot"
    empty_dir.mkdir()

    with pytest.raises(LexicalRunError, match="verification failed"):
        build_pilot_report(run_dir, snapshot_dir=empty_dir)


def test_supplied_corrupt_v0_baseline_is_rejected(snapshot, root, config, tmp_path):
    run_dir = _complete_run(snapshot, root, config)
    fake_snapshot = tmp_path / "fake-snapshot"
    fake_snapshot.mkdir()
    (fake_snapshot / "candidate_pairs.jsonl").write_bytes(b"not json\n")

    with pytest.raises(LexicalRunError, match="verification failed"):
        build_pilot_report(run_dir, snapshot_dir=fake_snapshot)


def test_baseline_hash_and_snapshot_binding_are_enforced(snapshot, root, config):
    run_dir = _complete_run(snapshot, root, config)
    path = snapshot / "candidate_pairs.jsonl"
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(LexicalRunError, match="verification failed"):
        build_pilot_report(run_dir, snapshot_dir=snapshot)
    manifest = snapshot / "manifest.json"
    data = json.loads(manifest.read_bytes())
    data["snapshot_id"] = "fabricated-other-snapshot"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(LexicalRunError, match="verification failed"):
        build_pilot_report(run_dir, snapshot_dir=snapshot)


def test_prefix_uses_directed_rank_and_declares_insufficient_baseline_depth():
    from entity_matching.lexical.report import _prefix_comparisons
    from entity_matching.lexical.retrieval import QueryRetrieval

    query = QueryRetrieval.model_validate_json(
        json.dumps(
            {
                "query_entity_id": "fabricated-query",
                "query_scope_id": "fabricated-scope-a",
                "method": "fabricated",
                "k": 50,
                "channel_hit_counts": {"fabricated": 1},
                "candidates": [
                    {
                        "entity_id": "fabricated-target",
                        "scope_id": "fabricated-scope-b",
                        "rank": 1,
                        "score": -0.1,
                        "channels": {"fabricated": {"rank": 1, "score": -0.1}},
                    }
                ],
            }
        )
    )
    baseline = {"fabricated-query": {"fabricated-target": 15}}
    compared = _prefix_comparisons([query], baseline, 50)
    assert compared[0].shared_candidates == 0
    assert compared[1].shared_candidates == 1
    assert compared[1].comparison_basis == "same_k"
    shallow = _prefix_comparisons([query], {}, 10)
    assert [c.v0_k_available for c in shallow] == [10, 10, 10]
    assert shallow[0].comparison_basis == "same_k"
    assert shallow[1].comparison_basis == "v2_prefix_vs_shallower_v0"


def test_report_cli_and_monitor_failure_precedence(snapshot, root, config, tmp_path):
    from typer.testing import CliRunner

    from entity_matching.cli import app

    run_dir = _complete_run(snapshot, root, config)
    result = CliRunner().invoke(app, ["report-lexical-run", "--run-dir", str(run_dir)])
    assert result.exit_code == 2  # Report exists, matching quality remains NOT_RUN.
    assert json.loads(result.stdout)["schema_version"] == "lexical_pilot_report.v2"
    partial = tmp_path / "fabricated.partial"
    partial.mkdir()
    (partial / "progress.json").write_text(
        json.dumps({"completed_queries": 1, "total_queries": 100, "session_seconds": 1})
    )
    (partial / "failure.json").write_text('{"error":"FABRICATED-PRIVATE-ERROR"}')
    for once in ([], ["--once"]):
        result = CliRunner().invoke(app, ["watch-baseline", "--output", str(partial), *once])
        assert result.exit_code == 2 and "failed" in result.stdout
        assert "Retrieval [" not in result.stdout
        assert "FABRICATED-PRIVATE-ERROR" not in result.stdout
