import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from entity_matching.config import read_config
from entity_matching.representatives import pipeline, selection
from entity_matching.representatives.contracts import RepresentativeConfig, RepresentativeError
from entity_matching.representatives.inputs import database, fingerprint, ingest, normalize, signals
from entity_matching.representatives.selection import centers_and_assignments, quotas


def fixture_catalog(path):
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE records (entity_id TEXT,source_row_id TEXT,scope_id TEXT,
            raw_name TEXT,trusted_unit_name TEXT,record_sha256 TEXT,selection_hash TEXT)""")
        db.executemany("INSERT INTO records VALUES (?,?,?,?,?,?,?)", [
            (f"id{position}", f"source{position}", scope, name, name, "a" * 64,
             f"{position:03}")
            for position, scope, name in [
                (1, "scope-a", "AB-120 5mm"), (2, "scope-a", "AB-120 5mm"),
                (3, "scope-b", "AB-120 5mm"), (4, "scope-a", "AB-121 5mm"),
                (5, "scope-b", "Viet bi 0.5"), (6, "scope-a", "But bi 0.5"),
                (7, "scope-a", " ")]
        ])


class FakeEncoder:
    def encode_passages(self, texts):
        return np.array([[1, 0, 0, 0] if "ab-" in text else [0, 1, 0, 0]
                         for text in texts], dtype="float32")


@pytest.fixture
def run_setup(tmp_path, monkeypatch):
    snapshot, index_dir = tmp_path / "snapshot", tmp_path / "index"
    snapshot.mkdir()
    index_dir.mkdir()
    fixture_catalog(snapshot / "catalog.sqlite3")

    (index_dir / "manifest.json").write_text('{"config": {}}', encoding="utf-8")
    info = {"snapshot_id": "fabricated", "snapshot_sha256": "0" * 64,
            "catalog_sha256": "1" * 64, "index_sha256": "2" * 64,
            "index_model": {"model_id": "fabricated", "revision": "test"},
            "index_metric": "cos", "index_dtype": "i8", "records": 7,
            "scope_count": 2, "dimension": 4, "vector_origin": "fresh_normalized_float32", "model_manifest_sha256": "3" * 64,
            "model_calls": 0}
    monkeypatch.setattr(pipeline, "preflight", lambda *_: info)
    monkeypatch.setattr(pipeline, "HybridIndexConfig", SimpleNamespace(
        model_validate_json=lambda _: SimpleNamespace(model="fake-model")))
    monkeypatch.setattr(pipeline, "SentenceEncoder", lambda *_: FakeEncoder())
    return snapshot, index_dir, tmp_path / "runs"


def test_normalization_and_lineage(tmp_path):
    assert normalize("  AB-120  5 mm ") == "ab-120 5 mm"
    assert normalize("viet bi") != normalize("but bi")
    assert "ab-120" in signals("AB-120 5mm")["codes"]
    catalog = tmp_path / "catalog.sqlite3"
    fixture_catalog(catalog)
    db = database(tmp_path / "lineage.sqlite3")
    with sqlite3.connect(catalog) as source:
        counts = ingest(source, db, RepresentativeConfig())
    assert counts["input_rows"] == 7
    assert counts["unique_inputs"] == 5
    assert counts["duplicate_rows"] == 1
    assert counts["empty_name"] == 1
    assert db.execute("SELECT count(*) FROM sources").fetchone()[0] == 7
    assert db.execute("SELECT count(*) FROM inputs WHERE duplicate_count=2").fetchone()[0] == 1
    db.close()


def test_rounded_weights_match_defaults_and_cli_config():
    expected = {
        "embedding_weight": 0.42,
        "lexical_weight": 0.21,
        "numeric_weight": 0.13,
        "code_weight": 0.08,
        "ngram_weight": 0.08,
        "unit_weight": 0.08,
    }
    path = Path(__file__).resolve().parents[1] / "configs/experiments/representatives_v2.json"
    configurations = (RepresentativeConfig(), read_config(path, RepresentativeConfig))
    for config in configurations:
        actual = config.model_dump(include=set(expected))
        assert actual == expected
        assert sum(actual.values()) == pytest.approx(1.0)


def test_quota_shortfall_and_capacity():
    clusters = [{"cluster": 0, "size": 1, "dispersion": 0.1},
                {"cluster": 1, "size": 9, "dispersion": 0.2}]
    config = RepresentativeConfig()
    assert sum(quotas(clusters, 1, config).values()) == 1
    assert quotas(clusters, 5, config)[0] == 1
    assert sum(quotas(clusters, 50, config).values()) == 10


def test_pipeline_export_and_reproducibility(run_setup):
    snapshot, index_dir, runs = run_setup
    config = RepresentativeConfig(budget=4, cluster_count=2,
                                  batch_size=2, evaluation_sample_size=5)
    updates = []
    result = pipeline.run(snapshot, index_dir, runs, "first", SimpleNamespace(model_dump=lambda **_: {"policy_version": "fabricated"}), config, progress=lambda *values: updates.append(values))
    assert {item[0] for item in updates} >= {"preflight", "ingestion", "embedding",
                                               "assignment", "selection", "coverage", "export"}
    metrics = json.loads((runs / "first" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["peak_ram_bytes"] > 0
    assert metrics["resources"]["peak_run_disk_bytes"] > 0
    assert metrics["resources"]["minimum_free_disk_bytes"] > 0
    assert metrics["clustering"] == {"method": "full_spherical_kmeans.v1",
                                     "fit_vectors": 5, "iterations": 10, "batch_size": 2}
    assert ("clustering", 50, 50) in {item[:3] for item in updates}
    assert result["summary"]["representatives"] == 4
    first = [json.loads(line) for line in (runs / "first" / "representatives.jsonl").read_text(
        encoding="utf-8").splitlines()]
    assert {entry["source_id"] for entry in first} <= {f"id{index}" for index in range(1, 7)}
    assert len({entry["input_key"] for entry in first}) == 4
    with sqlite3.connect(runs / "first" / "lineage.sqlite3") as lineage:
        assert lineage.execute("SELECT max(duplicate_count) FROM inputs").fetchone()[0] == 2
    pipeline.run(snapshot, index_dir, runs, "second", SimpleNamespace(model_dump=lambda **_: {"policy_version": "fabricated"}), config)
    second = [json.loads(line) for line in (runs / "second" / "representatives.jsonl").read_text(
        encoding="utf-8").splitlines()]
    assert [entry["input_key"] for entry in first] == [entry["input_key"] for entry in second]
    assert pipeline.verify_run(runs / "first")["representatives"] == 4
    assert list(pipeline.representative_query_ids(runs / "first")) == [
        entry["source_id"] for entry in first]
    with pytest.raises(RepresentativeError):
        pipeline.run(snapshot, index_dir, runs, "first", SimpleNamespace(model_dump=lambda **_: {"policy_version": "fabricated"}), config)



def test_resume_embedding_checkpoint_and_integrity(run_setup, monkeypatch):
    snapshot, index_dir, runs = run_setup
    config = RepresentativeConfig(budget=2, cluster_count=2, fit_sample_size=4, batch_size=2)
    policy = SimpleNamespace(model_dump=lambda **_: {"policy_version": "fabricated"})
    original = pipeline.embed

    def interrupted(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("fabricated interruption")

    monkeypatch.setattr(pipeline, "embed", interrupted)
    with pytest.raises(RuntimeError):
        pipeline.run(snapshot, index_dir, runs, "resumable", policy, config)
    monkeypatch.setattr(pipeline, "embed", original)
    result = pipeline.run(snapshot, index_dir, runs, "resumable", policy, config, resume=True)
    assert result["summary"]["representatives"] == 2
    metrics = json.loads((runs / "resumable" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["embedding"]["reused_checkpoint_vectors"] == 5
    with pytest.raises(RepresentativeError):
        pipeline.run(snapshot, index_dir, runs, "resumable", policy,
                     config.model_copy(update={"budget": 3}), resume=True)


def test_duplicate_source_identity_rejected(tmp_path):
    catalog = tmp_path / "catalog.sqlite3"
    fixture_catalog(catalog)
    with sqlite3.connect(catalog) as source:
        source.execute("UPDATE records SET source_row_id='source1' WHERE entity_id='id2'")
        source.commit()
        db = database(tmp_path / "lineage.sqlite3")
        with pytest.raises(RepresentativeError, match="Duplicate source"):
            ingest(source, db, RepresentativeConfig())
        assert db.execute("SELECT count(*) FROM sources").fetchone()[0] == 0
        db.close()


def test_retrieval_pilot_deduplicates_unordered_pairs(tmp_path, monkeypatch):
    from entity_matching.semantic import retrieval

    db = database(tmp_path / "lineage.sqlite3")
    with db:
        for key, entity in [("key-a", "a"), ("key-b", "b")]:
            db.execute("INSERT INTO inputs VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (key, "scope-a" if entity == "a" else "scope-b", entity, 1,
                        "fabricated", "fabricated", None, "{}", 1, key))
            db.execute("INSERT INTO selected VALUES (?,?,?,?)", (key, 0, 1, "fixture"))

    class FakeRetriever:
        def __init__(self, *_args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def retrieve(self, entity):
            scope = "scope-a" if entity == "a" else "scope-b"
            target = "b" if entity == "a" else "a"
            return SimpleNamespace(query_scope_id=scope, candidates=[
                SimpleNamespace(entity_id=entity, scope_id=scope),
                SimpleNamespace(entity_id=target,
                                scope_id="scope-b" if target == "b" else "scope-a")])

    monkeypatch.setattr(retrieval, "HybridRetriever", FakeRetriever)
    result = pipeline._retrieval_pilot(db, tmp_path, tmp_path / "source.sqlite3", "unused",
                                       RepresentativeConfig(retrieval_queries=2, retrieval_top_k=2))
    assert result["queries"] == 2
    assert result["unique_pairs"] == 1
    assert result["touched_records"] == 2
    db.close()


def test_fresh_vectors_use_normalized_name_and_versioned_cache(tmp_path):
    from entity_matching.representatives.inputs import embed, fingerprint

    db = database(tmp_path / "inputs.sqlite3")
    with db:
        for key, scope, unit in [("first", "scope-a", "mm"),
                                 ("second", "scope-b", "cm")]:
            db.execute("INSERT INTO inputs VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (key, scope, key, 1, "AB-120 5MM", "ab-120 5mm", unit,
                        json.dumps(signals("AB-120 5MM", unit)), 1, key))
    calls = []

    class Recorder:
        def encode_passages(self, texts):
            calls.append(texts)
            return np.array([[3, 4, 0, 0] for _ in texts], dtype=np.float32)

    cache_path = tmp_path / "cache.sqlite3"
    first = embed(db, Recorder(), 4, cache_path, fingerprint(["revision-a"]), 1)
    assert calls == [["ab-120 5mm"]]
    assert first["cache_misses"] == 1 and first["cache_hits"] == 1
    assert db.execute("SELECT count(*) FROM vectors").fetchone()[0] == 2
    with db:
        db.execute("DELETE FROM vectors")
    second = embed(db, Recorder(), 4, cache_path, fingerprint(["revision-b"]), 2)
    assert second["cache_misses"] == 1
    assert calls == [["ab-120 5mm"], ["ab-120 5mm"]]
    db.close()


def test_unit_and_casefold_input_key_and_signals(tmp_path):
    catalog = tmp_path / "source.sqlite3"
    with sqlite3.connect(catalog) as source:
        source.execute("""CREATE TABLE records (entity_id TEXT,source_row_id TEXT,scope_id TEXT,
            raw_name TEXT,trusted_unit_name TEXT,record_sha256 TEXT,selection_hash TEXT)""")
        source.executemany("INSERT INTO records VALUES (?,?,?,?,?,?,?)", [
            ("one", "one", "scope-a", "AB-120 0.5 mm", "cay", "a" * 64, "001"),
            ("two", "two", "scope-a", "ab-120 0.5 mm", "cay", "a" * 64, "002"),
            ("three", "three", "scope-a", "AB-120 0.5 mm", "hop", "a" * 64, "003"),
        ])
    db = database(tmp_path / "lineage.sqlite3")
    with sqlite3.connect(catalog) as source:
        counts = ingest(source, db, RepresentativeConfig())
    assert counts["unique_inputs"] == 2 and counts["duplicate_rows"] == 1
    rows = db.execute("SELECT features FROM inputs ORDER BY trusted_unit_name").fetchall()
    assert {json.loads(row[0])["unit"] for row in rows} == {"cay", "hop"}
    assert "0.5mm" in json.loads(rows[0][0])["number_units"]
    assert "ab-120" in json.loads(rows[0][0])["codes"]
    db.close()


def test_ingestion_progress_before_counts_return(tmp_path):
    catalog = tmp_path / "source.sqlite3"
    with sqlite3.connect(catalog) as source:
        source.execute("""CREATE TABLE records (entity_id TEXT,source_row_id TEXT,scope_id TEXT,
            raw_name TEXT,trusted_unit_name TEXT,record_sha256 TEXT,selection_hash TEXT)""")
        source.executemany("INSERT INTO records VALUES (?,?,?,?,?,?,?)", [
            (f"entity-{position}", f"row-{position}", "fabricated-scope", f"item {position}",
             None, "a" * 64, f"{position:06}") for position in range(1001)])
    events = []
    db = database(tmp_path / "lineage.sqlite3")
    with sqlite3.connect(catalog) as source:
        counts = ingest(source, db, RepresentativeConfig(),
                        lambda stage, completed: events.append((stage, completed)))
    assert counts["input_rows"] == 1001
    assert events == [("ingestion", 1000)]
    db.close()


def test_pipeline_reports_during_ingestion(run_setup):
    snapshot, index_dir, runs = run_setup
    with sqlite3.connect(snapshot / "catalog.sqlite3") as source:
        source.executemany("INSERT INTO records VALUES (?,?,?,?,?,?,?)", [
            (f"more-{position}", f"more-row-{position}", "scope-a", f"AB-{position} 5mm",
             "mm", "b" * 64, f"more-{position:06}") for position in range(1000)])
    events = []
    config = RepresentativeConfig(budget=2, cluster_count=2, fit_sample_size=4,
                                  evaluation_sample_size=4, batch_size=256)
    policy = SimpleNamespace(model_dump=lambda **_: {"policy_version": "fabricated"})
    pipeline.run(snapshot, index_dir, runs, "progress", policy, config,
                 progress=lambda stage, completed, *_: events.append((stage, completed)))
    assert ("ingestion", 1007) in events


@pytest.fixture
def clustering_db(tmp_path):
    import hashlib

    db = database(tmp_path / "clustering.sqlite3")
    vectors = np.array([[1, 0]] * 7 + [[0, 1]] * 3, dtype="<f4")
    with db:
        for position, vector in enumerate(vectors):
            key = f"fixture-{position:03}"
            db.execute("INSERT INTO inputs VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (key, "fixture-scope", key, position, "fixture", "fixture", None,
                        json.dumps(signals("fixture")), 1, fingerprint([20261117, key])))
            blob = vector.tobytes()
            db.execute("INSERT INTO vectors VALUES (?,?,?)",
                       (key, blob, hashlib.sha256(blob).hexdigest()))
    yield db
    db.close()


def test_full_fit_uses_every_vector_and_bounded_batches(clustering_db, monkeypatch):
    batches = []
    original = selection._matrix

    def record_batch(rows, dimension):
        batches.append(len(rows))
        return original(rows, dimension)

    monkeypatch.setattr(selection, "_matrix", record_batch)
    config = RepresentativeConfig(cluster_count=1, batch_size=2, iterations=2)
    centers, clusters = centers_and_assignments(clustering_db, config, 2)
    # Even the final rows, outside the first batches, must move the single center.
    expected = np.array([7, 3], dtype=float) / np.sqrt(58)
    np.testing.assert_allclose(centers[0], expected, atol=1e-7)
    assert len(batches) == 15  # Two full fit passes, then one final assignment pass.
    assert max(batches) <= config.batch_size
    assert clusters[0]["size"] == 10


def test_full_fit_resumes_completed_iteration(clustering_db):
    config = RepresentativeConfig(cluster_count=2, batch_size=3, iterations=3)

    def interrupt(stage, completed):
        if stage == "clustering" and completed == 10:
            raise RuntimeError("fabricated interruption after first iteration")

    with pytest.raises(RuntimeError, match="fabricated interruption"):
        centers_and_assignments(clustering_db, config, 2, interrupt)
    checkpoint = json.loads(clustering_db.execute(
        "SELECT value FROM state WHERE name='full_clustering'").fetchone()[0])
    assert checkpoint["iterations_completed"] == 1
    assert clustering_db.execute("SELECT count(*) FROM assignments").fetchone()[0] == 0
    events = []
    resumed_centers, resumed_clusters = centers_and_assignments(
        clustering_db, config, 2, lambda *args: events.append(args))
    assert events[0] == ("clustering", 10)
    assert ("clustering", 30) in events
    # Compare resuming with a complete, fresh fit on the same fabricated dataset.
    with clustering_db:
        clustering_db.execute("DELETE FROM state")
        clustering_db.execute("DELETE FROM assignments")
    fresh_centers, fresh_clusters = centers_and_assignments(clustering_db, config, 2)
    np.testing.assert_array_equal(resumed_centers, fresh_centers)
    assert resumed_clusters == fresh_clusters


def test_full_fit_resumes_partial_assignment(clustering_db):
    config = RepresentativeConfig(cluster_count=2, batch_size=3, iterations=2)

    def interrupt(stage, completed):
        if stage == "assignment" and completed == 3:
            raise RuntimeError("fabricated assignment interruption")

    with pytest.raises(RuntimeError, match="fabricated assignment interruption"):
        centers_and_assignments(clustering_db, config, 2, interrupt)
    events = []
    _, clusters = centers_and_assignments(
        clustering_db, config, 2, lambda *args: events.append(args))
    assert [n for stage, n in events if stage == "clustering"] == [20]
    assert sum(cluster["size"] for cluster in clusters) == 10
    assert clustering_db.execute("SELECT count(*) FROM assignments").fetchone()[0] == 10


def test_full_fit_requires_all_vectors(clustering_db):
    with clustering_db:
        clustering_db.execute("DELETE FROM vectors WHERE input_key='fixture-009'")
    with pytest.raises(RepresentativeError, match="vectors for every input"):
        centers_and_assignments(clustering_db, RepresentativeConfig(), 2)


def test_full_fit_rejects_changed_checkpoint_source(clustering_db):
    import hashlib

    config = RepresentativeConfig(cluster_count=2, batch_size=3, iterations=1)
    centers_and_assignments(clustering_db, config, 2)
    replacement = np.array([1, 0], dtype="<f4").tobytes()
    with clustering_db:
        clustering_db.execute("UPDATE vectors SET vector=?,sha256=? WHERE input_key='fixture-009'",
                              (replacement, hashlib.sha256(replacement).hexdigest()))
    with pytest.raises(RepresentativeError, match="differs from source or config"):
        centers_and_assignments(clustering_db, config, 2)


def test_full_fit_retains_unit_center_for_zero_mean(clustering_db):
    import hashlib

    with clustering_db:
        for position in range(10):
            blob = np.array([1 if position < 5 else -1, 0], dtype="<f4").tobytes()
            clustering_db.execute("UPDATE vectors SET vector=?,sha256=? WHERE input_key=?",
                                  (blob, hashlib.sha256(blob).hexdigest(), f"fixture-{position:03}"))
    config = RepresentativeConfig(cluster_count=1, batch_size=2, iterations=2)
    centers, clusters = centers_and_assignments(clustering_db, config, 2)
    np.testing.assert_allclose(np.linalg.norm(centers, axis=1), [1])
    assert sum(cluster["size"] for cluster in clusters) == 10
