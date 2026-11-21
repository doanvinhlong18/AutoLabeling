import math
import sqlite3
from bisect import insort
from fractions import Fraction
from pathlib import Path
from typing import Literal, NamedTuple, Self

from pydantic import Field, model_validator

from entity_matching.catalog.source import read_only
from entity_matching.lexical.contracts import LexicalContract, LexicalExperimentConfig
from entity_matching.lexical.index import CHANNEL_TABLES, INDEX_NAME, verify_lexical_index
from entity_matching.lexical.views import match_expression
from entity_matching.schemas import Nonblank


class LexicalRetrievalError(Exception):
    pass


class ChannelEvidence(LexicalContract):
    rank: int = Field(ge=1)
    score: float


class RetrievedCandidate(LexicalContract):
    entity_id: Nonblank
    scope_id: Nonblank
    rank: int = Field(ge=1)
    score: float
    score_direction: Literal["lower_is_better"] = "lower_is_better"
    channels: dict[str, ChannelEvidence] = Field(min_length=1)


class QueryRetrieval(LexicalContract):
    query_entity_id: Nonblank
    query_scope_id: Nonblank
    method: Nonblank
    k: int = Field(ge=1)
    channel_hit_counts: dict[str, int]
    candidates: list[RetrievedCandidate]

    @model_validator(mode="after")
    def check_candidates(self) -> "QueryRetrieval":
        seen: set[str] = set()
        for expected_rank, candidate in enumerate(self.candidates, start=1):
            if candidate.rank != expected_rank:
                raise ValueError("Candidate ranks must be consecutive from one")
            if candidate.entity_id == self.query_entity_id:
                raise ValueError("Self candidates are forbidden")
            if candidate.scope_id == self.query_scope_id:
                raise ValueError("Same-company candidates are forbidden")
            if candidate.entity_id in seen:
                raise ValueError("Duplicate candidates are forbidden")
            seen.add(candidate.entity_id)
        if len(self.candidates) > self.k:
            raise ValueError("Candidate list exceeds the configured output size")
        return self


class FusedScore(NamedTuple):
    entity_id: str
    rrf: Fraction
    channels: dict[str, ChannelEvidence]


def channel_hits(
    index: sqlite3.Connection, channel: str, scope_id: str, view_text: str, limit: int
) -> list[tuple[str, float]]:
    expression = match_expression(view_text)
    if not expression:
        return []
    table = CHANNEL_TABLES[channel]
    cursor = index.execute(
        f"""
        SELECT r.entity_id,{table}.rank FROM {table}
        JOIN records r ON r.rowid={table}.rowid
        WHERE {table} MATCH ? AND r.scope_id<>?
        ORDER BY {table}.rank
        """,
        (expression, scope_id),
    )
    selected: list[tuple[float, str]] = []
    try:
        for entity_id, score in cursor:
            if not math.isfinite(score):
                raise LexicalRetrievalError("Channel score is not finite")
            if len(selected) == limit and score > selected[-1][0]:
                break
            insort(selected, (score, entity_id))
            if len(selected) > limit:
                selected.pop()
    finally:
        cursor.close()
    return [(entity_id, score) for score, entity_id in selected]


def adaptive_channel_hits(
    index,
    channel,
    scope_id,
    view_text,
    limit,
    *,
    initial_hits=1000,
    max_hits=16000,
    on_stats=None,
):
    """Fetch FTS rank first, join metadata late; never truncate a boundary tie."""
    if limit < 1 or initial_hits < 1 or max_hits < initial_hits:
        raise ValueError("Invalid adaptive lexical budget")
    expression = match_expression(view_text)
    if not expression:
        return []
    table = CHANNEL_TABLES[channel]
    count = min(max_hits, max(limit, initial_hits))
    rounds, fetched = 0, 0
    while True:
        hits = index.execute(
            f"SELECT rowid,rank FROM {table} WHERE {table} MATCH ? ORDER BY rank LIMIT ?",
            (expression, count),
        ).fetchall()
        rounds += 1
        fetched += len(hits)
        metadata = {}
        for offset in range(0, len(hits), 400):
            keys = [hit[0] for hit in hits[offset : offset + 400]]
            placeholders = ",".join("?" for _ in keys)
            metadata.update(
                (rowid, (entity_id, scope))
                for rowid, entity_id, scope in index.execute(
                    f"SELECT rowid,entity_id,scope_id FROM records WHERE rowid IN ({placeholders})",
                    keys,
                )
            )
        if len(metadata) != len(hits):
            raise LexicalRetrievalError("Lexical hits reference missing metadata")
        selected = []
        for rowid, score in hits:
            if not math.isfinite(score):
                raise LexicalRetrievalError("Channel score is not finite")
            entity_id, scope = metadata[rowid]
            if scope != scope_id:
                selected.append((score, entity_id))
        selected.sort()
        full = len(hits) < count
        boundary_complete = len(selected) >= limit and hits[-1][1] > selected[limit - 1][0]
        if full or boundary_complete:
            if on_stats:
                on_stats({"rounds": rounds, "fetched_rows": fetched, "fallback": False})
            return [(entity_id, score) for score, entity_id in selected[:limit]]
        if count >= max_hits:
            if on_stats:
                on_stats({"rounds": rounds, "fetched_rows": fetched, "fallback": True})
            return channel_hits(index, channel, scope_id, view_text, limit)
        count = min(max_hits, count * 4)


