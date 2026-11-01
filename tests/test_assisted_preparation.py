import json

import pytest
import test_calibration_packets as calibration_fixtures
from assisted_fixtures import fake_config

from entity_matching.annotation.assisted_contracts import AssistedError, ExecutionPermit
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.legacy.assisted_io import AssistedBatch
from entity_matching.annotation.legacy.assisted_preparation import (
    AssistedPreparationApproval,
    prepare_assisted_inputs,
)
from entity_matching.catalog.source import digest_file

source = calibration_fixtures.source
protocol = calibration_fixtures.protocol
release = calibration_fixtures.release


def setup_approval(report, config):
    return AssistedPreparationApproval(
        protocol_version="fabricated-assisted.v1",
        approval_scope="llm_annotation_agent_review_human_final_development",
        approved_by="fabricated-data-owner",
        approval_reference="fabricated-assisted-authorization",
        calibration_manifest_sha256=report["manifest_sha256"],
        config_sha256=contract_sha256(config),
        allowed_fields=("raw.name", "trusted_unit_name"),
    )


def test_source_backed_preparation_has_no_calls_and_keeps_old_release(
    source, protocol, release, tmp_path
):
    snapshot, run, guideline = source
    calibration, acceptance = release
    config = fake_config(
        provider="deepseek", annotator_model="deepseek-flash", agent_model="deepseek-flash"
    )
    approval = setup_approval(acceptance, config)
    before = {
        str(path): digest_file(path)
        for root in (snapshot, run, calibration)
        for path in root.rglob("*")
        if path.is_file()
    }
    output = tmp_path / "assisted-inputs"
    report = prepare_assisted_inputs(
        snapshot, run, calibration, output, protocol, config, approval, guideline_path=guideline
    )
    assert report["input_pairs"] == 4 and report["model_calls"] == report["labels_created"] == 0
    batch = AssistedBatch.model_validate_json((output / "inputs.json").read_bytes())
    permits = [
        ExecutionPermit.model_validate_json(json.dumps(row))
        for row in json.loads((output / "permits.json").read_bytes())
    ]
    assert len(permits) == 4
    assert batch.inputs[0].context.protocol.sha256 == contract_sha256(approval)
    assert batch.inputs[0].context.protocol.sha256 != contract_sha256(protocol)
    assert all(
        p.input_sha256 == contract_sha256(i) for p, i in zip(permits, batch.inputs, strict=True)
    )
    assert {
        str(path): digest_file(path)
        for root in (snapshot, run, calibration)
        for path in root.rglob("*")
        if path.is_file()
    } == before


def test_blind_approval_cannot_be_reused_as_assisted_permission(
    source, protocol, release, tmp_path
):
    snapshot, run, guideline = source
    calibration, report = release
    config = fake_config(provider="deepseek")
    approval = setup_approval(report, config).model_copy(
        update={"approval_reference": protocol.approval_reference}
    )
    with pytest.raises(AssistedError):
        prepare_assisted_inputs(
            snapshot,
            run,
            calibration,
            tmp_path / "out",
            protocol,
            config,
            approval,
            guideline_path=guideline,
        )


def test_preparation_tamper_and_source_overlap_fail(source, protocol, release):
    snapshot, run, guideline = source
    calibration, report = release
    config = fake_config(provider="deepseek")
    approval = setup_approval(report, config)
    with pytest.raises(AssistedError):
        prepare_assisted_inputs(
            snapshot,
            run,
            calibration,
            calibration / "new",
            protocol,
            config,
            approval,
            guideline_path=guideline,
        )
    evidence = calibration / "reviewer-01/evidence.json"
    evidence.write_bytes(evidence.read_bytes() + b" ")
    with pytest.raises(AssistedError):
        prepare_assisted_inputs(
            snapshot,
            run,
            calibration,
            calibration.parent / "new",
            protocol,
            config,
            approval,
            guideline_path=guideline,
        )
