"""Read-only reconciliation of a candidate run with its source snapshot."""

import hashlib
import json
import math
import sqlite3
import tempfile
import time
from contextlib import closing
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path

from entity_matching.catalog.contracts import (
    BundleRecord,
    CandidatePair,
    PairBundle,
    SourceEvidence,
)
from entity_matching.catalog.query_selection import verify_run_queries
from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.pipeline import (
    HIT_KEYS,
    RETRIEVAL_KEYS,
    RETRIEVAL_VERSION,
    LexicalRunError,
    read_snapshot,
    verify_run,
)


class HandoffError(ValueError):
    """Only generic messages may cross this boundary."""


def _file(root: Path, name: str) -> Path:
    path = root / name
    if path.resolve(strict=True).parent != root or not path.is_file():
        raise HandoffError("Handoff artifact path is not confined to its published root")
    return path


def _rows(path: Path):
    with path.open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise HandoffError("Handoff JSONL rows must be objects")
            yield row


def _pair(row: dict) -> CandidatePair:
    if set(row) != set(CandidatePair.model_fields):
        raise HandoffError("Candidate keys differ from the frozen contract")
    return CandidatePair.model_validate_json(encoded(row))


def _fingerprint(value) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def _selection(run, catalog, external_queries=None):
    selected = {}
    positions = set()
    for row in _rows(_file(run, "pilot_selection.jsonl")):
        if (
            set(row) != {"position", "entity_id", "stratum"}
            or type(row["position"]) is not int
            or row["position"] < 0
            or type(row["stratum"]) is not int
            or not 0 <= row["stratum"] <= 4
            or not isinstance(row["entity_id"], str)
        ):
            raise HandoffError("Pilot selection does not satisfy its contract")
        entity_id = row["entity_id"]
        if external_queries is None:
            source = catalog.execute(
                "SELECT position,stratum FROM queries WHERE entity_id=?", (entity_id,)
            ).fetchone()
        else:
            origin = external_queries.get(entity_id)
            if origin is None:
                raise HandoffError("Pilot selection is outside the pinned query set")
            record = catalog.execute(
                "SELECT r.source_position,r.record_sha256,s.stratum FROM records r "
                "JOIN scopes s ON s.scope_id=r.scope_id WHERE r.entity_id=?",
                (entity_id,),
            ).fetchone()
            if record != (origin["source_position"], origin["record_sha256"], origin["stratum"]):
                raise HandoffError("Query set lineage differs from the catalog")
            source = (origin["position"], origin["stratum"])
        if (
            source != (row["position"], row["stratum"])
            or entity_id in selected
            or row["position"] in positions
        ):
            raise HandoffError("Pilot selection differs from the source query selection")
        selected[entity_id] = row["position"]
        positions.add(row["position"])
    if not selected:
        raise HandoffError("Handoff needs an explicit nonempty query selection")
    return selected


def _record_lookup(catalog):
    @lru_cache(maxsize=4096)
    def lookup(entity_id):
        row = catalog.execute(
            "SELECT scope_id,record_sha256,raw_name,trusted_unit_name,flags,evidence "
            "FROM records WHERE entity_id=?",
            (entity_id,),
        ).fetchone()
        if row is None:
            raise HandoffError("Bundle references a record outside the source catalog")
        record = BundleRecord(
            entity_id=entity_id,
            record_sha256=row[1],
            name=row[2],
            trusted_unit_name=row[3],
            quality_flags=json.loads(row[4]),
            evidence=json.loads(row[5]),
        )
        return row[0], record

    return lookup


