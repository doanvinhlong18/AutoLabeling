import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from test_semantic_hybrid import FakeEncoder, index_config, write_model, write_snapshot
from typer.testing import CliRunner

from entity_matching.annotation.attribute_tools import load_attribute_rules
from entity_matching.annotation.handoff import inspect_handoff
from entity_matching.catalog.source import digest_file
from entity_matching.cli import app
from entity_matching.lexical.pipeline import read_snapshot
from entity_matching.lexical.retrieval import QueryRetrieval, RetrievedCandidate
from entity_matching.schemas import DomainPolicy
from entity_matching.semantic import bucketed, commands
from entity_matching.semantic.contracts import HybridBucketedCandidateConfig
from entity_matching.semantic.features import pair_features, signature
from entity_matching.semantic.index import build_hybrid_index
from entity_matching.semantic.retrieval import HybridRetriever

RULES = Path("configs/annotation/attribute_rules.v1.json")


def config(**overrides):
    options = {
        "minimum_raw_unique_pairs": 2,
        "selected_pair_target": 2,
        "max_queries": 4,
        "query_batch_size": 2,
        "per_channel_k": 1,
        "raw_output_k": 3,
        "semantic_initial_hits": 1,
        "semantic_max_hits": 3,
        "bucket_targets": {
            key: (2 if key == "channel_disagreement" else 0)
            for key in HybridBucketedCandidateConfig().bucket_targets
        },
    }
    return HybridBucketedCandidateConfig(**(options | overrides))


def test_bucket_config_rejects_invalid_budgets():
    with pytest.raises(ValidationError):
        config(bucket_targets={key: 1 for key in HybridBucketedCandidateConfig().bucket_targets})
    with pytest.raises(ValidationError):
        config(minimum_raw_unique_pairs=1)
    with pytest.raises(ValidationError):
        config(semantic_initial_hits=0)


def test_features_quantity_model_pack_and_unavailable():
    rules = load_attribute_rules(RULES)
    left = signature("paint model ZX42 500 g pack 2", "cai", rules)
    right = signature("paint model ZX43 0.5 kg pack 3", "cai", rules)
    assert left["quantity"] == right["quantity"]
    assert left["model"] == "zx42" and right["model"] == "zx43"
    assert left["pack"] == 2 and right["pack"] == 3
    direction = [{"raw_rank": 4, "channels": {"accent_folded": {"rank": 4, "score": -1.0}}}]
    bucket, values, cluster = pair_features(left, right, direction)
    assert bucket == "channel_disagreement" and cluster is None
    collision = signature("paint model ZX43 500 g pack 2", "cai", rules)
    assert pair_features(left, collision, direction)[0] == "lexical_collision"
    assert values["relations"]["quantity"] == "equal"
    assert values["relations"]["model"] == values["relations"]["pack"] == "conflict"
    ambiguous = signature("paint 2 kg 3 kg model ZX42", "cai", rules)
    assert pair_features(ambiguous, right, direction)[1]["relations"]["quantity"] == "unavailable"
    same = signature("paint model ZX42 500 g pack 2", "cai", rules)
    assert pair_features(left, same, direction)[0] == "exact_signature_control"
    assert (
        pair_features(signature("paint", None, rules), signature("paint", None, rules), direction)[
            0
        ]
        != "exact_signature_control"
    )


def test_bucket_precedence_and_thresholds():
    rules = load_attribute_rules(RULES)
    left = signature("alpha beta gamma", None, rules)
    right = signature("omega delta theta", None, rules)

    def classify(channels, raw_rank=1):
        return pair_features(
            left,
            right,
            [
                {
                    "raw_rank": raw_rank,
                    "channels": {
                        name: {"rank": rank, "score": -1.0} for name, rank in channels.items()
                    },
                }
            ],
        )[0]

    assert classify({"semantic": 30}) == "semantic_bridge"
    assert classify({"semantic": 31}) == "mid_rank_boundary"
    assert classify({"semantic": 101, "accent_folded": 20}) == "channel_disagreement"
    assert classify({"semantic": 31, "accent_folded": 35}, raw_rank=30) == "mid_rank_boundary"
    assert classify({"semantic": 101, "accent_folded": 101}, raw_rank=151) == "coverage_control"