def fuse_channels(
    channels: dict[str, list[tuple[str, float]]], rrf_constant: int, output_k: int
) -> list[FusedScore]:
    totals: dict[str, Fraction] = {}
    evidence: dict[str, dict[str, ChannelEvidence]] = {}
    for channel, hits in channels.items():
        for rank, (entity_id, score) in enumerate(hits, start=1):
            per_candidate = evidence.setdefault(entity_id, {})
            if channel in per_candidate:
                raise LexicalRetrievalError("A channel returned the same candidate twice")
            per_candidate[channel] = ChannelEvidence(rank=rank, score=score)
            totals[entity_id] = totals.get(entity_id, Fraction(0)) + Fraction(
                1, rrf_constant + rank
            )
    ordered = sorted(totals, key=lambda entity_id: (-totals[entity_id], entity_id))
    return [
        FusedScore(entity_id, totals[entity_id], evidence[entity_id])
        for entity_id in ordered[:output_k]
    ]


class LexicalRetriever:
    def __init__(self, workspace: Path, config: LexicalExperimentConfig):
        self.config = config
        directory = Path(workspace).resolve()
        verify_lexical_index(directory, config)
        self.connection = read_only(directory / INDEX_NAME)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exception_details) -> None:
        self.close()

    def close(self) -> None:
        self.connection.close()

    def retrieve(self, query_entity_id: str) -> QueryRetrieval:
        try:
            return self.retrieve_unchecked(query_entity_id)
        except sqlite3.Error:
            raise LexicalRetrievalError("Lexical retrieval failed on the index") from None

    def retrieve_unchecked(self, query_entity_id: str) -> QueryRetrieval:
        row = self.connection.execute(
            "SELECT scope_id,preserving,folded FROM records WHERE entity_id=?",
            (query_entity_id,),
        ).fetchone()
        if row is None:
            raise LexicalRetrievalError("Query record is not in the lexical index")
        scope_id, preserving, folded = row
        views = {"accent_preserving": preserving, "accent_folded": folded}
        channels = {
            channel: channel_hits(
                self.connection, channel, scope_id, views[channel], self.config.per_channel_k
            )
            for channel in self.config.channels
        }
        fused = fuse_channels(channels, self.config.rrf_constant, self.config.output_k)
        candidates = []
        for rank, item in enumerate(fused, start=1):
            target_scope = self.connection.execute(
                "SELECT scope_id FROM records WHERE entity_id=?", (item.entity_id,)
            ).fetchone()[0]
            candidates.append(
                RetrievedCandidate(
                    entity_id=item.entity_id,
                    scope_id=target_scope,
                    rank=rank,
                    score=-float(item.rrf),
                    channels=item.channels,
                )
            )
        return QueryRetrieval(
            query_entity_id=query_entity_id,
            query_scope_id=scope_id,
            method=self.config.method,
            k=self.config.output_k,
            channel_hit_counts={channel: len(hits) for channel, hits in channels.items()},
            candidates=candidates,
        )

    def retrieve_many(self, query_entity_ids: list[str]) -> list[QueryRetrieval]:
        if len(set(query_entity_ids)) != len(query_entity_ids):
            raise LexicalRetrievalError("Duplicate query records are forbidden")
        return [self.retrieve(query_entity_id) for query_entity_id in query_entity_ids]
