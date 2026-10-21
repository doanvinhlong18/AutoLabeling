import hashlib
import json
from collections import Counter
from pathlib import Path

from pydantic import Field, ValidationError, model_validator

from entity_matching.ingestion.identity import make_record_id
from entity_matching.schemas import RawRecord, SourceConfig, StrictModel


class InspectionError(ValueError):
    pass


class InspectionReport(StrictModel):
    mode: str = "read_only_preflight"
    source_id: str
    source_sha256: str
    headers_sha256: str
    input_rows: int = Field(ge=0)
    header_rows: int = Field(ge=0)
    valid_rows: int = Field(ge=0)
    blocked_rows: int = Field(ge=0)
    distinct_scopes: int = Field(ge=0)
    distinct_valid_raw_names: int = Field(ge=0)
    valid_rows_missing_unit_name: int = Field(ge=0)
    reason_counts: dict[str, int]

    @model_validator(mode="after")
    def reconcile(self) -> "InspectionReport":
        if self.input_rows != self.valid_rows + self.blocked_rows:
            raise ValueError("Preflight row counts must reconcile")
        if self.blocked_rows != sum(self.reason_counts.values()):
            raise ValueError("Preflight reason counts must reconcile")
        return self


def reject_constant(value: str) -> None:
    raise ValueError("Nonfinite JSON constants are not supported")


def read_array(path: Path) -> tuple[bytes, list]:
    try:
        content = path.read_bytes()
        payload = json.loads(content.decode("utf-8-sig"), parse_constant=reject_constant)
    except (OSError, UnicodeError, ValueError) as error:
        raise InspectionError("Cannot read input as a valid UTF-8 JSON array") from error
    if not isinstance(payload, list):
        raise InspectionError("Input root must be a JSON array")
    return content, payload


def header_scopes(headers: list, config: SourceConfig) -> dict[str, str | None]:
    scopes = {}
    for header in headers:
        if not isinstance(header, dict):
            raise InspectionError("Header entries must be objects")
        header_id = header.get(config.fields.header_id)
        if not isinstance(header_id, str) or not header_id.strip():
            raise InspectionError("Header IDs must be nonblank strings")
        if header_id in scopes:
            raise InspectionError("Duplicate header IDs prevent safe scope enrichment")
        scope_id = header.get(config.fields.scope_id)
        scopes[header_id] = scope_id if isinstance(scope_id, str) and scope_id.strip() else None
    return scopes


def inspect_source(rows_path: Path, headers_path: Path, config: SourceConfig) -> InspectionReport:
    source_bytes, rows = read_array(rows_path)
    header_bytes, headers = read_array(headers_path)
    scopes = header_scopes(headers, config)
    reason_counts = Counter()
    valid_ids = set()
    valid_scopes = set()
    valid_names = set()
    missing_units = 0
    valid_rows = 0
    for row in rows:
        if not isinstance(row, dict):
            reason_counts["INVALID_RECORD_SCHEMA"] += 1
            continue
        try:
            record = RawRecord.model_validate(
                {
                    "source_row_id": row.get(config.fields.row_id),
                    "invoice_id": row.get(config.fields.invoice_id),
                    "name": row.get(config.fields.name),
                    "unit_name": row.get(config.fields.unit_name),
                }
            )
        except ValidationError:
            reason_counts["INVALID_RECORD_SCHEMA"] += 1
            continue
        if record.invoice_id not in scopes:
            reason_counts["HEADER_NOT_FOUND"] += 1
            continue
        scope_id = scopes[record.invoice_id]
        if scope_id is None:
            reason_counts["SCOPE_MISSING"] += 1
            continue
        record_id = make_record_id(config, scope_id, record.source_row_id)
        if record_id in valid_ids:
            raise InspectionError("Duplicate record IDs prevent safe ingestion")
        valid_ids.add(record_id)
        valid_scopes.add(scope_id)
        valid_names.add(record.name)
        valid_rows += 1
        if record.unit_name is None or not record.unit_name.strip():
            missing_units += 1
    return InspectionReport(
        source_id=config.source_id,
        source_sha256=hashlib.sha256(source_bytes).hexdigest(),
        headers_sha256=hashlib.sha256(header_bytes).hexdigest(),
        input_rows=len(rows),
        header_rows=len(headers),
        valid_rows=valid_rows,
        blocked_rows=len(rows) - valid_rows,
        distinct_scopes=len(valid_scopes),
        distinct_valid_raw_names=len(valid_names),
        valid_rows_missing_unit_name=missing_units,
        reason_counts=dict(sorted(reason_counts.items())),
    )
