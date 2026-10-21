import json
from uuid import UUID

import pytest
from pydantic import ValidationError

from entity_matching.config import ConfigurationError, load_domain_policy, load_source_config
from entity_matching.ingestion.identity import make_record_id
from entity_matching.schemas import (
    AttributeEvidence,
    CanonicalEntity,
    Disposition,
    RawRecord,
    RunManifest,
)


def test_configs_load_and_domain_is_provisional(repository_root, source_config):
    assert isinstance(source_config.namespace, UUID)
    policy = load_domain_policy(repository_root / "configs/domains/material_goods.json")
    assert policy.provisional is True


def test_configuration_error_does_not_echo_private_input(tmp_path):
    config_path = tmp_path / "invalid.json"
    config_path.write_text(json.dumps({"private": "PRIVATE-CONFIG-VALUE"}), encoding="utf-8")
    with pytest.raises(ConfigurationError) as captured:
        load_source_config(config_path)
    assert "PRIVATE-CONFIG-VALUE" not in str(captured.value)


@pytest.mark.parametrize("name", [None, 123, True, "", "   "])
def test_raw_name_validation_is_strict(name):
    with pytest.raises(ValidationError):
        RawRecord(source_row_id="row", invoice_id="invoice", name=name)


def test_raw_name_and_optional_unit_are_preserved():
    record = RawRecord(source_row_id="row", invoice_id="invoice", name="  EX-027 0.5mm  ")
    assert record.name == "  EX-027 0.5mm  "
    assert record.unit_name is None


def test_record_ids_are_stable_and_scoped(source_config):
    first_id = make_record_id(source_config, "scope-a", "row-1")
    assert first_id == make_record_id(source_config, "scope-a", "row-1")
    assert first_id != make_record_id(source_config, "scope-b", "row-1")
    assert first_id != make_record_id(source_config, "scope-a", "row-2")
    other_source = source_config.model_copy(update={"source_id": "other_source"})
    assert first_id != make_record_id(other_source, "scope-a", "row-1")


def test_canonical_entity_has_no_inferred_identity_or_normalization(source_config):
    entity = CanonicalEntity.model_validate(
        {
            "entity_id": make_record_id(source_config, "scope", "row"),
            "source_id": source_config.source_id,
            "source_row_id": "row",
            "scope_id": "scope",
            "raw": {"name": "example item"},
            "provenance": {"ingest_id": "example-run", "source_row_position": 0},
        }
    )
    assert entity.identity_id is None
    assert entity.normalized is None
    assert entity.attributes == {}
    assert entity.is_synthetic is False


def test_attribute_requires_evidence():
    with pytest.raises(ValidationError):
        AttributeEvidence(value="blue", status="derived", extractor_version="example-v1")


def test_missing_attribute_cannot_contain_a_value():
    with pytest.raises(ValidationError):
        AttributeEvidence(value="blue", status="missing", extractor_version="example-v1")


def test_quarantine_requires_reason():
    with pytest.raises(ValidationError):
        Disposition(source_row_position=0, status="quarantined")


def test_manifest_requires_reconciled_counts():
    with pytest.raises(ValidationError):
        RunManifest(
            ingest_id="example-run",
            source_id="example-source",
            source_sha256="a" * 64,
            headers_sha256="b" * 64,
            config_sha256="c" * 64,
            input_rows=2,
            accepted_rows=1,
            quarantined_rows=0,
        )
