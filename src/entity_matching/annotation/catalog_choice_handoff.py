"""Read-only checks and seeded representative sampling before paid labeling."""

import hashlib
import json
import math
import random
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from entity_matching.catalog.source import digest_file, read_only

RUN_ARTIFACTS = {
    "lineage.sqlite3",
    "representatives.jsonl",
    "clusters.jsonl",
    "config.json",
    "metrics.json",
}


def _verify_artifacts(directory, artifacts):
    root = Path(directory).resolve()
    for name, expected in artifacts.items():
        path = (root / name).resolve()
        if not path.is_relative_to(root) or digest_file(path) != expected:
            raise ValueError("Artifact verification failed")


def verified_representatives(directory):
    root = Path(directory)
    manifest = json.loads((root / "manifest.json").read_bytes())
    if (
        manifest.get("schema_version") != "representative_run.v2"
        or manifest.get("status") != "complete"
        or set(manifest.get("artifacts", {})) != RUN_ARTIFACTS
    ):
        raise ValueError("Expected a complete representative run")
    _verify_artifacts(root, manifest["artifacts"])
    config = json.loads((root / "config.json").read_bytes())
    encoded = json.dumps(
        config, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    if hashlib.sha256(encoded).hexdigest() != manifest["config_sha256"]:
        raise ValueError("Representative configuration binding failed")
    with (root / "representatives.jsonl").open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    if (
        len(rows) != manifest["summary"]["representatives"]
        or len({row["input_key"] for row in rows}) != len(rows)
        or len({row["source_id"] for row in rows}) != len(rows)
        or any(
            row["run_id"] != manifest["run_id"]
            or row["snapshot_id"] != manifest["snapshot_id"]
            or not isinstance(row["scope_id"], str)
            or not row["scope_id"].strip()
            or row["label_status"] != "unlabeled"
            for row in rows
        )
    ):
        raise ValueError("Representative frame is inconsistent")
    return manifest, rows


def prepare_representative_frame(directory, limit=20, seed=20261120):
    manifest, rows = verified_representatives(directory)
    if not 1 <= limit <= len(rows):
        raise ValueError("Invalid representative sample size")
    clusters = defaultdict(list)
    for row in rows:
        clusters[row["cluster_id"]].append(row)
    rng = random.Random(seed)
    cluster_ids = sorted(clusters)
    rng.shuffle(cluster_ids)
    if limit < len(cluster_ids):
        chosen = cluster_ids[:limit]
        quotas = {cluster: 1 for cluster in chosen}
        cluster_probability = limit / len(cluster_ids)
    else:
        shares = {
            cluster: (limit - len(cluster_ids)) * len(clusters[cluster]) / len(rows)
            for cluster in cluster_ids
        }
        quotas = {
            cluster: min(len(clusters[cluster]), 1 + math.floor(shares[cluster]))
            for cluster in cluster_ids
        }
        remaining = limit - sum(quotas.values())
        order = sorted(
            cluster_ids, key=lambda cluster: -(shares[cluster] - math.floor(shares[cluster]))
        )
        while remaining:
            for cluster in order:
                if remaining and quotas[cluster] < len(clusters[cluster]):
                    quotas[cluster] += 1
                    remaining -= 1
        cluster_probability = 1
    selected = []
    with closing(read_only(Path(directory) / "lineage.sqlite3")) as db:
        for cluster, quota in quotas.items():
            members = sorted(clusters[cluster], key=lambda row: row["input_key"])
            for row in rng.sample(members, quota):
                source = db.execute(
                    "SELECT scope_id,record_sha256,input_key FROM sources WHERE entity_id=?",
                    (row["source_id"],),
                ).fetchone()
                if (
                    source is None
                    or source[0] != row["scope_id"]
                    or source[2] != row["input_key"]
                    or len(source[1]) != 64
                ):
                    raise ValueError("Representative source lineage failed")
                selected.append(
                    {
                        "representative_id": row["representative_id"],
                        "input_key": row["input_key"],
                        "stratum": cluster,
                        "sampling_probability": cluster_probability * quota / len(members),
                        "record": {
                            "entity_id": row["source_id"],
                            "scope_id": row["scope_id"],
                            "record_sha256": source[1],
                        },
                        "fields": {
                            "name": row["raw_name"],
                            **(
                                {"trusted_unit_name": row["trusted_unit_name"]}
                                if row["trusted_unit_name"]
                                else {}
                            ),
                        },
                    }
                )
    return {
        "schema_version": "catalog_choice_representative_frame.v1",
        "representative_manifest": digest_file(Path(directory) / "manifest.json"),
        "snapshot_id": manifest["snapshot_id"],
        "seed": seed,
        "sampling_method": "cluster_quota_uniform_without_replacement.v1",
        "purpose": "retrieval_seeds",
        "population": len(rows),
        "clusters": len(clusters),
        "selected": selected,
    }


def preflight_handoff(directory, snapshot_dir, index_dir):
    manifest, rows = verified_representatives(directory)
    source = manifest["source"]
    blockers = []
    snapshot = Path(snapshot_dir)
    index = Path(index_dir)
    try:
        snapshot_manifest = json.loads((snapshot / "manifest.json").read_bytes())
        if snapshot_manifest.get("status") != "complete":
            blockers.append("snapshot_incomplete")
        if digest_file(snapshot / "manifest.json")["sha256"] != source["snapshot_sha256"]:
            blockers.append("snapshot_manifest_binding")
        if snapshot_manifest.get("snapshot_id") != source["snapshot_id"]:
            blockers.append("snapshot_identity_binding")
        artifacts = snapshot_manifest["artifacts"]
        _verify_artifacts(
            snapshot,
            {name: artifacts[name] for name in ("catalog.sqlite3", "query_selection.jsonl")},
        )
        if artifacts["catalog.sqlite3"]["sha256"] != source["catalog_sha256"]:
            blockers.append("catalog_binding")
    except (OSError, ValueError, KeyError, TypeError):
        blockers.append("snapshot_artifacts_unavailable")
    try:
        index_manifest = json.loads((index / "manifest.json").read_bytes())
        if index_manifest.get("status") != "complete":
            blockers.append("index_incomplete")
        if digest_file(index / "manifest.json")["sha256"] != source["index_sha256"]:
            blockers.append("index_manifest_binding")
        _verify_artifacts(index, index_manifest["artifacts"])
        lock = json.loads((index / "lock.json").read_bytes())
        bound = lock["source_snapshot"]
        if (
            bound["snapshot_id"] != source["snapshot_id"]
            or bound["manifest_sha256"] != source["snapshot_sha256"]
            or bound["catalog_sha256"] != source["catalog_sha256"]
        ):
            blockers.append("index_source_binding")
    except (OSError, ValueError, KeyError, TypeError):
        blockers.append("index_artifacts_unavailable")
    return {
        "ready_for_retrieval": not blockers,
        "representatives": len(rows),
        "clusters": len({row["cluster_id"] for row in rows}),
        "blockers": blockers,
        "api_calls": 0,
    }
