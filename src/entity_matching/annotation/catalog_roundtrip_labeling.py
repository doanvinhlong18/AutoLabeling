"""Select source-bound teacher tasks from a sealed pool, without rerunning retrieval."""

import hashlib
import json
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.catalog_choice import (
    CatalogEntry,
    ChoiceBatch,
    ChoiceTask,
    SourceRecord,
)
from entity_matching.annotation.contracts import AnnotationContract, contract_sha256
from entity_matching.catalog.source import digest_file, encoded, read_only


class PoolLabelingConfig(AnnotationContract):
    schema_version: Literal["catalog_roundtrip_labeling.v1"]
    required_pool_groups: int = Field(ge=1, le=100000)
    sample_groups: int = Field(ge=1, le=10000)
    seed: int = 20261121
    allocation: Literal["proportional_strata_without_replacement.v1"]
    concurrency: int = Field(default=20, ge=1, le=20)
    max_output_tokens: int = Field(default=16384, ge=256, le=16384)

    @model_validator(mode="after")
    def check_size(self):
        if self.sample_groups > self.required_pool_groups:
            raise ValueError("Sample exceeds sealed pool")
        return self


def _release(pool_directory, snapshot_directory, config):
    root = Path(pool_directory)
    manifest = json.loads((root / "manifest.json").read_bytes())
    summary = manifest["summary"]
    if (
        manifest["schema_version"] != "catalog_roundtrip_manifest.v1"
        or manifest["status"] != "complete"
        or summary["clean_groups"] != config.required_pool_groups
        or summary["clean_pairs"] != config.required_pool_groups * 5
        or summary["catalog_processed"] != summary["catalog_total"]
        or set(manifest["artifacts"]) != {"pool_groups.jsonl", "pool_pairs.jsonl", "issues.jsonl"}
    ):
        raise ValueError("Complete pool release required")
    for name in ("pool_groups.jsonl", "pool_pairs.jsonl", "issues.jsonl"):
        if digest_file(root / name) != manifest["artifacts"][name]:
            raise ValueError("Pool release artifact changed")
    source = manifest["binding"]["binding"]
    snapshot = Path(snapshot_directory) / "manifest.json"
    if digest_file(snapshot) != source["snapshot"]:
        raise ValueError("Pool snapshot binding failed")
    snapshot_id = json.loads(snapshot.read_bytes())["snapshot_id"]
    with closing(read_only(root / "pool.sqlite3")) as db:
        if (
            db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
            or json.loads(db.execute("SELECT value FROM meta WHERE key='binding'").fetchone()[0])
            != manifest["binding"]
            or db.execute("SELECT count(*) FROM seeds WHERE status!='done'").fetchone()[0]
            or db.execute("SELECT count(*) FROM raw_queries WHERE status='ready'").fetchone()[0]
            != config.required_pool_groups
        ):
            raise ValueError("Pool checkpoint does not match release")
        catalog = tuple(
            CatalogEntry.model_validate_json(row[0])
            for row in db.execute("SELECT source FROM seeds ORDER BY id")
        )
    if len(catalog) != summary["catalog_total"]:
        raise ValueError("Incomplete catalog evidence")
    return manifest, snapshot_id, catalog


def _quotas(populations, count):
    if count < len(populations):
        raise ValueError("Sample cannot cover every available stratum")
    # Give each stratum one task, then allocate the remaining capacity proportionally.
    remaining = count - len(populations)
    capacity = sum(value - 1 for value in populations.values())
    quotas = {key: 1 for key in populations}
    if not remaining:
        return quotas
    remainders = []
    for key, value in populations.items():
        base, remainder = divmod(remaining * (value - 1), capacity)
        quotas[key] += base
        remainders.append((-remainder, key))
    for _, key in sorted(remainders)[: count - sum(quotas.values())]:
        quotas[key] += 1
    return quotas


def _checked_group(payload, catalog):
    if (
        payload["schema_version"] != "catalog_roundtrip_group.v1"
        or payload["label_status"] != "unlabeled"
        or payload["answer"] is not None
        or payload["none_option"] != "NONE"
        or len(payload["candidates"]) != 5
        or not payload["origin_canonical_ids"]
    ):
        raise ValueError("Expected an unlabeled five-candidate group")
    query = SourceRecord.model_validate(payload["query"])
    candidates = payload["candidates"]
    codes = [row["canonical_id"] for row in candidates]
    if len(set(codes)) != 5 or [row["rank"] for row in candidates] != [1, 2, 3, 4, 5]:
        raise ValueError("Invalid candidate identity or order")
    for row in candidates:
        entry = catalog.get(row["canonical_id"])
        if (
            entry is None
            or entry.record.model_dump(mode="json") != row["record"]
            or entry.fields != row["fields"]
            or entry.record.scope_id == query.record.scope_id
        ):
            raise ValueError("Candidate evidence disagrees with sealed catalog")
    if not set(payload["origin_canonical_ids"]) <= catalog.keys():
        raise ValueError("Unknown origin identity")
    expected = hashlib.sha256(encoded(query.record.model_dump(mode="json"))).hexdigest()[:24]
    if payload["group_id"] != expected:
        raise ValueError("Group identity binding failed")
    return query, tuple(codes)


