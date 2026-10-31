"""Immutable train-job preparation/preflight. No provider or credential access."""

import json
import os
import random
from pathlib import Path

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_contracts import LabelingBatch
from entity_matching.annotation.labeling_decision_policy import (
    decision_batch,
    validate_decision_batch,
)
from entity_matching.annotation.labeling_job_contracts import parse_labeling_job_config
from entity_matching.annotation.labeling_pipeline import (
    LabelingPipelineError,
    _workset_anchor,
    implementation_sha256,
    validate_protocol,
)
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.pipeline import write_json


def _validate_items(items, config):
    if len(items) != config.expected_pairs:
        raise ValueError("Job pair count differs from configuration")
    pairs, ids, records = set(), set(), {}
    context = None
    for item in items:
        item = PreparedWorkItem.model_validate_json(item.model_dump_json())
        if item.purpose != "train" or item.review_lane != "assisted_review":
            raise ValueError("Job only accepts the train review lane")
        current = (item.pair.candidate_snapshot_id, item.pair.retrieval_policy_version)
        if context is None:
            context = current
        if current != context:
            raise ValueError("Job snapshot or retrieval policy differs across pairs")
        identity = (item.pair.left.entity_id, item.pair.right.entity_id)
        if identity in pairs or item.pair.pair_id in ids:
            raise ValueError("Repeated job pair")
        pairs.add(identity)
        ids.add(item.pair.pair_id)
        for ref in (item.pair.left, item.pair.right):
            if records.setdefault(ref.entity_id, ref) != ref:
                raise ValueError("Job source record drift")


def _source_membership(items, template, source_workset):
    if template.data_kind != "business":
        return
    if source_workset is None:
        raise ValueError("Business job requires the pinned train workset")
    _workset_anchor(source_workset, template.source_workset_manifest_sha256)
    available = [
        PreparedWorkItem.model_validate_json(line)
        for line in (Path(source_workset) / "train.jsonl").read_bytes().splitlines()
    ]
    # Production job is the whole locked train frame. Pilots use max_new_pairs,
    # not a second independently billed selection or a silent split change.
    if sorted(contract_sha256(i) for i in items) != sorted(contract_sha256(i) for i in available):
        raise ValueError("Job differs from the locked train frame")


def write_labeling_job(output, items, template, config, *, source_workset=None):
    try:
        config = parse_labeling_job_config(config.model_dump_json())
        template = LabelingBatch.model_validate_json(template.model_dump_json())
        validate_protocol(config.labeler)
        items = tuple(items)
        _validate_items(items, config)
        _source_membership(items, template, source_workset)
        if config.labeler.provider == "fixture" and template.data_kind != "fabricated":
            raise ValueError("Fixture jobs need fabricated sources")
        root = Path(output).resolve()
        partial = root.with_name(root.name + ".partial")
        if root.exists() or partial.exists() or root.name.endswith(".partial"):
            raise ValueError("Job output already exists")
        if source_workset is not None:
            source = Path(source_workset).resolve()
            if source == root or source in root.parents or root in source.parents:
                raise ValueError("Job output overlaps source")
        ordered = list(items)
        random.Random(config.seed).shuffle(ordered)
        partial.mkdir(parents=True)
        (partial / "batches").mkdir()
        write_json(partial / "config.json", config.model_dump(mode="json"))
        entries = []
        for offset in range(0, len(ordered), config.batch_size):
            name = f"batch-{len(entries):05d}"
            batch = decision_batch(
                template.model_copy(
                    update={
                        "items": tuple(ordered[offset : offset + config.batch_size]),
                    }
                ),
                config.labeler,
            )
            filename = "batches/" + name + ".json"
            write_json(partial / filename, batch.model_dump(mode="json"))
            entries.append(
                {
                    "id": name,
                    "file": filename,
                    "artifact": digest_file(partial / filename),
                    "batch_sha256": contract_sha256(batch),
                    "ordered_items": [contract_sha256(i) for i in batch.items],
                }
            )
        manifest = {
            "schema_version": "candidate_labeling_job.v1",
            "implementation_sha256": implementation_sha256(),
            "config_artifact": digest_file(partial / "config.json"),
            "config_sha256": contract_sha256(config),
            "source_workset": str(Path(source_workset).resolve()) if source_workset else None,
            "batches": entries,
            "pairs": len(ordered),
            "ordered_items_sha256": text_sha256(json.dumps([contract_sha256(i) for i in ordered])),
            "api_calls": 0,
            "status": "OFFLINE_PREPARED_NOT_SCALE_APPROVED",
        }
        write_json(partial / "manifest.json", manifest)
        os.rename(partial, root)
        return {
            "pairs": len(ordered),
            "batches": len(entries),
            "api_calls": 0,
            "manifest_sha256": digest_file(root / "manifest.json")["sha256"],
        }
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Labeling job preparation failed") from None


def _load_labeling_job(root, expected_manifest_sha256, *, implementation_pin):
    try:
        root = Path(root).resolve()
        if digest_file(root / "manifest.json")["sha256"] != expected_manifest_sha256:
            raise ValueError
        manifest = json.loads((root / "manifest.json").read_bytes())
        if (
            manifest["schema_version"] != "candidate_labeling_job.v1"
            or manifest["implementation_sha256"] != implementation_pin
            or digest_file(root / "config.json") != manifest["config_artifact"]
        ):
            raise ValueError
        config = parse_labeling_job_config((root / "config.json").read_bytes())
        if contract_sha256(config) != manifest["config_sha256"]:
            raise ValueError
        validate_protocol(config.labeler)
        batches, items = [], []
        if (root / "batches").resolve().parent != root:
            raise ValueError
        for index, entry in enumerate(manifest["batches"]):
            name = f"batch-{index:05d}"
            filename = "batches/" + name + ".json"
            if entry["id"] != name or entry["file"] != filename:
                raise ValueError
            path = root / filename
            if (
                path.resolve().parent != (root / "batches").resolve()
                or digest_file(path) != entry["artifact"]
            ):
                raise ValueError
            batch = LabelingBatch.model_validate_json(path.read_bytes())
            validate_decision_batch(batch, config.labeler)
            if (
                contract_sha256(batch) != entry["batch_sha256"]
                or [contract_sha256(i) for i in batch.items] != entry["ordered_items"]
                or not 1 <= len(batch.items) <= config.batch_size
                or (index < len(manifest["batches"]) - 1 and len(batch.items) != config.batch_size)
            ):
                raise ValueError
            if batches and any(
                getattr(batch, k) != getattr(batches[0], k)
                for k in (
                    "data_kind",
                    "source_workset_manifest_sha256",
                    "policy",
                    "extractor",
                    "attribute_rules_sha256",
                    "guideline",
                )
            ):
                raise ValueError
            if config.labeler.provider == "fixture" and batch.data_kind != "fabricated":
                raise ValueError
            batches.append(batch)
            items.extend(batch.items)
        if not batches or manifest["pairs"] != config.expected_pairs:
            raise ValueError
        _validate_items(items, config)
        if (
            text_sha256(json.dumps([contract_sha256(i) for i in items]))
            != manifest["ordered_items_sha256"]
        ):
            raise ValueError
        _source_membership(items, batches[0], manifest["source_workset"])
        return config, tuple(batches), manifest
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise LabelingPipelineError("Labeling job validation failed") from None


def load_labeling_job(root, expected_manifest_sha256):
    return _load_labeling_job(
        root, expected_manifest_sha256, implementation_pin=implementation_sha256()
    )
