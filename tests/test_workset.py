import json
import sqlite3
from pathlib import Path
from uuid import uuid5

import pytest
from catalog_fixtures import make_catalog, refresh_manifest

from entity_matching.annotation.contracts import VersionedReference
from entity_matching.annotation.reserved_sampling import plan_reserved_frame
from entity_matching.annotation.sampling import SamplingConfig, SamplingError
from entity_matching.annotation.workset import (
    PreparedWorkItem,
    expansion_frame,
    prepare_workset,
    verify_workset,
)
from entity_matching.catalog.contracts import BaselineConfig
from entity_matching.catalog.pipeline import build_baseline
from entity_matching.lexical.contracts import LexicalExperimentConfig
from entity_matching.lexical.expansion import ExpansionConfig, expand_candidate_pool
from entity_matching.lexical.pipeline import artifact_digests
from entity_matching.schemas import DomainPolicy


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    root = tmp_path_factory.mktemp("fabricated-workset")
    raw = make_catalog(root / "raw")
    manifest = json.loads((raw / "manifest.json").read_bytes())
    from uuid import UUID

    namespace = UUID(manifest["entity_namespace"])
    rows, entities = [], []
    for group in range(50):
        name = "fabricatedtoken" + chr(97 + group // 26) + chr(97 + group % 26)
        for side in ("a", "b"):
            row_id, scope = f"fabricated-row-{group}-{side}", "fabricated-company-" + side
            key = json.dumps(
                ["fabricated:catalog", scope, row_id], ensure_ascii=False, separators=(",", ":")
            )
            rows.append((row_id, scope, name))
            entities.append(
                {
                    "schema_version": "entity.v1",
                    "entity_id": str(uuid5(namespace, key)),
                    "source_id": "fabricated:catalog",
                    "source_row_id": row_id,
                    "scope_id": scope,
                    "identity_id": None,
                    "raw": {"name": name, "unit_name": None},
                    "normalized": None,
                    "attributes": {},
                    "is_synthetic": False,
                    "provenance": {
                        "ingest_id": "fabricated-run",
                        "source_row_position": len(entities),
                    },
                }
            )
    with sqlite3.connect(raw / "clone.sqlite3") as connection:
        connection.execute("DELETE FROM MaterialGoods")
        connection.executemany(
            "INSERT INTO MaterialGoods VALUES (?,?,?,NULL,NULL,1,0,NULL,NULL)", rows
        )
        manifest["tables"] = [
            {
                "table": r[0],
                "rows": connection.execute('SELECT COUNT(*) FROM "' + r[0] + '"').fetchone()[0],
            }
            for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
    entities.sort(key=lambda e: e["source_row_id"])
    for position, entity in enumerate(entities):
        entity["provenance"]["source_row_position"] = position
    (raw / "entities.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in entities), encoding="utf-8"
    )
    (raw / "quarantine.jsonl").write_text("", encoding="utf-8")
    manifest["entities"] = {
        "input_rows": 100,
        "accepted_rows": 100,
        "quarantined_rows": 0,
        "missing_unit_references": 0,
    }
    (raw / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    refresh_manifest(raw)
    policy = DomainPolicy(
        policy_version="fabricated.v1",
        domain="material_goods",
        task_type="identity_matching",
        identity_level="sellable_sku",
        provisional=True,
    )
    snapshot = root / "snapshot"
    build_baseline(raw, snapshot, BaselineConfig(max_queries=2, queries_per_stratum=2), policy)
    lexical = LexicalExperimentConfig.model_validate_json(
        Path("configs/experiments/catalog_lexical_v2.json").read_bytes()
    )
    from entity_matching.lexical.pipeline import build_lexical_run

    build_lexical_run(snapshot, root / "indexes", "fabricated", lexical, policy)
    index = root / "indexes/catalog_lexical_v2/fabricated"
    expanded = root / "expanded"
    report = expand_candidate_pool(
        snapshot,
        index,
        expanded,
        ExpansionConfig(
            seed=42,
            new_queries=100,
            new_queries_per_stratum=100,
            queries_per_company=50,
            minimum_unique_pairs=50,
        ),
        lexical,
        policy,
    )
    frame, links = expansion_frame(
        expanded,
        snapshot,
        (),
        VersionedReference(version="fabricated-reservations.v1", sha256="a" * 64),
    )
    config = SamplingConfig(
        version="fabricated-work.v1",
        seed=42,
        train_pairs=3,
        development_pairs=2,
        held_out_pairs=2,
        train_weight=7,
        development_weight=2,
        held_out_weight=1,
        grouping="candidate_components_plus_source_links.v1",
        allocation="proportional_strata_largest_remainder.v1",
    )
    plan = plan_reserved_frame(frame, config, grouping_links=links)
    return expanded, snapshot, index, frame, plan, config, links, report["manifest_sha256"]


def prepare(source, output):
    expanded, snapshot, index, frame, plan, config, links, pin = source
    return prepare_workset(
        output,
        expanded,
        snapshot,
        index,
        frame,
        plan,
        config,
        expected_expansion_sha256=pin,
        grouping_links=links,
        expected_pairs=7,
    )


def test_seven_fabricated_items_have_exact_source_evidence_and_separate_blind_lanes(
    source, tmp_path
):
    expanded, snapshot, index, _, _, _, _, _ = source
    output = tmp_path / "work"
    report = prepare(source, output)
    assert report["candidate_pairs"] == 7 and report["gold_pairs"] == 0
    verified = verify_workset(
        output, expanded, snapshot, index, expected_manifest_sha256=report["manifest_sha256"]
    )
    assert verified["selected_by_purpose"] == {"train": 3, "development": 2, "held_out": 2}
    for purpose in ("train", "development", "held_out"):
        for line in (output / (purpose + ".jsonl")).read_bytes().splitlines():
            item = PreparedWorkItem.model_validate_json(line)
            assert item.purpose == purpose and item.release_status == "not_released"
            assert "proposal" not in json.loads(line) and len(item.evidence) == 4
            assert all(
                e.status == "missing" for e in item.evidence if e.field == "trusted_unit_name"
            )
    with pytest.raises(SamplingError):
        prepare(source, output)


def test_changed_evidence_and_self_rehashed_manifest_fail_source_replay(source, tmp_path):
    expanded, snapshot, index, _, _, _, _, _ = source
    output = tmp_path / "work"
    prepare(source, output)
    path = output / "train.jsonl"
    rows = path.read_bytes().splitlines()
    item = json.loads(rows[0])
    item["review_lane"] = "blind_test"
    rows[0] = json.dumps(item).encode()
    path.write_bytes(b"\n".join(rows) + b"\n")
    manifest = json.loads((output / "manifest.json").read_bytes())
    manifest["artifacts"] = artifact_digests(output, excluded=("manifest.json",))
    (output / "manifest.json").write_text(json.dumps(manifest))
    from entity_matching.catalog.source import digest_file

    with pytest.raises(SamplingError):
        verify_workset(
            output,
            expanded,
            snapshot,
            index,
            expected_manifest_sha256=digest_file(output / "manifest.json")["sha256"],
        )


def test_self_rehashed_false_gold_report_is_rejected(source, tmp_path):
    from entity_matching.catalog.source import digest_file

    expanded, snapshot, index, _, _, _, _, _ = source
    output = tmp_path / "work"
    prepare(source, output)
    path = output / "report.json"
    report = json.loads(path.read_bytes())
    report["gold_pairs"] = 7
    path.write_text(json.dumps(report))
    manifest = json.loads((output / "manifest.json").read_bytes())
    manifest["artifacts"] = artifact_digests(output, excluded=("manifest.json",))
    (output / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(SamplingError):
        verify_workset(
            output,
            expanded,
            snapshot,
            index,
            expected_manifest_sha256=digest_file(output / "manifest.json")["sha256"],
        )
