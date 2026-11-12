import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from entity_matching.annotation.handoff import inspect_handoff
from entity_matching.catalog.source import digest_file, encoded
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.retrieval import QueryRetrieval, fuse_channels
from entity_matching.schemas import DomainPolicy
from entity_matching.semantic.contracts import (
    HybridCandidateConfig,
    HybridIndexConfig,
    SemanticModelConfig,
    SemanticModelManifest,
)
from entity_matching.semantic.index import build_hybrid_index, inspect_hybrid_index
from entity_matching.semantic.model import prepare_semantic_model, verify_semantic_model
from entity_matching.semantic.pipeline import HybridRunError, build_hybrid_candidates
from entity_matching.semantic.retrieval import HybridRetriever

MODEL_REVISION = "a" * 40


class FakeEncoder:
    def __init__(self, _directory, config):
        self.dimension = config.dimension

    def _vectors(self, texts):
        rows = []
        for text in texts:
            folded = text.casefold()
            vector = np.zeros(self.dimension, dtype=np.float32)
            if "toilet cleaner" in folded or "nhà vệ sinh" in folded:
                vector[0] = 1.0
            elif "500ml" in folded:
                vector[0], vector[1] = 0.8, 0.2
            elif "soap" in folded:
                vector[2] = 1.0
            else:
                vector[3] = 1.0
            vector /= np.linalg.norm(vector)
            rows.append(vector)
        return np.asarray(rows, dtype=np.float32)

    def encode_passages(self, texts):
        return self._vectors(texts)

    def encode_queries(self, texts):
        return self._vectors(texts)


def lexical_config():
    return LexicalExperimentConfig(
        schema_version="catalog_lexical_experiment.v1",
        source_snapshot_schema="baseline_snapshot.v1",
        matching_scope="cross_company",
        method="bm25_dual_channel_rrf",
        channels=("accent_preserving", "accent_folded"),
        normalization_version="catalog_lexical_views.v1",
        tokenizer="unicode61 remove_diacritics 0",
        per_channel_k=50,
        output_k=50,
        evaluation_ks=(10, 20, 50),
        rrf_constant=60,
        pilot_queries_per_stratum=20,
        pilot_max_queries=100,
    )


def model_config():
    return SemanticModelConfig(
        model_id="intfloat/multilingual-e5-small",
        revision=MODEL_REVISION,
        dimension=384,
        max_sequence_length=128,
        batch_size=2,
    )


def index_config():
    return HybridIndexConfig(
        lexical=lexical_config(),
        model=model_config(),
        checkpoint_records=1_000,
    )


def run_config():
    return HybridCandidateConfig(
        minimum_unique_pairs=4,
        max_queries=4,
        query_batch_size=2,
        per_channel_k=3,
        semantic_initial_hits=4,
        semantic_max_hits=8,
        output_k=3,
        search_threads=1,
    )


def write_model(root: Path):
    model = root / "model"
    model.mkdir(parents=True)
    onnx = model / "model_qint8_avx2.onnx"
    onnx.write_bytes(b"fabricated-onnx")
    manifest = SemanticModelManifest(
        model_id="intfloat/multilingual-e5-small",
        revision=MODEL_REVISION,
        backend="onnx",
        quantization="avx2",
        dimension=384,
        max_sequence_length=128,
        onnx_file=onnx.name,
        artifacts={onnx.name: digest_file(onnx)},
    )
    (root / "manifest.json").write_bytes(encoded(manifest.model_dump(mode="json")) + b"\n")


