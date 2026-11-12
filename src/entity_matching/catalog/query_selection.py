"""Versioned query sets selected read-only from a published catalog."""

import hashlib
import heapq
import os
import sqlite3
from collections import Counter, deque
from contextlib import closing
from itertools import zip_longest
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, model_validator

from entity_matching.catalog.contracts import FileDigest, QuerySelection
from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.contracts import LexicalContract, Sha256, SourceSnapshotLock
from entity_matching.lexical.pipeline import LexicalRunError, read_snapshot, write_json
from entity_matching.schemas import Nonblank


class QuerySetError(ValueError):
    pass


class CatalogQueryConfig(LexicalContract):
    schema_version: Literal["catalog_query_selection.v1"] = "catalog_query_selection.v1"
    query_target: int = Field(default=50_000, ge=1)
    queries_per_company: int = Field(default=20, ge=1)
    selection_seed: int = 20261111


class QueryLineage(LexicalContract):
    position: int = Field(ge=0)
    entity_id: Nonblank
    source_position: int = Field(ge=0)
    record_sha256: Sha256


class QuerySetSummary(LexicalContract):
    queries: int = Field(ge=1)
    catalog_records: int = Field(ge=1)
    catalog_companies: int = Field(ge=1)
    companies_with_queries: int = Field(ge=1)
    stratum_counts: dict[Literal["0", "1", "2", "3", "4"], Annotated[int, Field(ge=0)]]
    eligible_queries_after_company_cap: int = Field(ge=1)
    stratum_capacity: dict[Literal["0", "1", "2", "3", "4"], Annotated[int, Field(ge=0)]]

    @model_validator(mode="after")
    def reconcile(self):
        if (
            set(self.stratum_capacity) != {"0", "1", "2", "3", "4"}
            or sum(self.stratum_counts.values()) != self.queries
            or sum(self.stratum_capacity.values()) != self.eligible_queries_after_company_cap
            or self.queries > self.eligible_queries_after_company_cap
            or self.eligible_queries_after_company_cap > self.catalog_records
            or self.catalog_companies > self.catalog_records
            or self.companies_with_queries > min(self.catalog_companies, self.queries)
            or any(
                count > self.stratum_capacity[stratum]
                for stratum, count in self.stratum_counts.items()
            )
        ):
            raise ValueError("Query summary counts do not reconcile")
        return self


class QuerySetManifest(LexicalContract):
    schema_version: Literal["catalog_query_set.v1"] = "catalog_query_set.v1"
    status: Literal["complete"] = "complete"
    source_snapshot: SourceSnapshotLock
    config: CatalogQueryConfig
    config_sha256: Sha256
    code_sha256: Sha256
    artifacts: dict[str, FileDigest]
    summary: QuerySetSummary


RUN_QUERY_FILES = {
    "manifest.json": "query_set_manifest.json",
    "query_selection.jsonl": "source_query_selection.jsonl",
    "query_lineage.jsonl": "source_query_lineage.jsonl",
}