def _pairs(run, catalog, seen, selected, snapshot_id, policy_version, method, output_k):
    lookup = _record_lookup(catalog)
    pair_count = 0
    for pair_row, bundle_row in zip_longest(
        _rows(_file(run, "candidate_pairs.jsonl")), _rows(_file(run, "pair_bundles.jsonl"))
    ):
        if pair_row is None or bundle_row is None:
            raise HandoffError("Pair and bundle counts differ")
        pair = _pair(pair_row)
        if pair.snapshot_id != snapshot_id or pair.policy_version != policy_version:
            raise HandoffError("Candidate snapshot or policy differs from the run lock")
        if set(bundle_row) != set(PairBundle.model_fields):
            raise HandoffError("Bundle keys differ from the frozen contract")
        _pair(bundle_row["pair"])
        for side in ("left", "right"):
            record_row = bundle_row[side]
            if set(record_row) != set(BundleRecord.model_fields):
                raise HandoffError("Bundle record keys differ from the frozen contract")
            for item in record_row["evidence"]:
                if set(item) != set(SourceEvidence.model_fields):
                    raise HandoffError("Source evidence keys differ from the frozen contract")
        bundle = PairBundle.model_validate_json(encoded(bundle_row))
        if bundle.pair != pair:
            raise HandoffError("Bundle pair content differs from the candidate pair")
        seen.execute(
            "INSERT INTO pairs VALUES (?,?,?)",
            (
                pair.pair_id,
                pair.left_entity_id,
                pair.right_entity_id,
            ),
        )
        for scope, record in (
            (pair.left_scope_id, bundle.left),
            (pair.right_scope_id, bundle.right),
        ):
            expected_scope, expected_record = lookup(record.entity_id)
            if scope != expected_scope or record != expected_record:
                raise HandoffError("Bundle content does not match the locked source catalog")
            seen.execute("INSERT OR IGNORE INTO records VALUES (?)", (record.entity_id,))
        directions = {
            (pair.left_entity_id, pair.right_entity_id),
            (pair.right_entity_id, pair.left_entity_id),
        }
        if not 1 <= len(pair.retrieval) <= 2:
            raise HandoffError("A candidate must retain one or two retrieval directions")
        for hit in pair.retrieval:
            if (
                set(hit) != RETRIEVAL_KEYS
                or (hit["query_entity_id"], hit["target_entity_id"]) not in directions
                or hit["query_entity_id"] not in selected
                or hit["method"] != method
                or type(hit["k"]) is not int
                or hit["k"] != output_k
                or type(hit["rank"]) is not int
                or not 1 <= hit["rank"] <= output_k
                or type(hit["score"]) is not float
                or not math.isfinite(hit["score"])
                or hit["score"] >= 0
                or hit["score_direction"] != "lower_is_better"
            ):
                raise HandoffError("Candidate retrieval provenance is invalid")
            comparable = {key: value for key, value in hit.items() if key not in {"method", "k"}}
            seen.execute(
                "INSERT INTO directions VALUES (?,?,?,?,0)",
                (
                    hit["query_entity_id"],
                    hit["target_entity_id"],
                    hit["rank"],
                    _fingerprint(comparable),
                ),
            )
        pair_count += 1
    return pair_count


def _hits(run, seen, selected):
    count = 0
    for hit in _rows(_file(run, "retrieval_hits.jsonl")):
        if set(hit) != HIT_KEYS or type(hit["query_position"]) is not int:
            raise HandoffError("Retrieval hit keys or types differ from the frozen contract")
        query_id, target_id = hit["query_entity_id"], hit["target_entity_id"]
        if query_id not in selected or selected[query_id] != hit["query_position"]:
            raise HandoffError("Retrieval hit query position differs from pilot selection")
        expected = seen.execute(
            "SELECT fingerprint,seen FROM directions WHERE query_id=? AND target_id=?",
            (query_id, target_id),
        ).fetchone()
        comparable = {key: value for key, value in hit.items() if key != "query_position"}
        if expected != (_fingerprint(comparable), 0):
            raise HandoffError("Retrieval hits and candidate directions do not reconcile")
        seen.execute(
            "UPDATE directions SET seen=1 WHERE query_id=? AND target_id=?", (query_id, target_id)
        )
        count += 1
    if seen.execute("SELECT COUNT(*) FROM directions WHERE seen=0").fetchone()[0]:
        raise HandoffError("Candidate directions are missing from retrieval hits")
    if seen.execute(
        "SELECT 1 FROM directions GROUP BY query_id "
        "HAVING MIN(rank)<>1 OR MAX(rank)<>COUNT(*) LIMIT 1"
    ).fetchone():
        raise HandoffError("Retrieval ranks must be contiguous within each query")
    return count


def _verify_candidate_run(run: Path):
    manifest = json.loads(_file(run, "manifest.json").read_bytes())
    version = manifest.get("retrieval_version")
    if version == RETRIEVAL_VERSION:
        return verify_run(run)
    if version == "catalog_hybrid_semantic_v1":
        from entity_matching.semantic.pipeline import verify_candidate_run

        return verify_candidate_run(run)
    if version == "catalog_hybrid_bucketed_v2":
        from entity_matching.semantic.bucketed import verify_bucketed_run

        return verify_bucketed_run(run)
    raise HandoffError("Unsupported retrieval version")


