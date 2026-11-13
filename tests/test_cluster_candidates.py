import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from usearch.index import Index

from entity_matching.catalog.contracts import CandidatePair, PairBundle
from entity_matching.catalog.source import digest_file
from entity_matching.schemas import DomainPolicy
from entity_matching.semantic import cluster_candidates as experiment
from entity_matching.semantic.cluster_preflight import (
    ClusterExperimentConfig,
    ClusterPreflightError,
)


class FakeEncoder:
    def __init__(self, _directory, _config):
        pass

    def encode_queries(self, texts):
        return np.asarray(
            [[1, 0, 0, 0] if text == "fabricated-a" else [0, 1, 0, 0] for text in texts],
            dtype=np.float32,
        )


@pytest.fixture
def fabricated(tmp_path: Path, monkeypatch):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    index_dir = tmp_path / "index"
    index_dir.mkdir()
    (index_dir / "manifest.json").write_text("{}", encoding="utf-8")
    with sqlite3.connect(snapshot / "catalog.sqlite3") as db:
        db.execute(
            "CREATE TABLE records (entity_id TEXT,scope_id TEXT,record_sha256 TEXT,"
            "raw_name TEXT,trusted_unit_name TEXT,flags TEXT,evidence TEXT,"
            "selection_hash TEXT,semantic_text TEXT)"
        )
        db.executemany(
            "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?)",
            [
                (
                    f"id{index}",
                    f"scope-{index % 2}",
                    "a" * 64,
                    f"fabricated-{index}",
                    None,
                    "[]",
                    "[]",
                    f"{index:03}",
                    "fabricated-a" if index <= 3 else "fabricated-b",
                )
                for index in range(1, 7)
            ],
        )
    global_index = Index(ndim=4, dtype="i8", metric="cos")
    vectors = np.asarray([[1, 0, 0, 0]] * 3 + [[0, 1, 0, 0]] * 3, dtype=np.float32)
    global_index.add(np.arange(1, 7, dtype=np.uint64), vectors)
    global_index.save(str(index_dir / "semantic.usearch"))
    index_config = SimpleNamespace(
        model=SimpleNamespace(dimension=4),
        metric="cos",
        dtype="i8",
        connectivity=16,
        expansion_add=128,
        expansion_search=128,
    )
    monkeypatch.setattr(
        experiment,
        "preflight_cluster_experiment",
        lambda *_: {
            "records": 6,
            "snapshot_sha256": "locked",
            "index_config_sha256": "locked",
        },
    )
    monkeypatch.setattr(experiment, "config_index", lambda _: index_config)
    monkeypatch.setattr(experiment, "SentenceEncoder", FakeEncoder)
    monkeypatch.setattr(
        experiment, "read_snapshot", lambda _: SimpleNamespace(manifest_sha256="locked")
    )
    config = ClusterExperimentConfig(
        matching_scope="cross_company",
        target_unique_pairs=3,
        max_queries=4,
        top_k=2,
        batch_size=2,
        cluster_count=2,
        adjacent_probes=2,
    )
    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="test",
        task_type="identity_matching",
        identity_level="sku",
        provisional=True,
    )
    return snapshot, index_dir, tmp_path / "runs", config, policy


