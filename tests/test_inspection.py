import hashlib
import json

import pytest

from entity_matching.ingestion.inspection import InspectionError, inspect_source


def write_inputs(tmp_path, rows, headers):
    rows_path = tmp_path / "rows.json"
    headers_path = tmp_path / "headers.json"
    rows_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    headers_path.write_text(json.dumps(headers), encoding="utf-8")
    return rows_path, headers_path


def example_row(**updates):
    row = {
        "id": "PRIVATE-ROW-ID",
        "saBillTaxID": "PRIVATE-INVOICE-ID",
        "description": "PRIVATE-ITEM-NAME",
        "unitName": "unit",
    }
    row.update(updates)
    return row


def example_header(**updates):
    header = {"id": "PRIVATE-INVOICE-ID", "companyID": "PRIVATE-COMPANY-ID"}
    header.update(updates)
    return header


def test_fabricated_fixture_preflight_is_read_only(source_config, fixture_paths):
    rows_path, headers_path = fixture_paths
    original_rows = rows_path.read_bytes()
    original_headers = headers_path.read_bytes()
    report = inspect_source(rows_path, headers_path, source_config)
    assert report.valid_rows == 2
    assert report.blocked_rows == 0
    assert report.distinct_valid_raw_names == 1
    assert report.valid_rows_missing_unit_name == 1
    assert report.distinct_scopes == 1
    assert report.source_sha256 == hashlib.sha256(original_rows).hexdigest()
    assert rows_path.read_bytes() == original_rows
    assert headers_path.read_bytes() == original_headers


def test_report_does_not_expose_raw_values(tmp_path, source_config):
    paths = write_inputs(tmp_path, [example_row()], [example_header()])
    output = inspect_source(*paths, source_config).model_dump_json()
    for private_value in [
        "PRIVATE-ROW-ID",
        "PRIVATE-INVOICE-ID",
        "PRIVATE-ITEM-NAME",
        "PRIVATE-COMPANY-ID",
    ]:
        assert private_value not in output
    assert len(list(tmp_path.iterdir())) == 2


@pytest.mark.parametrize("headers", [[example_header(companyID=None)], []])
def test_missing_scope_or_header_blocks_row(tmp_path, source_config, headers):
    paths = write_inputs(tmp_path, [example_row()], headers)
    report = inspect_source(*paths, source_config)
    assert report.valid_rows == 0
    assert report.blocked_rows == 1
    assert sum(report.reason_counts.values()) == 1
    assert report.distinct_scopes == 0


@pytest.mark.parametrize("row", [None, 42, example_row(description=""), example_row(id=123)])
def test_invalid_record_is_counted_without_coercion(tmp_path, source_config, row):
    paths = write_inputs(tmp_path, [row], [example_header()])
    report = inspect_source(*paths, source_config)
    assert report.blocked_rows == 1
    assert report.reason_counts == {"INVALID_RECORD_SCHEMA": 1}


def test_duplicate_header_id_fails_without_exposing_values(tmp_path, source_config):
    paths = write_inputs(tmp_path, [example_row()], [example_header(), example_header()])
    with pytest.raises(InspectionError, match="Duplicate header IDs") as captured:
        inspect_source(*paths, source_config)
    assert "PRIVATE" not in str(captured.value)


def test_duplicate_record_id_fails(tmp_path, source_config):
    paths = write_inputs(tmp_path, [example_row(), example_row()], [example_header()])
    with pytest.raises(InspectionError, match="Duplicate record IDs"):
        inspect_source(*paths, source_config)


def test_same_source_row_id_in_different_scopes_is_distinct(tmp_path, source_config):
    paths = write_inputs(
        tmp_path,
        [example_row(), example_row(saBillTaxID="other-invoice")],
        [example_header(), example_header(id="other-invoice", companyID="other-company")],
    )
    report = inspect_source(*paths, source_config)
    assert report.valid_rows == 2
    assert report.distinct_scopes == 2


@pytest.mark.parametrize("payload", ['{"root": []}', "[", '[{"quantity": NaN}]'])
def test_invalid_json_or_root_fails(tmp_path, source_config, payload):
    paths = write_inputs(tmp_path, [], [])
    paths[0].write_text(payload, encoding="utf-8")
    with pytest.raises(InspectionError):
        inspect_source(*paths, source_config)


def test_empty_arrays_produce_reconciled_report(tmp_path, source_config):
    report = inspect_source(*write_inputs(tmp_path, [], []), source_config)
    assert report.input_rows == report.valid_rows == report.blocked_rows == 0
    assert report.reason_counts == {}
