import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.pipeline import read_snapshot
from entity_matching.representatives.contracts import RepresentativeConfig, RepresentativeError
from entity_matching.representatives.inputs import database, embed, fingerprint, ingest
from entity_matching.representatives.selection import centers_and_assignments, coverage, select
from entity_matching.representatives.telemetry import RunTelemetry
from entity_matching.semantic.contracts import HybridIndexConfig
from entity_matching.semantic.index import MODEL_DIRECTORY, verify_hybrid_index
from entity_matching.semantic.model import SentenceEncoder


def preflight(snapshot_dir, index_dir, policy, config):
    try:
        source = read_snapshot(Path(snapshot_dir))
        manifest, lock, index_config = verify_hybrid_index(Path(index_dir))
        if lock.source_snapshot != source or index_config.lexical.matching_scope != config.matching_scope:
            raise RepresentativeError("Snapshot and index scope binding differs")
        if policy.task_type != "identity_matching":
            raise RepresentativeError("Domain policy does not allow identity matching")
        with closing(read_only(Path(snapshot_dir) / "catalog.sqlite3")) as catalog:
            count, scopes, missing = catalog.execute(
                "SELECT count(*),count(DISTINCT scope_id),"
                "sum(CASE WHEN scope_id IS NULL OR trim(scope_id)='' THEN 1 ELSE 0 END)"
                " FROM records").fetchone()
            if count != manifest["summary"]["records"] or scopes < 2 or missing:
                raise RepresentativeError("Catalog count or scope is invalid")
            if config.max_records is not None and config.max_records > count:
                raise RepresentativeError("Requested sample exceeds snapshot")
        return {"snapshot_id": source.snapshot_id,
                "snapshot_sha256": source.manifest_sha256,
                "catalog_sha256": source.catalog_sha256,
                "index_sha256": digest_file(Path(index_dir) / "manifest.json")["sha256"],
                "index_model": index_config.model.model_dump(mode="json"),
                "index_metric": index_config.metric, "index_dtype": index_config.dtype,
                "records": count, "scope_count": scopes,
                "dimension": index_config.model.dimension,
                "vector_origin": "fresh_normalized_float32",
                "model_manifest_sha256": lock.model_manifest_sha256,
                "model_calls": 0}
    except RepresentativeError:
        raise
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError):
        raise RepresentativeError("Representative preflight failed") from None


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")


def _retrieval_pilot(db, index_dir, catalog_path, index_config, config):
    if not config.retrieval_queries:
        return {"status": "not_run", "unique_pairs": None, "touched_records": None}
    from entity_matching.semantic.contracts import HybridCandidateConfig
    from entity_matching.semantic.retrieval import HybridRetriever

    run_config = HybridCandidateConfig(minimum_unique_pairs=1, max_queries=config.retrieval_queries,
                                      output_k=config.retrieval_top_k)
    pairs = set()
    touched = set()
    queries = db.execute("""SELECT i.entity_id FROM selected s JOIN inputs i USING(input_key)
        ORDER BY s.cluster,s.rank LIMIT ?""", (config.retrieval_queries,))
    with HybridRetriever(index_dir, catalog_path, index_config, run_config) as retriever:
        count = 0
        for (entity,) in queries:
            result = retriever.retrieve(entity)
            count += 1
            touched.add(entity)
            for candidate in result.candidates:
                if entity != candidate.entity_id and result.query_scope_id != candidate.scope_id:
                    pairs.add(tuple(sorted((entity, candidate.entity_id))))
                    touched.add(candidate.entity_id)
    return {"status": "measured", "queries": count, "unique_pairs": len(pairs),
            "touched_records": len(touched), "pre_filter_upper_bound": count * config.retrieval_top_k,
            "scope": "global_index_cross_company"}