def write_snapshot(root: Path):
    root.mkdir()
    database = root / "catalog.sqlite3"
    records = [
        ("E1", "A", "Nước rửa nhà vệ sinh", "Nước rửa nhà vệ sinh"),
        ("E2", "B", "Toilet cleaner", "Toilet cleaner"),
        ("E3", "A", "Toilet cleaner nội bộ", "Toilet cleaner nội bộ"),
        ("E4", "C", "Nước rửa 500ml", "Nước rửa 500ml"),
        ("E5", "D", "Hand soap", "Hand soap"),
        ("E6", "E", "Unrelated product", "Unrelated product"),
    ]
    connection = sqlite3.connect(database)
    connection.executescript(
        "CREATE TABLE records (entity_id TEXT UNIQUE,scope_id TEXT,record_sha256 TEXT,"
        "raw_name TEXT,trusted_unit_name TEXT,semantic_text TEXT,lexical TEXT,"
        "source_position INTEGER UNIQUE,flags TEXT,evidence TEXT);"
        "CREATE TABLE scopes (scope_id TEXT PRIMARY KEY,records INTEGER,stratum INTEGER);"
        "CREATE TABLE queries (position INTEGER PRIMARY KEY,entity_id TEXT UNIQUE,stratum INTEGER);"
    )
    for position, (entity, scope, raw, semantic) in enumerate(records):
        connection.execute(
            "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                entity,
                scope,
                (entity.casefold() * 64)[:64],
                raw,
                None,
                semantic,
                raw.casefold(),
                position,
                "[]",
                "[]",
            ),
        )
        connection.execute("INSERT OR IGNORE INTO scopes VALUES (?,?,?)", (scope, 1, position % 5))
    query_path = root / "query_selection.jsonl"
    with query_path.open("wb") as stream:
        for position, (entity, _scope, _raw, _semantic) in enumerate(records[:4]):
            connection.execute("INSERT INTO queries VALUES (?,?,?)", (position, entity, 0))
            stream.write(
                encoded(
                    {
                        "position": position,
                        "entity_id": entity,
                        "stratum": 0,
                        "selection_sha256": "fabricated",
                    }
                )
                + b"\n"
            )
    connection.commit()
    connection.close()
    artifacts = {
        name: digest_file(root / name) for name in ("catalog.sqlite3", "query_selection.jsonl")
    }
    (root / "manifest.json").write_bytes(
        encoded(
            {
                "schema_version": "baseline_snapshot.v1",
                "status": "complete",
                "snapshot_id": "fabricated-snapshot",
                "artifacts": artifacts,
            }
        )
        + b"\n"
    )


def test_prepare_semantic_model_packages_runtime_files(monkeypatch, tmp_path):
    import huggingface_hub
    import sentence_transformers
    import sentence_transformers.backend

    def fake_snapshot_download(*, local_dir, allow_patterns, **_kwargs):
        assert allow_patterns == ["*.json", "*.model", "onnx/model.onnx"]
        source = Path(local_dir)
        (source / "onnx").mkdir(parents=True)
        (source / "1_Pooling").mkdir()
        (source / ".cache").mkdir()
        (source / "onnx" / "model.onnx").write_bytes(b"unquantized")
        (source / "modules.json").write_text("[]", encoding="utf-8")
        (source / "tokenizer.json").write_text("{}", encoding="utf-8")
        (source / "1_Pooling" / "config.json").write_text("{}", encoding="utf-8")
        (source / ".cache" / "ignored").write_text("ignored", encoding="utf-8")
        return str(source)

    class FakeSentenceTransformer:
        def __init__(self, location, **kwargs):
            root = Path(location)
            onnx_file = kwargs["model_kwargs"]["file_name"]
            assert (root / onnx_file).is_file()
            if root.name == "model":
                assert (root / "modules.json").is_file()
                assert (root / "tokenizer.json").is_file()
                assert (root / "1_Pooling" / "config.json").is_file()
            self.max_seq_length = None

        def encode(self, texts, **_kwargs):
            return np.ones((len(texts), 384), dtype=np.float32)

    def fake_export(_encoder, _quantization, output, *, file_suffix):
        root = Path(output)
        assert (root / "modules.json").is_file()
        assert (root / "onnx" / "model.onnx").is_file()
        (root / "onnx" / f"model_{file_suffix}.onnx").write_bytes(b"quantized")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_snapshot_download)
    monkeypatch.setattr(sentence_transformers, "SentenceTransformer", FakeSentenceTransformer)
    monkeypatch.setattr(
        sentence_transformers.backend,
        "export_dynamic_quantized_onnx_model",
        fake_export,
    )

    output = tmp_path / "prepared-model"
    report = prepare_semantic_model(output, model_config())

    assert report["status"] == "complete"
    assert (output / "model" / "modules.json").is_file()
    assert (output / "model" / "tokenizer.json").is_file()
    assert (output / "model" / "1_Pooling" / "config.json").is_file()
    assert (output / "model" / "onnx" / "model_qint8_avx2.onnx").is_file()
    assert not (output / "model" / "onnx" / "model.onnx").exists()
    assert not (output / "model" / ".cache").exists()
    verify_semantic_model(output, model_config())


