import json
import math
import sqlite3
import time

from pydantic import ValidationError

from entity_matching.catalog.contracts import BundleRecord, CandidatePair, PairBundle
from entity_matching.data_browser import (
    MAX_JSON_BYTES,
    MAX_RESPONSE_BYTES,
    BrowserError,
    DataBrowser,
    encode_response,
    revision,
    sqlite_authorizer,
)


def joined_pairs(
    browser: DataBrowser,
    relative: str,
    cursor: int,
    limit: int,
    reveal: bool,
    expected_revision: str = "",
) -> dict:
    directory = browser.resolve(relative)
    if not directory.is_dir():
        raise BrowserError("NOT_DIRECTORY")
    pairs_path = browser.file(browser.relative(directory / "candidate_pairs.jsonl"), "jsonl")
    catalog_path = browser.file(browser.relative(directory / "catalog.sqlite3"), "sqlite")

    def check_catalog():
        if any(
            catalog_path.with_name(catalog_path.name + suffix).exists()
            for suffix in ("-wal", "-journal")
        ):
            raise BrowserError("SQLITE_LIVE_UNSUPPORTED", 409)

    def current_revision():
        check_catalog()
        return f"{revision(pairs_path)}:{revision(catalog_path)}"

    before = current_revision()
    if expected_revision and expected_revision != before:
        raise BrowserError("FILE_CHANGED", 409)
    page = browser.lines_page(
        browser.relative(pairs_path), cursor, limit, reveal, revision(pairs_path), "jsonl"
    )
    page.update(kind="pairs", revision=before)
    if page["invalid"]:
        raise BrowserError("PAIR_INVALID")
    if reveal and page["rows"]:
        try:
            pairs = [CandidatePair.model_validate(row) for row in page["rows"]]
            for pair in pairs:
                directions = {
                    (pair.left_entity_id, pair.right_entity_id),
                    (pair.right_entity_id, pair.left_entity_id),
                }
                if not pair.retrieval or len(pair.retrieval) > 20:
                    raise BrowserError("PAIR_INVALID")
                for hit in pair.retrieval:
                    if (
                        not isinstance(hit.get("query_entity_id"), str)
                        or not isinstance(hit.get("target_entity_id"), str)
                        or (hit["query_entity_id"], hit["target_entity_id"]) not in directions
                        or type(hit.get("rank")) is not int
                        or type(hit.get("k")) is not int
                        or not 1 <= hit["rank"] <= hit["k"] <= 10
                        or type(hit.get("score")) not in (int, float)
                        or not math.isfinite(hit["score"])
                        or hit.get("score_direction") != "lower_is_better"
                        or hit.get("method") != "bm25_name_only"
                    ):
                        raise BrowserError("PAIR_INVALID")
            identifiers = sorted(
                {
                    identifier
                    for pair in pairs
                    for identifier in (pair.left_entity_id, pair.right_entity_id)
                }
            )
            deadline = time.monotonic() + 2.0
            connection = sqlite3.connect(catalog_path.as_uri() + "?mode=ro&immutable=1", uri=True)
            try:
                connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_JSON_BYTES)
                connection.execute("PRAGMA query_only=ON")
                connection.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
                connection.set_authorizer(sqlite_authorizer)
                placeholders = ",".join("?" for identifier in identifiers)
                rows = connection.execute(
                    "SELECT entity_id, source_row_id, scope_id, raw_name, raw_unit_name, "
                    "trusted_unit_name, record_sha256, flags, evidence FROM records "
                    f"WHERE entity_id IN ({placeholders})",
                    identifiers,
                )
                records = {}
                response_bytes = 0
                for row in rows:
                    (
                        entity_id,
                        source_row_id,
                        scope,
                        name,
                        raw_unit,
                        unit,
                        digest,
                        flags,
                        evidence,
                    ) = row
                    if (
                        entity_id in records
                        or not isinstance(scope, str)
                        or not scope.strip()
                        or not isinstance(source_row_id, str)
                        or not source_row_id.strip()
                    ):
                        raise BrowserError("PAIR_REFERENCE_MISMATCH")
                    record = BundleRecord(
                        entity_id=entity_id,
                        record_sha256=digest,
                        name=name,
                        trusted_unit_name=unit,
                        quality_flags=json.loads(flags),
                        evidence=json.loads(evidence),
                    )
                    displayed = dict(
                        record.model_dump(),
                        source_row_id=source_row_id,
                        scope_id=scope,
                        raw_unit_name=raw_unit,
                    )
                    response_bytes += len(encode_response(displayed))
                    if response_bytes > MAX_RESPONSE_BYTES // 2:
                        raise BrowserError("PAGE_TOO_LARGE", 413)
                    records[entity_id] = (scope, record, displayed)
                result = []
                result_bytes = 0
                for pair in pairs:
                    if pair.left_entity_id not in records or pair.right_entity_id not in records:
                        raise BrowserError("PAIR_REFERENCE_MISMATCH")
                    left_scope, left, left_display = records[pair.left_entity_id]
                    right_scope, right, right_display = records[pair.right_entity_id]
                    if left_scope != pair.left_scope_id or right_scope != pair.right_scope_id:
                        raise BrowserError("PAIR_REFERENCE_MISMATCH")
                    bundle = PairBundle(pair=pair, left=left, right=right)
                    displayed = dict(
                        bundle.model_dump(),
                        schema_version="joined_pair.v1",
                        left=left_display,
                        right=right_display,
                    )
                    result_bytes += len(encode_response(displayed))
                    if result_bytes > MAX_RESPONSE_BYTES // 2:
                        raise BrowserError("PAGE_TOO_LARGE", 413)
                    result.append(displayed)
                page["rows"] = result
            finally:
                connection.close()
        except sqlite3.Error:
            raise BrowserError("SQLITE_READ_FAILED") from None
        except (ValidationError, ValueError, TypeError, RecursionError):
            raise BrowserError("PAIR_INVALID") from None
    if current_revision() != before:
        raise BrowserError("FILE_CHANGED", 409)
    encode_response(page)
    return page
