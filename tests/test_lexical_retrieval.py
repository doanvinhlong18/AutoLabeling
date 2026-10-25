import sqlite3
from contextlib import closing
from fractions import Fraction

import pytest
from pydantic import ValidationError

from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.index import (
    INDEX_NAME,
    LexicalIndexError,
    build_lexical_index,
    file_sha256,
)
from entity_matching.lexical.retrieval import (
    ChannelEvidence,
    LexicalRetrievalError,
    LexicalRetriever,
    QueryRetrieval,
    RetrievedCandidate,
    fuse_channels,
)

QUERY_SCOPE = "scope-query"
OTHER_SCOPE = "scope-other"


@pytest.fixture
def config(repository_root):
    path = repository_root / "configs/experiments/catalog_lexical_v2.json"
    return LexicalExperimentConfig.model_validate_json(path.read_bytes())


def make_workspace(tmp_path, config, rows):
    catalog = tmp_path / "snapshot" / "catalog.sqlite3"
    catalog.parent.mkdir(parents=True)
    with closing(sqlite3.connect(catalog)) as connection:
        connection.execute(
            "CREATE TABLE records (entity_id TEXT, scope_id TEXT, record_sha256 TEXT, lexical TEXT)"
        )
        connection.executemany(
            "INSERT INTO records VALUES (?,?,?,?)",
            [(entity_id, scope, "a" * 64, text) for entity_id, scope, text in rows],
        )
        connection.commit()
    workspace = tmp_path / "experiments" / "catalog_lexical_v2" / "run-one.partial"
    build_lexical_index(
        catalog, workspace, config, expected_catalog_sha256=file_sha256(catalog)
    )
    return workspace


def evidence(rank, score=-1.0):
    return ChannelEvidence(rank=rank, score=score)


def test_fusion_sums_reciprocal_ranks_with_exact_fractions():
    channels = {
        "first": [("x", -3.0), ("y", -2.0)],
        "second": [("y", -5.0), ("z", -4.0)],
    }

    fused = fuse_channels(channels, rrf_constant=60, output_k=50)

    assert [item.entity_id for item in fused] == ["y", "x", "z"]
    assert fused[0].rrf == Fraction(1, 62) + Fraction(1, 61)
    assert fused[1].rrf == Fraction(1, 61)
    assert fused[2].rrf == Fraction(1, 62)
    assert set(fused[0].channels) == {"first", "second"}
    assert fused[0].channels["first"].rank == 2
    assert fused[0].channels["second"].rank == 1
    assert set(fused[1].channels) == {"first"}


def test_fusion_ignores_channel_scores_and_breaks_ties_by_entity_id():
    channels = {"first": [("m", -100.0)], "second": [("k", -0.001)]}

    fused = fuse_channels(channels, rrf_constant=60, output_k=50)

    assert [item.entity_id for item in fused] == ["k", "m"]
    assert fused[0].rrf == fused[1].rrf == Fraction(1, 61)


def test_fusion_truncates_to_output_k_after_ordering():
    hits = [(f"id-{index:02d}", -1.0) for index in range(10)]

    fused = fuse_channels({"only": hits}, rrf_constant=60, output_k=3)

    assert [item.entity_id for item in fused] == ["id-00", "id-01", "id-02"]


def test_fusion_handles_empty_channels():
    assert fuse_channels({"first": [], "second": []}, rrf_constant=60, output_k=50) == []


def test_fusion_rejects_a_channel_that_repeats_a_candidate():
    with pytest.raises(LexicalRetrievalError):
        fuse_channels({"first": [("x", -1.0), ("x", -0.5)]}, rrf_constant=60, output_k=50)


def test_retrieval_excludes_same_company_records_before_ranking(tmp_path, config):
    rows = [
        ("query", QUERY_SCOPE, "ong nhua pvc"),
        ("same-company", QUERY_SCOPE, "ong nhua pvc"),
        ("other", OTHER_SCOPE, "ong nhua pvc"),
    ]
    workspace = make_workspace(tmp_path, config, rows)

    with LexicalRetriever(workspace, config) as retriever:
        result = retriever.retrieve("query")

    assert [item.entity_id for item in result.candidates] == ["other"]
    assert result.query_scope_id == QUERY_SCOPE
    assert result.candidates[0].scope_id == OTHER_SCOPE
    assert result.method == "bm25_dual_channel_rrf"
    assert result.k == 50


def test_accent_folded_channel_recovers_candidates_the_preserving_channel_misses(
    tmp_path, config
):
    rows = [
        ("query", QUERY_SCOPE, "ống nhựa"),
        ("a-folded-only", OTHER_SCOPE, "ong nhua"),
        ("e-exact", OTHER_SCOPE, "ống nhựa"),
    ]
    workspace = make_workspace(tmp_path, config, rows)

    with LexicalRetriever(workspace, config) as retriever:
        result = retriever.retrieve("query")

    assert [item.entity_id for item in result.candidates] == ["e-exact", "a-folded-only"]
    by_id = {item.entity_id: item for item in result.candidates}
    assert set(by_id["e-exact"].channels) == {"accent_preserving", "accent_folded"}
    assert set(by_id["a-folded-only"].channels) == {"accent_folded"}
    assert result.channel_hit_counts == {"accent_preserving": 1, "accent_folded": 2}