def _export(db, root, info, config, clusters, quotas_by_cluster, metrics, checkpoint, telemetry):
    run_id = root.name.removesuffix(".partial")
    with (root / "representatives.jsonl").open("w", encoding="utf-8") as stream:
        for row in db.execute("""SELECT s.input_key,i.entity_id,i.scope_id,i.raw_name,
            i.normalized_name,i.trusted_unit_name,s.cluster,s.reason,s.rank,i.duplicate_count
            FROM selected s JOIN inputs i USING(input_key)
            ORDER BY s.cluster,s.rank"""):
            key, entity, scope, raw, normalized, unit, cluster, reason, rank, duplicates = row
            record = {"schema_version": "representative.v2", "run_id": run_id,
                      "snapshot_id": info["snapshot_id"], "representative_id": fingerprint([run_id, key]),
                      "source_id": entity, "scope_id": scope, "input_key": key, "raw_name": raw,
                      "normalized_name": normalized, "trusted_unit_name": unit,
                      "cluster_id": cluster,
                      "selection_reason": reason, "selection_rank": rank,
                      "duplicate_count": duplicates, "label_status": "unlabeled"}
            stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    selected = dict(db.execute("SELECT cluster,count(*) FROM selected GROUP BY cluster"))
    with (root / "clusters.jsonl").open("w", encoding="utf-8") as stream:
        for row in clusters:
            row = {**row, "requested": quotas_by_cluster[row["cluster"]],
                   "selected": selected.get(row["cluster"], 0)}
            stream.write(json.dumps(row, sort_keys=True) + "\n")
    _write_json(root / "config.json", config.model_dump(mode="json"))
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.execute("PRAGMA journal_mode=DELETE")
    db.commit()
    db.close()
    telemetry.sample("export", metrics["summary"]["representatives"],
                     metrics["summary"]["representatives"], force=True)
    metrics["resources"] = telemetry.metrics()
    metrics["peak_ram_bytes"] = telemetry.peak_rss
    metrics["peak_ram_note"] = "sampled process RSS; not a continuous peak"
    _write_json(root / "metrics.json", metrics)
    files = {name: digest_file(root / name) for name in
             ("lineage.sqlite3", "representatives.jsonl", "clusters.jsonl",
              "config.json", "metrics.json")}
    _write_json(root / "manifest.json", {"schema_version": "representative_run.v2",
                "status": "complete", "run_id": run_id, "snapshot_id": info["snapshot_id"],
                "source": info, "code_sha256": checkpoint["code_sha256"],
                "policy_sha256": checkpoint["policy_sha256"],
                "config_sha256": fingerprint(config.model_dump(mode="json")),
                "artifacts": files, "summary": metrics["summary"]})


