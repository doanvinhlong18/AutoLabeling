import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from entity_matching.catalog.source import read_only
from entity_matching.lexical import index as index_module
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.index import (
    INDEX_NAME,
    LexicalIndexError,
    build_lexical_index,
    file_sha256,
    verify_lexical_index,
)

ROWS = [
    ("entity-a", "scope-one", "1" * 64, "ống nhựa pvc 20mm"),
    ("entity-b", "scope-two", "2" * 64, "ong nhua pvc 20mm"),
    ("entity-c", "scope-two", "3" * 64, "đèn led 9w"),
    ("entity-d", "scope-three", "4" * 64, "den led 9w"),
]


@pytest.fixture
def config(repository_root):
    path = repository_root / "configs/experiments/catalog_lexical_v2.json"
    return LexicalExperimentConfig.model_validate_json(path.read_bytes())


def make_catalog(path: Path, rows=ROWS) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            "CREATE TABLE records (entity_id TEXT, scope_id TEXT, record_sha256 TEXT, lexical TEXT)"
        )
        connection.executemany("INSERT INTO records VALUES (?,?,?,?)", rows)
        connection.commit()
    return file_sha256(path)


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "snapshot" / "catalog.sqlite3"
    return path, make_catalog(path)


@pytest.fixture
def workspace(tmp_path):
    return tmp_path / "experiments" / "catalog_lexical_v2" / "run-one.partial"


def build(source, workspace, config):
    path, digest = source
    return build_lexical_index(path, workspace, config, expected_catalog_sha256=digest)


def search(workspace, table, expression):
    with closing(read_only(workspace / INDEX_NAME)) as connection:
        rows = connection.execute(
            f"SELECT r.entity_id FROM {table} JOIN records r ON r.rowid={table}.rowid "
            f"WHERE {table} MATCH ? ORDER BY r.entity_id",
            (expression,),
        )
        return [row[0] for row in rows]


def tamper(workspace, statement, parameters=()):
    with closing(sqlite3.connect(workspace / INDEX_NAME)) as connection:
        connection.execute(statement, parameters)
        connection.commit()


def test_build_reports_counts_versions_and_digests(source, workspace, config):
    summary = build(source, workspace, config)

    assert summary.record_count == len(ROWS)
    assert summary.view_version == "catalog_lexical_views.v1"
    assert summary.tokenizer == "unicode61 remove_diacritics 0"
    assert summary.source_catalog_sha256 == source[1]
    assert summary.index_sha256 == file_sha256(workspace / INDEX_NAME)
    assert not (workspace / (INDEX_NAME + ".building")).exists()


def test_views_digest_is_deterministic_across_builds(source, tmp_path, workspace, config):
    first = build(source, workspace, config)
    second = build(source, tmp_path / "other-run.partial", config)

    assert first.views_sha256 == second.views_sha256
    assert first.record_count == second.record_count


def test_views_digest_changes_when_a_record_changes(tmp_path, workspace, config):
    first_path = tmp_path / "first" / "catalog.sqlite3"
    second_path = tmp_path / "second" / "catalog.sqlite3"
    first_digest = make_catalog(first_path)
    changed = [*ROWS[:-1], ("entity-d", "scope-three", "4" * 64, "den led 12w")]
    second_digest = make_catalog(second_path, changed)

    first = build_lexical_index(
        first_path, workspace, config, expected_catalog_sha256=first_digest
    )
    second = build_lexical_index(
        second_path, tmp_path / "other", config, expected_catalog_sha256=second_digest
    )

    assert first.views_sha256 != second.views_sha256


def test_channels_match_accented_and_folded_queries_differently(source, workspace, config):
    build(source, workspace, config)

    assert search(workspace, "preserving_names", '"ống"') == ["entity-a"]
    assert search(workspace, "preserving_names", '"ong"') == ["entity-b"]
    assert search(workspace, "folded_names", '"ong"') == ["entity-a", "entity-b"]
    assert search(workspace, "folded_names", '"den"') == ["entity-c", "entity-d"]
    assert search(workspace, "folded_names", '"20mm"') == ["entity-a", "entity-b"]
    assert search(workspace, "preserving_names", '"đèn"') == ["entity-c"]


def test_index_keeps_record_identity_scope_and_hash(source, workspace, config):
    build(source, workspace, config)

    with closing(read_only(workspace / INDEX_NAME)) as connection:
        stored = connection.execute(
            "SELECT entity_id,scope_id,record_sha256,preserving FROM records ORDER BY entity_id"
        ).fetchall()

    assert stored == [tuple(row) for row in ROWS]


def test_source_catalog_is_not_modified(source, workspace, config):
    path, digest = source
    before = path.stat().st_mtime_ns

    build(source, workspace, config)

    assert file_sha256(path) == digest
    assert path.stat().st_mtime_ns == before
    assert sorted(item.name for item in path.parent.iterdir()) == ["catalog.sqlite3"]


def test_verify_accepts_a_fresh_index_and_matches_build_summary(source, workspace, config):
    built = build(source, workspace, config)

    assert verify_lexical_index(workspace, config) == built


def test_build_refuses_existing_output_without_overwriting(source, workspace, config):
    build(source, workspace, config)
    before = file_sha256(workspace / INDEX_NAME)

    with pytest.raises(LexicalIndexError):
        build(source, workspace, config)

    assert file_sha256(workspace / INDEX_NAME) == before


