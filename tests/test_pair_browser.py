import hashlib
import json
import os
import sqlite3

import pytest
from pair_fixtures import make_pair_snapshot

from entity_matching import pair_browser
from entity_matching.data_browser import MASKED, BrowserError, DataBrowser, encode_response
from entity_matching.pair_browser import joined_pairs


@pytest.fixture
def browser(tmp_path):
    return DataBrowser(make_pair_snapshot(tmp_path / "pairs"))


def fingerprint(root):
    return {
        path.name: (path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
        for path in root.iterdir()
    }


def test_join_is_read_only_and_does_not_infer_identity_from_repeated_names(browser):
    before = fingerprint(browser.root)
    page = joined_pairs(browser, "", 0, 1, True)
    bundle = page["rows"][0]
    assert page["kind"] == "pairs"
    assert bundle["schema_version"] == "joined_pair.v1"
    assert bundle["left"]["name"] == bundle["right"]["name"] == "fabricated-private-name"
    assert bundle["left"]["entity_id"] != bundle["right"]["entity_id"]
    assert bundle["left"]["scope_id"] != bundle["right"]["scope_id"]
    assert bundle["pair"]["label"] is None
    assert bundle["pair"]["label_status"] == "unlabeled"
    assert bundle["left"]["trusted_unit_name"] == "fabricated-unit"
    assert bundle["right"]["trusted_unit_name"] is None
    assert bundle["right"]["raw_unit_name"] == "fabricated-raw-unit"
    assert bundle["right"]["quality_flags"] == ["UNIT_OWNER_MISMATCH"]
    assert bundle["right"]["evidence"][1]["value"] is None
    assert bundle["right"]["evidence"][1]["status"] == "untrusted"
    assert fingerprint(browser.root) == before


def test_masking_happens_before_join_values_are_serialized(browser):
    page = joined_pairs(browser, "", 0, 25, False)
    assert page["rows"] == [MASKED, MASKED]
    assert b"fabricated" not in encode_response(page)


def test_cursor_pages_and_revision_track_both_inputs(browser):
    first = joined_pairs(browser, "", 0, 1, True)
    second = joined_pairs(browser, "", first["next_cursor"], 1, True, first["revision"])
    assert first["rows"][0]["pair"]["pair_id"] != second["rows"][0]["pair"]["pair_id"]
    assert second["next_cursor"] is None
    assert first["revision"] == second["revision"]


@pytest.mark.parametrize("filename", ["catalog.sqlite3", "candidate_pairs.jsonl"])
def test_drift_of_either_input_stops_pagination(browser, filename):
    first = joined_pairs(browser, "", 0, 1, True)
    path = browser.root / filename
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000_000))
    with pytest.raises(BrowserError, match="^FILE_CHANGED$"):
        joined_pairs(browser, "", first["next_cursor"], 1, True, first["revision"])


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM records WHERE entity_id = 'fabricated-entity-b'",
        "UPDATE records SET scope_id = 'fabricated-other-scope' WHERE entity_id = 'fabricated-entity-b'",
        "UPDATE records SET scope_id = NULL WHERE entity_id = 'fabricated-entity-b'",
        "UPDATE records SET source_row_id = NULL WHERE entity_id = 'fabricated-entity-b'",
        "UPDATE records SET record_sha256 = 'fabricated-other-hash' WHERE entity_id = 'fabricated-entity-b'",
        "UPDATE records SET evidence = '[]' || 'fabricated-invalid-json' WHERE entity_id = 'fabricated-entity-b'",
    ],
)
def test_broken_join_fails_closed_without_raw_error_values(browser, statement):
    with sqlite3.connect(browser.root / "catalog.sqlite3") as database:
        database.execute(statement)
    with pytest.raises(BrowserError) as caught:
        joined_pairs(browser, "", 0, 25, True)
    assert str(caught.value) in {"PAIR_REFERENCE_MISMATCH", "PAIR_INVALID"}
    assert "fabricated" not in str(caught.value)


@pytest.mark.parametrize(
    "change",
    [
        {"label": True},
        {"label_status": "positive"},
        {"right_scope_id": "fabricated-scope-a"},
        {"schema_version": "fabricated-invalid"},
    ],
)
def test_pair_contract_errors_are_sanitized(browser, change):
    path = browser.root / "candidate_pairs.jsonl"
    pair = json.loads(path.read_text().splitlines()[0])
    pair.update(change)
    path.write_text(json.dumps(pair) + "\n", encoding="utf-8")
    with pytest.raises(BrowserError, match="^PAIR_INVALID$"):
        joined_pairs(browser, "", 0, 25, True)


