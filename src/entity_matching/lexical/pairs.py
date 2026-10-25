from typing import Literal

from pydantic import Field, model_validator

from entity_matching.lexical.contracts import LexicalContract
from entity_matching.lexical.evaluation import RankedCandidate, RankedQuery, RankingSet
from entity_matching.lexical.retrieval import ChannelEvidence, QueryRetrieval
from entity_matching.schemas import Nonblank


class DirectedProvenance(LexicalContract):
    query_entity_id: Nonblank
    target_entity_id: Nonblank
    rank: int = Field(ge=1)
    score: float
    score_direction: Literal["lower_is_better"] = "lower_is_better"
    method: Nonblank
    k: int = Field(ge=1)
    channels: dict[str, ChannelEvidence] = Field(min_length=1)


class DedupedPair(LexicalContract):
    left_entity_id: Nonblank
    right_entity_id: Nonblank
    left_scope_id: Nonblank
    right_scope_id: Nonblank
    label: None = None
    label_status: Literal["unlabeled"] = "unlabeled"
    directions: list[DirectedProvenance] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def check_pair(self) -> "DedupedPair":
        if self.left_entity_id >= self.right_entity_id:
            raise ValueError("Pair entity identifiers must be ordered and distinct")
        if self.left_scope_id == self.right_scope_id:
            raise ValueError("Same-company pairs are forbidden")
        allowed = {
            (self.left_entity_id, self.right_entity_id),
            (self.right_entity_id, self.left_entity_id),
        }
        seen = [(item.query_entity_id, item.target_entity_id) for item in self.directions]
        if len(set(seen)) != len(seen) or not set(seen) <= allowed:
            raise ValueError("Pair directions must be distinct and belong to the pair")
        return self


def dedupe_pairs(retrievals: list[QueryRetrieval]) -> list[DedupedPair]:
    scopes: dict[str, str] = {}
    grouped: dict[tuple[str, str], list[DirectedProvenance]] = {}
    seen_queries: set[str] = set()
    for retrieval in retrievals:
        if retrieval.query_entity_id in seen_queries:
            raise ValueError("Duplicate query retrievals are forbidden")
        seen_queries.add(retrieval.query_entity_id)
        records = [(retrieval.query_entity_id, retrieval.query_scope_id)]
        records += [(item.entity_id, item.scope_id) for item in retrieval.candidates]
        for entity_id, scope_id in records:
            if scopes.setdefault(entity_id, scope_id) != scope_id:
                raise ValueError("Record scope is inconsistent across retrievals")
        for candidate in retrieval.candidates:
            key = tuple(sorted((retrieval.query_entity_id, candidate.entity_id)))
            grouped.setdefault(key, []).append(
                DirectedProvenance(
                    query_entity_id=retrieval.query_entity_id,
                    target_entity_id=candidate.entity_id,
                    rank=candidate.rank,
                    score=candidate.score,
                    method=retrieval.method,
                    k=retrieval.k,
                    channels=candidate.channels,
                )
            )
    return [
        DedupedPair(
            left_entity_id=left,
            right_entity_id=right,
            left_scope_id=scopes[left],
            right_scope_id=scopes[right],
            directions=sorted(grouped[(left, right)], key=lambda item: item.query_entity_id),
        )
        for left, right in sorted(grouped)
    ]


def to_ranking_set(retrievals: list[QueryRetrieval]) -> RankingSet:
    methods = {retrieval.method for retrieval in retrievals}
    if len(methods) != 1:
        raise ValueError("Rankings must come from exactly one method")
    return RankingSet(
        method=methods.pop(),
        queries=[
            RankedQuery(
                entity_id=retrieval.query_entity_id,
                scope_id=retrieval.query_scope_id,
                candidates=[
                    RankedCandidate(entity_id=item.entity_id, scope_id=item.scope_id)
                    for item in retrieval.candidates
                ],
            )
            for retrieval in retrievals
        ],
    )
