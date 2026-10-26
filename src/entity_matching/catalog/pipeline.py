import ctypes
import hashlib
import json
import math
import os
import shutil
import sqlite3
import time
from bisect import insort
from collections.abc import Callable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from entity_matching.catalog.contracts import BundleRecord, CandidatePair, PairBundle
from entity_matching.catalog.foundation import normalize_name, prepare_catalog, query_expression
from entity_matching.catalog.source import (
    CatalogError,
    digest_file,
    encoded,
    lock_source,
    read_only,
    validate_tables,
)


def write_json(path: Path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(encoded(value) + b"\n")
    os.replace(temporary, path)


def peak_memory_bytes():
    if os.name == "nt":

        class Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "peak_working",
                    "working",
                    "peak_paged",
                    "paged",
                    "peak_nonpaged",
                    "nonpaged",
                    "pagefile",
                    "peak_pagefile",
                )
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        if psapi.GetProcessMemoryInfo(
            kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            return counters.peak_working
        return None
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def code_digest() -> str:
    root = Path(__file__).resolve().parents[3]
    paths = sorted((root / "src").rglob("*.py")) + [root / "pyproject.toml", root / "uv.lock"]
    return hashlib.sha256(
        encoded([[str(path.relative_to(root)), digest_file(path)] for path in paths])
    ).hexdigest()


def artifact_digests(directory: Path, excluded=()) -> dict:
    return {
        path.name: digest_file(path)
        for path in sorted(directory.iterdir())
        if path.is_file() and path.name not in excluded and not path.name.endswith(".tmp")
    }


def verify_prepared(directory: Path, prepared: dict):
    for name, expected in prepared["artifacts"].items():
        if (directory / name).resolve().parent != directory.resolve():
            raise CatalogError("Prepared artifact path escapes the run")
        if digest_file(directory / name) != expected:
            raise CatalogError("Prepared artifact changed; resume/publication refused")


def retrieve(catalog, query_id: str, top_k: int) -> list[tuple]:
    scope, name = catalog.execute(
        "SELECT scope_id,lexical FROM records WHERE entity_id=?", (query_id,)
    ).fetchone()
    expression = query_expression(name)
    if not expression:
        return []
    cursor = catalog.execute(
        """
        SELECT r.entity_id,names.rank score FROM names
        JOIN records r ON r.rowid=names.rowid
        WHERE names MATCH ? AND r.scope_id<>?
        ORDER BY names.rank
    """,
        (expression, scope),
    )
    selected = []
    try:
        for entity_id, score in cursor:
            if len(selected) == top_k and score > selected[-1][0]:
                break
            insort(selected, (score, entity_id))
            if len(selected) > top_k:
                selected.pop()
    finally:
        cursor.close()
    return [(entity_id, score) for score, entity_id in selected]


def run_retrieval(
    directory: Path,
    config,
    stop_after_queries=None,
    progress_callback: Callable[[int, int, float], None] | None = None,
) -> dict:
    catalog = read_only(directory / "catalog.sqlite3")
    results = sqlite3.connect(directory / "retrieval.sqlite3")
    results.execute("PRAGMA journal_mode=DELETE")
    results.executescript("""
        CREATE TABLE IF NOT EXISTS query_results (
            position INTEGER PRIMARY KEY,entity_id TEXT UNIQUE,status TEXT,hit_count INTEGER);
        CREATE TABLE IF NOT EXISTS hits (
            position INTEGER,query_id TEXT,target_id TEXT,rank INTEGER,score REAL,
            PRIMARY KEY(position,rank),UNIQUE(query_id,target_id));
    """)
    completed = results.execute("SELECT COUNT(*) FROM query_results").fetchone()[0]
    last = results.execute("SELECT MAX(position) FROM query_results").fetchone()[0]
    if last is not None and last != completed - 1:
        raise CatalogError("Retrieval checkpoint sequence is invalid")
    total = catalog.execute("SELECT COUNT(*) FROM queries").fetchone()[0]
    started = time.monotonic()
    start_completed = completed
    try:
        if progress_callback is not None:
            progress_callback(completed, total, 0.0)
        for position, entity_id in catalog.execute(
            "SELECT position,entity_id FROM queries WHERE position>=? ORDER BY position",
            (completed,),
        ):
            if stop_after_queries is not None and completed >= stop_after_queries:
                break
            hits = retrieve(catalog, entity_id, config.top_k)
            results.executemany(
                "INSERT INTO hits VALUES (?,?,?,?,?)",
                [
                    (position, entity_id, target, rank, score)
                    for rank, (target, score) in enumerate(hits, start=1)
                ],
            )
            results.execute(
                "INSERT INTO query_results VALUES (?,?,?,?)",
                (position, entity_id, "hits" if hits else "abstain", len(hits)),
            )
            completed += 1
            if progress_callback is not None:
                progress_callback(completed, total, time.monotonic() - started)
            if completed % config.checkpoint_queries == 0:
                results.commit()
                write_json(
                    directory / "progress.json",
                    {
                        "stage": "retrieval",
                        "completed_queries": completed,
                        "total_queries": total,
                        "session_seconds": time.monotonic() - started,
                        "peak_memory_bytes": peak_memory_bytes(),
                    },
                )
        results.commit()
        summary = {
            "status": "retrieved" if completed == total else "paused",
            "completed_queries": completed,
            "total_queries": total,
            "session_queries": completed - start_completed,
            "session_seconds": time.monotonic() - started,
            "peak_memory_bytes": peak_memory_bytes(),
        }
        write_json(directory / "progress.json", summary)
        with (directory / "benchmarks.jsonl").open("ab") as stream:
            stream.write(encoded(summary) + b"\n")
        return summary
    finally:
        results.close()
        catalog.close()


def validate_catalog(directory: Path, source_lock: dict) -> dict:
    connection = read_only(directory / "catalog.sqlite3")
    records = 0
    try:
        for row in connection.execute("""
            SELECT entity_id,source_row_id,scope_id,raw_name,raw_unit_name,trusted_unit_name,
                   semantic_text,lexical,record_sha256,source_position,flags,evidence FROM records
        """):
            (
                entity_id,
                row_id,
                scope,
                name,
                raw_unit,
                trusted,
                semantic,
                lexical,
                digest,
                position,
                flags,
                evidence,
            ) = row
            payload = {
                "schema_version": "entity.v1",
                "entity_id": entity_id,
                "source_id": source_lock["source_id"],
                "source_row_id": row_id,
                "scope_id": scope,
                "identity_id": None,
                "raw": {"name": name, "unit_name": raw_unit},
                "normalized": None,
                "attributes": {},
                "is_synthetic": False,
                "provenance": {"ingest_id": source_lock["run_id"], "source_row_position": position},
            }
            if hashlib.sha256(encoded(payload)).hexdigest() != digest:
                raise CatalogError("Staged raw record hash does not reconcile")
            if normalize_name(name) != (semantic, lexical):
                raise CatalogError("Normalized view failed replay")
            flags = json.loads(flags)
            evidence = json.loads(evidence)
            if len(evidence) != 2 or any(item["record_sha256"] != digest for item in evidence):
                raise CatalogError("Evidence record reference mismatch")
            name_proof, unit_proof = evidence
            if (
                name_proof["value"] != name
                or name_proof["start"] != 0
                or name_proof["end"] != len(name)
                or name_proof["source_row_id"] != row_id
            ):
                raise CatalogError("Name evidence does not match raw span")
            if unit_proof["value"] != trusted or (
                trusted is not None
                and (
                    trusted != raw_unit
                    or unit_proof["status"] != "observed"
                    or any(flag.startswith("UNIT_") for flag in flags)
                )
            ):
                raise CatalogError("Untrusted unit leaked into evidence")
            records += 1
        if records != source_lock["entities"]["accepted_rows"]:
            raise CatalogError("Staged corpus count mismatch")
        return {"validated_records": records, "raw_mutations": 0, "broken_evidence_references": 0}
    finally:
        connection.close()


def export_pairs(directory: Path, config, snapshot_id: str, policy) -> dict:
    catalog = read_only(directory / "catalog.sqlite3")
    results = sqlite3.connect(directory / "retrieval.sqlite3")
    records = results.execute(
        "SELECT COUNT(*),COALESCE(SUM(hit_count),0),COALESCE(SUM(hit_count=0),0) FROM query_results"
    ).fetchone()
    if records[0] != catalog.execute("SELECT COUNT(*) FROM queries").fetchone()[0]:
        raise CatalogError("Cannot publish incomplete retrieval")
    if records[1] != results.execute("SELECT COUNT(*) FROM hits").fetchone()[0]:
        raise CatalogError("Retrieval hit counts do not reconcile")
    for position, entity_id, status, declared, observed in results.execute("""
        SELECT q.position,q.entity_id,q.status,q.hit_count,COUNT(h.rank)
        FROM query_results q LEFT JOIN hits h ON h.position=q.position
        GROUP BY q.position ORDER BY q.position
    """):
        expected = catalog.execute(
            "SELECT entity_id FROM queries WHERE position=?", (position,)
        ).fetchone()
        if (
            expected is None
            or expected[0] != entity_id
            or declared != observed
            or declared < 0
            or declared > config.top_k
            or status != ("hits" if declared else "abstain")
        ):
            raise CatalogError("Per-query checkpoint reconciliation failed")

    @lru_cache(maxsize=4096)
    def bundle_record(entity_id):
        row = catalog.execute(
            """
            SELECT scope_id,record_sha256,raw_name,trusted_unit_name,flags,evidence
            FROM records WHERE entity_id=?
        """,
            (entity_id,),
        ).fetchone()
        if row is None:
            raise CatalogError("Broken candidate record reference")
        return row[0], BundleRecord(
            entity_id=entity_id,
            record_sha256=row[1],
            name=row[2],
            trusted_unit_name=row[3],
            quality_flags=json.loads(row[4]),
            evidence=json.loads(row[5]),
        )

    pair_count = 0
    try:
        with (directory / "retrieval_hits.jsonl").open("wb") as stream:
            previous = None
            previous_key = None
            expected_rank = 0
            for position, query_id, target_id, rank, score in results.execute(
                "SELECT * FROM hits ORDER BY position,rank"
            ):
                query_row = catalog.execute(
                    "SELECT entity_id FROM queries WHERE position=?", (position,)
                ).fetchone()
                query_scope, _ = bundle_record(query_id)
                target_scope, _ = bundle_record(target_id)
                same_query = previous == position
                expected_rank = expected_rank + 1 if same_query else 1
                previous = position
                if (
                    query_row is None
                    or query_row[0] != query_id
                    or query_scope == target_scope
                    or query_id == target_id
                    or rank != expected_rank
                    or rank > config.top_k
                    or not math.isfinite(score)
                    or (same_query and previous_key >= (score, target_id))
                ):
                    raise CatalogError("Retrieval scope, rank or reference invariant failed")
                previous_key = (score, target_id)
                stream.write(
                    encoded(
                        {
                            "query_position": position,
                            "query_entity_id": query_id,
                            "target_entity_id": target_id,
                            "rank": rank,
                            "score": score,
                            "score_direction": "lower_is_better",
                        }
                    )
                    + b"\n"
                )
        keys = results.execute("""
            SELECT MIN(query_id,target_id) left_id,MAX(query_id,target_id) right_id
            FROM hits GROUP BY left_id,right_id ORDER BY left_id,right_id
        """)
        with (
            (directory / "candidate_pairs.jsonl").open("wb") as pairs,
            (directory / "pair_bundles.jsonl").open("wb") as bundles,
        ):
            for left_id, right_id in keys:
                left_scope, left = bundle_record(left_id)
                right_scope, right = bundle_record(right_id)
                retrieval = [
                    {
                        "query_entity_id": query_id,
                        "target_entity_id": target_id,
                        "rank": rank,
                        "score": score,
                        "score_direction": "lower_is_better",
                        "method": config.method,
                        "k": config.top_k,
                    }
                    for query_id, target_id, rank, score in results.execute(
                        """
                                 SELECT query_id,target_id,rank,score FROM hits
                                 WHERE (query_id=? AND target_id=?) OR (query_id=? AND target_id=?)
                                 ORDER BY query_id,target_id
                             """,
                        (left_id, right_id, right_id, left_id),
                    )
                ]
                pair_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        encoded(
                            [
                                "candidate_pair.v1",
                                snapshot_id,
                                policy.policy_version,
                                left_id,
                                right_id,
                            ]
                        ).decode(),
                    )
                )
                pair = CandidatePair(
                    pair_id=pair_id,
                    snapshot_id=snapshot_id,
                    policy_version=policy.policy_version,
                    left_entity_id=left_id,
                    right_entity_id=right_id,
                    left_scope_id=left_scope,
                    right_scope_id=right_scope,
                    left_record_sha256=left.record_sha256,
                    right_record_sha256=right.record_sha256,
                    retrieval=retrieval,
                )
                bundle = PairBundle(pair=pair, left=left, right=right)
                pairs.write(encoded(pair.model_dump()) + b"\n")
                bundles.write(encoded(bundle.model_dump()) + b"\n")
                pair_count += 1
        return {
            "queries": records[0],
            "directed_hits": records[1],
            "no_hit_queries": records[2],
            "no_hit_rate": records[2] / records[0] if records[0] else None,
            "unique_pairs": pair_count,
            "same_company_pairs": 0,
            "duplicate_pair_keys": 0,
            "label_status": "unlabeled",
            "dataset_purpose": "exploratory_not_gold",
        }
    finally:
        catalog.close()
        results.close()


