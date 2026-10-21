import json

import pytest
from catalog_fixtures import make_catalog, refresh_manifest
from typer.testing import CliRunner

from entity_matching.catalog.source import CatalogError, digest_file, inspect_catalog, lock_source
from entity_matching.cli import app


def test_full_catalog_preflight_is_read_only(tmp_path):
    root = make_catalog(tmp_path / "source")
    before = {path.name: digest_file(path) for path in root.iterdir()}
    report = inspect_catalog(root)
    assert (report["input_rows"], report["accepted_rows"], report["quarantined_rows"]) == (7, 5, 2)
    assert report["eligible_companies"] == 3
    assert before == {path.name: digest_file(path) for path in root.iterdir()}


@pytest.mark.parametrize("field", ["entity_id", "scope_id", "source_id", "raw", "provenance"])
def test_entity_source_mismatch_fails_without_raw_values(tmp_path, field):
    root = make_catalog(tmp_path / "source")
    path = root / "entities.jsonl"
    values = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    values[0][field] = "FABRICATED-PRIVATE-VALUE"
    path.write_text("".join(json.dumps(value) + "\n" for value in values), encoding="utf-8")
    refresh_manifest(root)
    with pytest.raises(CatalogError) as caught:
        inspect_catalog(root)
    assert "FABRICATED-PRIVATE-VALUE" not in str(caught.value)


def test_hash_mismatch_and_partial_fail(tmp_path):
    root = make_catalog(tmp_path / "source")
    (root / "entities.jsonl").write_bytes(b"broken")
    with pytest.raises(CatalogError, match="integrity"):
        lock_source(root)
    partial = make_catalog(tmp_path / "source.partial")
    with pytest.raises(CatalogError, match="Partial"):
        lock_source(partial)


def test_truncated_json_and_wrong_quarantine_fail(tmp_path):
    root = make_catalog(tmp_path / "source")
    (root / "entities.jsonl").write_bytes(b"{")
    refresh_manifest(root)
    with pytest.raises(CatalogError, match="JSONL"):
        inspect_catalog(root)
    root = make_catalog(tmp_path / "other")
    (root / "quarantine.jsonl").write_text("{}\n{}\n", encoding="utf-8")
    refresh_manifest(root)
    with pytest.raises(CatalogError, match="quarantine"):
        inspect_catalog(root)


def test_catalog_cli_prints_counts_not_business_values(tmp_path):
    root = make_catalog(tmp_path / "source")
    result = CliRunner().invoke(app, ["inspect-catalog", "--dataset-dir", str(root)])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["accepted_rows"] == 5
    assert "fabricated-company" not in result.output
    assert "fabricated-code" not in result.output