def test_selection_enforces_all_caps(tmp_path):
    with bucketed._open_pool(tmp_path / "pool.sqlite3") as db:
        for ordinal, (left, right, cluster) in enumerate(
            [("a", "b", "shared"), ("a", "c", "shared"), ("d", "b", "shared")]
        ):
            db.execute(
                "INSERT INTO pairs VALUES(?,?,?,?,?,?,?,?)",
                (left, right, "A", "B", "channel_disagreement", f"{ordinal:064x}", cluster, "{}"),
            )
            db.execute(
                "INSERT INTO directions VALUES(?,?,?,?,?,?)", (left, right, ordinal, 1, -1.0, "{}")
            )
        settings = config(
            selected_pair_target=2,
            caps={
                "max_selected_pairs_per_query": 1,
                "max_selected_pairs_per_record": 1,
                "max_pairs_per_exact_cluster": 1,
                "max_pairs_per_company_pair": 1,
            },
        )
        count, shortfall = bucketed._select(db, settings)
        assert count == 1 and shortfall == {"channel_disagreement": 1}


@pytest.mark.parametrize(
    "cap",
    (
        "max_selected_pairs_per_query",
        "max_selected_pairs_per_record",
        "max_pairs_per_exact_cluster",
        "max_pairs_per_company_pair",
    ),
)
def test_each_diversity_cap_applies(tmp_path, cap):
    with bucketed._open_pool(tmp_path / "pool.sqlite3") as db:
        pairs = [("a", "b", "A", "B"), ("c", "d", "A", "B")]
        if cap in {"max_selected_pairs_per_query", "max_selected_pairs_per_record"}:
            pairs[1] = ("a", "d", "A", "B")
        for ordinal, (left, right, left_scope, right_scope) in enumerate(pairs):
            db.execute(
                "INSERT INTO pairs VALUES(?,?,?,?,?,?,?,?)",
                (
                    left,
                    right,
                    left_scope,
                    right_scope,
                    "channel_disagreement",
                    f"{ordinal:064x}",
                    "shared",
                    "{}",
                ),
            )
            db.execute(
                "INSERT INTO directions VALUES(?,?,?,?,?,?)", (left, right, ordinal, 1, -0.01, "{}")
            )
        caps = {key: (1 if key == cap else 10) for key in type(config().caps).model_fields}
        selected, missing = bucketed._select(db, config(caps=caps))
        assert selected == 1 and missing == {"channel_disagreement": 1}