def inspect_handoff(snapshot_dir: Path, run_dir: Path) -> dict:
    """Verify a published candidate handoff; return only aggregate counts/hashes."""
    started = time.monotonic()
    try:
        snapshot, run = Path(snapshot_dir).resolve(strict=True), Path(run_dir).resolve(strict=True)
        if (
            not snapshot.is_dir()
            or not run.is_dir()
            or snapshot.name.endswith(".partial")
            or run.name.endswith(".partial")
            or snapshot == run
            or snapshot in run.parents
            or run in snapshot.parents
        ):
            raise HandoffError("Handoff needs separate complete snapshot and run directories")
        _file(snapshot, "manifest.json")
        _file(snapshot, "catalog.sqlite3")
        _file(snapshot, "query_selection.jsonl")
        _file(run, "manifest.json")
        source = read_snapshot(snapshot)
        manifest, lock = _verify_candidate_run(run)
        if manifest["retrieval_version"] == RETRIEVAL_VERSION:
            method, output_k = "bm25_dual_channel_rrf", 50
        else:
            contract = manifest.get("retrieval_contract")
            if not isinstance(contract, dict):
                raise HandoffError("Hybrid retrieval contract is missing")
            method, output_k = contract.get("method"), contract.get("k")
            if not isinstance(method, str) or type(output_k) is not int or output_k < 1:
                raise HandoffError("Hybrid retrieval contract is invalid")
        if not {
            "candidate_pairs.jsonl",
            "pair_bundles.jsonl",
            "retrieval_hits.jsonl",
        } <= set(manifest["artifacts"]):
            raise HandoffError("Handoff artifacts must be bound by the run manifest")
        run_digest = digest_file(run / "manifest.json")
        if lock.source_snapshot != source:
            raise HandoffError("Lexical run was built from a different source snapshot")
        external_queries = None
        if hasattr(lock, "query_set_manifest_sha256"):
            _query_manifest, query_rows = verify_run_queries(run, lock)
            external_queries = {item["entity_id"]: item for item in query_rows}
        with closing(read_only(snapshot / "catalog.sqlite3")) as catalog:
            selected = _selection(run, catalog, external_queries)
            with (
                tempfile.TemporaryDirectory(prefix="emlab-handoff-") as temporary,
                closing(sqlite3.connect(str(Path(temporary) / "seen.sqlite3"))) as seen,
            ):
                seen.executescript(
                    "CREATE TABLE pairs(pair_id TEXT UNIQUE,left_id TEXT,right_id TEXT,UNIQUE(left_id,right_id));"
                    "CREATE TABLE records(entity_id TEXT PRIMARY KEY);"
                    "CREATE TABLE directions(query_id TEXT,target_id TEXT,rank INTEGER,fingerprint TEXT,seen INTEGER,PRIMARY KEY(query_id,target_id),UNIQUE(query_id,rank));"
                )
                pairs = _pairs(
                    run,
                    catalog,
                    seen,
                    selected,
                    manifest["snapshot_id"],
                    lock.policy_version,
                    method,
                    output_k,
                )
                hits = _hits(run, seen, selected)
                records = seen.execute("SELECT COUNT(*) FROM records").fetchone()[0]
                hit_queries = seen.execute(
                    "SELECT COUNT(DISTINCT query_id) FROM directions"
                ).fetchone()[0]
        counts = {
            "queries": len(selected),
            "unique_pairs": pairs,
            "directed_hits": hits,
            "no_hit_queries": len(selected) - hit_queries,
            "same_company_pairs": 0,
        }
        summary = manifest["summary"]
        if (
            any(
                type(summary[key]) is not int or summary[key] != value
                for key, value in counts.items()
            )
            or summary["label_status"] != "unlabeled"
            or summary["dataset_purpose"] != "exploratory_not_gold"
            or type(summary["no_hit_rate"]) is not float
            or not math.isclose(
                summary["no_hit_rate"], counts["no_hit_queries"] / len(selected), abs_tol=1e-12
            )
        ):
            raise HandoffError("Manifest summary does not reconcile with handoff artifacts")
        if (
            read_snapshot(snapshot) != source
            or _verify_candidate_run(run)[0] != manifest
            or digest_file(run / "manifest.json") != run_digest
        ):
            raise HandoffError("Source or run changed during handoff inspection")
        return {
            "schema_version": "candidate_handoff_inspection.v1",
            "status": "PASS",
            "mode": "read_only_preflight",
            "source_manifest_sha256": source.manifest_sha256,
            "run_manifest_sha256": run_digest["sha256"],
            "checked_records": records,
            "label_status": "unlabeled",
            "quality_evaluation": "NOT_RUN",
            **counts,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        sqlite3.Error,
        OverflowError,
        LexicalRunError,
    ):
        raise HandoffError("Candidate handoff integrity or content validation failed") from None