def run(snapshot_dir, index_dir, output_root, run_id, policy, config, *, resume=False,
        progress=None):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", run_id) or run_id.endswith(".partial"):
        raise RepresentativeError("Invalid run identifier")
    source = Path(snapshot_dir).resolve()
    index_dir = Path(index_dir).resolve()
    output_root = Path(output_root).resolve()
    if source == output_root or source in output_root.parents or output_root in source.parents \
            or index_dir == output_root or index_dir in output_root.parents \
            or output_root in index_dir.parents:
        raise RepresentativeError("Output overlaps immutable input")
    started = time.monotonic()
    started_at = datetime.now(UTC).isoformat()
    info = preflight(source, index_dir, policy, config)
    preflight_seconds = round(time.monotonic() - started, 3)
    index_config = HybridIndexConfig.model_validate_json(
        encoded(json.loads((index_dir / "manifest.json").read_bytes())["config"]))
    output_root.mkdir(parents=True, exist_ok=True)
    root = output_root / f"{run_id}.partial"
    if (output_root / run_id).exists() or root.exists() != resume:
        raise RepresentativeError("Run already exists or checkpoint is missing")
    code_hash = hashlib.sha256(b"".join(
        (Path(__file__).parent / name).read_bytes() for name in
        ("contracts.py", "inputs.py", "selection.py", "pipeline.py")
    )).hexdigest()
    checkpoint = {"source": info,
                  "config_sha256": fingerprint(config.model_dump(mode="json")),
                  "policy_sha256": fingerprint(policy.model_dump(mode="json")),
                  "code_sha256": code_hash}
    if not resume:
        root.mkdir()
        _write_json(root / "checkpoint.json", checkpoint)
    elif json.loads((root / "checkpoint.json").read_text(encoding="utf-8")) != checkpoint:
        raise RepresentativeError("Resume source or configuration mismatch")
    telemetry = RunTelemetry(root, progress)
    total_inputs = min(config.max_records or info["records"], info["records"])
    telemetry.sample("preflight", 1, 1, force=True)
    stages = {"preflight": preflight_seconds}
    db = database(root / "lineage.sqlite3")
    try:
        def report(stage, completed):
            if stage == "ingestion":
                total = total_inputs
            elif stage == "selection":
                total = min(config.budget, counts["unique_inputs"])
            elif stage == "clustering":
                total = counts["unique_inputs"] * config.iterations
            else:
                total = counts["unique_inputs"]
            telemetry.sample(stage, completed, total,
                             force=stage == "clustering" and completed == total)

        with closing(read_only(source / "catalog.sqlite3")) as catalog:
            began = time.monotonic()
            counts = ingest(catalog, db, config, report)
            stages["ingestion"] = round(time.monotonic() - began, 3)
            if not counts.get("unique_inputs"):
                raise RepresentativeError("No eligible names in catalog sample")
            telemetry.sample("ingestion", counts["input_rows"], total_inputs, force=True)
            began = time.monotonic()
            encoder = SentenceEncoder(index_dir / MODEL_DIRECTORY, index_config.model)
            binding = fingerprint([info["model_manifest_sha256"], info["index_model"],
                                   info["vector_origin"], config.representation,
                                   config.normalization])
            embedding = embed(db, encoder, info["dimension"], root / "embedding_cache.sqlite3",
                              binding, config.batch_size, report)
            telemetry.sample("embedding", counts["unique_inputs"], counts["unique_inputs"], force=True)
            stages["embedding"] = round(time.monotonic() - began, 3)
            began = time.monotonic()
            centers, clusters = centers_and_assignments(db, config, info["dimension"], report)
            telemetry.sample("assignment", counts["unique_inputs"], counts["unique_inputs"], force=True)
            stages["clustering"] = round(time.monotonic() - began, 3)
            began = time.monotonic()
            allocation = select(db, centers, clusters, config, info["dimension"], report)
            telemetry.sample("selection", min(config.budget, counts["unique_inputs"]),
                             min(config.budget, counts["unique_inputs"]), force=True)
            stages["selection"] = round(time.monotonic() - began, 3)
            began = time.monotonic()
            evaluation = coverage(db, config, info["dimension"])
            stages["coverage"] = round(time.monotonic() - began, 3)
            telemetry.sample("coverage", 1, 1, force=True)
            began = time.monotonic()
            retrieval = _retrieval_pilot(db, index_dir, source / "catalog.sqlite3",
                                         index_config, config)
            stages["retrieval"] = round(time.monotonic() - began, 3) if config.retrieval_queries else None
            if config.retrieval_queries:
                telemetry.sample("retrieval", config.retrieval_queries,
                                 config.retrieval_queries, force=True)
        selected = db.execute("SELECT count(*) FROM selected").fetchone()[0]
        actual = min(config.budget, counts["unique_inputs"])
        if selected != actual:
            raise RepresentativeError("Representative budget did not reconcile")
        scopes_with_representatives = db.execute(
            "SELECT count(DISTINCT i.scope_id) FROM selected s JOIN inputs i USING(input_key)"
        ).fetchone()[0]
        summary = {"input_rows": counts["input_rows"], "unique_inputs": counts["unique_inputs"],
                   "duplicate_rows": counts["duplicate_rows"], "rejected_rows": counts["rejected_rows"],
                   "long_names": counts.get("long_names", 0),
                   "rejection_reasons": {reason: counts.get(reason, 0)
                                         for reason in ("empty_name", "invalid_text")},
                   "clusters_nonempty": len(clusters), "scopes_with_representatives":
                   scopes_with_representatives, "clusters_unrepresented":
                   sum(not allocation[row["cluster"]] for row in clusters),
                   "budget_requested": config.budget, "budget_effective": actual,
                   "representatives": selected, "retrieval": retrieval}
        metrics = {"schema_version": "representative_metrics.v2", "snapshot_id": info["snapshot_id"],
                   "run_id": run_id, "started_at": started_at,
                   "environment": {"python": os.sys.version.split()[0], "numpy": np.__version__},
                   "model": info["index_model"], "metric": "cosine_on_fresh_normalized_float32_vectors",
                   "config": config.model_dump(mode="json"), "stages_seconds": stages,
                   "embedding": embedding, "coverage": evaluation,
                   "clustering": {
                       "method": "full_spherical_kmeans.v1" if config.fit_sample_size is None
                       else "sampled_spherical_kmeans.v1",
                       "fit_vectors": counts["unique_inputs"] if config.fit_sample_size is None
                       else min(config.fit_sample_size, counts["unique_inputs"]),
                       "iterations": config.iterations, "batch_size": config.batch_size},
                   "cluster_sizes": {"min": min(row["size"] for row in clusters),
                                     "median": float(np.median([row["size"] for row in clusters])),
                                     "p90": float(np.percentile(
                                         [row["size"] for row in clusters], 90)),
                                     "max": max(row["size"] for row in clusters)},
                   "throughput_per_second": {
                       stage: round(value / stages[stage], 2) if stages[stage] else None
                       for stage, value in (("ingestion", counts["input_rows"]),
                                            ("embedding", counts["unique_inputs"]),
                                            ("clustering", counts["unique_inputs"]),
                                            ("selection", selected))},
                   "summary": summary, "total_seconds_before_export":
                   round(time.monotonic() - started, 3), "peak_ram_bytes": None,
                   "peak_ram_note": "sampled process RSS; not a continuous peak"}
        _export(db, root, info, config, clusters, allocation, metrics, checkpoint, telemetry)
        os.rename(root, output_root / run_id)
        return {"status": "complete", "run_id": run_id, "summary": summary,
                "coverage": evaluation, "stages_seconds": stages,
                "total_seconds": round(time.monotonic() - started, 3)}
    finally:
        try:
            db.close()
        except sqlite3.Error:
            pass


