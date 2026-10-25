import pytest
from pydantic import ValidationError

from entity_matching.lexical.evaluation import RankingSet
from entity_matching.lexical.pairs import DedupedPair, dedupe_pairs, to_ranking_set
from entity_matching.lexical.retrieval import (
    ChannelEvidence,
    QueryRetrieval,
    RetrievedCandidate,
)

SCOPES = {"a": "scope-one", "b": "scope-two", "c": "scope-three", "d": "scope-one"}


def make_retrieval(query_id, targets, method="bm25_dual_channel_rrf"):
    candidates = [
        RetrievedCandidate(
            entity_id=target_id,
            scope_id=SCOPES[target_id],
            rank=rank,
            score=-1 / (60 + rank),
            channels={"accent_folded": ChannelEvidence(rank=rank, score=-2.0)},
        )
        for rank, target_id in enumerate(targets, start=1)
    ]
    return QueryRetrieval(
        query_entity_id=query_id,
        query_scope_id=SCOPES[query_id],
        method=method,
        k=50,
        channel_hit_counts={"accent_folded": len(candidates)},
        candidates=candidates,
    )


def test_reverse_hits_collapse_into_one_pair_with_both_directions():
    pairs = dedupe_pairs([make_retrieval("a", ["b", "c"]), make_retrieval("b", ["a"])])

    assert [(pair.left_entity_id, pair.right_entity_id) for pair in pairs] == [
        ("a", "b"),
        ("a", "c"),
    ]
    both = pairs[0]
    assert [(item.query_entity_id, item.target_entity_id) for item in both.directions] == [
        ("a", "b"),
        ("b", "a"),
    ]
    assert len(pairs[1].directions) == 1


def test_directional_provenance_keeps_rank_score_method_k_and_channels():
    pairs = dedupe_pairs([make_retrieval("a", ["c", "b"])])

    pair = next(item for item in pairs if item.right_entity_id == "b")
    direction = pair.directions[0]
    assert direction.rank == 2
    assert direction.score == pytest.approx(-1 / 62)
    assert direction.score_direction == "lower_is_better"
    assert direction.method == "bm25_dual_channel_rrf"
    assert direction.k == 50
    assert direction.channels["accent_folded"].rank == 2


def test_pairs_are_unlabeled_and_ordered_regardless_of_input_order():
    forward = dedupe_pairs([make_retrieval("a", ["b"]), make_retrieval("c", ["a"])])
    backward = dedupe_pairs([make_retrieval("c", ["a"]), make_retrieval("a", ["b"])])

    assert forward == backward
    for pair in forward:
        assert pair.label is None
        assert pair.label_status == "unlabeled"
        assert pair.left_entity_id < pair.right_entity_id


def test_pair_scopes_follow_the_records():
    pair = dedupe_pairs([make_retrieval("b", ["a"])])[0]

    assert (pair.left_entity_id, pair.left_scope_id) == ("a", "scope-one")
    assert (pair.right_entity_id, pair.right_scope_id) == ("b", "scope-two")


def test_no_candidates_produce_no_pairs():
    assert dedupe_pairs([make_retrieval("a", [])]) == []
    assert dedupe_pairs([]) == []


def test_duplicate_query_retrievals_are_refused():
    with pytest.raises(ValueError):
        dedupe_pairs([make_retrieval("a", ["b"]), make_retrieval("a", ["c"])])


def test_scope_disagreement_between_retrievals_is_refused():
    other = make_retrieval("b", ["a"])
    bad = other.model_copy(
        update={
            "candidates": [other.candidates[0].model_copy(update={"scope_id": "scope-changed"})]
        }
    )

    with pytest.raises(ValueError):
        dedupe_pairs([make_retrieval("a", ["b"]), bad])


def test_deduped_pair_contract_rejects_invalid_pairs():
    pair = dedupe_pairs([make_retrieval("a", ["b"])])[0]
    payload = pair.model_dump()

    for change in (
        {"left_entity_id": "z"},
        {"right_scope_id": "scope-one"},
        {"label": "match"},
        {"label_status": "labeled"},
        {"directions": payload["directions"] * 2},
        {"directions": []},
    ):
        with pytest.raises(ValidationError):
            DedupedPair.model_validate({**payload, **change})

    foreign = {**payload["directions"][0], "query_entity_id": "x", "target_entity_id": "y"}
    with pytest.raises(ValidationError):
        DedupedPair.model_validate({**payload, "directions": [foreign]})


def test_ranking_set_preserves_query_order_and_candidate_order():
    rankings = to_ranking_set([make_retrieval("a", ["c", "b"]), make_retrieval("b", ["a"])])

    assert isinstance(rankings, RankingSet)
    assert rankings.method == "bm25_dual_channel_rrf"
    assert [query.entity_id for query in rankings.queries] == ["a", "b"]
    assert [item.entity_id for item in rankings.queries[0].candidates] == ["c", "b"]
    assert rankings.queries[0].candidates[0].scope_id == "scope-three"


def test_ranking_set_requires_exactly_one_method():
    mixed = [make_retrieval("a", ["b"]), make_retrieval("b", ["a"], method="other-method")]

    with pytest.raises(ValueError):
        to_ranking_set(mixed)
    with pytest.raises(ValueError):
        to_ranking_set([])
