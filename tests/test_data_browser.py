import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from entity_matching.data_browser import (
    MASKED,
    MAX_JSON_BYTES,
    MAX_LINE_BYTES,
    BrowserError,
    DataBrowser,
    encode_response,
    page_integer,
    sqlite_authorizer,
)


@pytest.fixture
def browser(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    records = [
        {"id": index, "scope_id": f"fabricated-tenant-{index % 2}", "name": "Bút giả"}
        for index in range(7)
    ]
    (root / "records.json").write_text(json.dumps(records), encoding="utf-8")
    (root / "records.jsonl").write_text(
        "\ufeff" + "\r\n".join(json.dumps(row, ensure_ascii=False) for row in records),
        encoding="utf-8",
    )
    (root / "notes.md").write_text("fabricated-private-contact\nsecond line\n", encoding="utf-8")
    connection = sqlite3.connect(root / "catalog.sqlite3")
    connection.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, scope_id TEXT, name TEXT)")
    connection.executemany(
        "INSERT INTO records VALUES (?, ?, ?)",
        [(row["id"], row["scope_id"], row["name"]) for row in records],
    )
    connection.execute('CREATE TABLE "odd""table" ("odd""column" TEXT)')
    connection.execute('INSERT INTO "odd""table" VALUES (?)', ("fabricated-value",))
    connection.commit()
    connection.close()
    return DataBrowser(root)


def test_inventory_is_real_and_does_not_return_absolute_root(browser):
    entries = browser.listing("")["entries"]
    assert {entry["name"] for entry in entries} == {
        "catalog.sqlite3",
        "records.json",
        "records.jsonl",
        "notes.md",
    }
    assert str(browser.root) not in json.dumps(entries)


@pytest.mark.parametrize("path", ["../outside", "/absolute", "C:/outside", "..\\outside"])
def test_paths_cannot_escape_root(browser, path):
    with pytest.raises(BrowserError, match="PATH_FORBIDDEN"):
        browser.resolve(path)


def test_symlink_escape_is_denied(browser, tmp_path):
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    link = browser.root / "escape.json"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks require OS permissions")
    with pytest.raises(BrowserError, match="PATH_FORBIDDEN"):
        browser.resolve("escape.json")
    assert "escape.json" not in {entry["name"] for entry in browser.listing("")["entries"]}


def test_json_pages_require_reveal_for_business_values(browser):
    masked = browser.json_page("records.json", 0, 3, False)
    assert masked["rows"] == [MASKED] * 3
    assert "fabricated-tenant" not in json.dumps(masked)
    assert masked["total"] == 7
    assert masked["next_offset"] == 3
    observed = browser.json_page("records.json", 3, 3, True)
    assert [row["id"] for row in observed["rows"]] == [3, 4, 5]
    assert observed["rows"][0]["scope_id"] == "fabricated-tenant-1"


def test_large_or_invalid_json_has_sanitized_errors(browser):
    path = browser.root / "invalid.json"
    path.write_text("fabricated-private-contact", encoding="utf-8")
    with pytest.raises(BrowserError, match="^CONTENT_INVALID$"):
        browser.json_page(path.name, 0, 25, True)
    path.write_bytes(b" " * (MAX_JSON_BYTES + 1))
    with pytest.raises(BrowserError, match="^JSON_TOO_LARGE$"):
        browser.json_page(path.name, 0, 25, True)


def test_jsonl_byte_cursors_visit_all_rows_without_materialization(browser, monkeypatch):
    monkeypatch.setattr(Path, "read_text", lambda *_args, **_kwargs: pytest.fail("full read"))
    cursor, observed, expected_revision = 0, [], ""
    while cursor is not None:
        page = browser.lines_page("records.jsonl", cursor, 2, True, expected_revision)
        observed.extend(page["rows"])
        expected_revision = page["revision"]
        cursor = page["next_cursor"]
    assert [row["id"] for row in observed] == list(range(7))


def test_jsonl_invalid_rows_are_counted_and_not_echoed(browser):
    (browser.root / "invalid.jsonl").write_text(
        '{"id":1}\nfabricated-private-contact\n{"id":2}\n', encoding="utf-8"
    )
    page = browser.lines_page("invalid.jsonl", 0, 25, False)
    assert page["invalid"] == 1
    assert page["rows"] == [MASKED, MASKED]
    assert "fabricated-private-contact" not in json.dumps(page)