def prepare_pool_labeling(pool_directory, output, snapshot_directory, policy, config):
    """Keep the pool immutable; publish a separate selection ledger and teacher batch."""
    from entity_matching.annotation.catalog_choice_commands import _write_new
    from entity_matching.annotation.labeling_pipeline import exclusive_run

    root, destination = Path(pool_directory).resolve(), Path(output).resolve()
    if destination == root or destination.is_relative_to(root):
        raise ValueError("Labeling needs a separate output directory")
    manifest, snapshot_id, entries = _release(root, snapshot_directory, config)
    pool_pin = digest_file(root / "manifest.json")
    catalog = {entry.canonical_id: entry for entry in entries}
    catalog_sources = {entry.record.entity_id for entry in entries}
    strata, identities, queries, inputs = defaultdict(list), set(), set(), set()
    with (root / "pool_groups.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            group = json.loads(line)
            query, codes = _checked_group(group, catalog)
            identity, query_id = group["group_id"], query.record.entity_id
            fingerprint = hashlib.sha256(
                encoded(
                    [
                        query.record.scope_id,
                        query.fields,
                        [(code, catalog[code].fields) for code in codes],
                    ]
                )
            ).hexdigest()
            if (
                identity in identities
                or query_id in queries
                or query_id in catalog_sources
                or fingerprint in inputs
            ):
                raise ValueError("Duplicate or reference-source query in pool")
            identities.add(identity)
            queries.add(query_id)
            inputs.add(fingerprint)
            stratum = json.dumps(group["stratum"], sort_keys=True)
            priority = hashlib.sha256(encoded([config.seed, identity])).hexdigest()
            strata[stratum].append((priority, identity))
    if len(identities) != config.required_pool_groups:
        raise ValueError("Pool group count mismatch")
    quotas = _quotas({key: len(values) for key, values in strata.items()}, config.sample_groups)
    selected = {
        identity for key, values in strata.items() for _, identity in sorted(values)[: quotas[key]]
    }
    tasks, selection = [], []
    with (root / "pool_groups.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            group = json.loads(line)
            identity = group["group_id"]
            stratum = json.dumps(group["stratum"], sort_keys=True)
            assigned = identity in selected
            selection.append(
                {
                    "group_id": identity,
                    "stratum": group["stratum"],
                    "selected": assigned,
                    "inclusion_probability_within_pool_stratum": quotas[stratum]
                    / len(strata[stratum]),
                }
            )
            if assigned:
                tasks.append(
                    ChoiceTask(
                        task_id=identity,
                        query=SourceRecord.model_validate(group["query"]),
                        candidate_ids=tuple(row["canonical_id"] for row in group["candidates"]),
                    )
                )
    if (
        len(tasks) != config.sample_groups
        or digest_file(root / "pool_groups.jsonl") != manifest["artifacts"]["pool_groups.jsonl"]
    ):
        raise ValueError("Pool changed while selecting tasks")
    batch = ChoiceBatch(
        schema_version="catalog_choice_batch.v2",
        catalog_snapshot_id=snapshot_id,
        source_snapshot_id=snapshot_id,
        retrieval_run_id="roundtrip_pool_selection.v1." + pool_pin["sha256"][:16],
        identity_policy_version=policy.identity_policy_version,
        purpose="development",
        catalog=entries,
        tasks=tuple(tasks),
        catalog_identity_verified=False,
    )
    with exclusive_run(destination):
        if any(
            (destination / name).exists()
            for name in ("batch.json", "selection.jsonl", "selection-manifest.json", "ready.json")
        ):
            raise ValueError("Selection output must be fresh")
        _write_new(destination / "batch.json", batch.model_dump_json(indent=2) + "\n")
        _write_new(
            destination / "selection.jsonl", "".join(json.dumps(row) + "\n" for row in selection)
        )
        provenance = {
            "schema_version": "catalog_roundtrip_labeling_selection.v1",
            "pool_directory": str(root),
            "pool_manifest": pool_pin,
            "pool_groups": manifest["artifacts"]["pool_groups.jsonl"],
            "config": config.model_dump(mode="json"),
            "policy_sha256": contract_sha256(policy),
            "batch_sha256": contract_sha256(batch),
            "batch_file": digest_file(destination / "batch.json"),
            "selection_file": digest_file(destination / "selection.jsonl"),
            "selected_groups": len(tasks),
            "unselected_groups": len(identities) - len(tasks),
            "strata": len(strata),
            "sampling_frame": "retrieval_enriched_clean_pool",
            "raw_population_inclusion_probability": None,
            "api_calls": 0,
        }
        _write_new(destination / "selection-manifest.json", json.dumps(provenance, indent=2) + "\n")
        _write_new(
            destination / "ready.json",
            json.dumps(
                {"batch_sha256": contract_sha256(batch), "tasks": len(tasks), "api_calls": 0}
            )
            + "\n",
        )
    return provenance


def validate_pool_labeling(directory, policy, config):
    root = Path(directory)
    selection = json.loads((root / "selection-manifest.json").read_bytes())
    batch = ChoiceBatch.model_validate_json((root / "batch.json").read_bytes())
    ready = json.loads((root / "ready.json").read_bytes())
    source = Path(selection["pool_directory"])
    if (
        selection["schema_version"] != "catalog_roundtrip_labeling_selection.v1"
        or selection["config"] != config.model_dump(mode="json")
        or selection["policy_sha256"] != contract_sha256(policy)
        or selection["batch_sha256"] != contract_sha256(batch)
        or selection["batch_file"] != digest_file(root / "batch.json")
        or selection["selection_file"] != digest_file(root / "selection.jsonl")
        or selection["pool_manifest"] != digest_file(source / "manifest.json")
        or selection["pool_groups"] != digest_file(source / "pool_groups.jsonl")
        or len(batch.tasks) != config.sample_groups
        or ready
        != {"batch_sha256": contract_sha256(batch), "tasks": config.sample_groups, "api_calls": 0}
        or any(len(task.candidate_ids) != 5 for task in batch.tasks)
    ):
        raise ValueError("Pool labeling selection binding failed")
    return batch, selection
