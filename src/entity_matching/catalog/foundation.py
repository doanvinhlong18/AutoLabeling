import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import ExitStack
from pathlib import Path

from entity_matching.catalog.contracts import BaselineConfig, RecordQuality, SourceEvidence
from entity_matching.catalog.source import CatalogError, encoded, iter_catalog, read_only


def normalize_name(name: str) -> tuple[str, str]:
    semantic = " ".join(unicodedata.normalize("NFC", name).split())
    return semantic, unicodedata.normalize("NFC", semantic.casefold())


def query_expression(text: str) -> str:
    tokens = dict.fromkeys(re.findall(r"[^\W_]+", normalize_name(text)[1], re.UNICODE))
    return " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)


def stratum(size: int) -> int:
    return (
        0 if size == 1 else 1 if size <= 100 else 2 if size <= 1000 else 3 if size <= 10000 else 4
    )


def load_references(directory: Path) -> tuple[dict, dict, dict, dict]:
    connection = read_only(directory / "clone.sqlite3")
    converted = defaultdict(list)
    specifications = defaultdict(list)
    try:
        for row in connection.execute("""
            SELECT c.ID,c.MaterialGoodsID,c.UnitID,u.ID,u.CompanyID,u.UnitName
            FROM MaterialGoodsConvertUnit c LEFT JOIN Unit u ON c.UnitID=u.ID
            ORDER BY c.MaterialGoodsID,c.ID
        """):
            converted[row[1]].append(
                {
                    "reference_id": row[0],
                    "unit_id": row[2],
                    "target_id": row[3],
                    "owner": row[4],
                    "name": row[5],
                }
            )
        for row in connection.execute("""
            SELECT ID,MaterialGoodsID,MaterialGoodsSpecificationsCode,
                   MaterialGoodsSpecificationsName FROM MaterialGoodsSpecifications
            ORDER BY MaterialGoodsID,ID
        """):
            specifications[row[1]].append({"reference_id": row[0], "code": row[2], "name": row[3]})
        categories = {
            row[0]: {"owner": row[1], "parent_id": row[2]}
            for row in connection.execute("SELECT ID,CompanyID,ParentID FROM MaterialGoodsCategory")
        }
        raw_summary = connection.execute("""
            SELECT COUNT(*),COUNT(DISTINCT CompanyID),SUM(CompanyID IS NULL),
                   SUM(UnitID IS NULL) FROM MaterialGoods
        """).fetchone()
        summary = dict(zip(("rows", "companies", "null_company", "null_unit"), raw_summary))
        return converted, specifications, categories, summary
    finally:
        connection.close()


def reference_flag(target_id, owner, scope) -> str | None:
    if target_id is None:
        return "LOOKUP_NOT_FOUND"
    if owner is None:
        return "LOOKUP_OWNER_UNVERIFIED"
    if owner != scope:
        return "LOOKUP_CROSS_SCOPE"
    return None


def category_flags(category_id, scope, categories) -> list[str]:
    flags = []
    visited = set()
    while category_id is not None:
        if category_id in visited:
            flags.append("CATEGORY_CYCLE")
            break
        if len(visited) >= 100:
            flags.append("CATEGORY_DEPTH_EXCEEDED")
            break
        visited.add(category_id)
        target = categories.get(category_id)
        reason = reference_flag(
            category_id if target else None, target["owner"] if target else None, scope
        )
        if reason:
            flags.append("CATEGORY_" + reason)
            break
        category_id = target["parent_id"]
    return flags