def test_cursor_revision_and_line_limits_are_enforced(browser):
    page = browser.lines_page("records.jsonl", 0, 2, True)
    with pytest.raises(BrowserError, match="CURSOR_INVALID"):
        browser.lines_page("records.jsonl", 5, 2, True)
    with (browser.root / "records.jsonl").open("ab") as stream:
        stream.write(b"\n{}")
    with pytest.raises(BrowserError, match="FILE_CHANGED"):
        browser.lines_page("records.jsonl", page["next_cursor"], 2, True, page["revision"])
    (browser.root / "large.jsonl").write_bytes(b"x" * (MAX_LINE_BYTES + 1))
    with pytest.raises(BrowserError, match="LINE_TOO_LARGE"):
        browser.lines_page("large.jsonl", 0, 25, True)


def test_text_reader_masks_and_pages_source_text(browser):
    masked = browser.lines_page("notes.md", 0, 1, False, kind="text")
    assert masked["rows"] == [MASKED]
    observed = browser.lines_page("notes.md", masked["next_cursor"], 1, True, kind="text")
    assert observed["rows"] == ["second line"]


def test_sqlite_tables_schema_pagination_and_exact_filters(browser):
    schema = browser.sqlite_page("catalog.sqlite3", "", 0, 3, False)
    assert {table["name"] for table in schema["tables"]} == {"records", 'odd"table'}
    page = browser.sqlite_page("catalog.sqlite3", "records", 0, 3, False)
    assert page["rows"] == [[MASKED] * 3] * 3
    assert page["next_offset"] == 3
    assert "fabricated-tenant" not in json.dumps(page)
    page = browser.sqlite_page("catalog.sqlite3", "records", 3, 3, True)
    assert [row[0] for row in page["rows"]] == [3, 4, 5]
    filtered = browser.sqlite_page(
        "catalog.sqlite3", "records", 0, 25, True, "scope_id", "fabricated-tenant-1"
    )
    assert [row[0] for row in filtered["rows"]] == [1, 3, 5]
    quoted = browser.sqlite_page(
        "catalog.sqlite3", 'odd"table', 0, 25, True, 'odd"column', "fabricated-value"
    )
    assert quoted["rows"] == [["fabricated-value"]]


def test_sqlite_injection_and_masked_search_are_rejected(browser):
    with pytest.raises(BrowserError, match="TABLE_UNSUPPORTED"):
        browser.sqlite_page("catalog.sqlite3", "records; DROP TABLE records", 0, 25, True)
    with pytest.raises(BrowserError, match="COLUMN_UNSUPPORTED"):
        browser.sqlite_page("catalog.sqlite3", "records", 0, 25, True, "id OR 1=1", "x")
    with pytest.raises(BrowserError, match="REVEAL_REQUIRED"):
        browser.sqlite_page("catalog.sqlite3", "records", 0, 25, False, "name", "Bút giả")
    page = browser.sqlite_page("catalog.sqlite3", "records", 0, 25, True, "name", "' OR 1=1 --")
    assert page["rows"] == []


def test_authorizer_denies_sqlite_write_attach_and_functions():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE records (id INTEGER)")
    connection.set_authorizer(sqlite_authorizer)
    for statement in (
        "INSERT INTO records VALUES (1)",
        "DROP TABLE records",
        "ATTACH ':memory:' AS other",
        "SELECT load_extension('private')",
    ):
        with pytest.raises(sqlite3.DatabaseError):
            connection.execute(statement)
    connection.close()


def test_sqlite_live_wal_is_not_silently_ignored(browser):
    (browser.root / "catalog.sqlite3-wal").write_bytes(b"fabricated")
    with pytest.raises(BrowserError, match="SQLITE_LIVE_UNSUPPORTED"):
        browser.sqlite_page("catalog.sqlite3", "records", 0, 25, True)


def test_readers_leave_every_input_byte_and_file_inventory_unchanged(browser):
    def digests():
        return {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in browser.root.iterdir()
        }

    before = digests()
    browser.json_page("records.json", 0, 25, True)
    browser.lines_page("records.jsonl", 0, 25, True)
    browser.sqlite_page("catalog.sqlite3", "records", 0, 25, True)
    assert digests() == before


