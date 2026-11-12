"""Resumable, deterministic bucket selection over hybrid retrievals."""

import json
import os
import shutil
import sqlite3
from collections import Counter, deque
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from entity_matching.annotation.attribute_tools import load_attribute_rules
from entity_matching.catalog.query_selection import (
    RUN_QUERY_FILES,
    verify_catalog_queries,
    verify_run_queries,
)
from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.pipeline import (
    artifact_digests,
    export_outputs,
    read_snapshot,
    verify_outputs,
    write_json,
)
from entity_matching.lexical.retrieval import QueryRetrieval, RetrievedCandidate
from entity_matching.semantic.contracts import (
    HybridBucketedCandidateConfig,
    HybridBucketedCandidateLock,
    HybridBucketedQuerySetLock,
)
from entity_matching.semantic.features import FEATURE_VERSION, pair_features, signature
from entity_matching.semantic.index import verify_hybrid_index
from entity_matching.semantic.pipeline import (
    RUN_ID_PATTERN,
    HybridRunError,
    _code_sha256,
    _selection,
    _sha256,
    _start_partial,
)
from entity_matching.semantic.retrieval import HybridRetriever

RETRIEVAL_VERSION = "catalog_hybrid_bucketed_v2"
RUN_SCHEMA = "hybrid_candidate_run.v2"
BUCKET_ORDER = (
    "lexical_collision",
    "semantic_bridge",
    "channel_disagreement",
    "hybrid_consensus_nonexact",
    "mid_rank_boundary",
    "coverage_control",
    "exact_signature_control",
)


def _open_pool(path):
    db = sqlite3.connect(path)
    db.executescript("""
        PRAGMA journal_mode=DELETE;
        CREATE TABLE IF NOT EXISTS queries(
            ordinal INTEGER PRIMARY KEY, position INTEGER UNIQUE, entity_id TEXT UNIQUE,
            scope_id TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS directions(
            query_id TEXT, target_id TEXT, position INTEGER, raw_rank INTEGER,
            score REAL, channels TEXT, PRIMARY KEY(query_id,target_id));
        CREATE TABLE IF NOT EXISTS pairs(
            left_id TEXT, right_id TEXT, left_scope TEXT, right_scope TEXT,
            bucket TEXT, priority TEXT, cluster TEXT, features TEXT,
            PRIMARY KEY(left_id,right_id));
        CREATE INDEX IF NOT EXISTS pairs_priority ON pairs(bucket,priority,left_id,right_id);
        CREATE TABLE IF NOT EXISTS selected_pairs(
            ordinal INTEGER PRIMARY KEY, left_id TEXT, right_id TEXT, bucket TEXT,
            UNIQUE(left_id,right_id));
    """)
    return db


def _schedule(snapshot, config, source=None):
    if source is None:
        source = _selection(snapshot / "query_selection.jsonl", config.max_queries)
    elif len(source) < config.max_queries:
        raise HybridRunError("Query set is smaller than max_queries")
    else:
        source = source[: config.max_queries]
    strata = [deque() for _ in range(5)]
    with closing(read_only(snapshot / "catalog.sqlite3")) as catalog:
        for item in source:
            row = catalog.execute(
                "SELECT scope_id FROM records WHERE entity_id=?", (item["entity_id"],)
            ).fetchone()
            if row is None:
                raise HybridRunError("Published query selection references a missing record")
            strata[item["stratum"]].append(item | {"scope_id": row[0]})
    counts = Counter()
    result = []
    while any(strata):
        for group in strata:
            if not group:
                continue
            item = group.popleft()
            if counts[item["scope_id"]] < config.queries_per_company:
                result.append(item)
                counts[item["scope_id"]] += 1
    return result


