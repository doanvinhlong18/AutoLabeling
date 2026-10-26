import json
import sqlite3

import pytest
from catalog_fixtures import make_catalog, refresh_manifest
from pydantic import ValidationError
from typer.testing import CliRunner

from entity_matching.catalog import pipeline
from entity_matching.catalog.contracts import BaselineConfig, PairBundle
from entity_matching.catalog.foundation import category_flags, normalize_name, query_expression
from entity_matching.catalog.pipeline import build_baseline, retrieve
from entity_matching.catalog.source import CatalogError, digest_file
from entity_matching.cli import app
from entity_matching.schemas import DomainPolicy


def policy():
    return DomainPolicy(
        policy_version="fabricated.provisional.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=True,
    )


def test_normalization_preserves_diacritics_digits_and_packs():
    semantic, lexical = normalize_name("  Bu\u0301t  M8x30   500ML  ")
    assert semantic == "B\u00fat M8x30 500ML"
    assert lexical == "b\u00fat m8x30 500ml"
    assert normalize_name(semantic) == (semantic, lexical)
    assert query_expression('M8x30: "OR" (500ML) *') == '"m8x30" OR "or" OR "500ml"'
    assert query_expression("___ + *") == ""


def test_category_ownership_cycles_and_missing_parents():
    assert category_flags("a", "one", {"a": {"owner": "one", "parent_id": "a"}}) == [
        "CATEGORY_CYCLE"
    ]
    assert category_flags("a", "one", {"a": {"owner": "two", "parent_id": None}}) == [
        "CATEGORY_LOOKUP_CROSS_SCOPE"
    ]
    assert category_flags("missing", "one", {}) == ["CATEGORY_LOOKUP_NOT_FOUND"]


def test_end_to_end_real_only_pairs_and_evidence(tmp_path):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "complete"
    before = digest_file(source / "clone.sqlite3")
    result = build_baseline(source, output, BaselineConfig(top_k=2), policy())
    assert result["status"] == "complete"
    assert result["queries"] == 5
    assert result["directed_hits"] <= 10
    assert result["same_company_pairs"] == 0
    assert before == digest_file(source / "clone.sqlite3")
    assert not output.with_name("complete.partial").exists()
    bundles = [
        PairBundle.model_validate_json(line)
        for line in (output / "pair_bundles.jsonl").read_bytes().splitlines()
    ]
    assert bundles
    assert len({bundle.pair.pair_id for bundle in bundles}) == len(bundles)
    for bundle in bundles:
        assert bundle.pair.label is None
        assert bundle.pair.left_scope_id != bundle.pair.right_scope_id
        for record in (bundle.left, bundle.right):
            if "UNIT_LOOKUP_CROSS_SCOPE" in record.quality_flags:
                assert record.trusted_unit_name is None
                assert record.evidence[1].value is None
    profile = json.loads((output / "profile.json").read_bytes())
    assert profile["eligible_records"] == 5
    assert profile["record_flag_counts"]["UNIT_LOOKUP_CROSS_SCOPE"] == 1
    assert profile["record_flag_counts"]["CONVERT_UNIT_LOOKUP_NOT_FOUND"] == 1
    manifest = json.loads((output / "manifest.json").read_bytes())
    for name, expected in manifest["artifacts"].items():
        assert digest_file(output / name) == expected
    with pytest.raises(CatalogError, match="already exists"):
        build_baseline(source, output, BaselineConfig(top_k=2), policy())
    payload = bundles[0].model_dump()
    payload["left"]["entity_id"] = "wrong-record"
    with pytest.raises(ValidationError):
        PairBundle.model_validate(payload)


def test_pause_resume_is_deterministic_and_config_drift_refused(tmp_path):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "resumed"
    config = BaselineConfig(checkpoint_queries=1)
    first = build_baseline(source, output, config, policy(), stop_after_queries=1)
    assert first["status"] == "paused"
    partial = output.with_name("resumed.partial")
    assert not (partial / "manifest.json").exists()
    with pytest.raises(CatalogError, match="changed"):
        build_baseline(source, output, BaselineConfig(seed=43), policy(), resume=True)
    result = build_baseline(source, output, config, policy(), resume=True)
    assert result["status"] == "complete"
    fresh = tmp_path / "fresh"
    build_baseline(source, fresh, config, policy())
    for name in [
        "query_selection.jsonl",
        "retrieval_hits.jsonl",
        "candidate_pairs.jsonl",
        "pair_bundles.jsonl",
    ]:
        assert digest_file(output / name) == digest_file(fresh / name)


def test_modified_prepared_artifact_and_source_drift_refuse_resume(tmp_path):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "paused"
    config = BaselineConfig()
    build_baseline(source, output, config, policy(), stop_after_queries=1)
    partial = output.with_name("paused.partial")
    (partial / "record_evidence.jsonl").write_bytes(b"broken")
    with pytest.raises(CatalogError, match="changed"):
        build_baseline(source, output, config, policy(), resume=True)


