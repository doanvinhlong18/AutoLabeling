import sqlite3
from pathlib import Path

from entity_matching.catalog.source import read_only
from entity_matching.lexical.index import INDEX_NAME
from entity_matching.lexical.retrieval import (
    QueryRetrieval,
    RetrievedCandidate,
    channel_hits,
    fuse_channels,
)
from entity_matching.semantic.contracts import HybridCandidateConfig, HybridIndexConfig
from entity_matching.semantic.index import MODEL_DIRECTORY, SEMANTIC_INDEX_NAME
from entity_matching.semantic.model import SentenceEncoder


class HybridRetrievalError(ValueError):
    pass


def _usearch_index(path: Path):
    try:
        from usearch.index import Index

        index = Index.restore(str(path), view=True)
    except (ImportError, RuntimeError, ValueError):
        raise HybridRetrievalError("Semantic index cannot be opened") from None
    if index is None:
        raise HybridRetrievalError("Semantic index cannot be opened")
    return index


def _chunks(values, size=500):
    for start in range(0, len(values), size):
        yield values[start : start + size]


class HybridRetriever:
    def __init__(
        self,
        index_directory: Path,
        catalog_path: Path,
        index_config: HybridIndexConfig,
        run_config: HybridCandidateConfig,
        *,
        encoder_factory=SentenceEncoder,
        semantic_index=None,
        channel_retriever=None,
    ):
        root = Path(index_directory).resolve()
        self.index_config = index_config
        self.run_config = run_config
        self.lexical = read_only(root / INDEX_NAME)
        self.catalog = read_only(Path(catalog_path))
        self.semantic = semantic_index or _usearch_index(root / SEMANTIC_INDEX_NAME)
        self.encoder = encoder_factory(root / MODEL_DIRECTORY, index_config.model)
        self.channel_retriever = channel_retriever

    def __enter__(self):
        return self

    def __exit__(self, *details):
        self.close()

    def close(self) -> None:
        self.lexical.close()
        self.catalog.close()

    def _catalog_rows(self, rowids: list[int]) -> dict[int, tuple[str, str]]:
        found = {}
        for chunk in _chunks(rowids):
            placeholders = ",".join("?" for _ in chunk)
            for rowid, entity_id, scope_id in self.catalog.execute(
                f"SELECT rowid,entity_id,scope_id FROM records WHERE rowid IN ({placeholders})",
                chunk,
            ):
                found[rowid] = (entity_id, scope_id)
        if len(found) != len(set(rowids)):
            raise HybridRetrievalError("Semantic index references records outside the catalog")
        return found

    def _semantic_hits(self, query_rowid: int, scope_id: str, semantic_text: str):
        vector = self.encoder.encode_queries([semantic_text])[0]
        count = min(self.run_config.semantic_initial_hits, len(self.semantic))
        selected = []
        while count:
            matches = self.semantic.search(
                vector,
                count=count,
                threads=self.run_config.search_threads,
            )
            keys = [int(value) for value in matches.keys]
            rows = self._catalog_rows(keys)
            selected = [
                (rows[key][0], float(distance))
                for key, distance in zip(keys, matches.distances, strict=True)
                if key != query_rowid and rows[key][1] != scope_id
            ]
            if len(selected) >= self.run_config.per_channel_k:
                break
            if count >= min(self.run_config.semantic_max_hits, len(self.semantic)):
                break
            count = min(count * 2, self.run_config.semantic_max_hits, len(self.semantic))
        return selected[: self.run_config.per_channel_k]

    def _target_scopes(self, entity_ids: list[str]) -> dict[str, str]:
        found = {}
        for chunk in _chunks(entity_ids):
            placeholders = ",".join("?" for _ in chunk)
            found.update(
                self.lexical.execute(
                    f"SELECT entity_id,scope_id FROM records WHERE entity_id IN ({placeholders})",
                    chunk,
                )
            )
        if len(found) != len(set(entity_ids)):
            raise HybridRetrievalError("Fused retrieval references records outside the index")
        return found

    def retrieve(self, query_entity_id: str) -> QueryRetrieval:
        try:
            lexical_row = self.lexical.execute(
                "SELECT scope_id,preserving,folded FROM records WHERE entity_id=?",
                (query_entity_id,),
            ).fetchone()
            catalog_row = self.catalog.execute(
                "SELECT rowid,scope_id,semantic_text FROM records WHERE entity_id=?",
                (query_entity_id,),
            ).fetchone()
            if lexical_row is None or catalog_row is None or lexical_row[0] != catalog_row[1]:
                raise HybridRetrievalError("Query record is not consistent across hybrid indexes")
            scope_id, preserving, folded = lexical_row
            lexical_hits = self.channel_retriever or channel_hits
            channels = {
                "accent_preserving": lexical_hits(
                    self.lexical,
                    "accent_preserving",
                    scope_id,
                    preserving,
                    self.run_config.per_channel_k,
                ),
                "accent_folded": lexical_hits(
                    self.lexical,
                    "accent_folded",
                    scope_id,
                    folded,
                    self.run_config.per_channel_k,
                ),
                "semantic": self._semantic_hits(catalog_row[0], scope_id, catalog_row[2]),
            }
            fused = fuse_channels(
                channels,
                self.run_config.rrf_constant,
                getattr(self.run_config, "output_k", None) or self.run_config.raw_output_k,
            )
            scopes = self._target_scopes([item.entity_id for item in fused])
            candidates = [
                RetrievedCandidate(
                    entity_id=item.entity_id,
                    scope_id=scopes[item.entity_id],
                    rank=rank,
                    score=-float(item.rrf),
                    channels=item.channels,
                )
                for rank, item in enumerate(fused, start=1)
            ]
            return QueryRetrieval(
                query_entity_id=query_entity_id,
                query_scope_id=scope_id,
                method=self.run_config.method,
                k=getattr(self.run_config, "output_k", None) or self.run_config.raw_output_k,
                channel_hit_counts={name: len(hits) for name, hits in channels.items()},
                candidates=candidates,
            )
        except (sqlite3.Error, KeyError, TypeError):
            raise HybridRetrievalError("Hybrid retrieval failed") from None

    def retrieve_many(self, entity_ids: list[str]) -> list[QueryRetrieval]:
        if len(entity_ids) != len(set(entity_ids)):
            raise HybridRetrievalError("Duplicate query records are forbidden")
        return [self.retrieve(entity_id) for entity_id in entity_ids]