def test_invalid_json_lines_are_not_silently_skipped_in_join(browser):
    with (browser.root / "candidate_pairs.jsonl").open("a", encoding="utf-8") as stream:
        stream.write("fabricated-invalid-json\n")
    with pytest.raises(BrowserError, match="^PAIR_INVALID$"):
        joined_pairs(browser, "", 0, 25, True)


def test_evidence_hash_mismatch_is_not_published(browser):
    with sqlite3.connect(browser.root / "catalog.sqlite3") as database:
        payload = database.execute("SELECT evidence FROM records LIMIT 1").fetchone()[0]
        evidence = json.loads(payload)
        evidence[0]["record_sha256"] = "fabricated-other-hash"
        database.execute(
            "UPDATE records SET evidence = ? WHERE entity_id = ?",
            (json.dumps(evidence), "fabricated-entity-a"),
        )
    with pytest.raises(BrowserError, match="^PAIR_INVALID$"):
        joined_pairs(browser, "", 0, 25, True)


def test_duplicate_entity_references_are_not_arbitrarily_selected(browser):
    with sqlite3.connect(browser.root / "catalog.sqlite3") as database:
        database.execute("CREATE TABLE duplicate_records AS SELECT * FROM records")
        database.execute("DROP TABLE records")
        database.execute("ALTER TABLE duplicate_records RENAME TO records")
        database.execute("INSERT INTO records SELECT * FROM records LIMIT 1")
    with pytest.raises(BrowserError, match="^PAIR_REFERENCE_MISMATCH$"):
        joined_pairs(browser, "", 0, 25, True)


@pytest.mark.parametrize("suffix", ["-wal", "-journal"])
def test_live_catalog_is_rejected(browser, suffix):
    (browser.root / ("catalog.sqlite3" + suffix)).touch()
    with pytest.raises(BrowserError, match="^SQLITE_LIVE_UNSUPPORTED$"):
        joined_pairs(browser, "", 0, 25, True)


def test_missing_snapshot_and_traversal_do_not_fallback_to_demo(browser):
    with pytest.raises(BrowserError, match="^PATH_FORBIDDEN$"):
        joined_pairs(browser, "../outside", 0, 25, True)
    (browser.root / "candidate_pairs.jsonl").unlink()
    with pytest.raises(BrowserError, match="^PATH_NOT_FOUND$"):
        joined_pairs(browser, "", 0, 25, True)


@pytest.mark.parametrize(
    "change",
    [
        {"query_entity_id": "fabricated-unrelated-entity"},
        {"target_entity_id": []},
        {"rank": True},
        {"rank": 0},
        {"score": "fabricated-score"},
        {"k": 11},
        {"score_direction": "higher_is_better"},
        {"method": "fabricated-method"},
    ],
)
def test_retrieval_must_reference_pair_and_preserve_score_semantics(browser, change):
    path = browser.root / "candidate_pairs.jsonl"
    pair = json.loads(path.read_text().splitlines()[0])
    pair["retrieval"][0].update(change)
    path.write_text(json.dumps(pair) + "\n", encoding="utf-8")
    with pytest.raises(BrowserError, match="^PAIR_INVALID$"):
        joined_pairs(browser, "", 0, 25, True)


def test_join_response_has_a_bounded_buffer(browser, monkeypatch):
    monkeypatch.setattr(pair_browser, "MAX_RESPONSE_BYTES", 1000)
    with pytest.raises(BrowserError, match="^PAGE_TOO_LARGE$"):
        joined_pairs(browser, "", 0, 25, True)


def test_catalog_drift_during_a_join_is_rejected(browser, monkeypatch):
    original = browser.lines_page

    def changed(*args, **kwargs):
        page = original(*args, **kwargs)
        path = browser.root / "catalog.sqlite3"
        os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000_000))
        return page

    monkeypatch.setattr(browser, "lines_page", changed)
    with pytest.raises(BrowserError, match="^FILE_CHANGED$"):
        joined_pairs(browser, "", 0, 25, True)


def test_entity_identifiers_are_bound_values_not_executable_sql(browser):
    before = fingerprint(browser.root)
    path = browser.root / "candidate_pairs.jsonl"
    pair = json.loads(path.read_text().splitlines()[0])
    pair["left_entity_id"] = "' UNION SELECT * FROM records --"
    pair["retrieval"][0]["query_entity_id"] = pair["left_entity_id"]
    path.write_text(json.dumps(pair) + "\n", encoding="utf-8")
    with pytest.raises(BrowserError, match="^PAIR_REFERENCE_MISMATCH$"):
        joined_pairs(browser, "", 0, 25, True)
    assert fingerprint(browser.root)["catalog.sqlite3"] == before["catalog.sqlite3"]
