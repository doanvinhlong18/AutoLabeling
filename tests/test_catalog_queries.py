import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from test_semantic_bucketed import config as candidate_config
from test_semantic_hybrid import write_snapshot
from typer.testing import CliRunner

from entity_matching.annotation.handoff import inspect_handoff
from entity_matching.catalog.query_selection import (
    CatalogQueryConfig,
    QuerySetError,
    build_catalog_queries,
    inspect_catalog_queries,
    verify_catalog_queries,
)
from entity_matching.catalog.source import digest_file, encoded
from entity_matching.cli import app
from entity_matching.lexical.pipeline import read_snapshot
from entity_matching.lexical.retrieval import QueryRetrieval, RetrievedCandidate
from entity_matching.schemas import DomainPolicy
from entity_matching.semantic import bucketed


@pytest.fixture
def catalog(tmp_path):
    snapshot = tmp_path / "snapshot"
    write_snapshot(snapshot)
    return snapshot


def test_query_sets_expand_deterministically_without_changing_source(catalog, tmp_path):
    source = read_snapshot(catalog)
    first, second = tmp_path / "queries-a", tmp_path / "queries-b"
    config = CatalogQueryConfig(query_target=6, queries_per_company=2)
    events = []
    report = build_catalog_queries(
        catalog, first, config, progress_callback=lambda *counts: events.append(counts)
    )
    build_catalog_queries(catalog, second, config)
    assert report["queries"] == 6
    assert report["stratum_counts"] == {"0": 3, "1": 1, "3": 1, "4": 1}
    assert events[0][:2] == (0, 6) and events[-1][:2] == (6, 6)
    assert read_snapshot(catalog) == source
    for name in ("manifest.json", "query_selection.jsonl", "query_lineage.jsonl"):
        assert digest_file(first / name) == digest_file(second / name)
    assert inspect_catalog_queries(catalog, first)["status"] == "PASS"
    _manifest, rows = verify_catalog_queries(first, source)
    assert {row["entity_id"] for row in rows} == {"E1", "E2", "E3", "E4", "E5", "E6"}
    assert [row["position"] for row in rows] == list(range(6))
    assert {row["source_position"] for row in rows} == set(range(6))
    assert b"Toilet cleaner" not in (first / "query_selection.jsonl").read_bytes()
    assert b"Toilet cleaner" not in (first / "query_lineage.jsonl").read_bytes()


def test_query_caps_shortfall_and_immutable_output(catalog, tmp_path):
    output = tmp_path / "queries"
    report = build_catalog_queries(
        catalog, output, CatalogQueryConfig(query_target=5, queries_per_company=1)
    )
    assert report["queries"] == 5
    with pytest.raises(QuerySetError, match="fresh"):
        build_catalog_queries(catalog, output, CatalogQueryConfig(query_target=1))
    with pytest.raises(QuerySetError, match="separate"):
        build_catalog_queries(catalog, catalog / "queries", CatalogQueryConfig(query_target=1))
    with pytest.raises(QuerySetError, match="capacity"):
        build_catalog_queries(
            catalog,
            tmp_path / "too-many",
            CatalogQueryConfig(query_target=6, queries_per_company=1),
        )
    assert not (tmp_path / "too-many").exists()
    failure = (tmp_path / "too-many.partial" / "failure.json").read_text()
    assert "Toilet cleaner" not in failure and '"scope_id"' not in failure


def test_query_selection_covers_companies_before_repeating(catalog, tmp_path):
    output = tmp_path / "queries"
    build_catalog_queries(
        catalog, output, CatalogQueryConfig(query_target=5, queries_per_company=2)
    )
    _manifest, rows = verify_catalog_queries(output, read_snapshot(catalog))
    with sqlite3.connect(catalog / "catalog.sqlite3") as db:
        scopes = {
            db.execute(
                "SELECT scope_id FROM records WHERE entity_id=?", (row["entity_id"],)
            ).fetchone()[0]
            for row in rows
        }
    assert len(scopes) == 5


def test_query_verification_rejects_mutated_lineage(catalog, tmp_path):
    output = tmp_path / "queries"
    build_catalog_queries(catalog, output, CatalogQueryConfig(query_target=6))
    lineage = output / "query_lineage.jsonl"
    rows = [json.loads(line) for line in lineage.read_bytes().splitlines()]
    rows[0]["source_position"] += 100
    lineage.write_bytes(b"".join(encoded(row) + b"\n" for row in rows))
    with pytest.raises(QuerySetError):
        inspect_catalog_queries(catalog, output)
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["artifacts"]["query_lineage.jsonl"] = digest_file(lineage)
    manifest_path.write_bytes(encoded(manifest))
    with pytest.raises(QuerySetError):
        inspect_catalog_queries(catalog, output)


def test_minimum_queries_config_validation():
    with pytest.raises(ValidationError):
        candidate_config(minimum_processed_queries=5)


