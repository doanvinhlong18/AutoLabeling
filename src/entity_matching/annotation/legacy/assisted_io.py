"""Immutable development run bundles and an independent digest-pinned loader."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.assisted_contracts import (
    AssistedConfig,
    AssistedError,
    AssistedInput,
    AssistedPacket,
    AssistedResult,
    ExecutionPermit,
    checked,
)
from entity_matching.annotation.contracts import (
    AnnotationContract,
    ReleaseArtifact,
    VersionedReference,
    contract_sha256,
)
from entity_matching.annotation.legacy.assisted_evaluation import (
    AssistedReference,
    evaluate_assisted,
)
from entity_matching.annotation.legacy.assisted_runtime import (
    PROMPT_VERSION,
    encoded,
    run_assisted_pair,
    validate_execution,
)
from entity_matching.catalog.pipeline import code_digest


class AssistedBatch(AnnotationContract):
    schema_version: Literal["assisted_batch.v1"] = "assisted_batch.v1"
    inputs: tuple[AssistedInput, ...] = Field(min_length=1, max_length=50, repr=False)

    @model_validator(mode="after")
    def consistent(self):
        context = self.inputs[0].context
        seen, records, evidence = set(), {}, {}
        for item in self.inputs:
            pair = (item.task.pair.left.entity_id, item.task.pair.right.entity_id)
            if item.context != context or item.task.task_id in seen or pair in seen:
                raise ValueError("Batch repeats a task/pair or mixes contexts")
            seen.update((item.task.task_id, pair))
            for record in (item.task.pair.left, item.task.pair.right):
                if records.setdefault(record.entity_id, record) != record:
                    raise ValueError("Batch record lineage drift")
            for proof in item.evidence:
                key = proof.reference.entity_id, proof.reference.field
                value = proof.reference.record_sha256, proof.reference.status, proof.value
                if evidence.setdefault(key, value) != value:
                    raise ValueError("Batch evidence values are inconsistent")
        if len({i.data_kind for i in self.inputs}) != 1:
            raise ValueError("Batch cannot mix fabricated and business data")
        return self


def _digest(data):
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def _bytes(value):
    if isinstance(value, AnnotationContract):
        value = value.model_dump(mode="json")
    return encoded(value) + b"\n"


BASE_FILES = {"inputs.json", "config.json", "results.json", "report.json"}
PACKET_FILES = {f"reviewer-{i:02d}.{ext}" for i in (1, 2) for ext in ("json", "html")}


def publish_assisted_run(
    output: Path,
    batch: AssistedBatch,
    config: AssistedConfig,
    provider,
    *,
    permits: tuple[ExecutionPermit, ...] = (),
    reference: AssistedReference | None = None,
    reviewers=("reviewer-01", "reviewer-02"),
):
    """Fresh-run only. Stale locks/partials are refused; no silent paid-call resume."""
    lock = None
    try:
        batch, config = checked(batch), checked(config)
        if len(reviewers) != 2 or len(set(reviewers)) != 2:
            raise ValueError("Two distinct reviewer assignments are required")
        # Validate even names on Windows that ordinary Path checks accept.
        target = Path(output).absolute()
        ReleaseArtifact(
            role="judgments", relative_path=target.name, digest={"sha256": "0" * 64, "bytes": 0}
        )
        partial = target.with_name(target.name + ".partial")
        if (
            target.exists()
            or partial.exists()
            or any(p.casefold().endswith(".partial") for p in target.parts)
        ):
            raise ValueError("Output must be fresh and complete")
        if config.provider != provider.name:
            raise ValueError("Provider mismatch")
        if config.provider != "scripted" and len(permits) != len(batch.inputs):
            raise ValueError("An explicit permit is required for every model input")
        if reference is not None:
            reference = checked(reference)
            if reference.context_sha256 != contract_sha256(batch.inputs[0].context):
                raise ValueError("Reference context mismatch")
            if not {j.input_sha256 for j in reference.judgments} <= {
                contract_sha256(i) for i in batch.inputs
            } or (
                reference.origin == "fabricated_expected"
                and batch.inputs[0].data_kind != "fabricated"
            ):
                raise ValueError("Reference scope mismatch")
        for index, item in enumerate(batch.inputs):
            validate_execution(item, config, provider, permit=permits[index] if permits else None)
        implementation = code_digest()
        # Reference is coordinator-side only; never passed to provider/controller.
        lock = target.with_name(target.name + ".lock")
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.close(fd)
        partial.mkdir()
        results = []
        cap = config.max_run_cost_usd
        spent = 0
        for index, item in enumerate(batch.inputs):
            # Reserve a full pair cap before starting it. Per-pair controller enforces calls.
            if spent + config.max_cost_usd > cap:
                raise AssistedError("Run budget cannot reserve another complete pair")
            result = run_assisted_pair(
                item, config, provider, permit=permits[index] if permits else None
            )
            results.append(result)
            spent += result.accounted_cost_usd
            # Preserve finished pair results after interruption, but never auto-replay paid calls.
            (partial / f"checkpoint-{index:03d}.json").write_bytes(_bytes(result))
        report = evaluate_assisted(batch.inputs, results, reference=reference)
        ready = [
            (item, result)
            for item, result in zip(batch.inputs, results, strict=True)
            if result.status == "review_ready"
        ]
        contents = {
            "inputs.json": _bytes(batch),
            "config.json": _bytes(config),
            "results.json": _bytes([r.model_dump(mode="json") for r in results]),
            "report.json": _bytes(report),
        }
        if reference is not None:
            contents["reference.json"] = _bytes(reference)
        if ready:
            from entity_matching.annotation.assisted_form import render_assisted_form

            created = datetime.now(UTC)
            for index, reviewer in enumerate(reviewers, 1):
                packet = AssistedPacket(
                    reviewer_id=reviewer,
                    created_at=created,
                    inputs=tuple(i for i, _ in ready),
                    results=tuple(r for _, r in ready),
                )
                contents[f"reviewer-{index:02d}.json"] = _bytes(packet)
                contents[f"reviewer-{index:02d}.html"] = render_assisted_form(packet).encode()
        for name, data in contents.items():
            (partial / name).write_bytes(data)
        # Keep checkpoints until aggregate artifacts have been written successfully.
        for index in range(len(results)):
            (partial / f"checkpoint-{index:03d}.json").unlink()
        manifest = {
            "schema_version": "assisted_development_run.v1",
            "status": "complete",
            "purpose": "development",
            "batch_sha256": contract_sha256(batch),
            "config_sha256": contract_sha256(config),
            "code_sha256": implementation,
            "prompt_version": PROMPT_VERSION,
            "artifacts": {name: _digest(data) for name, data in contents.items()},
        }
        if code_digest() != implementation:
            raise ValueError("Implementation changed during model run")
        (partial / "manifest.json").write_bytes(_bytes(manifest))
        if target.exists():
            raise ValueError("Output appeared during run")
        os.rename(partial, target)
        return {
            k: report[k]
            for k in (
                "input_pairs",
                "review_ready",
                "failed",
                "model_calls",
                "tool_calls",
                "quality_status",
                "gold_release",
            )
        } | {"status": "complete", "manifest_sha256": _digest(_bytes(manifest))["sha256"]}
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        raise AssistedError("Assisted run failed; existing outputs are not overwritten") from None
    finally:
        # A failed acquisition must never remove another process's lock.
        if lock is not None and "fd" in locals():
            lock.unlink(missing_ok=True)


def load_assisted_run(directory: Path, *, expected_manifest_sha256: str):
    try:
        root = Path(directory).resolve(strict=True)
        if any(part.casefold().endswith(".partial") for part in root.parts):
            raise ValueError("Partial run")

        def read(name):
            path = root / name
            if (
                path.resolve(strict=True).parent != root
                or not path.is_file()
                or path.stat().st_size > 64 * 1024 * 1024
            ):
                raise ValueError("Artifact is not confined or exceeds size limit")
            return path.read_bytes()

        raw_manifest = read("manifest.json")
        if _digest(raw_manifest)["sha256"] != expected_manifest_sha256:
            raise ValueError("Manifest anchor mismatch")
        manifest = json.loads(raw_manifest)
        if (
            set(manifest)
            != {
                "schema_version",
                "status",
                "purpose",
                "batch_sha256",
                "config_sha256",
                "artifacts",
                "code_sha256",
                "prompt_version",
            }
            or manifest["schema_version"] != "assisted_development_run.v1"
            or manifest["status"] != "complete"
            or manifest["purpose"] != "development"
        ):
            raise ValueError("Run metadata mismatch")
        VersionedReference(version=manifest["prompt_version"], sha256=manifest["code_sha256"])
        if manifest["prompt_version"] != PROMPT_VERSION:
            raise ValueError("Unsupported prompt protocol")
        names = set(manifest["artifacts"])
        if not BASE_FILES <= names or not names <= BASE_FILES | PACKET_FILES | {"reference.json"}:
            raise ValueError("Unexpected artifact paths or roles")
        if bool(names & PACKET_FILES) and not PACKET_FILES <= names:
            raise ValueError("Reviewer artifacts incomplete")
        contents = {name: read(name) for name in names}
        if any(_digest(data) != manifest["artifacts"][name] for name, data in contents.items()):
            raise ValueError("Artifact digest mismatch")
        batch = AssistedBatch.model_validate_json(contents["inputs.json"])
        config = AssistedConfig.model_validate_json(contents["config.json"])
        results = tuple(
            AssistedResult.model_validate_json(json.dumps(row))
            for row in json.loads(contents["results.json"])
        )
        reference = (
            AssistedReference.model_validate_json(contents["reference.json"])
            if "reference.json" in contents
            else None
        )
        report = evaluate_assisted(batch.inputs, results, reference=reference)
        if (
            contract_sha256(batch) != manifest["batch_sha256"]
            or contract_sha256(config) != manifest["config_sha256"]
            or any(r.config_sha256 != contract_sha256(config) for r in results)
            or report != json.loads(contents["report.json"])
        ):
            raise ValueError("Content reconciliation failed")
        ready = [
            (i, r) for i, r in zip(batch.inputs, results, strict=True) if r.status == "review_ready"
        ]
        if bool(ready) != bool(names & PACKET_FILES):
            raise ValueError("Review readiness mismatch")
        packets = []
        for index in (1, 2) if ready else ():
            packet = AssistedPacket.model_validate_json(contents[f"reviewer-{index:02d}.json"])
            if packet.inputs != tuple(i for i, _ in ready) or packet.results != tuple(
                r for _, r in ready
            ):
                raise ValueError("Reviewer content binding failed")
            from entity_matching.annotation.assisted_form import render_assisted_form

            if contents[f"reviewer-{index:02d}.html"] not in {
                render_assisted_form(packet).encode(),
                render_assisted_form(packet, session=False).encode(),
            }:
                raise ValueError("Reviewer form binding failed")
            packets.append(packet)
        if packets and packets[0].reviewer_id == packets[1].reviewer_id:
            raise ValueError("Reviewer assignments must be distinct")
        if read("manifest.json") != raw_manifest:
            raise ValueError("Run changed during verification")
        return batch, config, results, tuple(packets), report
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError):
        raise AssistedError("Assisted run integrity verification failed") from None