def _record_rows(catalog, entity_ids):
    found = {}
    ids = list(set(entity_ids))
    for start in range(0, len(ids), 400):
        chunk = ids[start : start + 400]
        placeholders = ",".join("?" for _ in chunk)
        for row in catalog.execute(
            f"SELECT entity_id,scope_id,record_sha256,raw_name,trusted_unit_name FROM records WHERE entity_id IN ({placeholders})",
            chunk,
        ):
            found[row[0]] = row[1:]
    if len(found) != len(ids):
        raise HybridRunError("Raw retrieval references records outside the catalog")
    return found


def _ingest(db, catalog, retrieval, item, ordinal, rules, config_sha, seed):
    query_id = retrieval.query_entity_id
    if query_id != item["entity_id"] or retrieval.query_scope_id != item["scope_id"]:
        raise HybridRunError("Retrieved query differs from the published selection")
    records = _record_rows(
        catalog, [query_id] + [candidate.entity_id for candidate in retrieval.candidates]
    )
    sigs = {key: signature(row[2], row[3], rules) for key, row in records.items()}
    for candidate in retrieval.candidates:
        target = candidate.entity_id
        if (
            query_id == target
            or records[query_id][0] == records[target][0]
            or candidate.scope_id != records[target][0]
        ):
            raise HybridRunError("Self or same-company hit in raw retrieval")
        db.execute(
            "INSERT INTO directions VALUES(?,?,?,?,?,?)",
            (
                query_id,
                target,
                item["position"],
                candidate.rank,
                candidate.score,
                json.dumps(
                    {key: value.model_dump() for key, value in candidate.channels.items()},
                    sort_keys=True,
                ),
            ),
        )
        left, right = sorted((query_id, target))
        old = db.execute(
            "SELECT 1 FROM pairs WHERE left_id=? AND right_id=?", (left, right)
        ).fetchone()
        if old is not None:
            directions = [
                {"raw_rank": rank, "score": score, "channels": json.loads(channels)}
                for rank, score, channels in db.execute(
                    "SELECT raw_rank,score,channels FROM directions WHERE (query_id=? AND target_id=?) OR (query_id=? AND target_id=?)",
                    (left, right, right, left),
                )
            ]
        else:
            directions = [
                {
                    "raw_rank": candidate.rank,
                    "score": candidate.score,
                    "channels": {
                        key: value.model_dump() for key, value in candidate.channels.items()
                    },
                }
            ]
        bucket, features, cluster = pair_features(sigs[left], sigs[right], directions)
        priority = _sha256([config_sha, seed, left, right, records[left][1], records[right][1]])
        db.execute(
            "INSERT OR REPLACE INTO pairs VALUES(?,?,?,?,?,?,?,?)",
            (
                left,
                right,
                records[left][0],
                records[right][0],
                bucket,
                priority,
                cluster,
                json.dumps(features, sort_keys=True),
            ),
        )
    db.execute(
        "INSERT INTO queries VALUES(?,?,?,?)",
        (ordinal, item["position"], query_id, item["scope_id"]),
    )