def test_bucketed_fresh_resume_and_handoff(monkeypatch, tmp_path):
    snapshot = tmp_path / "snapshot"
    write_snapshot(snapshot)
    index = tmp_path / "index"
    index.mkdir()
    (index / "manifest.json").write_text("{}")
    source = read_snapshot(snapshot)
    monkeypatch.setattr(
        bucketed,
        "verify_hybrid_index",
        lambda _index: ({}, SimpleNamespace(source_snapshot=source), None),
    )

    class FakeRetriever:
        def __init__(self, *args):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def retrieve(self, entity_id):
            scopes = {"E1": "A", "E2": "B", "E3": "A", "E4": "C", "E5": "D", "E6": "E"}
            targets = {"E1": "E2", "E2": "E1", "E3": "E5", "E4": "E6"}
            return QueryRetrieval(
                query_entity_id=entity_id,
                query_scope_id=scopes[entity_id],
                method="bm25_dual_channel_semantic_rrf",
                k=3,
                channel_hit_counts={"accent_folded": 1},
                candidates=[
                    RetrievedCandidate(
                        entity_id=targets[entity_id],
                        scope_id=scopes[targets[entity_id]],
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
    runs = tmp_path / "runs"
    events = []
    params = {
        "attribute_rules_path": RULES,
        "retriever_factory": FakeRetriever,
        "progress_callback": lambda *args: events.append(args),
    }
    impossible = config(
        minimum_raw_unique_pairs=41,
        selected_pair_target=41,
        per_channel_k=4,
        raw_output_k=12,
        semantic_initial_hits=4,
        semantic_max_hits=4,
        bucket_targets={
            key: (41 if key == "channel_disagreement" else 0)
            for key in HybridBucketedCandidateConfig().bucket_targets
        },
        caps={"max_selected_pairs_per_record": 10},
    )
    with pytest.raises(bucketed.HybridRunError, match="diversity caps"):
        bucketed.build_bucketed_candidates(
            snapshot, index, runs, "impossible", impossible, policy, **params
        )
    paused = bucketed.build_bucketed_candidates(
        snapshot, index, runs, "resumed", config(), policy, stop_after_queries=1, **params
    )
    assert paused["status"] == "paused"
    changed_rules = tmp_path / "rules.json"
    changed = json.loads(RULES.read_bytes())
    changed["notes"] = "fabricated modified notes"
    changed_rules.write_text(json.dumps(changed))
    with pytest.raises(bucketed.HybridRunError, match="resume refused"):
        bucketed.build_bucketed_candidates(
            snapshot,
            index,
            runs,
            "resumed",
            config(),
            policy,
            resume=True,
            **(params | {"attribute_rules_path": changed_rules}),
        )
    with pytest.raises(bucketed.HybridRunError, match="resume refused"):
        bucketed.build_bucketed_candidates(
            snapshot,
            index,
            runs,
            "resumed",
            config(selection_seed=3),
            policy,
            resume=True,
            **params,
        )
    (index / "manifest.json").write_text('{"fabricated": true}')
    with pytest.raises(bucketed.HybridRunError, match="resume refused"):
        bucketed.build_bucketed_candidates(
            snapshot, index, runs, "resumed", config(), policy, resume=True, **params
        )
    (index / "manifest.json").write_text("{}")
    monkeypatch.setattr(
        bucketed,
        "verify_hybrid_index",
        lambda _index: ({}, SimpleNamespace(source_snapshot=object()), None),
    )
    with pytest.raises(bucketed.HybridRunError, match="different snapshot"):
        bucketed.build_bucketed_candidates(
            snapshot, index, runs, "resumed", config(), policy, resume=True, **params
        )
    monkeypatch.setattr(
        bucketed,
        "verify_hybrid_index",
        lambda _index: ({}, SimpleNamespace(source_snapshot=source), None),
    )
    completed = bucketed.build_bucketed_candidates(
        snapshot, index, runs, "resumed", config(), policy, resume=True, **params
    )
    fresh_root = tmp_path / "fresh-runs"
    fresh = bucketed.build_bucketed_candidates(
        snapshot, index, fresh_root, "resumed", config(), policy, **params
    )
    assert completed["unique_pairs"] == fresh["unique_pairs"] == 2
    assert {event[0] for event in events} == {"Retrieval", "Selection"}
    namespace = runs / bucketed.RETRIEVAL_VERSION
    fresh_namespace = fresh_root / bucketed.RETRIEVAL_VERSION
    assert inspect_handoff(snapshot, namespace / "resumed")["status"] == "PASS"
    for filename in (
        "candidate_pairs.jsonl",
        "pair_bundles.jsonl",
        "retrieval_hits.jsonl",
        "pair_selection.jsonl",
        "candidate_pool.sqlite3",
    ):
        if filename == "candidate_pool.sqlite3":
            with sqlite3.connect(namespace / "resumed" / filename) as db:
                rows = db.execute(
                    "SELECT left_id,right_id,bucket FROM pairs ORDER BY left_id,right_id"
                ).fetchall()
            with sqlite3.connect(fresh_namespace / "resumed" / filename) as db:
                assert (
                    rows
                    == db.execute(
                        "SELECT left_id,right_id,bucket FROM pairs ORDER BY left_id,right_id"
                    ).fetchall()
                )
            assert digest_file(namespace / "resumed" / filename) == digest_file(
                fresh_namespace / "resumed" / filename
            )
        else:
            assert digest_file(namespace / "resumed" / filename) == digest_file(
                fresh_namespace / "resumed" / filename
            )
    text = (namespace / "resumed" / "pair_selection.jsonl").read_text()
    assert "Toilet cleaner" not in text and '"scope_id"' not in text
    assert b"Toilet cleaner" not in (namespace / "resumed" / "candidate_pool.sqlite3").read_bytes()

    shortfall_root = tmp_path / "shortfall-runs"
    settings = config(
        bucket_targets={
            key: (2 if key == "semantic_bridge" else 0)
            for key in HybridBucketedCandidateConfig().bucket_targets
        }
    )
    with pytest.raises(bucketed.HybridRunError, match="strict bucket quotas"):
        bucketed.build_bucketed_candidates(
            snapshot, index, shortfall_root, "shortfall", settings, policy, **params
        )
    shortfall_partial = shortfall_root / bucketed.RETRIEVAL_VERSION / "shortfall.partial"
    assert not (shortfall_root / bucketed.RETRIEVAL_VERSION / "shortfall").exists()
    summary = json.loads((shortfall_partial / "bucket_summary.json").read_bytes())
    assert summary["bucket_shortfalls"] == {"semantic_bridge": 2}
    assert "Toilet cleaner" not in (shortfall_partial / "failure.json").read_text()


def test_bucketed_retriever_keeps_raw_union(tmp_path):
    snapshot = tmp_path / "snapshot"
    write_snapshot(snapshot)
    model = tmp_path / "model"
    write_model(model)
    index = tmp_path / "index"
    build_hybrid_index(snapshot, model, index, index_config(), encoder_factory=FakeEncoder)
    with HybridRetriever(
        index, snapshot / "catalog.sqlite3", index_config(), config(), encoder_factory=FakeEncoder
    ) as retriever:
        retrieved = retriever.retrieve("E1")
    assert retrieved.k == 3
    assert len(retrieved.candidates) <= 3
    assert all(item.scope_id != "A" and item.entity_id != "E1" for item in retrieved.candidates)
    assert any("semantic" in item.channels for item in retrieved.candidates)
    assert all(item.rank == position for position, item in enumerate(retrieved.candidates, 1))


def test_hybrid_consensus_and_unit_conflict():
    rules = load_attribute_rules(RULES)
    left = signature("blue paint label", "hop", rules)
    right = signature("blue paint box", "tui", rules)
    channels = [
        {
            "raw_rank": 23,
            "channels": {
                "accent_folded": {"rank": 23, "score": -1.0},
                "semantic": {"rank": 25, "score": 0.1},
            },
        }
    ]
    bucket, features, _ = pair_features(left, right, channels)
    assert bucket == "hybrid_consensus_nonexact"
    assert features["relations"]["unit"] == "conflict"


def test_cli_dispatches_explicit_v1_and_default_v2(monkeypatch):
    calls = []

    def v1(*args, **kwargs):
        calls.append(("v1", args[4].schema_version))
        return {"status": "paused"}

    def v2(*args, **kwargs):
        calls.append(("v2", args[4].schema_version, kwargs["attribute_rules_path"]))
        return {"status": "paused"}

    monkeypatch.setattr(commands, "build_hybrid_candidates", v1)
    monkeypatch.setattr(commands, "build_bucketed_candidates", v2)
    runner = CliRunner()
    base = [
        "build-hybrid-candidates",
        "--snapshot-dir",
        "fabricated-snapshot",
        "--index-dir",
        "fabricated-index",
        "--run-id",
        "fabricated-run",
    ]
    explicit = runner.invoke(
        app, base + ["--config", "configs/experiments/catalog_hybrid_candidates_100k_v1.json"]
    )
    default = runner.invoke(app, base)
    assert explicit.exit_code == default.exit_code == 2
    assert calls == [
        ("v1", "catalog_hybrid_candidates.v1"),
        ("v2", "catalog_hybrid_bucketed_candidates.v2", RULES),
    ]