def test_top_k_excludes_same_company_before_limit(tmp_path):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "built"
    build_baseline(source, output, BaselineConfig(top_k=1), policy())
    connection = sqlite3.connect(output / "catalog.sqlite3")
    scopes = dict(connection.execute("SELECT entity_id,scope_id FROM records"))
    connection.close()
    hits = [
        json.loads(line) for line in (output / "retrieval_hits.jsonl").read_bytes().splitlines()
    ]
    assert len(hits) == 5
    assert all(scopes[hit["query_entity_id"]] != scopes[hit["target_entity_id"]] for hit in hits)


def test_build_cli_sanitizes_and_pauses(tmp_path, repository_root):
    source = make_catalog(tmp_path / "source")
    result = CliRunner().invoke(
        app,
        [
            "build-baseline",
            "--dataset-dir",
            str(source),
            "--output",
            str(tmp_path / "cli"),
            "--config",
            str(repository_root / "configs/baselines/catalog_v0.json"),
            "--domain-config",
            str(repository_root / "configs/domains/material_goods.json"),
            "--stop-after-queries",
            "1",
        ],
    )
    assert result.exit_code == 2, result.output
    assert json.loads(result.output)["status"] == "paused"
    assert "fabricated-company" not in result.output
    assert "fabricated-code" not in result.output


def test_build_cli_rejects_output_under_project_data(tmp_path, repository_root, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        app,
        [
            "build-baseline",
            "--output",
            "data/baseline/forbidden",
            "--config",
            str(repository_root / "configs/baselines/catalog_v0.json"),
        ],
    )
    assert result.exit_code == 1
    assert "--output must be outside the project data directory" in result.output


def test_watch_baseline_cli_renders_aggregate_progress_only(tmp_path):
    output = tmp_path / "watched"
    partial = output.with_name("watched.partial")
    partial.mkdir()
    (partial / "progress.json").write_text(
        json.dumps(
            {
                "stage": "retrieval",
                "completed_queries": 25,
                "total_queries": 100,
                "session_seconds": 65.2,
            }
        ),
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["watch-baseline", "--output", str(output), "--once"])
    assert result.exit_code == 0, result.output
    assert "Retrieval [" in result.output
    assert "25/100 ( 25.0%)" in result.output
    assert "01:05" in result.output
    assert "fabricated-company" not in result.output


def test_baseline_progress_callback_reports_aggregate_query_counts(tmp_path):
    source = make_catalog(tmp_path / "source")
    reported = []
    result = build_baseline(
        source,
        tmp_path / "progress-callback",
        BaselineConfig(top_k=1),
        policy(),
        progress_callback=lambda completed, total, seconds: reported.append(
            (completed, total, seconds)
        ),
    )
    assert result["status"] == "complete"
    assert [completed for completed, _, _ in reported] == list(range(result["queries"] + 1))
    assert {total for _, total, _ in reported} == {result["queries"]}
    assert all(seconds >= 0 for _, _, seconds in reported)


def test_rank_cursor_matches_reference_sort_and_handles_accented_tokens(tmp_path):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "ranked"
    build_baseline(source, output, BaselineConfig(), policy())
    connection = sqlite3.connect(output / "catalog.sqlite3")
    for entity_id, scope, name in connection.execute(
        "SELECT entity_id,scope_id,lexical FROM records"
    ):
        expression = query_expression(name)
        expected = connection.execute(
            """
            SELECT r.entity_id,bm25(names) score FROM names JOIN records r ON r.rowid=names.rowid
            WHERE names MATCH ? AND r.scope_id<>? ORDER BY score,r.entity_id LIMIT 2
        """,
            (expression, scope),
        ).fetchall()
        assert retrieve(connection, entity_id, 2) == expected
    accented = connection.execute(
        "SELECT COUNT(*) FROM names WHERE names MATCH ?", ('"b\u00fat"',)
    ).fetchone()[0]
    unaccented = connection.execute(
        "SELECT COUNT(*) FROM names WHERE names MATCH ?", ('"but"',)
    ).fetchone()[0]
    assert (accented, unaccented) == (4, 1)
    connection.close()


def test_query_caps_have_no_quota_transfer(tmp_path):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "quotas"
    build_baseline(
        source, output, BaselineConfig(queries_per_company=1, queries_per_stratum=1), policy()
    )
    selected = [
        json.loads(line) for line in (output / "query_selection.jsonl").read_bytes().splitlines()
    ]
    assert len(selected) == 2
    assert {value["stratum"] for value in selected} == {0, 1}