def _select(db, config):
    db.execute("DELETE FROM selected_pairs")
    cursors = {
        bucket: db.execute(
            "SELECT left_id,right_id,left_scope,right_scope,cluster FROM pairs WHERE bucket=? ORDER BY priority,left_id,right_id",
            (bucket,),
        )
        for bucket in BUCKET_ORDER
    }
    counts = Counter()
    query_counts = Counter()
    record_counts = Counter()
    cluster_counts = Counter()
    company_counts = Counter()
    exhausted = set()
    ordinal = 0
    while len(exhausted) < len(cursors):
        advanced = False
        for bucket, cursor in cursors.items():
            if bucket in exhausted:
                continue
            if counts[bucket] >= config.bucket_targets[bucket]:
                exhausted.add(bucket)
                continue
            while True:
                row = cursor.fetchone()
                if row is None:
                    exhausted.add(bucket)
                    break
                left, right, left_scope, right_scope, cluster = row
                queries = [
                    query
                    for (query,) in db.execute(
                        "SELECT query_id FROM directions WHERE (query_id=? AND target_id=?) OR (query_id=? AND target_id=?)",
                        (left, right, right, left),
                    )
                ]
                company = tuple(sorted((left_scope, right_scope)))
                caps = config.caps
                if (
                    record_counts[left] >= caps.max_selected_pairs_per_record
                    or record_counts[right] >= caps.max_selected_pairs_per_record
                    or company_counts[company] >= caps.max_pairs_per_company_pair
                    or cluster is not None
                    and cluster_counts[cluster] >= caps.max_pairs_per_exact_cluster
                    or any(
                        query_counts[query] >= caps.max_selected_pairs_per_query
                        for query in queries
                    )
                ):
                    continue
                db.execute(
                    "INSERT INTO selected_pairs VALUES(?,?,?,?)", (ordinal, left, right, bucket)
                )
                ordinal += 1
                counts[bucket] += 1
                record_counts[left] += 1
                record_counts[right] += 1
                company_counts[company] += 1
                if cluster is not None:
                    cluster_counts[cluster] += 1
                for query in queries:
                    query_counts[query] += 1
                advanced = True
                break
        if not advanced and len(exhausted) < len(cursors):
            raise HybridRunError("Bucket selection did not advance")
    db.commit()
    shortfalls = {
        bucket: config.bucket_targets[bucket] - counts[bucket]
        for bucket in BUCKET_ORDER
        if counts[bucket] < config.bucket_targets[bucket]
    }
    return ordinal, shortfalls


def _final_retrievals(db, config, selection):
    chosen = selection[: db.execute("SELECT count(*) FROM queries").fetchone()[0]]
    retrievals = []
    for item in chosen:
        rows = db.execute(
            """
            SELECT d.target_id,p.right_scope,p.left_scope,d.raw_rank,d.score,d.channels
            FROM directions d
            JOIN pairs p ON p.left_id=min(d.query_id,d.target_id)
                        AND p.right_id=max(d.query_id,d.target_id)
            JOIN selected_pairs s ON s.left_id=p.left_id AND s.right_id=p.right_id
            WHERE d.query_id=? ORDER BY d.raw_rank,d.target_id
        """,
            (item["entity_id"],),
        ).fetchall()
        candidates = [
            RetrievedCandidate(
                entity_id=target,
                scope_id=right_scope if target > item["entity_id"] else left_scope,
                rank=index,
                score=score,
                channels=json.loads(channels),
            )
            for index, (target, right_scope, left_scope, _rank, score, channels) in enumerate(
                rows, 1
            )
        ]
        retrievals.append(
            QueryRetrieval(
                query_entity_id=item["entity_id"],
                query_scope_id=item["scope_id"],
                method=config.method,
                k=config.raw_output_k,
                channel_hit_counts={
                    channel: sum(channel in candidate.channels for candidate in candidates)
                    for channel in ("accent_preserving", "accent_folded", "semantic")
                },
                candidates=candidates,
            )
        )
    return chosen, retrievals


def _sidecar(db, partial):
    ids = {}
    with (partial / "candidate_pairs.jsonl").open("rb") as stream:
        for line in stream:
            pair = json.loads(line)
            ids[pair["left_entity_id"], pair["right_entity_id"]] = pair["pair_id"]
    with (partial / "pair_selection.jsonl").open("wb") as stream:
        for left, right, bucket, priority, features in db.execute("""
            SELECT p.left_id,p.right_id,p.bucket,p.priority,p.features FROM selected_pairs s
            JOIN pairs p ON p.left_id=s.left_id AND p.right_id=s.right_id ORDER BY s.ordinal
        """):
            raw = [
                {
                    "direction": "left_to_right" if query == left else "right_to_left",
                    "rank": rank,
                    "score": score,
                    "channels": json.loads(channels),
                }
                for query, rank, score, channels in db.execute(
                    "SELECT query_id,raw_rank,score,channels FROM directions WHERE (query_id=? AND target_id=?) OR (query_id=? AND target_id=?) ORDER BY query_id",
                    (left, right, right, left),
                )
            ]
            stream.write(
                encoded(
                    {
                        "pair_id": ids[left, right],
                        "bucket": bucket,
                        "feature_version": FEATURE_VERSION,
                        "features": json.loads(features),
                        "raw_directions": raw,
                        "priority_hash": priority,
                    }
                )
                + b"\n"
            )
    if len(ids) != db.execute("SELECT count(*) FROM selected_pairs").fetchone()[0]:
        raise HybridRunError("Selected pairs do not reconcile with handoff")