def test_candidate_run_preserves_handoff_and_unordered_dedup(fabricated):
    source, index, runs, config, policy = fabricated
    summary = experiment.run_cluster_candidates(source, index, runs, "fixture", policy, config)
    assert summary["status"] == "complete"
    output = runs / "fixture"
    assert summary["counts"]["accepted_pairs"] == 3
    assert summary["counts"]["search_calls"] > 0
    assert summary["counts"]["batches"] > 0
    assert summary["counts"]["partner_max"] >= 2
    pairs = [
        CandidatePair.model_validate_json(line)
        for line in (output / "candidate_pairs.jsonl").read_bytes().splitlines()
    ]
    bundles = [
        PairBundle.model_validate_json(line)
        for line in (output / "pair_bundles.jsonl").read_bytes().splitlines()
    ]
    assert len(pairs) == len(bundles) == 3
    assert len({(pair.left_entity_id, pair.right_entity_id) for pair in pairs}) == 3
    assert all(pair.label is None and pair.left_scope_id != pair.right_scope_id for pair in pairs)
    metrics = json.loads((output / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["counts"]["accepted_pairs"] == len(pairs)
    assert "fabricated-1" not in (output / "events.jsonl").read_text(encoding="utf-8")
    with pytest.raises(ClusterPreflightError, match="already exists"):
        experiment.run_cluster_candidates(source, index, runs, "fixture", policy, config)


def test_target_unmet_is_explicit(fabricated):
    source, index, runs, config, policy = fabricated
    config = config.model_copy(update={"target_unique_pairs": 8})
    metrics = experiment.run_cluster_candidates(source, index, runs, "shortfall", policy, config)
    assert metrics["status"] == "target_unmet"
    assert metrics["counts"]["accepted_pairs"] < 8
    assert digest_file(source / "catalog.sqlite3")["bytes"] > 0


def test_resume_keeps_partition_and_pair_identity(fabricated, monkeypatch):
    source, index, runs, config, policy = fabricated

    class InterruptedEncoder(FakeEncoder):
        def encode_queries(self, _texts):
            raise RuntimeError("fabricated interruption")

    monkeypatch.setattr(experiment, "SentenceEncoder", InterruptedEncoder)
    with pytest.raises(ClusterPreflightError, match="checkpoint retained"):
        experiment.run_cluster_candidates(source, index, runs, "resume-fixture", policy, config)
    assert (runs / "resume-fixture.partial" / "checkpoint.sqlite3").exists()
    assert (runs / "resume-fixture.partial" / "failure.json").exists()
    monkeypatch.setattr(experiment, "SentenceEncoder", FakeEncoder)
    result = experiment.run_cluster_candidates(
        source, index, runs, "resume-fixture", policy, config, resume=True
    )
    assert result["status"] == "complete"
    assert result["counts"]["accepted_pairs"] == 3
    assert not (runs / "resume-fixture" / "failure.json").exists()


def test_empty_cluster_is_skipped_and_oversized_cluster_is_rejected(tmp_path):
    from entity_matching.semantic.cluster_candidates import _database, _local_indexes

    root = tmp_path / "partial"
    root.mkdir()
    index = Index(ndim=4, dtype="i8", metric="cos")
    index.add(
        np.array([1, 2], dtype=np.uint64), np.array([[127, 0, 0, 0], [0, 127, 0, 0]], dtype=np.int8)
    )
    settings = SimpleNamespace(
        model=SimpleNamespace(dimension=4),
        metric="cos",
        dtype="i8",
        connectivity=16,
        expansion_add=128,
        expansion_search=128,
    )
    with _database(root) as db:
        db.executemany("INSERT INTO assignments VALUES (?,?)", [(1, 0), (2, 0)])
        sizes = _local_indexes(root, db, index, settings, 2, 2, 100)
        assert sizes == [2, 0]
        assert not (root / "clusters" / "1.usearch").exists()
        with pytest.raises(ClusterPreflightError, match="Oversized"):
            _local_indexes(root, db, index, settings, 2, 2, 1)


def test_resume_after_committed_batch_keeps_exact_pair_count(fabricated, monkeypatch):
    source, index, runs, config, policy = fabricated
    config = config.model_copy(update={"target_unique_pairs": 6})

    class FailAfterBatch(FakeEncoder):
        calls = 0

        def encode_queries(self, texts):
            self.calls += 1
            if self.calls > 1:
                raise RuntimeError("fabricated interruption")
            return super().encode_queries(texts)

    monkeypatch.setattr(experiment, "SentenceEncoder", FailAfterBatch)
    with pytest.raises(ClusterPreflightError, match="checkpoint retained"):
        experiment.run_cluster_candidates(source, index, runs, "midbatch", policy, config)
    with closing(sqlite3.connect(runs / "midbatch.partial" / "checkpoint.sqlite3")) as db:
        before = db.execute("SELECT COUNT(*) FROM pairs").fetchone()[0]
        assert before > 0
        assert db.execute("SELECT value FROM state WHERE key='queries'").fetchone()[0] == 2
    monkeypatch.setattr(experiment, "SentenceEncoder", FakeEncoder)
    report = experiment.run_cluster_candidates(
        source, index, runs, "midbatch", policy, config, resume=True
    )
    with closing(sqlite3.connect(runs / "midbatch" / "checkpoint.sqlite3")) as db:
        assert (
            db.execute("SELECT COUNT(*) FROM pairs").fetchone()[0]
            == report["counts"]["accepted_pairs"]
        )
    assert before < report["counts"]["accepted_pairs"] <= 6
    assert report["counts"]["queries"] <= 4
