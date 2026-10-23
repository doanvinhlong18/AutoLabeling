import json
from copy import deepcopy
from datetime import timedelta

import pytest
from pydantic import ValidationError

from entity_matching.catalog.contracts import BaselineConfig
from entity_matching.config import ConfigurationError, read_config
from entity_matching.lexical.contracts import (
    DevelopmentGold,
    LexicalExperimentConfig,
    LexicalExperimentLock,
    SourceSnapshotLock,
)


@pytest.fixture
def experiment_payload(repository_root):
    path = repository_root / "configs/experiments/catalog_lexical_v2.json"
    return json.loads(path.read_bytes())


@pytest.fixture
def gold_payload():
    return {
        "schema_version": "lexical_development_gold.v1",
        "purpose": "development",
        "origin": "human_review",
        "gold_id": "fabricated-development-set",
        "source_snapshot": {
            "snapshot_schema": "baseline_snapshot.v1",
            "snapshot_status": "complete",
            "snapshot_id": "fabricated-snapshot",
            "manifest_sha256": "a" * 64,
            "catalog_sha256": "b" * 64,
            "query_selection_sha256": "c" * 64,
        },
        "policy": {
            "policy_version": "fabricated.approved.v1",
            "policy_sha256": "d" * 64,
            "domain": "material_goods",
            "task_type": "identity_matching",
            "identity_level": "sellable_sku",
            "provisional": False,
            "approved_by": "fabricated-policy-reviewer",
            "approval_reference": "fabricated-policy-review",
        },
        "judgments": [
            {
                "query": {
                    "entity_id": "fabricated-query",
                    "scope_id": "fabricated-scope-one",
                    "record_sha256": "e" * 64,
                },
                "target": {
                    "entity_id": "fabricated-target",
                    "scope_id": "fabricated-scope-two",
                    "record_sha256": "f" * 64,
                },
                "label": "match",
                "review": {
                    "reviewer_id": "fabricated-reviewer",
                    "review_reference": "fabricated-review",
                    "reviewed_at": "2026-10-20T09:00:00+07:00",
                },
            }
        ],
    }


def test_versioned_experiment_config_round_trip(repository_root):
    config = read_config(
        repository_root / "configs/experiments/catalog_lexical_v2.json",
        LexicalExperimentConfig,
    )
    assert config.channels == ("accent_preserving", "accent_folded")
    assert config.evaluation_ks == (10, 20, 50)
    assert (config.per_channel_k, config.output_k, config.rrf_constant) == (50, 50, 60)
    assert (config.pilot_queries_per_stratum, config.pilot_max_queries) == (20, 100)
    assert LexicalExperimentConfig.model_validate_json(config.model_dump_json()) == config


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "catalog_baseline.v1"),
        ("source_snapshot_schema", "baseline_snapshot.v2"),
        ("matching_scope", "within_company"),
        ("method", "bm25_name_only"),
        ("channels", ["accent_folded", "accent_preserving"]),
        ("channels", ["accent_preserving", "accent_preserving"]),
        ("normalization_version", "unversioned"),
        ("tokenizer", "unicode61 remove_diacritics 2"),
        ("per_channel_k", 10),
        ("per_channel_k", 50.0),
        ("output_k", 100),
        ("evaluation_ks", [10, 20, 20]),
        ("evaluation_ks", [10, 20, 50.0]),
        ("rrf_constant", 10),
        ("pilot_queries_per_stratum", 21),
        ("pilot_max_queries", 101),
        ("unexpected_option", True),
    ],
)
def test_experiment_rejects_protocol_drift(experiment_payload, field, value):
    experiment_payload[field] = value
    with pytest.raises(ValidationError):
        LexicalExperimentConfig.model_validate_json(json.dumps(experiment_payload))


def test_experiment_requires_explicit_scope(experiment_payload):
    experiment_payload.pop("matching_scope")
    with pytest.raises(ValidationError):
        LexicalExperimentConfig.model_validate_json(json.dumps(experiment_payload))


def test_baseline_config_remains_independent(repository_root, experiment_payload):
    baseline = read_config(repository_root / "configs/baselines/catalog_v0.json", BaselineConfig)
    assert baseline.top_k == 10
    assert baseline.method == "bm25_name_only"
    with pytest.raises(ValidationError):
        BaselineConfig(top_k=20)
    with pytest.raises(ValidationError):
        BaselineConfig.model_validate_json(json.dumps(experiment_payload))
    with pytest.raises(ValidationError):
        LexicalExperimentConfig.model_validate_json(baseline.model_dump_json())