def _sha(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def _priority(seed, entity_id, record_sha256):
    return _sha(["catalog_query_selection.v1", seed, entity_id, record_sha256])


def _choose(catalog_path, config, progress_callback):
    companies = {}
    with closing(read_only(catalog_path)) as catalog:
        total = catalog.execute("SELECT count(*) FROM records").fetchone()[0]
        if progress_callback:
            progress_callback(0, total, 0.0)
        for completed, row in enumerate(
            catalog.execute(
                "SELECT r.entity_id,r.scope_id,r.record_sha256,r.source_position,s.stratum "
                "FROM records r LEFT JOIN scopes s ON s.scope_id=r.scope_id"
            ),
            1,
        ):
            entity_id, scope_id, record_sha, source_position, stratum = row
            if not scope_id or stratum not in range(5) or type(source_position) is not int:
                raise QuerySetError("Catalog query scope or source lineage is invalid")
            priority = _priority(config.selection_seed, entity_id, record_sha)
            entry = (-int(priority, 16), -source_position, entity_id, stratum, record_sha, priority)
            heap = companies.setdefault(scope_id, [])
            if len(heap) < config.queries_per_company:
                heapq.heappush(heap, entry)
            elif entry > heap[0]:
                heapq.heapreplace(heap, entry)
            if progress_callback and (completed % 10_000 == 0 or completed == total):
                progress_callback(completed, total, 0.0)
    strata = [[] for _ in range(5)]
    for scope_id, heap in companies.items():
        for company_rank, entry in enumerate(sorted(heap, key=lambda item: (-item[0], -item[1]))):
            _inverse, negative_position, entity_id, stratum, record_sha, priority = entry
            strata[stratum].append(
                (company_rank, priority, -negative_position, entity_id, record_sha, scope_id)
            )
    capacity = {stratum: len(group) for stratum, group in enumerate(strata)}
    if sum(capacity.values()) < config.query_target:
        raise QuerySetError(
            f"Catalog query capacity is below target: eligible={sum(capacity.values())}, "
            f"requested={config.query_target}"
        )
    queues = [deque(sorted(group)) for group in strata]
    selected = []
    while len(selected) < config.query_target:
        for stratum, queue in enumerate(queues):
            if queue and len(selected) < config.query_target:
                _rank, priority, source_position, entity_id, record_sha, scope_id = queue.popleft()
                selected.append(
                    (entity_id, stratum, priority, source_position, record_sha, scope_id)
                )
    return selected, total, capacity, len(companies)


def build_catalog_queries(snapshot_dir, output, config, *, progress_callback=None):
    snapshot, final = Path(snapshot_dir).resolve(), Path(output).resolve()
    partial = final.with_name(final.name + ".partial")
    if final.name.endswith(".partial"):
        raise QuerySetError("Query output must have a complete directory name")
    if snapshot == final or snapshot in final.parents or final in snapshot.parents:
        raise QuerySetError("Query output must be separate from the immutable snapshot")
    if final.exists() or partial.exists():
        raise QuerySetError("Query output must be fresh; choose a new output directory")
    try:
        source = read_snapshot(snapshot)
        partial.mkdir(parents=True)
        selected, records, capacity, company_count = _choose(
            snapshot / "catalog.sqlite3", config, progress_callback
        )
        with (
            (partial / "query_selection.jsonl").open("wb") as queries,
            (partial / "query_lineage.jsonl").open("wb") as lineage,
        ):
            for position, (
                entity_id,
                stratum,
                priority,
                source_position,
                record_sha,
                _scope,
            ) in enumerate(selected):
                query = QuerySelection(
                    position=position,
                    entity_id=entity_id,
                    stratum=stratum,
                    selection_sha256=priority,
                )
                origin = QueryLineage(
                    position=position,
                    entity_id=entity_id,
                    source_position=source_position,
                    record_sha256=record_sha,
                )
                queries.write(encoded(query.model_dump()) + b"\n")
                lineage.write(encoded(origin.model_dump()) + b"\n")
        if read_snapshot(snapshot) != source:
            raise QuerySetError("Source snapshot changed during query selection")
        counts = Counter(str(row[1]) for row in selected)
        summary = {
            "queries": len(selected),
            "catalog_records": records,
            "catalog_companies": company_count,
            "companies_with_queries": len({row[5] for row in selected}),
            "stratum_counts": dict(counts),
            "eligible_queries_after_company_cap": sum(capacity.values()),
            "stratum_capacity": {str(key): value for key, value in capacity.items()},
        }
        manifest = QuerySetManifest(
            source_snapshot=source,
            config=config,
            config_sha256=_sha(config.model_dump(mode="json")),
            code_sha256=digest_file(Path(__file__))["sha256"],
            summary=summary,
            artifacts={
                name: digest_file(partial / name)
                for name in ("query_selection.jsonl", "query_lineage.jsonl")
            },
        )
        write_json(partial / "manifest.json", manifest.model_dump(mode="json"))
        os.rename(partial, final)
        return {"status": "complete"} | summary
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, LexicalRunError) as error:
        if partial.is_dir():
            write_json(
                partial / "failure.json",
                {
                    "status": "failed_attempt",
                    "message": "Query selection failed; no complete query set published",
                },
            )
        if isinstance(error, QuerySetError):
            raise
        raise QuerySetError("Query selection failed; no complete query set published") from None