def build_bucketed_candidates(
    snapshot_dir,
    index_dir,
    experiments_root,
    run_id,
    config: HybridBucketedCandidateConfig,
    policy,
    *,
    attribute_rules_path,
    query_set_dir=None,
    resume=False,
    stop_after_queries=None,
    retriever_factory=HybridRetriever,
    progress_callback=None,
):
    snapshot, index = Path(snapshot_dir).resolve(), Path(index_dir).resolve()
    if not RUN_ID_PATTERN.match(run_id):
        raise HybridRunError("Run ID is not a safe directory name")
    root = Path(experiments_root).resolve() / RETRIEVAL_VERSION
    final, partial = root / run_id, root / (run_id + ".partial")
    if final.exists():
        raise HybridRunError("Complete bucketed run already exists")
    try:
        source_lock = read_snapshot(snapshot)
        _manifest, index_lock, index_config = verify_hybrid_index(index)
        if index_lock.source_snapshot != source_lock:
            raise HybridRunError("Hybrid index was built from a different snapshot")
        rules_path = Path(attribute_rules_path).resolve()
        rules = load_attribute_rules(rules_path)
        lock_values = {
            "source_snapshot": source_lock,
            "index_manifest_sha256": digest_file(index / "manifest.json")["sha256"],
            "config_sha256": _sha256(config.model_dump(mode="json")),
            "code_sha256": _code_sha256(),
            "policy_version": policy.policy_version,
            "policy_sha256": _sha256(policy.model_dump()),
            "attribute_rules_version": rules.version,
            "attribute_rules_sha256": digest_file(rules_path)["sha256"],
        }
        query_source = None
        query_root = Path(query_set_dir).resolve() if query_set_dir is not None else None
        if query_root is not None:
            _query_manifest, query_source = verify_catalog_queries(
                query_root, source_lock, catalog_path=snapshot / "catalog.sqlite3"
            )
            lock_values["code_sha256"] = _sha256(
                [
                    lock_values["code_sha256"],
                    digest_file(Path(__file__).parents[1] / "catalog" / "query_selection.py"),
                ]
            )
            lock = HybridBucketedQuerySetLock(
                **lock_values,
                query_set_manifest_sha256=digest_file(query_root / "manifest.json")["sha256"],
            )
        else:
            lock = HybridBucketedCandidateLock(**lock_values)
        root.mkdir(parents=True, exist_ok=True)
        _start_partial(partial, lock, resume)
        if query_root is not None:
            for source_name, run_name in RUN_QUERY_FILES.items():
                target = partial / run_name
                if target.exists():
                    if digest_file(target) != digest_file(query_root / source_name):
                        raise HybridRunError("Checkpoint query set artifacts changed")
                else:
                    temporary = target.with_name(target.name + ".tmp")
                    shutil.copyfile(query_root / source_name, temporary)
                    os.replace(temporary, target)
            verify_run_queries(partial, lock)
        selection = _schedule(snapshot, config, query_source)
        if (
            len(selection)
            * min(
                config.caps.max_selected_pairs_per_record, config.caps.max_selected_pairs_per_query
            )
            < config.selected_pair_target
            or len(selection) * config.raw_output_k < config.minimum_raw_unique_pairs
            or len(selection) < config.minimum_processed_queries
        ):
            raise HybridRunError(
                "Query selection and diversity caps cannot meet the configured targets"
            )
        with closing(_open_pool(partial / "candidate_pool.sqlite3")) as db:
            stored = db.execute(
                "SELECT ordinal,position,entity_id,scope_id FROM queries ORDER BY ordinal"
            ).fetchall()
            if stored != [
                (ordinal, item["position"], item["entity_id"], item["scope_id"])
                for ordinal, item in enumerate(selection[: len(stored)])
            ]:
                raise HybridRunError("Candidate checkpoint differs from published query schedule")
            unique = db.execute("SELECT count(*) FROM pairs").fetchone()[0]
            if progress_callback:
                progress_callback(
                    "Retrieval",
                    len(stored),
                    len(selection),
                    unique,
                    config.minimum_raw_unique_pairs,
                )
            session = 0
            selected, shortfalls = (
                0,
                {key: value for key, value in config.bucket_targets.items() if value},
            )
            with closing(read_only(snapshot / "catalog.sqlite3")) as catalog:
                if (
                    unique >= config.minimum_raw_unique_pairs
                    and len(stored) >= config.minimum_processed_queries
                ) and (len(stored) % config.query_batch_size == 0 or len(stored) == len(selection)):
                    selected, shortfalls = _select(db, config)
                    if progress_callback:
                        progress_callback(
                            "Selection",
                            selected,
                            config.selected_pair_target,
                            len(shortfalls),
                            len(config.bucket_targets),
                        )
                if shortfalls:
                    with retriever_factory(
                        index, snapshot / "catalog.sqlite3", index_config, config
                    ) as retriever:
                        for ordinal in range(len(stored), len(selection)):
                            if stop_after_queries is not None and session >= stop_after_queries:
                                unique = db.execute("SELECT count(*) FROM pairs").fetchone()[0]
                                write_json(
                                    partial / "progress.json",
                                    {
                                        "status": "paused",
                                        "minimum_processed_queries": config.minimum_processed_queries,
                                        "completed_queries": ordinal,
                                        "raw_unique_pairs": unique,
                                        "selected_pairs": selected,
                                        "bucket_shortfalls": shortfalls,
                                    },
                                )
                                return {
                                    "status": "paused",
                                    "completed_queries": ordinal,
                                    "raw_unique_pairs": unique,
                                    "selected_pairs": selected,
                                    "bucket_shortfalls": shortfalls,
                                }
                            item = selection[ordinal]
                            retrieval = retriever.retrieve(item["entity_id"])
                            with db:
                                _ingest(
                                    db,
                                    catalog,
                                    retrieval,
                                    item,
                                    ordinal,
                                    rules,
                                    lock.config_sha256,
                                    config.selection_seed,
                                )
                            session += 1
                            if (ordinal + 1) % config.query_batch_size == 0 or ordinal + 1 == len(
                                selection
                            ):
                                unique = db.execute("SELECT count(*) FROM pairs").fetchone()[0]
                                if progress_callback:
                                    progress_callback(
                                        "Retrieval",
                                        ordinal + 1,
                                        len(selection),
                                        unique,
                                        config.minimum_raw_unique_pairs,
                                    )
                                if (
                                    unique >= config.minimum_raw_unique_pairs
                                    and ordinal + 1 >= config.minimum_processed_queries
                                ):
                                    selected, shortfalls = _select(db, config)
                                    if progress_callback:
                                        progress_callback(
                                            "Selection",
                                            selected,
                                            config.selected_pair_target,
                                            len(shortfalls),
                                            len(config.bucket_targets),
                                        )
                                write_json(
                                    partial / "progress.json",
                                    {
                                        "status": "retrieving",
                                        "minimum_processed_queries": config.minimum_processed_queries,
                                        "completed_queries": ordinal + 1,
                                        "raw_unique_pairs": unique,
                                        "selected_pairs": selected,
                                        "bucket_shortfalls": shortfalls,
                                    },
                                )
                                if not shortfalls:
                                    break
            completed = db.execute("SELECT count(*) FROM queries").fetchone()[0]
            if (
                shortfalls
                or unique < config.minimum_raw_unique_pairs
                or completed < config.minimum_processed_queries
            ):
                write_json(
                    partial / "bucket_summary.json",
                    {
                        "status": "shortfall",
                        "minimum_processed_queries": config.minimum_processed_queries,
                        "completed_queries": completed,
                        "raw_unique_pairs": unique,
                        "selected_pairs": selected,
                        "bucket_shortfalls": shortfalls,
                        "raw_bucket_counts": dict(
                            db.execute("SELECT bucket,count(*) FROM pairs GROUP BY bucket")
                        ),
                        "selected_bucket_counts": dict(
                            db.execute("SELECT bucket,count(*) FROM selected_pairs GROUP BY bucket")
                        ),
                    },
                )
                raise HybridRunError(
                    "Query budget exhausted before raw target and strict bucket quotas"
                )
            chosen, retrievals = _final_retrievals(db, config, selection)
            with (partial / "pilot_selection.jsonl").open("wb") as stream:
                for item in chosen:
                    stream.write(
                        encoded({key: item[key] for key in ("position", "entity_id", "stratum")})
                        + b"\n"
                    )
            identity = encoded([RETRIEVAL_VERSION, run_id, lock.model_dump(mode="json")]).decode()
            snapshot_id = str(uuid5(NAMESPACE_URL, identity))
            summary = export_outputs(
                partial,
                config,
                policy,
                chosen,
                retrievals,
                snapshot_id,
                snapshot / "catalog.sqlite3",
            )
            if summary["unique_pairs"] != config.selected_pair_target:
                raise HybridRunError("Selected pair count differs from bucket quotas")
            verify_outputs(partial, summary)
            _sidecar(db, partial)
            with (partial / "hybrid_retrievals.jsonl").open("wb") as stream:
                for retrieval in retrievals:
                    stream.write(retrieval.model_dump_json().encode() + b"\n")
            write_json(
                partial / "bucket_summary.json",
                {
                    "status": "complete",
                    "minimum_processed_queries": config.minimum_processed_queries,
                    "completed_queries": completed,
                    "raw_unique_pairs": unique,
                    "selected_pairs": selected,
                    "bucket_targets": config.bucket_targets,
                    "raw_bucket_counts": dict(
                        db.execute("SELECT bucket,count(*) FROM pairs GROUP BY bucket")
                    ),
                    "selected_bucket_counts": dict(
                        db.execute("SELECT bucket,count(*) FROM selected_pairs GROUP BY bucket")
                    ),
                },
            )
        if (
            read_snapshot(snapshot) != source_lock
            or digest_file(index / "manifest.json")["sha256"] != lock.index_manifest_sha256
            or digest_file(rules_path)["sha256"] != lock.attribute_rules_sha256
            or query_root is not None
            and digest_file(query_root / "manifest.json")["sha256"]
            != lock.query_set_manifest_sha256
        ):
            raise HybridRunError("Source, index or rules changed during candidate generation")
        write_json(
            partial / "progress.json",
            {
                "status": "complete",
                "minimum_processed_queries": config.minimum_processed_queries,
                "completed_queries": completed,
                "raw_unique_pairs": unique,
                "selected_pairs": selected,
                "bucket_shortfalls": {},
            },
        )
        write_json(
            partial / "run_summary.json",
            summary
            | {
                "retrieval_version": RETRIEVAL_VERSION,
                "raw_unique_pairs": unique,
                "minimum_processed_queries": config.minimum_processed_queries,
                "bucket_targets": config.bucket_targets,
            },
        )
        failure = partial / "failure.json"
        if failure.exists():
            failure.unlink()
        write_json(
            partial / "manifest.json",
            {
                "schema_version": RUN_SCHEMA,
                "status": "complete",
                "retrieval_version": RETRIEVAL_VERSION,
                "run_id": run_id,
                "snapshot_id": snapshot_id,
                "created_at": datetime.now(UTC).isoformat(),
                "retrieval_contract": {"method": config.method, "k": config.raw_output_k},
                "lock": lock.model_dump(mode="json"),
                "summary": summary,
                "artifacts": artifact_digests(partial, excluded=("manifest.json",)),
            },
        )
        os.rename(partial, final)
        return {"status": "complete", "run_id": run_id, "snapshot_id": snapshot_id} | summary
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        if partial.is_dir():
            write_json(
                partial / "failure.json",
                {
                    "status": "failed_attempt",
                    "occurred_at": datetime.now(UTC).isoformat(),
                    "error_type": type(error).__name__,
                    "message": "Bucketed candidate run failed; no complete run published",
                },
            )
        if isinstance(error, HybridRunError):
            raise
        raise HybridRunError("Bucketed candidate run failed; no complete run published") from None


