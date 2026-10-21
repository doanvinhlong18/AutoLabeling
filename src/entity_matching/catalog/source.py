import hashlib
import json
import sqlite3
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid5

from pydantic import ValidationError

from entity_matching.catalog.contracts import CloneManifest
from entity_matching.schemas import CanonicalEntity


class CatalogError(ValueError):
    pass


def encoded(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest_file(path: Path) -> dict:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return {"sha256": digest.hexdigest(), "bytes": size}


def read_only(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    connection.execute("PRAGMA query_only=ON")
    connection.execute("PRAGMA cache_size=-32768")
    return connection


def lock_source(directory: Path) -> tuple[CloneManifest, dict]:
    directory = directory.resolve()
    if directory.name.endswith(".partial"):
        raise CatalogError("Partial source is not accepted")
    try:
        path = directory / "manifest.json"
        if path.resolve().parent != directory:
            raise CatalogError("Source path escapes the dataset")
        manifest = CloneManifest.model_validate_json(path.read_bytes())
        required = {"clone.sqlite3", "entities.jsonl", "quarantine.jsonl"}
        if set(manifest.files) != required:
            raise CatalogError("Unsupported source artifact set")
        actual = {}
        for name, expected in manifest.files.items():
            artifact = directory / name
            if artifact.resolve().parent != directory:
                raise CatalogError("Source path escapes the dataset")
            actual[name] = digest_file(artifact)
            if actual[name] != expected.model_dump():
                raise CatalogError("Source artifact integrity mismatch")
        lock = {
            "schema_version": "catalog_source_lock.v1",
            "run_id": manifest.run_id,
            "source_id": manifest.source_id,
            "entity_namespace": str(manifest.entity_namespace),
            "manifest": digest_file(path),
            "files": actual,
            "entities": manifest.entities.model_dump(),
            "isolation": manifest.isolation,
        }
        return manifest, lock
    except (OSError, ValidationError, ValueError) as error:
        if isinstance(error, CatalogError):
            raise
        raise CatalogError("Cannot validate source manifest or artifacts") from None


@dataclass
class CatalogRecord:
    entity: CanonicalEntity
    record_sha256: str
    context: dict


def _next_json(stream) -> dict:
    try:
        value = json.loads(next(stream))
    except (StopIteration, UnicodeError, ValueError):
        raise CatalogError("Source JSONL is missing, truncated or invalid") from None
    if not isinstance(value, dict):
        raise CatalogError("Source JSONL must contain objects")
    return value


def iter_catalog(directory: Path, manifest: CloneManifest):
    query = """
        SELECT m.ID, m.CompanyID, m.MaterialGoodsName, m.UnitID,
               u.ID, u.UnitName, u.CompanyID, m.MaterialGoodsCategoryID,
               c.ID, c.CompanyID, c.ParentID, m.IsActive, m.MaterialGoodsType,
               m.ExtraAttributes, m.MaterialGoodsCode
        FROM MaterialGoods m LEFT JOIN Unit u ON m.UnitID=u.ID
        LEFT JOIN MaterialGoodsCategory c ON m.MaterialGoodsCategoryID=c.ID
        ORDER BY m.ID
    """
    connection = read_only(directory / "clone.sqlite3")
    accepted = quarantined = input_rows = missing_units = 0
    try:
        with (
            (directory / "entities.jsonl").open("rb") as entities,
            (directory / "quarantine.jsonl").open("rb") as quarantine,
        ):
            for position, row in enumerate(connection.execute(query)):
                input_rows += 1
                row_id, scope, name, unit_id, resolved_unit, unit_name = row[:6]
                reasons = []
                for value, reason in (
                    (row_id, "INVALID_SOURCE_ROW_ID"),
                    (scope, "SCOPE_MISSING"),
                    (name, "NAME_MISSING"),
                ):
                    if not isinstance(value, str) or not value.strip():
                        reasons.append(reason)
                if unit_name is not None and not isinstance(unit_name, str):
                    reasons.append("INVALID_UNIT_NAME")
                if unit_id is not None and resolved_unit is None:
                    reasons.append("UNIT_REFERENCE_NOT_FOUND")
                    missing_units += 1
                if reasons:
                    disposition = _next_json(quarantine)
                    if disposition != {
                        "source_row_position": position,
                        "source_row_id": row_id,
                        "status": "quarantined",
                        "reason_codes": reasons,
                    }:
                        raise CatalogError("Source quarantine reconciliation failed")
                    quarantined += 1
                    continue
                payload = _next_json(entities)
                try:
                    entity = CanonicalEntity.model_validate_json(encoded(payload))
                except ValidationError:
                    raise CatalogError("Catalog entity schema validation failed") from None
                key = json.dumps(
                    [manifest.source_id, scope, row_id], ensure_ascii=False, separators=(",", ":")
                )
                if (
                    entity.source_id != manifest.source_id
                    or entity.source_row_id != row_id
                    or entity.scope_id != scope
                    or entity.raw.name != name
                    or entity.raw.unit_name != unit_name
                    or entity.provenance.ingest_id != manifest.run_id
                    or entity.provenance.source_row_position != position
                    or entity.entity_id != uuid5(manifest.entity_namespace, key)
                    or entity.normalized is not None
                    or entity.attributes
                ):
                    raise CatalogError("Catalog identity, provenance or raw source mismatch")
                accepted += 1
                context = {
                    "unit_id": unit_id,
                    "unit_target_id": resolved_unit,
                    "unit_name": unit_name,
                    "unit_owner": row[6],
                    "category_id": row[7],
                    "category_target_id": row[8],
                    "category_owner": row[9],
                    "category_parent_id": row[10],
                    "is_active": row[11],
                    "material_goods_type": row[12],
                    "extra_attributes": row[13],
                    "internal_code": row[14],
                }
                record_hash = hashlib.sha256(encoded(entity.model_dump(mode="json"))).hexdigest()
                yield CatalogRecord(entity, record_hash, context)
            if next(entities, None) is not None or next(quarantine, None) is not None:
                raise CatalogError("Unexpected trailing source rows")
        if (input_rows, accepted, quarantined, missing_units) != (
            manifest.entities.input_rows,
            manifest.entities.accepted_rows,
            manifest.entities.quarantined_rows,
            manifest.entities.missing_unit_references,
        ):
            raise CatalogError("Source row counts do not reconcile")
    except (OSError, sqlite3.Error, UnicodeError):
        raise CatalogError("Cannot read catalog source safely") from None
    finally:
        connection.close()


def validate_tables(directory: Path, manifest: CloneManifest) -> dict:
    allowed = {
        "MaterialGoods",
        "Unit",
        "MaterialGoodsCategory",
        "MaterialGoodsConvertUnit",
        "MaterialGoodsSpecifications",
        "EbOrganizationUnit",
    }
    try:
        tables = {table["table"]: table["rows"] for table in manifest.tables}
    except (KeyError, TypeError):
        raise CatalogError("Invalid catalog table metadata") from None
    if set(tables) != allowed or len(manifest.tables) != len(allowed):
        raise CatalogError("Unexpected catalog table set")
    connection = read_only(directory / "clone.sqlite3")
    try:
        actual = {
            name: connection.execute('SELECT COUNT(*) FROM "' + name + '"').fetchone()[0]
            for name in sorted(allowed)
        }
        if actual != tables or actual["MaterialGoods"] != manifest.entities.input_rows:
            raise CatalogError("Catalog table counts do not reconcile")
        return actual
    except sqlite3.Error:
        raise CatalogError("Cannot validate catalog table schema") from None
    finally:
        connection.close()


def inspect_catalog(directory: Path) -> dict:
    manifest, lock = lock_source(directory)
    tables = validate_tables(directory, manifest)
    scopes = Counter()
    with tempfile.TemporaryDirectory(prefix="emlab-preflight-") as temporary:
        connection = sqlite3.connect(str(Path(temporary) / "uniqueness.sqlite3"))
        connection.execute("CREATE TABLE seen (entity_id TEXT PRIMARY KEY, row_id TEXT UNIQUE)")
        try:
            for record in iter_catalog(directory, manifest):
                connection.execute(
                    "INSERT INTO seen VALUES (?, ?)",
                    (str(record.entity.entity_id), record.entity.source_row_id),
                )
                scopes[record.entity.scope_id] += 1
        except sqlite3.IntegrityError:
            raise CatalogError("Duplicate catalog record identity") from None
        finally:
            connection.close()
    if lock_source(directory)[1] != lock:
        raise CatalogError("Source changed during preflight")
    return {
        "schema_version": "catalog_inspection.v1",
        "mode": "read_only_preflight",
        "source_manifest_sha256": lock["manifest"]["sha256"],
        "input_rows": manifest.entities.input_rows,
        "accepted_rows": manifest.entities.accepted_rows,
        "quarantined_rows": manifest.entities.quarantined_rows,
        "eligible_companies": len(scopes),
        "table_counts": tables,
        "full_entity_schema_validation": True,
        "raw_mutations": 0,
    }