def enrich(record, converted, specifications, categories):
    entity = record.entity
    context = record.context
    flags = []
    if context["unit_id"] is None:
        unit_reason = "UNIT_NOT_PROVIDED"
    else:
        reason = reference_flag(context["unit_target_id"], context["unit_owner"], entity.scope_id)
        unit_reason = "UNIT_" + reason if reason else None
        if not unit_reason and (not context["unit_name"] or not context["unit_name"].strip()):
            unit_reason = "UNIT_NAME_MISSING"
    if unit_reason:
        flags.append(unit_reason)
    flags.extend(category_flags(context["category_id"], entity.scope_id, categories))
    convert_refs = []
    for reference in converted.get(entity.source_row_id, []):
        reason = reference_flag(reference["target_id"], reference["owner"], entity.scope_id)
        if reason:
            flags.append("CONVERT_UNIT_" + reason)
        convert_refs.append(
            {
                "reference_id": reference["reference_id"],
                "unit_id": reference["unit_id"],
                "quality": reason or "OBSERVED",
                "trusted_unit_name": reference["name"] if not reason else None,
            }
        )
    flags = sorted(set(flags))
    trusted_unit = context["unit_name"] if not unit_reason else None
    quality = RecordQuality(
        entity_id=str(entity.entity_id),
        record_sha256=record.record_sha256,
        flags=flags,
        eligible_for_unit_evidence=trusted_unit is not None,
    )
    name_evidence = SourceEvidence(
        evidence_id=f"{entity.entity_id}:name:observed.v1",
        record_sha256=record.record_sha256,
        field="raw.name",
        value=entity.raw.name,
        status="observed",
        source_table="MaterialGoods",
        source_column="MaterialGoodsName",
        source_row_id=entity.source_row_id,
        start=0,
        end=len(entity.raw.name),
    )
    unit_evidence = SourceEvidence(
        evidence_id=f"{entity.entity_id}:unit:observed.v1",
        record_sha256=record.record_sha256,
        field="trusted_unit_name",
        value=trusted_unit,
        status="observed"
        if trusted_unit is not None
        else "missing"
        if context["unit_id"] is None
        else "untrusted",
        source_table="Unit",
        source_column="UnitName",
        source_row_id=context["unit_id"],
    )
    evidence = [name_evidence.model_dump(), unit_evidence.model_dump()]
    published_context = {
        "schema_version": "catalog_context.v1",
        "entity_id": str(entity.entity_id),
        "record_sha256": record.record_sha256,
        "source_row_id": entity.source_row_id,
        "unit_id": context["unit_id"],
        "category_id": context["category_id"],
        "internal_code": context["internal_code"],
        "is_active": context["is_active"],
        "material_goods_type": context["material_goods_type"],
        "convert_units": convert_refs,
        "specifications": specifications.get(entity.source_row_id, []),
    }
    return quality, trusted_unit, evidence, published_context