def test_build_refuses_leftover_temporary_output(source, workspace, config):
    workspace.mkdir(parents=True)
    leftover = workspace / (INDEX_NAME + ".building")
    leftover.write_bytes(b"partial")

    with pytest.raises(LexicalIndexError):
        build(source, workspace, config)

    assert leftover.read_bytes() == b"partial"
    assert not (workspace / INDEX_NAME).exists()


@pytest.mark.parametrize("location", ["inside", "same", "parent"])
def test_build_refuses_workspace_overlapping_the_source_snapshot(
    source, config, location, tmp_path
):
    path, _ = source
    target = {
        "inside": path.parent / "lexical",
        "same": path.parent,
        "parent": tmp_path,
    }[location]

    with pytest.raises(LexicalIndexError):
        build(source, target, config)

    assert sorted(item.name for item in path.parent.iterdir()) == ["catalog.sqlite3"]


def test_build_refuses_a_catalog_that_differs_from_the_lock(source, workspace, config):
    path, _ = source

    with pytest.raises(LexicalIndexError):
        build_lexical_index(path, workspace, config, expected_catalog_sha256="0" * 64)

    assert not workspace.exists()


def test_build_refuses_a_missing_source(tmp_path, workspace, config):
    with pytest.raises(LexicalIndexError):
        build_lexical_index(
            tmp_path / "missing" / "catalog.sqlite3",
            workspace,
            config,
            expected_catalog_sha256="0" * 64,
        )

    assert not workspace.exists()


def test_build_refuses_an_empty_catalog_and_cleans_up(tmp_path, workspace, config):
    path = tmp_path / "empty" / "catalog.sqlite3"
    digest = make_catalog(path, rows=[])

    with pytest.raises(LexicalIndexError):
        build_lexical_index(path, workspace, config, expected_catalog_sha256=digest)

    assert not (workspace / INDEX_NAME).exists()
    assert not (workspace / (INDEX_NAME + ".building")).exists()


def test_build_failure_on_unreadable_source_is_generic_and_cleans_up(
    tmp_path, workspace, config
):
    path = tmp_path / "broken" / "catalog.sqlite3"
    path.parent.mkdir()
    path.write_bytes(b"not a database secret-marker-name" * 200)
    digest = file_sha256(path)

    with pytest.raises(LexicalIndexError) as caught:
        build_lexical_index(path, workspace, config, expected_catalog_sha256=digest)

    assert "secret-marker" not in str(caught.value)
    assert caught.value.__cause__ is None
    assert not (workspace / INDEX_NAME).exists()
    assert not (workspace / (INDEX_NAME + ".building")).exists()


def test_build_detects_source_change_during_build(source, workspace, config, monkeypatch):
    path, _ = source
    original = index_module.write_index

    def write_then_mutate(*arguments):
        result = original(*arguments)
        with path.open("ab") as stream:
            stream.write(b"changed")
        return result

    monkeypatch.setattr(index_module, "write_index", write_then_mutate)

    with pytest.raises(LexicalIndexError):
        build(source, workspace, config)

    assert not (workspace / INDEX_NAME).exists()
    assert not (workspace / (INDEX_NAME + ".building")).exists()


def test_verify_refuses_missing_index(workspace, config):
    workspace.mkdir(parents=True)

    with pytest.raises(LexicalIndexError):
        verify_lexical_index(workspace, config)


def test_verify_detects_folded_view_that_no_longer_matches_the_normalizer(
    source, workspace, config
):
    build(source, workspace, config)
    tamper(workspace, "UPDATE records SET folded='ong' WHERE entity_id='entity-a'")

    with pytest.raises(LexicalIndexError):
        verify_lexical_index(workspace, config)


def test_verify_detects_consistent_but_altered_views_through_the_digest(
    source, workspace, config
):
    build(source, workspace, config)
    tamper(
        workspace,
        "UPDATE records SET preserving='nhua pvc', folded='nhua pvc' WHERE entity_id='entity-a'",
    )

    with pytest.raises(LexicalIndexError):
        verify_lexical_index(workspace, config)


def test_verify_detects_metadata_count_and_version_drift(source, workspace, config):
    build(source, workspace, config)
    tamper(workspace, "UPDATE meta SET value='99' WHERE key='record_count'")
    with pytest.raises(LexicalIndexError):
        verify_lexical_index(workspace, config)

    tamper(workspace, "UPDATE meta SET value='4' WHERE key='record_count'")
    tamper(workspace, "UPDATE meta SET value='catalog_lexical_views.v0' WHERE key='view_version'")
    with pytest.raises(LexicalIndexError):
        verify_lexical_index(workspace, config)


def test_verify_detects_a_channel_index_that_misses_records(source, workspace, config):
    build(source, workspace, config)
    tamper(workspace, "DELETE FROM folded_names_docsize WHERE id=1")

    with pytest.raises(LexicalIndexError):
        verify_lexical_index(workspace, config)


def test_verify_reports_unreadable_index_generically(workspace, config):
    workspace.mkdir(parents=True)
    (workspace / INDEX_NAME).write_bytes(b"not a database secret-marker-name" * 200)

    with pytest.raises(LexicalIndexError) as caught:
        verify_lexical_index(workspace, config)

    assert "secret-marker" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_error_messages_do_not_expose_records(source, workspace, config):
    path, digest = source
    build(source, workspace, config)
    tamper(workspace, "UPDATE records SET folded='x' WHERE entity_id='entity-a'")

    with pytest.raises(LexicalIndexError) as caught:
        verify_lexical_index(workspace, config)

    message = str(caught.value)
    for forbidden in ("entity-", "scope-", "pvc", "nhua", digest):
        assert forbidden not in message
    json.dumps({"message": message})