def build_baseline(
    dataset_dir: Path,
    output: Path,
    config,
    policy,
    resume=False,
    stop_after_queries=None,
    progress_callback: Callable[[int, int, float], None] | None = None,
) -> dict:
    dataset_dir = dataset_dir.resolve()
    output = output.resolve()
    partial = output.with_name(output.name + ".partial")
    if output == dataset_dir or dataset_dir in output.parents or output in dataset_dir.parents:
        raise CatalogError("Output must be separate from immutable source")
    if output.exists():
        raise CatalogError("Complete output already exists; choose a new run")
    if policy.task_type != "identity_matching":
        raise CatalogError("Baseline requires an identity matching policy")
    manifest, source_lock = lock_source(dataset_dir)
    fingerprint = {
        "source_lock": source_lock,
        "config_sha256": hashlib.sha256(encoded(config.model_dump(mode="json"))).hexdigest(),
        "code_sha256": code_digest(),
        "policy_sha256": hashlib.sha256(encoded(policy.model_dump())).hexdigest(),
    }
    snapshot_id = str(uuid5(NAMESPACE_URL, encoded(fingerprint).decode()))
    if resume:
        try:
            prepared = json.loads((partial / "prepared.json").read_bytes())
        except (OSError, ValueError):
            raise CatalogError("No completed preparation checkpoint; use a new output") from None
        if prepared["fingerprint"] != fingerprint:
            raise CatalogError("Source, config, policy or code changed; resume refused")
        verify_prepared(partial, prepared)
    else:
        if partial.exists():
            raise CatalogError("Partial run exists; resume or choose a new output")
        if shutil.disk_usage(output.parent if output.parent.exists() else dataset_dir).free < (
            source_lock["files"]["entities.jsonl"]["bytes"] * 10
        ):
            raise CatalogError("Insufficient workspace disk budget")
        partial.mkdir(parents=True)
    started = time.monotonic()
    try:
        if not resume:
            validate_tables(dataset_dir, manifest)
            write_json(partial / "source_lock.json", source_lock)
            write_json(partial / "baseline_config.json", config.model_dump(mode="json"))
            write_json(
                partial / "policy_status.json", policy.model_dump() | {"mode": "retrieval_only"}
            )
            profile = prepare_catalog(dataset_dir, manifest, partial, config)
            if lock_source(dataset_dir)[1] != source_lock:
                raise CatalogError("Source changed during preparation")
            write_json(partial / "profile.json", profile)
            (partial / "profile.md").write_text(
                "# Aggregate catalog profile\n\nNo identity labels inferred.\n\n```json\n"
                + json.dumps(profile, indent=2)
                + "\n```\n",
                encoding="utf-8",
            )
            write_json(
                partial / "ingest_manifest.json",
                {
                    "schema_version": "catalog_ingest.v1",
                    "source": source_lock["files"],
                    "counts": manifest.entities.model_dump(),
                    "accepted_records": profile["eligible_records"],
                    "source_manifest_sha256": source_lock["manifest"]["sha256"],
                    "config_sha256": fingerprint["config_sha256"],
                    "code_sha256": fingerprint["code_sha256"],
                },
            )
            write_json(partial / "query_manifest.json", profile["query_selection"])
            write_json(
                partial / "lookup_report.json",
                {
                    "population": "eligible records; flags overlap",
                    "counts": profile["record_flag_counts"],
                },
            )
            prepared = {
                "fingerprint": fingerprint,
                "snapshot_id": snapshot_id,
                "preparation_seconds": time.monotonic() - started,
                "peak_memory_bytes": peak_memory_bytes(),
                "artifacts": artifact_digests(partial),
            }
            write_json(partial / "prepared.json", prepared)
        retrieval = run_retrieval(
            partial,
            config,
            stop_after_queries,
            progress_callback=progress_callback,
        )
        if retrieval["status"] == "paused":
            return retrieval | {"snapshot_id": snapshot_id}
        verify_prepared(partial, prepared)
        qa = validate_catalog(partial, source_lock)
        summary = export_pairs(partial, config, snapshot_id, policy)
        if lock_source(dataset_dir)[1] != source_lock:
            raise CatalogError("Source changed before publication")
        qa.update(summary | {"status": "pass", "source_integrity": "pass"})
        write_json(partial / "dataset_qa.json", qa)
        metrics = {
            "preparation_seconds": prepared["preparation_seconds"],
            "current_session_seconds": time.monotonic() - started,
            "peak_memory_bytes": max(prepared["peak_memory_bytes"] or 0, peak_memory_bytes() or 0),
            "artifact_bytes": sum(
                path.stat().st_size for path in partial.iterdir() if path.is_file()
            ),
        }
        write_json(partial / "run_summary.json", summary | metrics)
        complete = {
            "schema_version": "baseline_snapshot.v1",
            "status": "complete",
            "snapshot_id": snapshot_id,
            "created_at": datetime.now(UTC).isoformat(),
            "fingerprint": fingerprint,
            "summary": summary,
            "artifacts": artifact_digests(partial, excluded=("manifest.json",)),
        }
        write_json(partial / "manifest.json", complete)
        os.rename(partial, output)
        return {"status": "complete", "snapshot_id": snapshot_id} | summary | metrics
    except Exception as error:
        write_json(
            partial / "failure.json",
            {
                "status": "failed_attempt",
                "occurred_at": datetime.now(UTC).isoformat(),
                "error_type": type(error).__name__,
                "message": "Run failed; no complete snapshot published",
            },
        )
        if isinstance(error, CatalogError):
            raise
        raise CatalogError("Baseline failed; inspect sanitized failure report") from None
