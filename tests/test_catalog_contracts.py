import pytest
from pydantic import ValidationError

from entity_matching.catalog.contracts import BaselineConfig, CandidatePair, SourceEvidence


def test_baseline_defaults_and_scope():
    config = BaselineConfig()
    assert (config.seed, config.top_k, config.max_queries) == (42, 10, 10000)
    with pytest.raises(ValidationError):
        BaselineConfig(matching_scope="within_company")


def test_pair_rejects_same_company_and_unsorted_ids():
    fields = {
        "pair_id": "pair",
        "snapshot_id": "snapshot",
        "policy_version": "provisional",
        "left_entity_id": "a",
        "right_entity_id": "b",
        "left_scope_id": "one",
        "right_scope_id": "two",
        "left_record_sha256": "hash-a",
        "right_record_sha256": "hash-b",
        "retrieval": [],
    }
    assert CandidatePair(**fields).label is None
    with pytest.raises(ValidationError):
        CandidatePair(**(fields | {"right_scope_id": "one"}))
    with pytest.raises(ValidationError):
        CandidatePair(**(fields | {"right_entity_id": "a"}))


def test_untrusted_evidence_does_not_assert_a_value():
    fields = {
        "evidence_id": "e",
        "record_sha256": "h",
        "field": "unit_name",
        "value": None,
        "status": "untrusted",
        "source_table": "Unit",
        "source_column": "UnitName",
        "source_row_id": "fabricated-unit",
    }
    assert SourceEvidence(**fields).value is None
    with pytest.raises(ValidationError):
        SourceEvidence(**(fields | {"value": "fabricated"}))