def test_external_queries_resume_minimum_processing_and_handoff(catalog, tmp_path, monkeypatch):
    query_set = tmp_path / "queries"
    build_catalog_queries(catalog, query_set, CatalogQueryConfig(query_target=6))
    index = tmp_path / "index"
    index.mkdir()
    (index / "manifest.json").write_text("{}")
    source = read_snapshot(catalog)
    monkeypatch.setattr(
        bucketed,
        "verify_hybrid_index",
        lambda _index: ({}, SimpleNamespace(source_snapshot=source), None),
    )
    calls = []

    class FakeRetriever:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def retrieve(self, entity_id):
            calls.append(entity_id)
            scopes = {"E1": "A", "E2": "B", "E3": "A", "E4": "C", "E5": "D", "E6": "E"}
            targets = {"E1": "E2", "E2": "E1", "E3": "E5", "E4": "E6", "E5": "E3", "E6": "E4"}
            target = targets[entity_id]
            return QueryRetrieval(
                query_entity_id=entity_id,
                query_scope_id=scopes[entity_id],
                method="bm25_dual_channel_semantic_rrf",
                k=3,
                channel_hit_counts={"accent_folded": 1},
                candidates=[
                    RetrievedCandidate(
                        entity_id=target,
                        scope_id=scopes[target],
                        rank=1,
                        score=-0.02,
                        channels={"accent_folded": {"rank": 1, "score": -1.0}},
                    )
                ],
            )

    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=False,
    )
    settings = candidate_config(max_queries=6, minimum_processed_queries=6)
    options = {
        "attribute_rules_path": Path("configs/annotation/attribute_rules.v1.json"),
        "query_set_dir": query_set,
        "retriever_factory": FakeRetriever,
    }
    experiments = tmp_path / "experiments"
    paused = bucketed.build_bucketed_candidates(
        catalog, index, experiments, "expanded", settings, policy, stop_after_queries=3, **options
    )
    assert paused["status"] == "paused" and len(calls) == 3
    manifest_path = query_set / "manifest.json"
    original = manifest_path.read_bytes()
    modified = json.loads(original)
    modified["code_sha256"] = "0" * 64
    manifest_path.write_bytes(encoded(modified))
    with pytest.raises(bucketed.HybridRunError, match="resume refused"):
        bucketed.build_bucketed_candidates(
            catalog, index, experiments, "expanded", settings, policy, resume=True, **options
        )
    assert len(calls) == 3
    manifest_path.write_bytes(original)
    completed = bucketed.build_bucketed_candidates(
        catalog, index, experiments, "expanded", settings, policy, resume=True, **options
    )
    assert completed["queries"] == 6 and completed["unique_pairs"] == 2
    assert len(calls) == 6
    fresh_root = tmp_path / "fresh"
    bucketed.build_bucketed_candidates(
        catalog, index, fresh_root, "expanded", settings, policy, **options
    )
    run = experiments / bucketed.RETRIEVAL_VERSION / "expanded"
    fresh = fresh_root / bucketed.RETRIEVAL_VERSION / "expanded"
    for name in (
        "candidate_pool.sqlite3",
        "candidate_pairs.jsonl",
        "pair_bundles.jsonl",
        "pair_selection.jsonl",
        "source_query_selection.jsonl",
        "query_set_manifest.json",
    ):
        assert digest_file(run / name) == digest_file(fresh / name)
    query_set.rename(tmp_path / "moved-query-set")
    assert inspect_handoff(catalog, run)["status"] == "PASS"
    with sqlite3.connect(run / "candidate_pool.sqlite3") as db:
        assert db.execute("SELECT count(*) FROM queries").fetchone()[0] == 6


def test_query_commands_with_fabricated_catalog(catalog, tmp_path):
    config_file = tmp_path / "config.json"
    config_file.write_bytes(encoded(CatalogQueryConfig(query_target=6).model_dump()))
    output = tmp_path / "queries"
    runner = CliRunner()
    built = runner.invoke(
        app,
        [
            "build-catalog-queries",
            "--snapshot-dir",
            str(catalog),
            "--output",
            str(output),
            "--config",
            str(config_file),
        ],
    )
    assert built.exit_code == 0, built.output
    checked = runner.invoke(
        app,
        ["inspect-catalog-queries", "--snapshot-dir", str(catalog), "--query-set-dir", str(output)],
    )
    assert checked.exit_code == 0 and json.loads(checked.output)["status"] == "PASS"
    assert "Toilet cleaner" not in built.output + checked.output
    legacy = runner.invoke(
        app,
        [
            "build-hybrid-candidates",
            "--snapshot-dir",
            str(catalog),
            "--index-dir",
            "fabricated-index",
            "--run-id",
            "fabricated-run",
            "--config",
            "configs/experiments/catalog_hybrid_candidates_100k_v1.json",
            "--query-set-dir",
            str(output),
        ],
    )
    assert legacy.exit_code == 1 and "Toilet cleaner" not in legacy.output
