"""Opt-in centroid partitioning and local USEARCH candidate generation."""

import hashlib
import importlib.metadata
import json
import os
import platform
import re
import sqlite3
import subprocess
import time
from collections import OrderedDict
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import numpy as np

from entity_matching.catalog.contracts import BundleRecord, CandidatePair, PairBundle
from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.pipeline import read_snapshot, verify_outputs
from entity_matching.schemas import DomainPolicy
from entity_matching.semantic.cluster_preflight import (
    ClusterExperimentConfig,
    ClusterPreflightError,
    preflight_cluster_experiment,
)
from entity_matching.semantic.cluster_study import (
    ClusterStudyConfig,
    fit_sample,
    normalized_vectors,
)
from entity_matching.semantic.index import SEMANTIC_INDEX_NAME, _usearch
from entity_matching.semantic.model import SentenceEncoder

RUN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
METHOD = "cluster_centroid_local_topk.v1"


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(encoded(value) + b"\n")
    os.replace(temporary, path)


def _event(root: Path, stage: str, **counts) -> None:
    with (root / "events.jsonl").open("ab") as output:
        output.write(
            encoded({"utc": datetime.now(UTC).isoformat(), "stage": stage} | counts) + b"\n"
        )


def _library_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _git_revision(name: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", name],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    return result if re.fullmatch(r"[a-f0-9]{40}", result) else None


def _git_branch() -> str | None:
    try:
        result = subprocess.run(
            ["git", "branch", "--show-current"],
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None
    return result if re.fullmatch(r"[A-Za-z0-9/_.-]{1,100}", result) else None


def _peak_rss() -> dict:
    if os.name != "nt":
        return {"status": "unavailable", "reason": "Windows process counters not available"}
    try:
        import ctypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("page_faults", ctypes.c_ulong)] + [
                (name, ctypes.c_size_t)
                for name in (
                    "peak_working_set",
                    "working_set",
                    "quota_peak_paged_pool",
                    "quota_paged_pool",
                    "quota_peak_nonpaged_pool",
                    "quota_nonpaged_pool",
                    "pagefile_usage",
                    "peak_pagefile_usage",
                )
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = (
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_ulong,
        )
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return {"status": "measured", "bytes": counters.peak_working_set}
    except (AttributeError, OSError, ValueError):
        pass
    return {"status": "unavailable", "reason": "Process memory counter failed"}


def _database(root: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(root / "checkpoint.sqlite3")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(
        "CREATE TABLE IF NOT EXISTS assignments (rowid INTEGER PRIMARY KEY, cluster INTEGER NOT NULL);"
        "CREATE INDEX IF NOT EXISTS cluster_members ON assignments(cluster,rowid);"
        "CREATE TABLE IF NOT EXISTS pairs (left_rowid INTEGER NOT NULL,"
        " right_rowid INTEGER NOT NULL, query_rowid INTEGER NOT NULL,"
        " target_rowid INTEGER NOT NULL, score REAL NOT NULL, rank INTEGER NOT NULL,"
        " PRIMARY KEY(left_rowid,right_rowid));"
        "CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value INTEGER NOT NULL);"
    )
    return connection


def _state(connection, name: str) -> int:
    row = connection.execute("SELECT value FROM state WHERE key=?", (name,)).fetchone()
    return row[0] if row else 0


def _set_state(connection, name: str, value: int) -> None:
    connection.execute(
        "INSERT INTO state VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (name, value),
    )


def _centers(root, global_index, count, cluster_count, seed):
    path = root / "centers.npy"
    if path.exists():
        return np.load(path, allow_pickle=False)
    sample_keys = np.sort(
        np.random.default_rng(seed).choice(
            count, size=min(count, max(8192, cluster_count * 8)), replace=False
        )
        + 1
    ).astype(np.uint64)
    sample = normalized_vectors(global_index, sample_keys)
    study = ClusterStudyConfig(
        schema_version="cluster_feasibility.v1",
        sample_size=len(sample),
        cluster_count=cluster_count,
        probe_count=1,
        seed=seed,
    )
    centers, _ = fit_sample(sample, study)
    temporary = path.with_name("centers.tmp.npy")
    np.save(temporary, centers)
    os.replace(temporary, path)
    return centers


def _assign(root, db, global_index, centers, total, batch_size):
    completed = _state(db, "assigned")
    if db.execute("SELECT count(*) FROM assignments").fetchone()[0] != completed:
        raise ClusterPreflightError("Assignment checkpoint is inconsistent")
    for start in range(completed + 1, total + 1, batch_size):
        keys = np.arange(start, min(start + batch_size, total + 1), dtype=np.uint64)
        vectors = normalized_vectors(global_index, keys)
        clusters = (vectors @ centers.T).argmax(axis=1)
        with db:
            db.executemany(
                "INSERT INTO assignments VALUES (?,?)",
                zip(keys.tolist(), clusters.tolist(), strict=True),
            )
            _set_state(db, "assigned", int(keys[-1]))
    _event(root, "assignment_complete", records=total)


def _local_indexes(root, db, global_index, index_config, count, batch_size, max_cluster_records):
    directory = root / "clusters"
    directory.mkdir(exist_ok=True)
    sizes = []
    for cluster in range(count):
        path = directory / f"{cluster}.usearch"
        expected = db.execute(
            "SELECT count(*) FROM assignments WHERE cluster=?", (cluster,)
        ).fetchone()[0]
        sizes.append(expected)
        if expected > max_cluster_records:
            raise ClusterPreflightError("Oversized cluster exceeds configured resource cap")
        if path.exists():
            saved = _usearch().restore(str(path), view=True)
            if saved is None or len(saved) != expected:
                raise ClusterPreflightError("Local index checkpoint is inconsistent")
            continue
        if expected == 0:
            continue
        local = _usearch()(
            ndim=index_config.model.dimension,
            metric=index_config.metric,
            dtype=index_config.dtype,
            connectivity=index_config.connectivity,
            expansion_add=index_config.expansion_add,
            expansion_search=index_config.expansion_search,
        )
        cursor = db.execute(
            "SELECT rowid FROM assignments WHERE cluster=? ORDER BY rowid", (cluster,)
        )
        while rows := cursor.fetchmany(batch_size):
            keys = np.fromiter((row[0] for row in rows), dtype=np.uint64)
            vectors = np.asarray([global_index.get(int(key)) for key in keys], dtype=np.int8)
            local.add(keys, vectors, threads=1)
        temporary = path.with_name(path.name + ".tmp")
        local.save(str(temporary))
        os.replace(temporary, path)
        _event(root, "local_index_built", cluster=cluster, records=expected)
    return sizes


def _cached_local(root, cluster, cache):
    if cluster not in cache:
        cache[cluster] = _usearch().restore(
            str(root / "clusters" / f"{cluster}.usearch"), view=True
        )
        if cache[cluster] is None:
            raise ClusterPreflightError("Local index could not be opened")
        if len(cache) > 4:
            cache.popitem(last=False)
    cache.move_to_end(cluster)
    return cache[cluster]


def _catalog_rows(catalog, rowids):
    result = {}
    for start in range(0, len(rowids), 900):
        chunk = rowids[start : start + 900]
        placeholders = ",".join("?" for _ in chunk)
        result.update(
            (row[0], row[1:])
            for row in catalog.execute(
                f"SELECT rowid,entity_id,scope_id FROM records WHERE rowid IN ({placeholders})",
                chunk,
            )
        )
    if len(result) != len(set(rowids)):
        raise ClusterPreflightError("Index references records outside the catalog")
    return result


def _generate(root, db, catalog, encoder, centers, sizes, config):
    completed = _state(db, "queries")
    accepted = db.execute("SELECT count(*) FROM pairs").fetchone()[0]
    cache = OrderedDict()
    previous_accepted = accepted
    with db:
        _set_state(db, "session_start_queries", completed)
    seen = _state(db, "retrieved_hits")
    duplicates = _state(db, "duplicate_pairs")
    self_hits = _state(db, "self_hits")
    same_scope = _state(db, "same_scope_hits")
    search_calls = _state(db, "search_calls")
    batches = _state(db, "batches")
    stage_ms = {"query_embedding": 0.0, "local_search": 0.0, "pair_dedup": 0.0}
    cursor = catalog.execute(
        "SELECT rowid,semantic_text FROM records ORDER BY selection_hash, entity_id LIMIT ? OFFSET ?",
        (config.max_queries - completed, completed),
    )
    while accepted < config.target_unique_pairs and (rows := cursor.fetchmany(config.batch_size)):
        batch_started = time.monotonic()
        vectors = encoder.encode_queries([text for _, text in rows])
        stage_ms["query_embedding"] += (time.monotonic() - batch_started) * 1000
        with db:
            for (query_key, _), vector in zip(rows, vectors, strict=True):
                probes = np.argsort(-(centers @ vector), kind="stable")[: config.adjacent_probes]
                hits = {}
                for cluster in probes:
                    cluster = int(cluster)
                    if not sizes[cluster]:
                        continue
                    index = _cached_local(root, cluster, cache)
                    search_started = time.monotonic()
                    matches = index.search(vector, count=min(config.top_k + 32, sizes[cluster]))
                    stage_ms["local_search"] += (time.monotonic() - search_started) * 1000
                    search_calls += 1
                    for key, distance in zip(matches.keys, matches.distances, strict=True):
                        key = int(key)
                        hits[key] = min(hits.get(key, float("inf")), float(distance))
                seen += len(hits)
                references = _catalog_rows(catalog, [query_key, *hits])
                query_scope = references[query_key][1]
                rank = 0
                for key, score in sorted(hits.items(), key=lambda hit: (hit[1], hit[0])):
                    if key == query_key:
                        self_hits += 1
                        continue
                    if references[key][1] == query_scope:
                        same_scope += 1
                        continue
                    rank += 1
                    if rank > config.top_k:
                        break
                    left, right = sorted((query_key, key))
                    dedup_started = time.monotonic()
                    inserted = db.execute(
                        "INSERT OR IGNORE INTO pairs VALUES (?,?,?,?,?,?)",
                        (left, right, query_key, key, score, rank),
                    ).rowcount
                    stage_ms["pair_dedup"] += (time.monotonic() - dedup_started) * 1000
                    accepted += inserted
                    duplicates += not inserted
                    if accepted >= config.target_unique_pairs:
                        break
                completed += 1
                _set_state(db, "queries", completed)
                if accepted >= config.target_unique_pairs:
                    break
            batches += 1
            for name, value in (
                ("search_calls", search_calls),
                ("batches", batches),
                ("retrieved_hits", seen),
                ("duplicate_pairs", duplicates),
                ("self_hits", self_hits),
                ("same_scope_hits", same_scope),
            ):
                _set_state(db, name, value)
        _event(
            root,
            "query_batch",
            queries=completed,
            accepted_pairs=accepted,
            latency_ms=round((time.monotonic() - batch_started) * 1000, 3),
        )
    return {
        "queries": completed,
        "accepted_pairs": accepted,
        "session_queries": completed - _state(db, "session_start_queries"),
        "session_accepted_pairs": accepted - previous_accepted,
        "retrieved_hits": seen,
        "search_calls": search_calls,
        "batches": batches,
        "duplicate_pairs": duplicates,
        "self_hits": self_hits,
        "same_scope_hits": same_scope,
        "stage_timings_ms": {name: round(duration, 3) for name, duration in stage_ms.items()},
    }


def _bundle(catalog, rowid):
    row = catalog.execute(
        "SELECT entity_id,scope_id,record_sha256,raw_name,trusted_unit_name,flags,evidence "
        "FROM records WHERE rowid=?",
        (rowid,),
    ).fetchone()
    if row is None:
        raise ClusterPreflightError("Pair reference is missing")
    record = BundleRecord(
        entity_id=row[0],
        record_sha256=row[2],
        name=row[3],
        trusted_unit_name=row[4],
        quality_flags=json.loads(row[5]),
        evidence=json.loads(row[6]),
    )
    return row[1], record


def _export(root, db, catalog, snapshot_id, policy, top_k):
    covered = set()
    partners = {}
    pairs_path = root / "candidate_pairs.jsonl.tmp"
    bundles_path = root / "pair_bundles.jsonl.tmp"
    hits_path = root / "retrieval_hits.jsonl.tmp"
    with (
        pairs_path.open("wb") as pairs,
        bundles_path.open("wb") as bundles,
        hits_path.open("wb") as hits,
    ):
        for left_key, right_key, query_key, target_key, score, rank in db.execute(
            "SELECT left_rowid,right_rowid,query_rowid,target_rowid,score,rank "
            "FROM pairs ORDER BY left_rowid,right_rowid"
        ):
            left_scope, left_record = _bundle(catalog, left_key)
            right_scope, right_record = _bundle(catalog, right_key)
            if left_scope == right_scope:
                raise ClusterPreflightError("Same-scope pair found at export")
            left, right = sorted((left_record, right_record), key=lambda row: row.entity_id)
            scopes = {left_record.entity_id: left_scope, right_record.entity_id: right_scope}
            identity = encoded(
                [
                    "candidate_pair.v1",
                    snapshot_id,
                    policy.policy_version,
                    left.entity_id,
                    right.entity_id,
                ]
            ).decode()
            candidate = CandidatePair(
                pair_id=str(uuid5(NAMESPACE_URL, identity)),
                snapshot_id=snapshot_id,
                policy_version=policy.policy_version,
                left_entity_id=left.entity_id,
                right_entity_id=right.entity_id,
                left_scope_id=scopes[left.entity_id],
                right_scope_id=scopes[right.entity_id],
                left_record_sha256=left.record_sha256,
                right_record_sha256=right.record_sha256,
                retrieval=[
                    {
                        "query_entity_id": (
                            left_record if query_key == left_key else right_record
                        ).entity_id,
                        "target_entity_id": (
                            left_record if target_key == left_key else right_record
                        ).entity_id,
                        "rank": rank,
                        "score": float(score),
                        "score_direction": "lower_is_better",
                        "method": METHOD,
                        "k": top_k,
                    }
                ],
            )
            bundle = PairBundle(pair=candidate, left=left, right=right)
            pairs.write(encoded(candidate.model_dump()) + b"\n")
            bundles.write(encoded(bundle.model_dump()) + b"\n")
            hits.write(
                encoded(
                    {
                        "query_position": query_key,
                        "query_entity_id": candidate.retrieval[0]["query_entity_id"],
                        "target_entity_id": candidate.retrieval[0]["target_entity_id"],
                        "rank": rank,
                        "score": float(score),
                        "score_direction": "lower_is_better",
                    }
                )
                + b"\n"
            )
            covered.update((left_key, right_key))
            partners[left_key] = partners.get(left_key, 0) + 1
            partners[right_key] = partners.get(right_key, 0) + 1
    os.replace(pairs_path, root / "candidate_pairs.jsonl")
    os.replace(bundles_path, root / "pair_bundles.jsonl")
    os.replace(hits_path, root / "retrieval_hits.jsonl")
    return {
        "covered_records": len(covered),
        "partner_max": max(partners.values(), default=0),
        "partner_median": float(np.median(list(partners.values()))) if partners else 0.0,
    }


def run_cluster_candidates(
    snapshot_dir,
    index_dir,
    output,
    run_id,
    policy: DomainPolicy,
    config: ClusterExperimentConfig,
    *,
    resume=False,
) -> dict:
    """Publish a run only after all partition indexes and pair exports reconcile."""
    if _git_branch() != "experiment/cluster-aware-pair-generation":
        raise ClusterPreflightError("Cluster generation requires the experiment branch")
    if not RUN_ID.fullmatch(run_id):
        raise ClusterPreflightError("Invalid run ID")
    source, index_root, parent = (
        Path(path).resolve() for path in (snapshot_dir, index_dir, output)
    )
    root = parent / (run_id + ".partial")
    final = parent / run_id
    if any(
        parent == path or path in parent.parents or parent in path.parents
        for path in (source, index_root)
    ):
        raise ClusterPreflightError("Output must be separate from input artifacts")
    if (
        root.is_symlink()
        or final.is_symlink()
        or final.exists()
        or root.exists()
        and not resume
        or resume
        and not root.is_dir()
    ):
        raise ClusterPreflightError("Run already exists or resume checkpoint is missing")
    started = time.monotonic()
    cpu_started = time.process_time()
    report = preflight_cluster_experiment(source, index_root, policy, config)
    preflight_ms = round((time.monotonic() - started) * 1000, 3)
    lock = {
        "schema_version": config.schema_version,
        "snapshot_sha256": report["snapshot_sha256"],
        "index_config_sha256": report["index_config_sha256"],
        "index_manifest_sha256": digest_file(index_root / "manifest.json")["sha256"],
        "config_sha256": hashlib.sha256(encoded(config.model_dump())).hexdigest(),
        "policy_version": policy.policy_version,
        "policy_sha256": hashlib.sha256(encoded(policy.model_dump())).hexdigest(),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "reference_master_sha": "d2b977fd0fb78670498577923610e74e7a771447",
    }
    if resume:
        if json.loads((root / "lock.json").read_bytes()) != lock:
            raise ClusterPreflightError("Run checkpoint bindings differ")
    else:
        parent.mkdir(parents=True, exist_ok=True)
        root.mkdir(exist_ok=False)
        _write_json(root / "lock.json", lock)
        _write_json(root / "config.json", config.model_dump())
    _event(root, "start", resume=resume)
    times = {"preflight": preflight_ms}
    db = _database(root)
    previous_wall_ms = sum(
        json.loads(line).get("elapsed_ms", 0)
        for line in (root / "events.jsonl").read_bytes().splitlines()
        if json.loads(line).get("stage") == "failed"
    )
    try:
        with closing(read_only(source / "catalog.sqlite3")) as catalog:
            loaded = time.monotonic()
            global_index = _usearch().restore(str(index_root / SEMANTIC_INDEX_NAME), view=True)
            if global_index is None or len(global_index) != report["records"]:
                raise ClusterPreflightError("Global index size changed")
            times["index_load"] = round((time.monotonic() - loaded) * 1000, 3)
            trained = time.monotonic()
            centers = _centers(
                root, global_index, report["records"], config.cluster_count, config.seed
            )
            times["centroid_train_or_load"] = round((time.monotonic() - trained) * 1000, 3)
            assigned = time.monotonic()
            _assign(
                root, db, global_index, centers, report["records"], max(2048, config.batch_size)
            )
            times["assignment"] = round((time.monotonic() - assigned) * 1000, 3)
            built = time.monotonic()
            index_config = config_index(index_root)
            sizes = _local_indexes(
                root,
                db,
                global_index,
                index_config,
                config.cluster_count,
                max(2048, config.batch_size),
                config.max_cluster_records,
            )
            times["local_index_build_or_verify"] = round((time.monotonic() - built) * 1000, 3)
            encoder_loaded = time.monotonic()
            encoder = SentenceEncoder(index_root / "semantic_model", index_config.model)
            times["query_encoder_load"] = round((time.monotonic() - encoder_loaded) * 1000, 3)
            searched = time.monotonic()
            counts = _generate(root, db, catalog, encoder, centers, sizes, config)
            times["search_and_dedup"] = round((time.monotonic() - searched) * 1000, 3)
            times.update(counts.pop("stage_timings_ms"))
            times["preprocessing"] = "not_applicable"
            times["passage_embedding_generation"] = "not_applicable"

            exported = time.monotonic()
            snapshot_id = str(uuid5(NAMESPACE_URL, encoded([run_id, lock]).decode()))
            coverage = _export(root, db, catalog, snapshot_id, policy, config.top_k)
            times["export"] = round((time.monotonic() - exported) * 1000, 3)
            verify_outputs(
                root,
                {
                    "unique_pairs": counts["accepted_pairs"],
                    "directed_hits": counts["accepted_pairs"],
                },
            )
            if read_snapshot(source).manifest_sha256 != lock["snapshot_sha256"] or (
                digest_file(index_root / "manifest.json")["sha256"] != lock["index_manifest_sha256"]
            ):
                raise ClusterPreflightError("Input changed during experiment")
            cross_cluster = db.execute(
                "SELECT count(*) FROM pairs p "
                "JOIN assignments l ON p.left_rowid=l.rowid "
                "JOIN assignments r ON p.right_rowid=r.rowid WHERE l.cluster != r.cluster"
            ).fetchone()[0]
            counts["cross_cluster_pairs"] = cross_cluster
            counts["errors"] = 0
            counts["retries"] = int(resume)
            latencies = [
                event["latency_ms"]
                for line in (root / "events.jsonl").read_bytes().splitlines()
                if (event := json.loads(line)).get("stage") == "query_batch"
            ]
            latency_percentiles = (
                {
                    name: float(np.percentile(latencies, rank))
                    for name, rank in (("p50", 50), ("p95", 95), ("p99", 99))
                }
                if len(latencies) >= 20
                else "not_applicable"
            )
            status = (
                "complete"
                if counts["accepted_pairs"] == config.target_unique_pairs
                else "target_unmet"
            )
            session_wall_ms = round((time.monotonic() - started) * 1000, 3)
            metrics = {
                "schema_version": "cluster_candidate_metrics.v1",
                "status": status,
                "run_id": run_id,
                "reference_master_sha": lock["reference_master_sha"],
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "library_versions": {
                    name: _library_version(name)
                    for name in ("usearch", "numpy", "sentence-transformers")
                },
                "hardware": {
                    "system": platform.system(),
                    "machine": platform.machine(),
                    "processor": platform.processor(),
                },
                "experiment_commit_sha": _git_revision("HEAD"),
                "experiment_branch": _git_branch(),
                "input": report,
                "config": config.model_dump(),
                "counts": counts | coverage,
                "batch_latency_ms": latency_percentiles,
                "cluster_sizes": {
                    "min": min(sizes),
                    "median": float(np.median(sizes)),
                    "mean": float(np.mean(sizes)),
                    "p95": float(np.percentile(sizes, 95)),
                    "max": max(sizes),
                    "empty": sum(size == 0 for size in sizes),
                },
                "timings_ms": times
                | {
                    "total_wall": previous_wall_ms + session_wall_ms,
                    "current_session_wall": session_wall_ms,
                },
                "stage_timings_scope": "current_session" if resume else "full_run",
                "cpu_ms": round((time.process_time() - cpu_started) * 1000, 3),
                "rates_scope": "current_session" if resume else "full_run",
                "rates": {
                    "queries_per_second": counts["session_queries"]
                    / max(times["search_and_dedup"] / 1000, 1e-9),
                    "accepted_pairs_per_second": counts["session_accepted_pairs"]
                    / max(times["search_and_dedup"] / 1000, 1e-9),
                    "duplicate_rate": counts["duplicate_pairs"]
                    / max(counts["duplicate_pairs"] + counts["accepted_pairs"], 1),
                },
                "peak_rss": _peak_rss(),
                "gpu": {"status": "unavailable", "reason": "CPU-only model configuration"},
                "index_bytes": sum(
                    path.stat().st_size for path in (root / "clusters").glob("*.usearch")
                ),
            }
            with db:
                _set_state(db, "elapsed_ms", int(previous_wall_ms + session_wall_ms))
            _write_json(root / "metrics.json", metrics)
            (root / "failure.json").unlink(missing_ok=True)
            _event(root, "finish", status=status, pairs=counts["accepted_pairs"])
        db.close()
        os.rename(root, final)
        return metrics
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, RuntimeError):
        db.close()
        _write_json(
            root / "failure.json",
            {
                "status": "failed_attempt",
                "message": "Cluster candidate run failed; checkpoint retained",
                "elapsed_ms": round((time.monotonic() - started) * 1000, 3),
            },
        )
        _event(
            root,
            "failed",
            reason="cluster_candidate_run_failed",
            elapsed_ms=round((time.monotonic() - started) * 1000, 3),
        )
        raise ClusterPreflightError("Cluster candidate run failed; checkpoint retained") from None


def config_index(index_root):
    from entity_matching.semantic.index import verify_hybrid_index

    return verify_hybrid_index(index_root)[2]