def verify_bucketed_run(run_dir):
    root = Path(run_dir).resolve()
    try:
        manifest = json.loads((root / "manifest.json").read_bytes())
        required = {
            "candidate_pool.sqlite3",
            "pair_selection.jsonl",
            "candidate_pairs.jsonl",
            "pair_bundles.jsonl",
            "retrieval_hits.jsonl",
            "bucket_summary.json",
            "lock.json",
        }
        if (
            manifest.get("schema_version") != RUN_SCHEMA
            or manifest.get("status") != "complete"
            or manifest.get("retrieval_version") != RETRIEVAL_VERSION
            or not required <= set(manifest.get("artifacts", {}))
            or not isinstance(manifest.get("retrieval_contract"), dict)
            or manifest["retrieval_contract"].get("method") != "bm25_dual_channel_semantic_rrf"
            or type(manifest["retrieval_contract"].get("k")) is not int
            or manifest["retrieval_contract"]["k"] < 1
        ):
            raise HybridRunError("Directory is not a complete bucketed run")
        for name, expected in manifest["artifacts"].items():
            path = (root / name).resolve()
            if path.parent != root or not path.is_file() or digest_file(path) != expected:
                raise HybridRunError("Bucketed run artifact integrity mismatch")
        lock_schema = (
            HybridBucketedQuerySetLock
            if manifest["lock"].get("schema_version")
            == "catalog_hybrid_candidate_query_set_lock.v1"
            else HybridBucketedCandidateLock
        )
        lock = lock_schema.model_validate_json(encoded(manifest["lock"]))
        if lock.model_dump(mode="json") != json.loads((root / "lock.json").read_bytes()):
            raise HybridRunError("Bucketed run lock differs from manifest")
        if isinstance(lock, HybridBucketedQuerySetLock):
            if not set(RUN_QUERY_FILES.values()) <= set(manifest["artifacts"]):
                raise HybridRunError("Run lacks pinned query set artifacts")
            verify_run_queries(root, lock)
        bucket_summary = json.loads((root / "bucket_summary.json").read_bytes())
        with closing(read_only(root / "candidate_pool.sqlite3")) as db:
            counts = dict(db.execute("SELECT bucket,count(*) FROM selected_pairs GROUP BY bucket"))
            raw_counts = dict(db.execute("SELECT bucket,count(*) FROM pairs GROUP BY bucket"))
            selected = db.execute("SELECT count(*) FROM selected_pairs").fetchone()[0]
            raw = db.execute("SELECT count(*) FROM pairs").fetchone()[0]
        if (
            bucket_summary.get("status") != "complete"
            or counts
            != {key: value for key, value in bucket_summary["bucket_targets"].items() if value}
            or counts != bucket_summary["selected_bucket_counts"]
            or raw_counts != bucket_summary["raw_bucket_counts"]
            or selected != bucket_summary["selected_pairs"]
            or selected != manifest["summary"]["unique_pairs"]
            or raw != bucket_summary["raw_unique_pairs"]
        ):
            raise HybridRunError("Bucketed pool and selected quotas do not reconcile")
        return manifest, lock
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        raise HybridRunError("Cannot verify bucketed run") from None