def test_page_parameters_and_non_json_numbers_are_rejected():
    assert page_integer("", 100, 25) == 25
    for value in ("-1", "nan", "101", "99999999999999999999", "１"):
        with pytest.raises(BrowserError, match="INVALID_PAGE"):
            page_integer(value, 100)
    with pytest.raises(BrowserError, match="CONTENT_INVALID"):
        encode_response({"value": float("nan")})


def test_json_integer_identity_is_never_rounded_by_javascript(browser):
    (browser.root / "integer.json").write_text('{"id":9223372036854775807}', encoding="utf-8")
    page = browser.json_page("integer.json", 0, 25, True)
    assert page["rows"][0]["id"] == {"type": "integer", "decimal": "9223372036854775807"}
    (browser.root / "overflow.json").write_text('{"number":1e999}', encoding="utf-8")
    with pytest.raises(BrowserError, match="CONTENT_INVALID"):
        browser.json_page("overflow.json", 0, 25, True)


def test_json_revision_prevents_mixed_pages(browser):
    page = browser.json_page("records.json", 0, 3, True)
    (browser.root / "records.json").write_text("[]", encoding="utf-8")
    with pytest.raises(BrowserError, match="FILE_CHANGED"):
        browser.json_page("records.json", 3, 3, True, page["revision"])


def test_sqlite_int64_and_blobs_are_explicitly_represented(browser):
    connection = sqlite3.connect(browser.root / "typed.sqlite3")
    connection.execute("CREATE TABLE typed (identifier INTEGER, payload BLOB)")
    connection.execute("INSERT INTO typed VALUES (?, ?)", (2**63 - 1, b"fabricated-bytes"))
    connection.commit()
    connection.close()
    page = browser.sqlite_page("typed.sqlite3", "typed", 0, 25, True)
    assert page["rows"] == [
        [{"type": "int64", "decimal": str(2**63 - 1)}, {"type": "blob", "bytes": 16}]
    ]


def test_overview_only_uses_reconciled_unlabeled_aggregate_reports(browser):
    directory = browser.root / "published"
    directory.mkdir()
    summary = {
        "queries": 2,
        "directed_hits": 2,
        "unique_pairs": 2,
        "no_hit_queries": 0,
        "label_status": "unlabeled",
        "dataset_purpose": "exploratory_not_gold",
    }
    reports = {
        "manifest.json": {
            "schema_version": "baseline_snapshot.v1",
            "status": "complete",
            "summary": summary,
        },
        "profile.json": {
            "schema_version": "catalog_profile.v1",
            "eligible_records": 4,
            "eligible_companies": 2,
            "scope_size_strata": {"1": 2},
            "source_dispositions": {"input_rows": 5, "quarantined_rows": 1},
        },
        "run_summary.json": summary,
        "dataset_qa.json": {
            **summary,
            "validated_records": 4,
            "status": "pass",
            "source_integrity": "pass",
            "raw_mutations": 0,
            "same_company_pairs": 0,
            "duplicate_pair_keys": 0,
            "broken_evidence_references": 0,
        },
    }
    for name, report in reports.items():
        (directory / name).write_text(json.dumps(report), encoding="utf-8")
    assert browser.overview("published")["records"] == 4
    assert browser.overview("published")["hashes_verified"] is False
    reports["dataset_qa.json"]["raw_mutations"] = 1
    (directory / "dataset_qa.json").write_text(
        json.dumps(reports["dataset_qa.json"]), encoding="utf-8"
    )
    with pytest.raises(BrowserError, match="REPORT_UNAVAILABLE"):
        browser.overview("published")
    archived = browser.root / "attempt.partial"
    archived.mkdir()
    for name, report in reports.items():
        (archived / name).write_text(json.dumps(report), encoding="utf-8")
    assert browser.json_page("attempt.partial/profile.json", 0, 25, False)["rows"] == [MASKED]
    with pytest.raises(BrowserError, match="REPORT_UNAVAILABLE"):
        browser.overview("attempt.partial")
    assert DataBrowser(archived).listing("")["partial"] is True