def test_interrupted_retrieval_resumes_without_duplicate_hits(tmp_path, monkeypatch):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "interrupted"
    config = BaselineConfig(checkpoint_queries=1)
    original = pipeline.retrieve
    calls = 0

    def interrupted(*args):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RuntimeError("FABRICATED-PRIVATE-ERROR")
        return original(*args)

    monkeypatch.setattr(pipeline, "retrieve", interrupted)
    with pytest.raises(CatalogError) as caught:
        build_baseline(source, output, config, policy())
    assert "FABRICATED-PRIVATE-ERROR" not in str(caught.value)
    partial = output.with_name("interrupted.partial")
    assert not (partial / "manifest.json").exists()
    assert "FABRICATED-PRIVATE-ERROR" not in (partial / "failure.json").read_text()
    monkeypatch.setattr(pipeline, "retrieve", original)
    assert build_baseline(source, output, config, policy(), resume=True)["status"] == "complete"


def test_code_drift_and_source_manifest_drift_refuse_resume(tmp_path, monkeypatch):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "drift"
    config = BaselineConfig()
    build_baseline(source, output, config, policy(), stop_after_queries=1)
    original = pipeline.code_digest
    monkeypatch.setattr(pipeline, "code_digest", lambda: "different-code")
    with pytest.raises(CatalogError, match="changed"):
        build_baseline(source, output, config, policy(), resume=True)
    monkeypatch.setattr(pipeline, "code_digest", original)
    manifest_path = source / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["warnings"].append("fabricated-new-warning")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CatalogError, match="changed"):
        build_baseline(source, output, config, policy(), resume=True)


def test_no_hit_and_empty_query_are_abstentions_not_padding(tmp_path):
    connection = sqlite3.connect(tmp_path / "catalog.sqlite3")
    connection.executescript("""
        CREATE TABLE records (entity_id TEXT,scope_id TEXT,lexical TEXT);
        INSERT INTO records VALUES ('a','fabricated-company-a','onlytoken');
        INSERT INTO records VALUES ('b','fabricated-company-a','onlytoken');
        INSERT INTO records VALUES ('c','fabricated-company-b','unrelated');
        INSERT INTO records VALUES ('d','fabricated-company-a','___ *');
        CREATE VIRTUAL TABLE names USING fts5(lexical,content='records',content_rowid='rowid');
        INSERT INTO names(names) VALUES('rebuild');
        CREATE TABLE queries (position INTEGER,entity_id TEXT);
        INSERT INTO queries VALUES (0,'a');
        INSERT INTO queries VALUES (1,'d');
    """)
    connection.close()
    summary = pipeline.run_retrieval(tmp_path, BaselineConfig())
    assert summary["completed_queries"] == 2
    connection = sqlite3.connect(tmp_path / "retrieval.sqlite3")
    assert connection.execute("SELECT COUNT(*) FROM hits").fetchone()[0] == 0
    assert connection.execute("SELECT DISTINCT status FROM query_results").fetchall() == [
        ("abstain",)
    ]
    connection.close()


def test_tampered_query_counts_cannot_publish(tmp_path):
    source = make_catalog(tmp_path / "source")
    output = tmp_path / "tampered"
    config = BaselineConfig()
    build_baseline(source, output, config, policy(), stop_after_queries=1)
    partial = output.with_name("tampered.partial")
    connection = sqlite3.connect(partial / "retrieval.sqlite3")
    connection.execute("UPDATE query_results SET hit_count=99")
    connection.commit()
    connection.close()
    with pytest.raises(CatalogError, match="reconcile"):
        build_baseline(source, output, config, policy(), resume=True)
    assert not output.exists()
    assert not (partial / "manifest.json").exists()


def test_source_output_overlap_is_rejected(tmp_path):
    source = make_catalog(tmp_path / "source")
    with pytest.raises(CatalogError, match="separate"):
        build_baseline(source, source / "derived", BaselineConfig(), policy())
    assert not (source / "derived.partial").exists()


def test_private_source_columns_never_enter_derived_payloads(tmp_path):
    source = make_catalog(tmp_path / "source")
    connection = sqlite3.connect(source / "clone.sqlite3")
    connection.execute("ALTER TABLE MaterialGoods ADD COLUMN SalePrice TEXT")
    connection.execute("UPDATE MaterialGoods SET SalePrice='FABRICATED-PRIVATE-PRICE'")
    connection.commit()
    connection.close()
    refresh_manifest(source)
    output = tmp_path / "allowlisted"
    build_baseline(source, output, BaselineConfig(), policy())
    for name in [
        "catalog_context.jsonl",
        "record_evidence.jsonl",
        "pair_bundles.jsonl",
        "profile.json",
    ]:
        assert "FABRICATED-PRIVATE-PRICE" not in (output / name).read_text(encoding="utf-8")