@pytest.fixture
def fabricated(tmp_path):
    snapshot, model = tmp_path / "snapshot", tmp_path / "prepared-model"
    write_snapshot(snapshot)
    write_model(model)
    return snapshot, model


def test_hybrid_index_pause_resume_and_semantic_filtering(fabricated, tmp_path):
    snapshot, model = fabricated
    index = tmp_path / "hybrid-index"
    paused = build_hybrid_index(
        snapshot,
        model,
        index,
        index_config(),
        stop_after_records=2,
        encoder_factory=FakeEncoder,
    )
    assert paused == {"status": "paused", "indexed_records": 2, "total_records": 6}
    completed = build_hybrid_index(
        snapshot,
        model,
        index,
        index_config(),
        resume=True,
        encoder_factory=FakeEncoder,
    )
    assert completed["records"] == 6
    assert inspect_hybrid_index(index)["records"] == 6
    verify_semantic_model(index / "semantic_model", model_config())

    with HybridRetriever(
        index,
        snapshot / "catalog.sqlite3",
        index_config(),
        run_config(),
        encoder_factory=FakeEncoder,
    ) as retriever:
        retrieval = retriever.retrieve("E1")
    candidates = {item.entity_id: item for item in retrieval.candidates}
    assert "E1" not in candidates
    assert "E3" not in candidates
    assert "E2" in candidates
    assert set(candidates["E2"].channels) == {"semantic"}
    assert "semantic" in candidates["E4"].channels
    assert "accent_preserving" in candidates["E4"].channels


def test_rrf_orders_semantic_only_bm25_only_and_shared_candidates():
    fused = fuse_channels(
        {
            "accent_preserving": [("bm25-only", 0.1), ("shared", 0.2)],
            "accent_folded": [("shared", 0.1), ("folded-only", 0.2)],
            "semantic": [("semantic-only", 0.01), ("shared", 0.02)],
        },
        rrf_constant=60,
        output_k=10,
    )

    assert [item.entity_id for item in fused] == [
        "shared",
        "bm25-only",
        "semantic-only",
        "folded-only",
    ]
    assert set(fused[0].channels) == {"accent_preserving", "accent_folded", "semantic"}
    assert set(fused[1].channels) == {"accent_preserving"}
    assert set(fused[2].channels) == {"semantic"}


def test_semantic_oversampling_filters_self_and_same_company(fabricated, tmp_path):
    snapshot, model = fabricated
    index = tmp_path / "hybrid-index"
    build_hybrid_index(snapshot, model, index, index_config(), encoder_factory=FakeEncoder)

    class FakeSemanticIndex:
        def __init__(self):
            self.counts = []

        def __len__(self):
            return 6

        def search(self, _vector, *, count, threads):
            assert threads == 1
            self.counts.append(count)
            keys = np.asarray([1, 3, 2, 4, 5, 6][:count], dtype=np.uint64)
            distances = np.arange(len(keys), dtype=np.float32) / 10
            return SimpleNamespace(keys=keys, distances=distances)

    semantic = FakeSemanticIndex()
    settings = run_config().model_copy(update={"semantic_initial_hits": 3, "semantic_max_hits": 6})
    with HybridRetriever(
        index,
        snapshot / "catalog.sqlite3",
        index_config(),
        settings,
        encoder_factory=FakeEncoder,
        semantic_index=semantic,
    ) as retriever:
        hits = retriever._semantic_hits(1, "A", "fabricated query")

    assert semantic.counts == [3, 6]
    assert [entity_id for entity_id, _distance in hits] == ["E2", "E4", "E5"]


