"""Reconcile fabricated published output, including deliberately re-sealed corruption."""

import json
import shutil
from pathlib import Path

import pytest
from catalog_fixtures import make_catalog
from typer.testing import CliRunner

from entity_matching.annotation.handoff import HandoffError, inspect_handoff
from entity_matching.catalog.contracts import BaselineConfig
from entity_matching.catalog.pipeline import build_baseline
from entity_matching.catalog.source import digest_file
from entity_matching.cli import app
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.pipeline import build_lexical_run
from entity_matching.schemas import DomainPolicy


@pytest.fixture(scope="module")
def handoff_source(tmp_path_factory):
    root = tmp_path_factory.mktemp("fabricated-handoff")
    policy = DomainPolicy(
        policy_version="fabricated.provisional.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=True,
    )
    snapshot = root / "snapshot"
    build_baseline(make_catalog(root / "source"), snapshot, BaselineConfig(top_k=2), policy)
    config = LexicalExperimentConfig.model_validate_json(
        (
            Path(__file__).resolve().parents[1] / "configs/experiments/catalog_lexical_v2.json"
        ).read_bytes()
    )
    build_lexical_run(snapshot, root / "experiments", "fabricated-run", config, policy)
    return snapshot, root / "experiments/catalog_lexical_v2/fabricated-run"


@pytest.fixture
def handoff(handoff_source, tmp_path):
    snapshot, run = tmp_path / "snapshot", tmp_path / "run"
    shutil.copytree(handoff_source[0], snapshot)
    shutil.copytree(handoff_source[1], run)
    return snapshot, run


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def write_rows(path, values):
    path.write_text("".join(json.dumps(row) + "\n" for row in values), encoding="utf-8")


def reseal(run):
    path = run / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["artifacts"] = {name: digest_file(run / name) for name in manifest["artifacts"]}
    path.write_text(json.dumps(manifest), encoding="utf-8")


def assert_rejected(snapshot, run):
    with pytest.raises(HandoffError) as error:
        inspect_handoff(snapshot, run)
    assert str(error.value) == "Candidate handoff integrity or content validation failed"
    assert error.value.__suppress_context__


def test_handoff_is_read_only_and_reports_only_counts_and_hashes(handoff):
    snapshot, run = handoff
    before = {str(path): digest_file(path) for root in handoff for path in root.iterdir()}
    report = inspect_handoff(snapshot, run)
    assert report["status"] == "PASS"
    assert report["queries"] == 5
    assert report["unique_pairs"] > 0
    assert report["directed_hits"] >= report["unique_pairs"]
    assert report["same_company_pairs"] == 0
    assert report["checked_records"] == 5
    assert report["label_status"] == "unlabeled"
    assert report["quality_evaluation"] == "NOT_RUN"
    assert before == {str(path): digest_file(path) for root in handoff for path in root.iterdir()}
    payload = json.dumps(report)
    for sensitive in ("fabricated-company", "fabricated-code", "But xanh", "Bút xanh"):
        assert sensitive not in payload


@pytest.mark.parametrize(
    "name", ["candidate_pairs.jsonl", "pair_bundles.jsonl", "retrieval_hits.jsonl", "lock.json"]
)
def test_unsealed_artifact_tampering_is_rejected(handoff, name):
    snapshot, run = handoff
    with (run / name).open("ab") as stream:
        stream.write(b"\n")
    assert_rejected(snapshot, run)


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize(
    "field,value",
    [
        ("name", "PRIVATE_BUSINESS_VALUE"),
        ("record_sha256", "f" * 64),
        ("trusted_unit_name", "PRIVATE_UNIT"),
        ("quality_flags", []),
    ],
)
def test_resealed_bundle_content_drift_is_rejected(handoff, side, field, value):
    snapshot, run = handoff
    path = run / "pair_bundles.jsonl"
    bundles = rows(path)
    if bundles[0][side][field] == value:
        value = ["FABRICATED_FLAG"]
    bundles[0][side][field] = value
    write_rows(path, bundles)
    reseal(run)
    assert_rejected(snapshot, run)


@pytest.mark.parametrize(
    "artifact",
    [
        "candidate_pairs.jsonl",
        "pair_bundles.jsonl",
        "retrieval_hits.jsonl",
        "pilot_selection.jsonl",
    ],
)
@pytest.mark.parametrize("mutation", ["missing", "duplicate", "extra_key"])
def test_resealed_row_loss_duplicates_or_schema_drift_is_rejected(handoff, artifact, mutation):
    snapshot, run = handoff
    path = run / artifact
    values = rows(path)
    if mutation == "missing":
        values.pop(0)
    elif mutation == "duplicate":
        values.append(values[0])
    else:
        values[0]["unexpected"] = "PRIVATE_BUSINESS_VALUE"
    write_rows(path, values)
    reseal(run)
    assert_rejected(snapshot, run)


@pytest.mark.parametrize(
    "field,value",
    [
        ("score", -123.0),
        ("rank", 50),
        ("query_position", 999),
        ("query_entity_id", "PRIVATE_QUERY"),
        ("target_entity_id", "PRIVATE_TARGET"),
    ],
)
def test_resealed_hit_provenance_drift_is_rejected(handoff, field, value):
    snapshot, run = handoff
    path = run / "retrieval_hits.jsonl"
    hits = rows(path)
    hits[0][field] = value
    write_rows(path, hits)
    reseal(run)
    assert_rejected(snapshot, run)