def _load(directory, source, *, filenames, expected_manifest_sha=None, catalog_path=None):
    root = Path(directory).resolve()
    paths = {name: (root / mapped).resolve() for name, mapped in filenames.items()}
    if any(path.parent != root or not path.is_file() for path in paths.values()):
        raise QuerySetError("Query set artifact is missing or escapes its directory")
    if (
        expected_manifest_sha
        and digest_file(paths["manifest.json"])["sha256"] != expected_manifest_sha
    ):
        raise QuerySetError("Query set manifest differs from its run lock")
    manifest = QuerySetManifest.model_validate_json(paths["manifest.json"].read_bytes())
    if (
        manifest.source_snapshot != source
        or manifest.config_sha256 != _sha(manifest.config.model_dump(mode="json"))
        or set(manifest.artifacts) != {"query_selection.jsonl", "query_lineage.jsonl"}
    ):
        raise QuerySetError("Query set source or configuration binding is invalid")
    for name, expected in manifest.artifacts.items():
        if digest_file(paths[name]) != expected.model_dump():
            raise QuerySetError("Query set artifact integrity mismatch")
    result, entities, source_positions = [], set(), set()
    with (
        paths["query_selection.jsonl"].open("rb") as queries,
        paths["query_lineage.jsonl"].open("rb") as lineage,
    ):
        for position, (query_bytes, lineage_bytes) in enumerate(zip_longest(queries, lineage)):
            if query_bytes is None or lineage_bytes is None:
                raise QuerySetError("Query set lineage counts differ")
            query = QuerySelection.model_validate_json(query_bytes)
            origin = QueryLineage.model_validate_json(lineage_bytes)
            if (
                query.position != position
                or origin.position != position
                or query.entity_id != origin.entity_id
                or query.entity_id in entities
                or origin.source_position in source_positions
                or query.selection_sha256
                != _priority(manifest.config.selection_seed, query.entity_id, origin.record_sha256)
            ):
                raise QuerySetError("Query set identity, order or lineage is invalid")
            entities.add(query.entity_id)
            source_positions.add(origin.source_position)
            result.append(
                query.model_dump()
                | {"source_position": origin.source_position, "record_sha256": origin.record_sha256}
            )
    if (
        len(result) != manifest.config.query_target
        or len(result) != manifest.summary.queries
        or dict(Counter(str(item["stratum"]) for item in result)) != manifest.summary.stratum_counts
    ):
        raise QuerySetError("Query set counts do not reconcile")
    if catalog_path is not None:
        companies = Counter()
        with closing(read_only(catalog_path)) as catalog:
            if (
                catalog.execute("SELECT count(*) FROM records").fetchone()[0]
                != manifest.summary.catalog_records
            ):
                raise QuerySetError("Query set catalog count differs from its source")
            for item in result:
                row = catalog.execute(
                    "SELECT r.scope_id,r.source_position,r.record_sha256,s.stratum "
                    "FROM records r JOIN scopes s ON s.scope_id=r.scope_id WHERE r.entity_id=?",
                    (item["entity_id"],),
                ).fetchone()
                if row is None or row[1:] != (
                    item["source_position"],
                    item["record_sha256"],
                    item["stratum"],
                ):
                    raise QuerySetError("Query lineage differs from the locked catalog")
                companies[row[0]] += 1
                if companies[row[0]] > manifest.config.queries_per_company:
                    raise QuerySetError("Query set exceeds its company cap")
        if len(companies) != manifest.summary.companies_with_queries:
            raise QuerySetError("Query company coverage does not reconcile")
    return manifest, result


def verify_catalog_queries(query_set_dir, source, *, catalog_path=None):
    root = Path(query_set_dir).resolve()
    if root.name.endswith(".partial"):
        raise QuerySetError("A complete query set is required")
    try:
        return _load(
            root,
            source,
            filenames={name: name for name in RUN_QUERY_FILES},
            catalog_path=catalog_path,
        )
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise QuerySetError("Query set verification failed") from None


def verify_run_queries(run_dir, lock):
    try:
        return _load(
            run_dir,
            lock.source_snapshot,
            filenames=RUN_QUERY_FILES,
            expected_manifest_sha=lock.query_set_manifest_sha256,
        )
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise QuerySetError("Run query set verification failed") from None


def inspect_catalog_queries(snapshot_dir, query_set_dir):
    try:
        snapshot = Path(snapshot_dir).resolve()
        source = read_snapshot(snapshot)
        manifest, _selection = verify_catalog_queries(
            query_set_dir, source, catalog_path=snapshot / "catalog.sqlite3"
        )
        return {"status": "PASS"} | manifest.summary.model_dump()
    except (OSError, ValueError, LexicalRunError):
        raise QuerySetError("Query set verification failed") from None