def prepare_catalog(directory, manifest, output: Path, config: BaselineConfig) -> dict:
    converted, specifications, categories, raw_summary = load_references(directory)
    connection = sqlite3.connect(output / "catalog.sqlite3")
    connection.execute("PRAGMA journal_mode=OFF")
    connection.execute("PRAGMA synchronous=OFF")
    connection.execute("PRAGMA cache_size=-131072")
    connection.executescript("""
        CREATE TABLE records (
            entity_id TEXT UNIQUE NOT NULL, source_row_id TEXT UNIQUE NOT NULL,
            scope_id TEXT NOT NULL, raw_name TEXT NOT NULL, raw_unit_name TEXT,
            trusted_unit_name TEXT, semantic_text TEXT NOT NULL, lexical TEXT NOT NULL,
            record_sha256 TEXT NOT NULL, source_position INTEGER UNIQUE NOT NULL,
            flags TEXT NOT NULL, evidence TEXT NOT NULL, selection_hash TEXT NOT NULL);
        CREATE TABLE scopes (scope_id TEXT PRIMARY KEY, records INTEGER, stratum INTEGER);
        CREATE TABLE queries (position INTEGER PRIMARY KEY, entity_id TEXT UNIQUE,
                              stratum INTEGER, selection_hash TEXT);
    """)
    profile = {
        "schema_version": "catalog_profile.v1",
        "raw_catalog": raw_summary,
        "source_dispositions": manifest.entities.model_dump(),
        "eligible_records": 0,
    }
    flags = Counter()
    activity = Counter()
    types = Counter()
    extra_status = Counter()
    scopes = Counter()
    name_lengths = Counter()
    files = [
        "catalog_disposition.jsonl",
        "catalog_context.jsonl",
        "record_quality.jsonl",
        "normalized_views.jsonl",
        "record_evidence.jsonl",
    ]
    try:
        with ExitStack() as stack:
            streams = {name: stack.enter_context((output / name).open("xb")) for name in files}
            batch = []
            for record in iter_catalog(directory, manifest):
                entity = record.entity
                quality, unit, evidence, context = enrich(
                    record, converted, specifications, categories
                )
                semantic, lexical = normalize_name(entity.raw.name)
                selection = hashlib.sha256(
                    encoded([config.seed, entity.source_id, entity.scope_id, str(entity.entity_id)])
                ).hexdigest()
                batch.append(
                    (
                        str(entity.entity_id),
                        entity.source_row_id,
                        entity.scope_id,
                        entity.raw.name,
                        entity.raw.unit_name,
                        unit,
                        semantic,
                        lexical,
                        record.record_sha256,
                        entity.provenance.source_row_position,
                        encoded(quality.flags).decode(),
                        encoded(evidence).decode(),
                        selection,
                    )
                )
                values = {
                    "catalog_disposition.jsonl": {
                        "entity_id": str(entity.entity_id),
                        "source_row_position": entity.provenance.source_row_position,
                        "status": "accepted",
                        "reason_codes": [],
                    },
                    "catalog_context.jsonl": context,
                    "record_quality.jsonl": quality.model_dump(),
                    "normalized_views.jsonl": {
                        "schema_version": "catalog_normalized.v1",
                        "entity_id": str(entity.entity_id),
                        "record_sha256": record.record_sha256,
                        "normalizer_version": "nfc_casefold_whitespace.v1",
                        "semantic_text": semantic,
                        "lexical_key": lexical,
                    },
                    "record_evidence.jsonl": {
                        "schema_version": "catalog_evidence.v1",
                        "entity_id": str(entity.entity_id),
                        "evidence": evidence,
                    },
                }
                for name, value in values.items():
                    streams[name].write(encoded(value) + b"\n")
                if len(batch) >= config.batch_size:
                    connection.executemany(
                        "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", batch
                    )
                    batch.clear()
                profile["eligible_records"] += 1
                scopes[entity.scope_id] += 1
                flags.update(quality.flags)
                activity[str(record.context["is_active"])] += 1
                types[str(record.context["material_goods_type"])] += 1
                name_lengths[len(entity.raw.name)] += 1
                extra = record.context["extra_attributes"]
                if extra is None or not str(extra).strip():
                    extra_status["missing"] += 1
                else:
                    try:
                        json.loads(extra)
                        extra_status["valid_json"] += 1
                    except (ValueError, TypeError):
                        extra_status["invalid_json"] += 1
            connection.executemany("INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", batch)
            connection.executemany(
                "INSERT INTO scopes VALUES (?,?,?)",
                [(scope, size, stratum(size)) for scope, size in scopes.items()],
            )
            connection.commit()
        connection.execute(
            "CREATE INDEX record_selection ON records(scope_id,selection_hash,entity_id)"
        )
        connection.execute("CREATE INDEX record_lexical ON records(lexical)")
        connection.execute("CREATE INDEX record_name ON records(raw_name)")
        profile.update(
            {
                "eligible_companies": len(scopes),
                "record_flag_counts": dict(flags),
                "activity_counts": dict(activity),
                "type_counts": dict(types),
                "extra_attributes_parseability": dict(extra_status),
                "scope_size_strata": dict(Counter(str(stratum(size)) for size in scopes.values())),
                "name_length": {
                    "minimum": min(name_lengths, default=0),
                    "maximum": max(name_lengths, default=0),
                },
                "identity_clusters_inferred": False,
            }
        )
        for column, key in [("raw_name", "exact_name"), ("lexical", "normalized_key")]:
            counts = connection.execute(f"""
                SELECT COUNT(*),COALESCE(SUM(total),0),COALESCE(SUM(companies>1),0)
                FROM (SELECT COUNT(*) total,COUNT(DISTINCT scope_id) companies
                      FROM records GROUP BY {column} HAVING COUNT(*)>1)
            """).fetchone()
            profile[key + "_collisions"] = dict(
                zip(("groups", "records", "cross_company_groups"), counts)
            )
        connection.execute(
            "CREATE VIRTUAL TABLE names USING fts5(lexical,content='records',content_rowid='rowid', tokenize='unicode61 remove_diacritics 0')"
        )
        connection.execute("INSERT INTO names(names) VALUES('rebuild')")
        connection.execute("INSERT INTO names(names,rank) VALUES('integrity-check',1)")
        selected = []
        quotas = Counter()
        cursor = connection.execute(
            """
            WITH ranked AS (
                SELECT r.entity_id,r.selection_hash,s.stratum,
                       ROW_NUMBER() OVER(PARTITION BY r.scope_id ORDER BY r.selection_hash,r.entity_id) ordinal
                FROM records r JOIN scopes s ON r.scope_id=s.scope_id)
            SELECT entity_id,selection_hash,stratum FROM ranked WHERE ordinal<=?
            ORDER BY selection_hash,entity_id
        """,
            (config.queries_per_company,),
        )
        for entity_id, selection_hash, bucket in cursor:
            if quotas[bucket] >= config.queries_per_stratum or len(selected) >= config.max_queries:
                continue
            selected.append((len(selected), entity_id, bucket, selection_hash))
            quotas[bucket] += 1
        connection.executemany("INSERT INTO queries VALUES (?,?,?,?)", selected)
        connection.commit()
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise CatalogError("Prepared catalog integrity check failed")
        connection.execute("PRAGMA journal_mode=DELETE")
        with (output / "query_selection.jsonl").open("xb") as stream:
            for position, entity_id, bucket, selection_hash in selected:
                stream.write(
                    encoded(
                        {
                            "position": position,
                            "entity_id": entity_id,
                            "stratum": bucket,
                            "selection_sha256": selection_hash,
                        }
                    )
                    + b"\n"
                )
        profile["query_selection"] = {
            "queries": len(selected),
            "stratum_counts": dict(quotas),
            "seed": config.seed,
            "selection_version": "sha256_sorted_json.v1",
        }
        return profile
    except sqlite3.IntegrityError:
        raise CatalogError("Duplicate catalog identity or staging integrity violation") from None
    finally:
        connection.close()