@pytest.mark.parametrize(
    "field,value",
    [
        ("queries", 999),
        ("unique_pairs", 999),
        ("directed_hits", 999),
        ("no_hit_queries", 999),
        ("same_company_pairs", 1),
        ("no_hit_rate", 0.75),
        ("label_status", "gold"),
        ("dataset_purpose", "gold"),
    ],
)
def test_manifest_summary_must_reconcile(handoff, field, value):
    snapshot, run = handoff
    path = run / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["summary"][field] = value
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert_rejected(snapshot, run)


def test_mismatched_source_snapshot_is_rejected(handoff):
    snapshot, run = handoff
    path = snapshot / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["snapshot_id"] = "fabricated-different-snapshot"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert_rejected(snapshot, run)


@pytest.mark.parametrize("mutation", ["label", "policy", "snapshot", "scope", "evidence"])
def test_coordinated_candidate_and_bundle_drift_is_rejected(handoff, mutation):
    snapshot, run = handoff
    pairs = rows(run / "candidate_pairs.jsonl")
    bundles = rows(run / "pair_bundles.jsonl")
    if mutation == "evidence":
        bundles[0]["left"]["evidence"][0]["value"] = "PRIVATE_EVIDENCE"
    else:
        field, value = {
            "label": ("label", "match"),
            "policy": ("policy_version", "fabricated-other-policy"),
            "snapshot": ("snapshot_id", "fabricated-other-snapshot"),
            "scope": ("left_scope_id", "fabricated-other-scope"),
        }[mutation]
        pairs[0][field] = value
        bundles[0]["pair"][field] = value
    write_rows(run / "candidate_pairs.jsonl", pairs)
    write_rows(run / "pair_bundles.jsonl", bundles)
    reseal(run)
    assert_rejected(snapshot, run)


def test_unknown_retrieval_version_is_rejected(handoff):
    snapshot, run = handoff
    path = run / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["retrieval_version"] = "unsupported-version"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert_rejected(snapshot, run)


@pytest.mark.parametrize(
    "artifact", ["candidate_pairs.jsonl", "pair_bundles.jsonl", "retrieval_hits.jsonl"]
)
def test_manifest_cannot_omit_handoff_artifact_digests(handoff, artifact):
    snapshot, run = handoff
    path = run / "manifest.json"
    manifest = json.loads(path.read_bytes())
    del manifest["artifacts"][artifact]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert_rejected(snapshot, run)


@pytest.mark.parametrize("mutation", ["duplicate_rank", "rank_gap"])
def test_coordinated_hit_rank_corruption_is_rejected(handoff, mutation):
    snapshot, run = handoff
    hits = rows(run / "retrieval_hits.jsonl")
    query_id = hits[0]["query_entity_id"]
    changed = [hit for hit in hits if hit["query_entity_id"] == query_id][1]
    target_id = changed["target_entity_id"]
    changed["rank"] = 1 if mutation == "duplicate_rank" else 50
    pairs = rows(run / "candidate_pairs.jsonl")
    bundles = rows(run / "pair_bundles.jsonl")
    for pair in [*pairs, *[bundle["pair"] for bundle in bundles]]:
        for hit in pair["retrieval"]:
            if hit["query_entity_id"] == query_id and hit["target_entity_id"] == target_id:
                hit["rank"] = changed["rank"]
    write_rows(run / "candidate_pairs.jsonl", pairs)
    write_rows(run / "pair_bundles.jsonl", bundles)
    write_rows(run / "retrieval_hits.jsonl", hits)
    reseal(run)
    assert_rejected(snapshot, run)


def test_no_hit_rate_cannot_be_boolean(handoff):
    snapshot, run = handoff
    path = run / "manifest.json"
    manifest = json.loads(path.read_bytes())
    assert manifest["summary"]["no_hit_rate"] == 0.0
    manifest["summary"]["no_hit_rate"] = False
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert_rejected(snapshot, run)


@pytest.mark.parametrize("kind", ["missing", "partial", "same", "nested"])
def test_incomplete_or_overlapping_roots_are_rejected(handoff, kind):
    snapshot, run = handoff
    if kind == "missing":
        run = run / "PRIVATE_MISSING"
    elif kind == "partial":
        target = run.with_name("run.partial")
        run.rename(target)
        run = target
    elif kind == "same":
        run = snapshot
    else:
        target = snapshot / "nested"
        run.rename(target)
        run = target
    assert_rejected(snapshot, run)


def test_cli_success_and_failure_are_sanitized(handoff):
    snapshot, run = handoff
    runner = CliRunner()
    arguments = ["inspect-handoff", "--snapshot-dir", str(snapshot), "--run-dir", str(run)]
    result = runner.invoke(app, arguments)
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["status"] == "PASS"
    (run / "manifest.json").write_text('{"PRIVATE_COMPANY":"PRIVATE_CONTACT"}', encoding="utf-8")
    result = runner.invoke(app, arguments)
    assert result.exit_code == 1
    assert "Candidate handoff validation failed" in result.output
    assert "PRIVATE" not in result.output