def test_hybrid_candidate_run_preserves_handoff_schema(fabricated, tmp_path):
    snapshot, model = fabricated
    index = tmp_path / "hybrid-index"
    build_hybrid_index(snapshot, model, index, index_config(), encoder_factory=FakeEncoder)

    def retriever_factory(index_dir, catalog_path, index_settings, run_settings):
        return HybridRetriever(
            index_dir,
            catalog_path,
            index_settings,
            run_settings,
            encoder_factory=FakeEncoder,
        )

    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=False,
    )
    paused = build_hybrid_candidates(
        snapshot,
        index,
        tmp_path / "experiments",
        "fabricated-100k-shape",
        run_config(),
        policy,
        stop_after_queries=1,
        retriever_factory=retriever_factory,
    )
    assert paused["status"] == "paused"
    assert paused["completed_queries"] == 1
    report = build_hybrid_candidates(
        snapshot,
        index,
        tmp_path / "experiments",
        "fabricated-100k-shape",
        run_config(),
        policy,
        resume=True,
        retriever_factory=retriever_factory,
    )
    assert report["status"] == "complete"
    assert report["unique_pairs"] >= 4
    run = tmp_path / "experiments" / "catalog_hybrid_semantic_v1" / "fabricated-100k-shape"
    handoff = inspect_handoff(snapshot, run)
    assert handoff["unique_pairs"] == report["unique_pairs"]
    with (run / "candidate_pairs.jsonl").open("rb") as stream:
        rows = [json.loads(line) for line in stream]
    assert all(row["schema_version"] == "candidate_pair.v1" for row in rows)
    assert all(row["label"] is None and row["label_status"] == "unlabeled" for row in rows)
    assert {item["method"] for row in rows for item in row["retrieval"]} == {
        "bm25_dual_channel_semantic_rrf"
    }

    fresh_report = build_hybrid_candidates(
        snapshot,
        index,
        tmp_path / "experiments",
        "fabricated-fresh",
        run_config(),
        policy,
        retriever_factory=retriever_factory,
    )
    assert fresh_report["unique_pairs"] == report["unique_pairs"]
    fresh_run = tmp_path / "experiments" / "catalog_hybrid_semantic_v1" / "fabricated-fresh"

    def pair_evidence(directory):
        with (directory / "candidate_pairs.jsonl").open("rb") as stream:
            return {
                (
                    row["left_entity_id"],
                    row["right_entity_id"],
                    json.dumps(row["retrieval"], sort_keys=True),
                )
                for row in map(json.loads, stream)
            }

    assert pair_evidence(run) == pair_evidence(fresh_run)


def test_candidate_run_rejects_snapshot_mismatch_before_retrieval(fabricated, tmp_path):
    snapshot, model = fabricated
    index = tmp_path / "hybrid-index"
    build_hybrid_index(snapshot, model, index, index_config(), encoder_factory=FakeEncoder)
    other_snapshot = tmp_path / "other-snapshot"
    write_snapshot(other_snapshot)
    with sqlite3.connect(other_snapshot / "catalog.sqlite3") as catalog:
        catalog.execute("UPDATE records SET semantic_text='changed' WHERE entity_id='E1'")
    manifest_path = other_snapshot / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["artifacts"]["catalog.sqlite3"] = digest_file(other_snapshot / "catalog.sqlite3")
    manifest_path.write_bytes(encoded(manifest) + b"\n")

    def forbidden_retriever(*_args, **_kwargs):
        raise AssertionError("retrieval must not start for a mismatched snapshot")

    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=False,
    )
    with pytest.raises(HybridRunError, match="different snapshot"):
        build_hybrid_candidates(
            other_snapshot,
            index,
            tmp_path / "experiments",
            "mismatched",
            run_config(),
            policy,
            retriever_factory=forbidden_retriever,
        )


