"""Checkpointed top-ten reverse retrieval for previously unsent selected queries only."""

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.catalog_roundtrip_labeling import validate_pool_labeling
from entity_matching.annotation.catalog_roundtrip_pool import PoolConfig
from entity_matching.annotation.catalog_roundtrip_source import RoundtripSource
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import digest_file, read_only


def inspect_remaining(base, policy, config):
    base = Path(base).resolve()
    batch, selection = validate_pool_labeling(base, policy, config)
    ledger = base / "teacher-run" / DB_NAME
    with closing(read_only(ledger)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Invalid source checkpoint")
        attempted = {row[0] for row in db.execute("SELECT task_id FROM attempts")}
        source_binding = json.loads(
            db.execute("SELECT value FROM binding WHERE id=1").fetchone()[0]
        )
        if (
            source_binding["batch_sha256"] != contract_sha256(batch)
            or source_binding["policy"] != policy.binding()
            or source_binding.get("call_budget") != config.sample_groups
        ):
            raise ValueError("Source teacher binding mismatch")
    if not attempted <= {task.task_id for task in batch.tasks}:
        raise ValueError("Source attempt identity mismatch")
    remaining = [task for task in batch.tasks if task.task_id not in attempted]
    if not remaining or len(attempted) + len(remaining) != config.sample_groups:
        raise ValueError("Invalid remaining call budget")
    binding = {
        "schema_version": "catalog_hard_expansion.v1",
        "source_directory": str(base),
        "source_batch_sha256": contract_sha256(batch),
        "source_ledger": digest_file(ledger),
        "source_attempts": len(attempted),
        "new_call_budget": len(remaining),
        "total_call_budget": config.sample_groups,
        "pool_directory": selection["pool_directory"],
        "pool_manifest": selection["pool_manifest"],
        "review_k": 10,
        "training_k": 5,
    }
    strata = {
        row["group_id"]: row["stratum"]
        for row in map(json.loads, (base / "selection.jsonl").read_text().splitlines())
        if row["selected"]
    }
    return batch, remaining, strata, binding


def expand_remaining(
    base,
    output,
    snapshot_directory,
    representative_directory,
    index_directory,
    base_policy,
    selection_config,
    *,
    source_factory=RoundtripSource,
    on_progress=None,
):
    output, base = Path(output).resolve(), Path(base).resolve()
    if output == base or output.is_relative_to(base):
        raise ValueError("Expanded batch needs a separate directory")
    with exclusive_run(base / "teacher-run"), exclusive_run(output):
        batch, remaining, strata, binding = inspect_remaining(base, base_policy, selection_config)
        pool_manifest = json.loads((Path(binding["pool_directory"]) / "manifest.json").read_bytes())
        pool_config = PoolConfig.model_validate_json(json.dumps(pool_manifest["binding"]["config"]))
        with closing(sqlite3.connect(output / "retrieval.sqlite3")) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE IF NOT EXISTS binding(id INTEGER PRIMARY KEY,payload TEXT)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS hits(task_id TEXT PRIMARY KEY,stratum TEXT,payload TEXT)"
            )
            with db:
                db.execute(
                    "INSERT OR IGNORE INTO binding VALUES (1,?)",
                    (json.dumps(binding, sort_keys=True),),
                )
            if (
                json.loads(db.execute("SELECT payload FROM binding WHERE id=1").fetchone()[0])
                != binding
            ):
                raise ValueError("Expansion checkpoint binding changed")
            done = {row[0] for row in db.execute("SELECT task_id FROM hits")}
            if not done <= {task.task_id for task in remaining}:
                raise ValueError("Expansion contains an unrelated task")
            started, last = time.monotonic(), 0

            def emit(phase, force=False):
                nonlocal last
                now = time.monotonic()
                if not force and now - last < 30:
                    return
                last = now
                report = {
                    "phase": phase,
                    "target_queries": len(remaining),
                    "completed_queries": len(done),
                    "source_attempts": binding["source_attempts"],
                    "review_candidates": 10,
                    "api_calls": 0,
                    "elapsed_seconds": round(now - started, 1),
                }
                partial = output / "retrieval-progress.partial.json"
                partial.write_text(json.dumps(report), encoding="utf-8")
                partial.replace(output / "retrieval-progress.json")
                if on_progress:
                    on_progress(report)

            emit("loading_reference", True)
            if len(done) < len(remaining):
                with closing(
                    source_factory(
                        representative_directory, snapshot_directory, index_directory, pool_config
                    )
                ) as source:
                    if source.binding != pool_manifest["binding"]["binding"]:
                        raise ValueError("Retrieval source differs from sealed pool")
                    catalog = {entry.canonical_id: entry for entry in batch.catalog}
                    if any(
                        catalog[seed["entry"].canonical_id] != seed["entry"]
                        for seed in source.seeds
                    ):
                        raise ValueError("Catalog evidence changed before expansion")
                    for task in remaining:
                        if task.task_id in done:
                            continue
                        hits = source.reverse(task.query, top_k=10)
                        codes = [hit["canonical_id"] for hit in hits]
                        if (
                            len(codes) != 10
                            or len(set(codes)) != 10
                            or any(
                                code not in catalog
                                or catalog[code].record.scope_id == task.query.record.scope_id
                                for code in codes
                            )
                        ):
                            raise ValueError("Cannot produce ten distinct cross-scope candidates")
                        with db:
                            db.execute(
                                "INSERT INTO hits VALUES (?,?,?)",
                                (
                                    task.task_id,
                                    json.dumps(strata[task.task_id]),
                                    json.dumps(hits, ensure_ascii=False),
                                ),
                            )
                        done.add(task.task_id)
                        emit("expanding_reverse_top10")
            emit("expanded", True)
            (output / "expansion.json").write_text(json.dumps(binding, indent=2), encoding="utf-8")
    return binding