def verify_run(directory):
    root = Path(directory).resolve()
    try:
        manifest = json.loads((root / "manifest.json").read_bytes())
        if manifest.get("schema_version") != "representative_run.v2" or \
                manifest.get("status") != "complete":
            raise RepresentativeError("Run is not complete")
        artifacts = manifest["artifacts"]
        expected = {"lineage.sqlite3", "representatives.jsonl", "clusters.jsonl",
                    "config.json", "metrics.json"}
        if set(artifacts) != expected:
            raise RepresentativeError("Run artifact set is invalid")
        for name in expected:
            if digest_file(root / name) != artifacts[name]:
                raise RepresentativeError("Run artifact checksum mismatch")
        config = RepresentativeConfig.model_validate_json((root / "config.json").read_bytes())
        if fingerprint(config.model_dump(mode="json")) != manifest["config_sha256"]:
            raise RepresentativeError("Run configuration mismatch")
        with closing(read_only(root / "lineage.sqlite3")) as db:
            selected = db.execute("SELECT count(*) FROM selected").fetchone()[0]
            sources = db.execute("SELECT count(*) FROM sources").fetchone()[0]
            if selected != manifest["summary"]["representatives"] or \
                    sources != manifest["summary"]["input_rows"]:
                raise RepresentativeError("Run lineage does not reconcile")
        return manifest["summary"]
    except RepresentativeError:
        raise
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise RepresentativeError("Cannot verify representative run") from None


def representative_query_ids(directory):
    verify_run(directory)
    root = Path(directory).resolve()
    with (root / "representatives.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)["source_id"]
