import json
import sqlite3


def make_pair_snapshot(root):
    root.mkdir()
    database = sqlite3.connect(root / "catalog.sqlite3")
    database.execute(
        "CREATE TABLE records (entity_id TEXT PRIMARY KEY, source_row_id TEXT, scope_id TEXT, "
        "raw_name TEXT, raw_unit_name TEXT, trusted_unit_name TEXT, record_sha256 TEXT, "
        "flags TEXT, evidence TEXT)"
    )
    for index, suffix in enumerate(("a", "b", "c")):
        entity_id = f"fabricated-entity-{suffix}"
        digest = str(index) * 64
        trusted_unit = None if suffix == "b" else "fabricated-unit"
        evidence = [
            {
                "evidence_id": f"{entity_id}:name",
                "record_sha256": digest,
                "field": "raw.name",
                "value": "fabricated-private-name",
                "status": "observed",
                "source_table": "MaterialGoods",
                "source_column": "MaterialGoodsName",
                "source_row_id": f"fabricated-row-{suffix}",
                "start": 0,
                "end": 23,
            },
            {
                "evidence_id": f"{entity_id}:unit",
                "record_sha256": digest,
                "field": "trusted_unit_name",
                "value": trusted_unit,
                "status": "untrusted" if trusted_unit is None else "observed",
                "source_table": "Unit",
                "source_column": "UnitName",
                "source_row_id": "fabricated-unit-reference",
            },
        ]
        database.execute(
            "INSERT INTO records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                entity_id,
                f"fabricated-row-{suffix}",
                f"fabricated-scope-{suffix}",
                "fabricated-private-name",
                "fabricated-raw-unit",
                trusted_unit,
                digest,
                json.dumps(["UNIT_OWNER_MISMATCH"] if suffix == "b" else []),
                json.dumps(evidence),
            ),
        )
    database.commit()
    database.close()
    pairs = []
    for index, suffix in enumerate(("b", "c"), start=1):
        pairs.append(
            {
                "schema_version": "candidate_pair.v1",
                "pair_id": f"fabricated-pair-{suffix}",
                "snapshot_id": "fabricated-snapshot",
                "task": "identity_matching",
                "policy_version": "fabricated-policy.v1",
                "left_entity_id": "fabricated-entity-a",
                "right_entity_id": f"fabricated-entity-{suffix}",
                "left_scope_id": "fabricated-scope-a",
                "right_scope_id": f"fabricated-scope-{suffix}",
                "left_record_sha256": "0" * 64,
                "right_record_sha256": str(index) * 64,
                "retrieval": [
                    {
                        "query_entity_id": "fabricated-entity-a",
                        "target_entity_id": f"fabricated-entity-{suffix}",
                        "rank": index,
                        "score": -2.0,
                        "score_direction": "lower_is_better",
                        "method": "bm25_name_only",
                        "k": 10,
                    }
                ],
                "label": None,
                "label_status": "unlabeled",
            }
        )
    (root / "candidate_pairs.jsonl").write_text(
        "\n".join(json.dumps(pair) for pair in pairs) + "\n", encoding="utf-8"
    )
    return root
