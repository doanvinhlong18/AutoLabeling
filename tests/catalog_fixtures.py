import json
import sqlite3
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from entity_matching.catalog.source import digest_file


def refresh_manifest(root: Path):
    manifest = json.loads((root / "manifest.json").read_bytes())
    manifest["files"] = {
        name: digest_file(root / name)
        for name in ("clone.sqlite3", "entities.jsonl", "quarantine.jsonl")
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def make_catalog(root: Path) -> Path:
    root.mkdir()
    connection = sqlite3.connect(root / "clone.sqlite3")
    connection.executescript("""
        CREATE TABLE MaterialGoods (
            ID TEXT PRIMARY KEY, CompanyID TEXT, MaterialGoodsName TEXT, UnitID TEXT,
            MaterialGoodsCategoryID TEXT, IsActive INTEGER, MaterialGoodsType INTEGER,
            ExtraAttributes TEXT, MaterialGoodsCode TEXT);
        CREATE TABLE Unit (ID TEXT PRIMARY KEY, CompanyID TEXT, UnitName TEXT);
        CREATE TABLE MaterialGoodsCategory (
            ID TEXT PRIMARY KEY, CompanyID TEXT, ParentID TEXT);
        CREATE TABLE MaterialGoodsConvertUnit (
            ID TEXT PRIMARY KEY, MaterialGoodsID TEXT, UnitID TEXT);
        CREATE TABLE MaterialGoodsSpecifications (
            ID TEXT PRIMARY KEY, MaterialGoodsID TEXT,
            MaterialGoodsSpecificationsCode TEXT, MaterialGoodsSpecificationsName TEXT);
        CREATE TABLE EbOrganizationUnit (ID TEXT PRIMARY KEY);
    """)
    connection.executemany(
        "INSERT INTO Unit VALUES (?, ?, ?)",
        [
            ("unit-a", "fabricated-company-a", "c\u00e1i"),
            ("unit-c", "fabricated-company-c", "c\u00e1i"),
        ],
    )
    rows = [
        ("row-a", "fabricated-company-a", "B\u00fat xanh 0.5 mm", "unit-a"),
        ("row-b", "fabricated-company-a", "B\u00fat xanh 0.5 mm", "unit-a"),
        ("row-c", "fabricated-company-b", "B\u00fat xanh 0.5 mm", "unit-a"),
        ("row-d", "fabricated-company-b", "But xanh 0.5 mm", None),
        ("row-e", "fabricated-company-c", "Oc M8x30", "unit-missing"),
        ("row-f", "fabricated-company-c", "  ", None),
        ("row-g", "fabricated-company-c", "B\u00fat xanh 0.7 mm", "unit-c"),
    ]
    connection.executemany(
        "INSERT INTO MaterialGoods VALUES (?, ?, ?, ?, NULL, 1, 0, ?, ?)",
        [(*row, '{"fabricated":true}', "fabricated-code") for row in rows],
    )
    connection.executemany(
        "INSERT INTO MaterialGoodsSpecifications VALUES (?, ?, ?, ?)",
        [
            ("spec-a", "row-a", "fabricated-code-a", "fabricated-spec-a"),
            ("spec-b", "row-a", "fabricated-code-b", "fabricated-spec-b"),
        ],
    )
    connection.executemany(
        "INSERT INTO MaterialGoodsConvertUnit VALUES (?, ?, ?)",
        [
            ("convert-a", "row-a", "unit-a"),
            ("convert-b", "row-a", "missing-convert-unit"),
        ],
    )
    connection.commit()
    namespace = uuid5(NAMESPACE_URL, "fabricated-catalog-namespace")
    entities = []
    quarantines = []
    for position, row in enumerate(rows):
        row_id, scope, name, unit_id = row
        reasons = ["NAME_MISSING"] if not name.strip() else []
        unit = connection.execute("SELECT UnitName FROM Unit WHERE ID=?", (unit_id,)).fetchone()
        if unit_id is not None and unit is None:
            reasons.append("UNIT_REFERENCE_NOT_FOUND")
        if reasons:
            quarantines.append(
                {
                    "source_row_position": position,
                    "source_row_id": row_id,
                    "status": "quarantined",
                    "reason_codes": reasons,
                }
            )
            continue
        key = json.dumps(
            ["fabricated:catalog", scope, row_id], ensure_ascii=False, separators=(",", ":")
        )
        entities.append(
            {
                "schema_version": "entity.v1",
                "entity_id": str(uuid5(namespace, key)),
                "source_id": "fabricated:catalog",
                "source_row_id": row_id,
                "scope_id": scope,
                "identity_id": None,
                "raw": {"name": name, "unit_name": unit[0] if unit else None},
                "normalized": None,
                "attributes": {},
                "is_synthetic": False,
                "provenance": {"ingest_id": "fabricated-run", "source_row_position": position},
            }
        )
    tables = [
        row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    ]
    counts = [
        {
            "table": table,
            "rows": connection.execute('SELECT COUNT(*) FROM "' + table + '"').fetchone()[0],
        }
        for table in tables
    ]
    connection.close()
    for name, values in [("entities.jsonl", entities), ("quarantine.jsonl", quarantines)]:
        (root / name).write_text(
            "".join(json.dumps(value, ensure_ascii=False) + "\n" for value in values),
            encoding="utf-8",
        )
    manifest = {
        "schema_version": "clone.v1",
        "status": "complete",
        "run_id": "fabricated-run",
        "started_at": "fabricated-start",
        "finished_at": "fabricated-finish",
        "source": {},
        "source_id": "fabricated:catalog",
        "entity_namespace": str(namespace),
        "isolation": "read-committed",
        "tls_certificate_verified": True,
        "filters": {},
        "tables": counts,
        "entities": {
            "input_rows": len(rows),
            "accepted_rows": len(entities),
            "quarantined_rows": len(quarantines),
            "missing_unit_references": 1,
        },
        "tax_inputs": None,
        "warnings": [],
        "files": {},
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    refresh_manifest(root)
    return root