def test_candidate_run_does_not_publish_below_target(fabricated, tmp_path):
    snapshot, model = fabricated
    index = tmp_path / "hybrid-index"
    build_hybrid_index(snapshot, model, index, index_config(), encoder_factory=FakeEncoder)

    class EmptyRetriever:
        def __init__(self, *_args, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_details):
            pass

        def retrieve(self, entity_id):
            return QueryRetrieval(
                query_entity_id=entity_id,
                query_scope_id="fabricated-query-scope",
                method="bm25_dual_channel_semantic_rrf",
                k=1,
                channel_hit_counts={
                    "accent_preserving": 0,
                    "accent_folded": 0,
                    "semantic": 0,
                },
                candidates=[],
            )

    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=False,
    )
    settings = HybridCandidateConfig(
        minimum_unique_pairs=1,
        max_queries=1,
        query_batch_size=1,
        per_channel_k=1,
        semantic_initial_hits=1,
        semantic_max_hits=1,
        output_k=1,
        search_threads=1,
    )
    experiments = tmp_path / "experiments"
    with pytest.raises(HybridRunError, match="budget ended"):
        build_hybrid_candidates(
            snapshot,
            index,
            experiments,
            "below-target",
            settings,
            policy,
            retriever_factory=EmptyRetriever,
        )
    namespace = experiments / "catalog_hybrid_semantic_v1"
    assert not (namespace / "below-target").exists()
    assert (namespace / "below-target.partial" / "failure.json").is_file()


def test_progress_callbacks_report_counts_only(fabricated, tmp_path):
    snapshot, model = fabricated
    index = tmp_path / "hybrid-index"
    events: list[tuple[int, int]] = []
    lexical_events: list[tuple[int, int]] = []

    def record(completed, total, session_seconds):
        assert session_seconds >= 0.0
        events.append((completed, total))

    paused = build_hybrid_index(
        snapshot,
        model,
        index,
        index_config(),
        stop_after_records=2,
        encoder_factory=FakeEncoder,
        lexical_progress_callback=lambda completed, total, _seconds: lexical_events.append(
            (completed, total)
        ),
        progress_callback=record,
    )
    assert paused["status"] == "paused"
    assert lexical_events == [(0, 6), (6, 6)]
    assert events == [(0, 6), (2, 6)]
    events.clear()
    completed = build_hybrid_index(
        snapshot,
        model,
        index,
        index_config(),
        resume=True,
        encoder_factory=FakeEncoder,
        progress_callback=record,
    )
    assert completed["status"] == "complete"
    assert events[0] == (2, 6)
    assert events[-1] == (6, 6)
    assert [item[0] for item in events] == sorted({item[0] for item in events})

    def retriever_factory(index_dir, catalog_path, index_settings, run_settings):
        return HybridRetriever(
            index_dir,
            catalog_path,
            index_settings,
            run_settings,
            encoder_factory=FakeEncoder,
        )

    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=False,
    )
    events.clear()
    report = build_hybrid_candidates(
        snapshot,
        index,
        tmp_path / "experiments",
        "fabricated-progress",
        run_config(),
        policy,
        retriever_factory=retriever_factory,
        progress_callback=record,
    )
    assert report["status"] == "complete"
    assert events[0] == (0, 4)
    assert all(total == 4 for _completed, total in events)
    counts = [item[0] for item in events]
    assert counts == sorted(counts)
    assert counts[-1] >= 1
