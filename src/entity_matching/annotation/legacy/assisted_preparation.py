"""Read-only bridge from verified calibration evidence into a NEW assisted protocol."""

import hashlib
import json
import os
from pathlib import Path
from typing import Literal

from entity_matching.annotation.assisted_contracts import (
    AssistedConfig,
    AssistedError,
    AssistedInput,
    ExecutionPermit,
    checked,
)
from entity_matching.annotation.calibration_packets import (
    CalibrationProtocol,
    DisplayRecord,
    load_calibration_release,
)
from entity_matching.annotation.contracts import (
    AnnotationContract,
    VersionedReference,
    contract_sha256,
)
from entity_matching.annotation.handoff import inspect_handoff
from entity_matching.annotation.legacy.assisted_io import AssistedBatch, _bytes, _digest
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank


class AssistedPreparationApproval(AnnotationContract):
    schema_version: Literal["assisted_preparation_approval.v1"] = "assisted_preparation_approval.v1"
    protocol_version: Nonblank
    approval_scope: Literal["llm_annotation_agent_review_human_final_development"]
    approved_by: Nonblank
    approval_reference: Nonblank
    calibration_manifest_sha256: Sha256
    config_sha256: Sha256
    allowed_fields: tuple[Literal["raw.name"], Literal["trusted_unit_name"]]


def prepare_assisted_inputs(
    snapshot: Path,
    lexical_run: Path,
    calibration: Path,
    output: Path,
    calibration_protocol: CalibrationProtocol,
    config: AssistedConfig,
    approval: AssistedPreparationApproval,
    *,
    guideline_path: Path,
):
    """Coordinator asserts actual model/data authority; typed strings alone are not approval."""
    try:
        config, approval = checked(config), checked(approval)
        calibration_protocol = checked(calibration_protocol)
        if config.provider not in {
            "deepseek",
            "ollama",
            "hhtech",
        } or approval.config_sha256 != contract_sha256(config):
            raise ValueError("Assisted preparation config mismatch")
        if approval.approval_reference == calibration_protocol.approval_reference:
            raise ValueError("Blind calibration approval cannot silently authorize model egress")
        target = output.absolute()
        partial = target.with_name(target.name + ".partial")
        sources = [p.resolve(strict=True) for p in (snapshot, lexical_run, calibration)]
        if target.exists() or partial.exists() or target.name.casefold().endswith(".partial"):
            raise ValueError("Preparation output is not fresh")
        if any(
            target.resolve().is_relative_to(p) or p.is_relative_to(target.resolve())
            for p in sources
        ):
            raise ValueError("Preparation cannot overlap source artifacts")
        before = digest_file(calibration / "manifest.json")["sha256"]
        if before != approval.calibration_manifest_sha256:
            raise ValueError("Calibration manifest anchor mismatch")
        handoff = inspect_handoff(snapshot, lexical_run)
        plan, packets = load_calibration_release(
            calibration, calibration_protocol, expected_manifest_sha256=before
        )
        if (
            digest_file(snapshot / "manifest.json")["sha256"]
            != calibration_protocol.baseline_manifest_sha256
            or digest_file(lexical_run / "manifest.json")["sha256"]
            != calibration_protocol.retrieval_manifest_sha256
        ):
            raise ValueError("Source/run mismatch")
        manifest_bytes = (calibration / "manifest.json").read_bytes()
        if hashlib.sha256(manifest_bytes).hexdigest() != before:
            raise ValueError("Calibration manifest changed")
        display_bytes = (calibration / "reviewer-01/evidence.json").read_bytes()
        if (
            _digest(display_bytes)
            != json.loads(manifest_bytes)["artifacts"]["reviewer-01/evidence.json"]
        ):
            raise ValueError("Display evidence bytes mismatch")
        records = {
            r.record.entity_id: r
            for r in (
                DisplayRecord.model_validate_json(json.dumps(row))
                for row in json.loads(display_bytes)
            )
        }
        guideline_bytes = guideline_path.read_bytes()
        if hashlib.sha256(guideline_bytes).hexdigest() != calibration_protocol.guideline_sha256:
            raise ValueError("Guideline mismatch")
        context = plan.context.model_copy(
            update={
                "protocol": VersionedReference(
                    version=approval.protocol_version, sha256=contract_sha256(approval)
                )
            }
        )
        inputs = []
        for task in packets[0].tasks:
            evidence = tuple(
                p
                for ref in (task.pair.left, task.pair.right)
                for p in records[ref.entity_id].evidence
            )
            inputs.append(
                AssistedInput(
                    data_kind="business",
                    context=context,
                    task=task,
                    evidence=evidence,
                    guideline=guideline_bytes.decode("utf-8"),
                    source_verification_reference="calibration:"
                    + before
                    + ":handoff:"
                    + hashlib.sha256(_bytes(handoff)).hexdigest(),
                )
            )
        batch = AssistedBatch(inputs=tuple(inputs))
        permits = tuple(
            ExecutionPermit(
                config_sha256=contract_sha256(config),
                context_sha256=contract_sha256(context),
                input_sha256=contract_sha256(item),
                provider=config.provider,
                allowed_fields=approval.allowed_fields,
                approved_by=approval.approved_by,
                approval_reference=approval.approval_reference,
            )
            for item in inputs
        )
        # Re-read the release verifier after reading evidence bytes, preventing stale byte adoption.
        load_calibration_release(calibration, calibration_protocol, expected_manifest_sha256=before)
        contents = {
            "inputs.json": _bytes(batch),
            "config.json": _bytes(config),
            "permits.json": _bytes([p.model_dump(mode="json") for p in permits]),
            "approval.json": _bytes(approval),
        }
        partial.mkdir()
        for name, data in contents.items():
            (partial / name).write_bytes(data)
        manifest = {
            "schema_version": "assisted_prepared_inputs.v1",
            "purpose": "development",
            "status": "complete",
            "artifacts": {name: _digest(data) for name, data in contents.items()},
            "calibration_manifest_sha256": before,
            "approval_sha256": contract_sha256(approval),
            "reserved_development_records": len(plan.reserved_development_records),
        }
        (partial / "manifest.json").write_bytes(_bytes(manifest))
        if target.exists():
            raise ValueError("Output already exists")
        os.rename(partial, target)
        return {
            "status": "complete",
            "input_pairs": len(inputs),
            "model_calls": 0,
            "labels_created": 0,
            "manifest_sha256": _digest(_bytes(manifest))["sha256"],
            "reserved_development_records": len(plan.reserved_development_records),
        }
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        raise AssistedError("Source-backed assisted input preparation failed") from None