def test_snapshot_and_experiment_locks_round_trip(gold_payload):
    payload = {
        "schema_version": "catalog_lexical_lock.v1",
        "source_snapshot": gold_payload["source_snapshot"],
        "config_sha256": "1" * 64,
        "code_sha256": "2" * 64,
        "policy_version": gold_payload["policy"]["policy_version"],
        "policy_sha256": gold_payload["policy"]["policy_sha256"],
    }
    lock = LexicalExperimentLock.model_validate_json(json.dumps(payload))
    assert lock.source_snapshot.snapshot_status == "complete"
    assert LexicalExperimentLock.model_validate_json(lock.model_dump_json()) == lock
    for field in ("config_sha256", "code_sha256", "policy_sha256"):
        with pytest.raises(ValidationError):
            LexicalExperimentLock.model_validate_json(json.dumps(payload | {field: "invalid"}))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("snapshot_schema", "baseline_snapshot.v2"),
        ("snapshot_status", "partial"),
        ("snapshot_id", " "),
        ("manifest_sha256", "invalid"),
        ("catalog_sha256", "A" * 64),
        ("query_selection_sha256", "c" * 63),
    ],
)
def test_source_lock_rejects_invalid_metadata(gold_payload, field, value):
    with pytest.raises(ValidationError):
        SourceSnapshotLock.model_validate(gold_payload["source_snapshot"] | {field: value})


@pytest.mark.parametrize("label", ["match", "non_match", "unknown"])
def test_human_development_judgments_round_trip(gold_payload, label):
    gold_payload["judgments"][0]["label"] = label
    gold = DevelopmentGold.model_validate_json(json.dumps(gold_payload))
    assert gold.judgments[0].label == label
    assert gold.judgments[0].review.reviewed_at.utcoffset() == timedelta(hours=7)
    assert DevelopmentGold.model_validate_json(gold.model_dump_json()) == gold


@pytest.mark.parametrize("purpose", ["held_out", "test", "train"])
def test_gold_rejects_non_development_purpose(gold_payload, purpose):
    gold_payload["purpose"] = purpose
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("policy", "provisional", True),
        ("policy", "provisional", 0),
        ("policy", "approved_by", " "),
        ("policy", "approval_reference", ""),
        ("policy", "identity_level", "product_family"),
        ("policy", "task_type", "business_mapping"),
        ("policy", "policy_sha256", "invalid"),
        ("query", "scope_id", " "),
        ("query", "record_sha256", "invalid"),
        ("review", "reviewer_id", ""),
        ("review", "review_reference", " "),
        ("review", "reviewed_at", "2026-10-20T09:00:00"),
    ],
)
def test_gold_requires_scoped_review_and_approval(gold_payload, section, field, value):
    target = (
        gold_payload["policy"] if section == "policy" else gold_payload["judgments"][0][section]
    )
    target[field] = value
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


@pytest.mark.parametrize(
    "field", ["schema_version", "purpose", "origin", "gold_id", "source_snapshot", "policy"]
)
def test_gold_requires_explicit_metadata(gold_payload, field):
    gold_payload.pop(field)
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


@pytest.mark.parametrize("section", ["query", "target"])
def test_gold_does_not_default_missing_scope(gold_payload, section):
    gold_payload["judgments"][0][section].pop("scope_id")
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


@pytest.mark.parametrize("field", ["entity_id", "scope_id"])
def test_gold_rejects_self_and_same_company_pairs(gold_payload, field):
    judgment = gold_payload["judgments"][0]
    judgment["target"][field] = judgment["query"][field]
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


def test_gold_rejects_duplicates_and_conflicting_reverse_labels(gold_payload):
    judgment = gold_payload["judgments"][0]
    gold_payload["judgments"].append(deepcopy(judgment))
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))
    reverse = deepcopy(judgment)
    reverse["query"], reverse["target"] = reverse["target"], reverse["query"]
    gold_payload["judgments"][1] = reverse
    assert len(DevelopmentGold.model_validate_json(json.dumps(gold_payload)).judgments) == 2
    reverse["label"] = "non_match"
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


@pytest.mark.parametrize("field", ["scope_id", "record_sha256"])
def test_gold_rejects_inconsistent_record_references(gold_payload, field):
    second = deepcopy(gold_payload["judgments"][0])
    second["target"]["entity_id"] = "fabricated-other-target"
    second["query"][field] = "3" * 64
    gold_payload["judgments"].append(second)
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", "lexical_development_gold.v2"),
        ("origin", "model_proposal"),
        ("judgments", []),
        ("raw_rows", [{"name": "fabricated-row"}]),
    ],
)
def test_gold_rejects_invalid_version_origin_and_payload(gold_payload, field, value):
    gold_payload[field] = value
    with pytest.raises(ValidationError):
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))


def test_validation_string_hides_nested_input(gold_payload):
    sensitive_value = "fabricated-private-input-not-for-output"
    gold_payload["judgments"][0]["query"]["scope_id"] = {"private": sensitive_value}
    with pytest.raises(ValidationError) as caught:
        DevelopmentGold.model_validate_json(json.dumps(gold_payload))
    assert sensitive_value not in str(caught.value)
    assert "input_value" not in str(caught.value)


def test_config_loader_sanitizes_failure(tmp_path, experiment_payload):
    sensitive_value = "fabricated-private-input-not-for-output"
    experiment_payload["matching_scope"] = sensitive_value
    path = tmp_path / "experiment.json"
    path.write_text(json.dumps(experiment_payload), encoding="utf-8")
    with pytest.raises(ConfigurationError) as caught:
        read_config(path, LexicalExperimentConfig)
    assert sensitive_value not in str(caught.value)