def test_scores_are_negative_fused_rrf_and_lower_is_better(tmp_path, config):
    rows = [("query", QUERY_SCOPE, "ong nhua pvc")] + [
        (f"target-{index:02d}", OTHER_SCOPE, f"ong nhua pvc {index}") for index in range(5)
    ]
    workspace = make_workspace(tmp_path, config, rows)

    with LexicalRetriever(workspace, config) as retriever:
        result = retriever.retrieve("query")

    scores = [item.score for item in result.candidates]
    assert all(score < 0 for score in scores)
    assert scores == sorted(scores)
    assert {item.score_direction for item in result.candidates} == {"lower_is_better"}
    assert [item.rank for item in result.candidates] == list(range(1, len(scores) + 1))


def test_output_is_capped_at_output_k_with_deterministic_tie_break(tmp_path, config):
    rows = [("query", QUERY_SCOPE, "ong nhua pvc")] + [
        (f"target-{index:02d}", OTHER_SCOPE, "ong nhua pvc") for index in range(60)
    ]
    workspace = make_workspace(tmp_path, config, rows)

    with LexicalRetriever(workspace, config) as retriever:
        result = retriever.retrieve("query")

    assert len(result.candidates) == 50
    assert [item.entity_id for item in result.candidates] == [
        f"target-{index:02d}" for index in range(50)
    ]
    assert result.channel_hit_counts == {"accent_preserving": 50, "accent_folded": 50}


def test_retrieval_is_deterministic_and_does_not_modify_the_index(tmp_path, config):
    rows = [("query", QUERY_SCOPE, "ống nhựa pvc")] + [
        (f"target-{index:02d}", OTHER_SCOPE, f"ong nhua pvc {index % 3}") for index in range(20)
    ]
    workspace = make_workspace(tmp_path, config, rows)
    before = file_sha256(workspace / INDEX_NAME)

    with LexicalRetriever(workspace, config) as retriever:
        first = retriever.retrieve("query")
        second = retriever.retrieve("query")

    assert first == second
    assert file_sha256(workspace / INDEX_NAME) == before


def test_query_without_tokens_returns_no_candidates(tmp_path, config):
    rows = [("query", QUERY_SCOPE, "-- //"), ("other", OTHER_SCOPE, "ong nhua")]
    workspace = make_workspace(tmp_path, config, rows)

    with LexicalRetriever(workspace, config) as retriever:
        result = retriever.retrieve("query")

    assert result.candidates == []
    assert result.channel_hit_counts == {"accent_preserving": 0, "accent_folded": 0}


def test_unknown_query_is_refused_without_echoing_the_identifier(tmp_path, config):
    workspace = make_workspace(tmp_path, config, [("query", QUERY_SCOPE, "ong nhua")])

    with LexicalRetriever(workspace, config) as retriever:
        with pytest.raises(LexicalRetrievalError) as caught:
            retriever.retrieve("secret-query-identifier")

    assert "secret-query-identifier" not in str(caught.value)


def test_retrieve_many_preserves_order_and_rejects_duplicates(tmp_path, config):
    rows = [
        ("query-b", QUERY_SCOPE, "ong nhua"),
        ("query-a", QUERY_SCOPE, "den led"),
        ("other", OTHER_SCOPE, "ong nhua den led"),
    ]
    workspace = make_workspace(tmp_path, config, rows)

    with LexicalRetriever(workspace, config) as retriever:
        results = retriever.retrieve_many(["query-b", "query-a"])
        with pytest.raises(LexicalRetrievalError):
            retriever.retrieve_many(["query-a", "query-a"])

    assert [item.query_entity_id for item in results] == ["query-b", "query-a"]


def test_retriever_refuses_a_tampered_index(tmp_path, config):
    workspace = make_workspace(tmp_path, config, [("query", QUERY_SCOPE, "ong nhua")])
    with closing(sqlite3.connect(workspace / INDEX_NAME)) as connection:
        connection.execute("UPDATE records SET folded='x' WHERE entity_id='query'")
        connection.commit()

    with pytest.raises(LexicalIndexError):
        LexicalRetriever(workspace, config)


def candidate(entity_id, rank, scope=OTHER_SCOPE):
    return RetrievedCandidate(
        entity_id=entity_id,
        scope_id=scope,
        rank=rank,
        score=-0.5,
        channels={"accent_folded": evidence(rank)},
    )


def retrieval(candidates, k=50):
    return QueryRetrieval(
        query_entity_id="query",
        query_scope_id=QUERY_SCOPE,
        method="bm25_dual_channel_rrf",
        k=k,
        channel_hit_counts={"accent_folded": len(candidates)},
        candidates=candidates,
    )


def test_query_retrieval_accepts_a_consistent_result():
    assert len(retrieval([candidate("a", 1), candidate("b", 2)]).candidates) == 2


@pytest.mark.parametrize(
    "candidates",
    [
        [candidate("a", 2)],
        [candidate("a", 1), candidate("b", 3)],
        [candidate("query", 1)],
        [candidate("a", 1, scope=QUERY_SCOPE)],
        [candidate("a", 1), candidate("a", 2)],
    ],
)
def test_query_retrieval_rejects_invalid_candidate_lists(candidates):
    with pytest.raises(ValidationError):
        retrieval(candidates)


def test_query_retrieval_rejects_more_candidates_than_k():
    with pytest.raises(ValidationError):
        retrieval([candidate("a", 1), candidate("b", 2)], k=1)


def test_candidate_requires_channel_provenance_and_rejects_extra_fields():
    with pytest.raises(ValidationError):
        RetrievedCandidate(
            entity_id="a", scope_id=OTHER_SCOPE, rank=1, score=-0.5, channels={}
        )
    with pytest.raises(ValidationError):
        RetrievedCandidate(
            entity_id="a",
            scope_id=OTHER_SCOPE,
            rank=1,
            score=-0.5,
            channels={"accent_folded": evidence(1)},
            label="match",
        )
