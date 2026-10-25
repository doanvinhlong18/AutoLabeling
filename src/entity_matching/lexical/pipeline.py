import hashlib
import json
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydantic import ValidationError

from entity_matching.catalog.contracts import (
    BundleRecord,
    CandidatePair,
    PairBundle,
    QuerySelection,
)
from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.contracts import (
    LexicalExperimentConfig,
    LexicalExperimentLock,
    SourceSnapshotLock,
)
from entity_matching.lexical.evaluation import (
    EvaluationReport,
    evaluate_development_rankings,
)
from entity_matching.lexical.index import (
    INDEX_NAME,
    LexicalIndexError,
    build_lexical_index,
    verify_lexical_index,
)
from entity_matching.lexical.pairs import dedupe_pairs, to_ranking_set
from entity_matching.lexical.retrieval import (
    LexicalRetrievalError,
    LexicalRetriever,
    QueryRetrieval,
)
from entity_matching.schemas import DomainPolicy

RETRIEVAL_VERSION = "catalog_lexical_v2"
RUN_SCHEMA = "lexical_run.v1"
SNAPSHOT_SCHEMA = "baseline_snapshot.v1"
SNAPSHOT_ARTIFACTS = ("catalog.sqlite3", "query_selection.jsonl")
EVALUATION_ARTIFACTS = ("lock.json", "lexical_retrievals.jsonl", "pilot_selection.jsonl")
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
HIT_KEYS = frozenset(
    {
        "query_position",
        "query_entity_id",
        "target_entity_id",
        "rank",
        "score",
        "score_direction",
    }
)
RETRIEVAL_KEYS = frozenset(
    {"query_entity_id", "target_entity_id", "rank", "score", "score_direction", "method", "k"}
)
HANDLED_ERRORS = (
    LexicalIndexError,
    LexicalRetrievalError,
    sqlite3.Error,
    OSError,
    ValidationError,
    ValueError,
    KeyError,
)


class LexicalRunError(Exception):
    pass


def sha256_of(value) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def lexical_code_digest() -> str:
    paths = sorted(Path(__file__).resolve().parent.glob("*.py"))
    return sha256_of([[path.name, digest_file(path)] for path in paths])


def write_json(path: Path, value) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(encoded(value) + b"\n")
    os.replace(temporary, path)


def artifact_digests(directory: Path, excluded=()) -> dict:
    return {
        path.name: digest_file(path)
        for path in sorted(directory.iterdir())
        if path.is_file() and path.name not in excluded and not path.name.endswith(".tmp")
    }


def read_manifest(path: Path) -> dict:
    try:
        manifest = json.loads(path.read_bytes())
    except (OSError, ValueError):
        raise LexicalRunError("Manifest cannot be read") from None
    if not isinstance(manifest, dict):
        raise LexicalRunError("Manifest is not an object")
    return manifest


def read_snapshot(snapshot_dir: Path) -> SourceSnapshotLock:
    manifest_path = snapshot_dir / "manifest.json"
    manifest = read_manifest(manifest_path)
    artifacts = manifest.get("artifacts")
    if (
        manifest.get("schema_version") != SNAPSHOT_SCHEMA
        or manifest.get("status") != "complete"
        or not isinstance(artifacts, dict)
    ):
        raise LexicalRunError("Source is not a complete baseline snapshot")
    digests = {}
    for name in SNAPSHOT_ARTIFACTS:
        path = snapshot_dir / name
        if not path.is_file() or name not in artifacts:
            raise LexicalRunError("Source snapshot artifact is missing")
        actual = digest_file(path)
        if actual != artifacts[name]:
            raise LexicalRunError("Source snapshot artifact does not match its manifest")
        digests[name] = actual["sha256"]
    return SourceSnapshotLock(
        snapshot_schema=SNAPSHOT_SCHEMA,
        snapshot_status="complete",
        snapshot_id=manifest.get("snapshot_id"),
        manifest_sha256=digest_file(manifest_path)["sha256"],
        catalog_sha256=digests["catalog.sqlite3"],
        query_selection_sha256=digests["query_selection.jsonl"],
    )


def make_lock(
    snapshot_lock: SourceSnapshotLock, config: LexicalExperimentConfig, policy: DomainPolicy
) -> LexicalExperimentLock:
    return LexicalExperimentLock(
        schema_version="catalog_lexical_lock.v1",
        source_snapshot=snapshot_lock,
        config_sha256=sha256_of(config.model_dump(mode="json")),
        code_sha256=lexical_code_digest(),
        policy_version=policy.policy_version,
        policy_sha256=sha256_of(policy.model_dump()),
    )


def check_layout(snapshot_dir: Path, *outputs: Path) -> None:
    for path in outputs:
        if path == snapshot_dir or snapshot_dir in path.parents or path in snapshot_dir.parents:
            raise LexicalRunError("Experiment output must be separate from the source snapshot")


def select_pilot(selection_path: Path, config: LexicalExperimentConfig) -> list[dict]:
    counts: Counter = Counter()
    selected: list[dict] = []
    entity_ids: set[str] = set()
    positions: set[int] = set()
    with selection_path.open("rb") as stream:
        for line in stream:
            if len(selected) == config.pilot_max_queries:
                break
            row = QuerySelection.model_validate_json(line)
            if row.entity_id in entity_ids or row.position in positions:
                raise LexicalRunError("Query selection contains duplicates")
            entity_ids.add(row.entity_id)
            positions.add(row.position)
            if counts[row.stratum] >= config.pilot_queries_per_stratum:
                continue
            counts[row.stratum] += 1
            selected.append(
                {"position": row.position, "entity_id": row.entity_id, "stratum": row.stratum}
            )
    if not selected:
        raise LexicalRunError("Query selection yields no pilot queries")
    return selected


def selection_bytes(selection: list[dict]) -> bytes:
    return b"".join(encoded(item) + b"\n" for item in selection)


def prepare_workspace(
    partial: Path, catalog_path: Path, config: LexicalExperimentConfig, lock, selection
) -> None:
    if not (partial / INDEX_NAME).exists():
        (partial / (INDEX_NAME + ".building")).unlink(missing_ok=True)
        build_lexical_index(
            catalog_path,
            partial,
            config,
            expected_catalog_sha256=lock.source_snapshot.catalog_sha256,
        )
    selection_path = partial / "pilot_selection.jsonl"
    expected = selection_bytes(selection)
    if selection_path.exists():
        if selection_path.read_bytes() != expected:
            raise LexicalRunError("Pilot selection changed; resume refused")
    else:
        temporary = selection_path.with_name(selection_path.name + ".tmp")
        temporary.write_bytes(expected)
        os.replace(temporary, selection_path)


def open_results(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=DELETE")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS results ("
        "position INTEGER PRIMARY KEY, entity_id TEXT NOT NULL, payload TEXT NOT NULL)"
    )
    return connection


def run_retrieval(
    partial: Path, config: LexicalExperimentConfig, selection: list[dict], stop_after
) -> tuple[bool, int]:
    with (
        LexicalRetriever(partial, config) as retriever,
        closing(open_results(partial / "results.sqlite3")) as results,
    ):
        done = dict(results.execute("SELECT position,entity_id FROM results"))
        if not set(done) <= {item["position"] for item in selection}:
            raise LexicalRunError("Checkpoint contains queries outside the selection")
        session = 0
        for item in selection:
            if item["position"] in done:
                if done[item["position"]] != item["entity_id"]:
                    raise LexicalRunError("Checkpoint does not match the selection")
                continue
            if stop_after is not None and session >= stop_after:
                return True, len(done) + session
            retrieval = retriever.retrieve(item["entity_id"])
            results.execute(
                "INSERT INTO results VALUES (?,?,?)",
                (item["position"], item["entity_id"], retrieval.model_dump_json()),
            )
            results.commit()
            session += 1
        return False, len(done) + session


def load_retrievals(
    partial: Path, config: LexicalExperimentConfig, selection: list[dict]
) -> list[QueryRetrieval]:
    with closing(open_results(partial / "results.sqlite3")) as results:
        stored = {
            position: (entity_id, payload)
            for position, entity_id, payload in results.execute(
                "SELECT position,entity_id,payload FROM results"
            )
        }
    if set(stored) != {item["position"] for item in selection}:
        raise LexicalRunError("Checkpoint does not cover the selection")
    retrievals = []
    for item in selection:
        entity_id, payload = stored[item["position"]]
        retrieval = QueryRetrieval.model_validate_json(payload)
        if (
            entity_id != item["entity_id"]
            or retrieval.query_entity_id != entity_id
            or retrieval.method != config.method
            or retrieval.k != config.output_k
        ):
            raise LexicalRunError("Checkpoint does not match the selection")
        retrievals.append(retrieval)
    return retrievals


def export_outputs(
    partial: Path,
    config: LexicalExperimentConfig,
    policy: DomainPolicy,
    selection: list[dict],
    retrievals: list[QueryRetrieval],
    snapshot_id: str,
    catalog_path: Path,
) -> dict:
    with closing(read_only(catalog_path)) as catalog:
        cache: dict[str, tuple[str, BundleRecord]] = {}

        def bundle_record(entity_id: str) -> tuple[str, BundleRecord]:
            if entity_id not in cache:
                row = catalog.execute(
                    "SELECT scope_id,record_sha256,raw_name,trusted_unit_name,flags,evidence "
                    "FROM records WHERE entity_id=?",
                    (entity_id,),
                ).fetchone()
                if row is None:
                    raise LexicalRunError("Candidate record reference is broken")
                cache[entity_id] = (
                    row[0],
                    BundleRecord(
                        entity_id=entity_id,
                        record_sha256=row[1],
                        name=row[2],
                        trusted_unit_name=row[3],
                        quality_flags=json.loads(row[4]),
                        evidence=json.loads(row[5]),
                    ),
                )
            return cache[entity_id]

        directed_hits = 0
        no_hit_queries = 0
        with (partial / "retrieval_hits.jsonl").open("wb") as stream:
            for item, retrieval in zip(selection, retrievals, strict=True):
                no_hit_queries += not retrieval.candidates
                for candidate in retrieval.candidates:
                    stream.write(
                        encoded(
                            {
                                "query_position": item["position"],
                                "query_entity_id": retrieval.query_entity_id,
                                "target_entity_id": candidate.entity_id,
                                "rank": candidate.rank,
                                "score": candidate.score,
                                "score_direction": "lower_is_better",
                            }
                        )
                        + b"\n"
                    )
                    directed_hits += 1
        unique_pairs = 0
        with (
            (partial / "candidate_pairs.jsonl").open("wb") as pairs,
            (partial / "pair_bundles.jsonl").open("wb") as bundles,
        ):
            for pair in dedupe_pairs(retrievals):
                left_scope, left = bundle_record(pair.left_entity_id)
                right_scope, right = bundle_record(pair.right_entity_id)
                if left_scope != pair.left_scope_id or right_scope != pair.right_scope_id:
                    raise LexicalRunError("Candidate scope does not match the catalog")
                directions = sorted(
                    pair.directions, key=lambda item: (item.query_entity_id, item.target_entity_id)
                )
                pair_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        encoded(
                            [
                                "candidate_pair.v1",
                                snapshot_id,
                                policy.policy_version,
                                pair.left_entity_id,
                                pair.right_entity_id,
                            ]
                        ).decode(),
                    )
                )
                candidate_pair = CandidatePair(
                    pair_id=pair_id,
                    snapshot_id=snapshot_id,
                    policy_version=policy.policy_version,
                    left_entity_id=pair.left_entity_id,
                    right_entity_id=pair.right_entity_id,
                    left_scope_id=left_scope,
                    right_scope_id=right_scope,
                    left_record_sha256=left.record_sha256,
                    right_record_sha256=right.record_sha256,
                    retrieval=[
                        {
                            "query_entity_id": item.query_entity_id,
                            "target_entity_id": item.target_entity_id,
                            "rank": item.rank,
                            "score": item.score,
                            "score_direction": "lower_is_better",
                            "method": item.method,
                            "k": item.k,
                        }
                        for item in directions
                    ],
                )
                bundle = PairBundle(pair=candidate_pair, left=left, right=right)
                pairs.write(encoded(candidate_pair.model_dump()) + b"\n")
                bundles.write(encoded(bundle.model_dump()) + b"\n")
                unique_pairs += 1
    return {
        "queries": len(retrievals),
        "directed_hits": directed_hits,
        "no_hit_queries": no_hit_queries,
        "no_hit_rate": no_hit_queries / len(retrievals),
        "unique_pairs": unique_pairs,
        "same_company_pairs": 0,
        "label_status": "unlabeled",
        "dataset_purpose": "exploratory_not_gold",
    }


def verify_outputs(directory: Path, expected: dict) -> None:
    pair_keys = set(CandidatePair.model_fields)
    pair_ids: list[str] = []
    with (directory / "candidate_pairs.jsonl").open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            if set(row) != pair_keys or row["label"] is not None:
                raise LexicalRunError("Candidate pair keys changed from the frozen schema")
            if row["schema_version"] != "candidate_pair.v1" or row["label_status"] != "unlabeled":
                raise LexicalRunError("Candidate pair version or label status changed")
            if row["left_scope_id"] == row["right_scope_id"]:
                raise LexicalRunError("Same-company pair in output")
            for item in row["retrieval"]:
                if set(item) != RETRIEVAL_KEYS or item["score_direction"] != "lower_is_better":
                    raise LexicalRunError("Retrieval object keys changed from the frozen schema")
                if type(item["rank"]) is not int or type(item["k"]) is not int:
                    raise LexicalRunError("Retrieval object types changed")
                if type(item["score"]) is not float or type(item["method"]) is not str:
                    raise LexicalRunError("Retrieval object types changed")
            pair_ids.append(row["pair_id"])
    bundle_ids: list[str] = []
    with (directory / "pair_bundles.jsonl").open("rb") as stream:
        for line in stream:
            bundle = PairBundle.model_validate_json(line)
            if bundle.schema_version != "pair_bundle.v1":
                raise LexicalRunError("Pair bundle version changed")
            bundle_ids.append(bundle.pair.pair_id)
    if pair_ids != bundle_ids or len(set(pair_ids)) != len(pair_ids):
        raise LexicalRunError("Pairs and bundles do not reconcile")
    hits = 0
    with (directory / "retrieval_hits.jsonl").open("rb") as stream:
        for line in stream:
            if set(json.loads(line)) != HIT_KEYS:
                raise LexicalRunError("Retrieval hit keys changed from the frozen schema")
            hits += 1
    if len(pair_ids) != expected["unique_pairs"] or hits != expected["directed_hits"]:
        raise LexicalRunError("Output counts do not reconcile")


def run_paths(experiments_root: Path, run_id: str) -> tuple[Path, Path]:
    if not RUN_ID_PATTERN.match(run_id):
        raise LexicalRunError("Run ID is not a safe directory name")
    namespace = Path(experiments_root).resolve() / RETRIEVAL_VERSION
    return namespace / run_id, namespace / (run_id + ".partial")


def read_gold_bytes(gold_path: Path | None) -> bytes | None:
    if gold_path is None:
        return None
    try:
        return Path(gold_path).read_bytes()
    except OSError:
        raise LexicalRunError("Development gold cannot be read") from None


def write_retrieval_artifact(partial: Path, retrievals: list[QueryRetrieval]) -> None:
    with (partial / "lexical_retrievals.jsonl").open("wb") as stream:
        for retrieval in retrievals:
            stream.write(retrieval.model_dump_json().encode() + b"\n")


def start_partial(partial: Path, lock: LexicalExperimentLock, resume: bool) -> None:
    lock_value = lock.model_dump(mode="json")
    if resume:
        try:
            stored = json.loads((partial / "lock.json").read_bytes())
        except (OSError, ValueError):
            raise LexicalRunError("No lock found in the partial run; use a new run ID") from None
        if stored != lock_value:
            raise LexicalRunError("Source, config, policy or code changed; resume refused")
        return
    if partial.exists():
        raise LexicalRunError("Partial run exists; resume or choose a new run ID")
    partial.mkdir(parents=True)
    write_json(partial / "lock.json", lock_value)


def check_index_lock(partial: Path, config: LexicalExperimentConfig, lock) -> None:
    summary = verify_lexical_index(partial, config)
    if summary.source_catalog_sha256 != lock.source_snapshot.catalog_sha256:
        raise LexicalRunError("Lexical index was built from a different catalog")


def build_lexical_run(
    snapshot_dir: Path,
    experiments_root: Path,
    run_id: str,
    config: LexicalExperimentConfig,
    policy: DomainPolicy,
    *,
    gold_path: Path | None = None,
    resume: bool = False,
    stop_after_queries: int | None = None,
) -> dict:
    snapshot_dir = Path(snapshot_dir).resolve()
    final, partial = run_paths(experiments_root, run_id)
    check_layout(snapshot_dir, final, partial)
    if final.exists():
        raise LexicalRunError("Complete run already exists; choose a new run ID")
    if policy.task_type != "identity_matching":
        raise LexicalRunError("Lexical experiment requires an identity matching policy")
    gold_bytes = read_gold_bytes(gold_path)
    try:
        snapshot_lock = read_snapshot(snapshot_dir)
        lock = make_lock(snapshot_lock, config, policy)
        selection = select_pilot(snapshot_dir / "query_selection.jsonl", config)
        start_partial(partial, lock, resume)
    except HANDLED_ERRORS as error:
        if isinstance(error, LexicalRunError):
            raise
        raise LexicalRunError("Snapshot, selection or run setup failed") from None
    try:
        return finish_run(
            snapshot_dir,
            final,
            partial,
            run_id,
            config,
            policy,
            lock,
            selection,
            gold_bytes,
            stop_after_queries,
        )
    except BaseException as error:
        record_failure(partial, error)
        if isinstance(error, LexicalRunError):
            raise
        if isinstance(error, HANDLED_ERRORS):
            raise LexicalRunError("Lexical run failed; no complete run published") from None
        raise


def record_failure(partial: Path, error: BaseException) -> None:
    if partial.is_dir():
        write_json(
            partial / "failure.json",
            {
                "status": "failed_attempt",
                "occurred_at": datetime.now(UTC).isoformat(),
                "error_type": type(error).__name__,
                "message": "Run failed; no complete run published",
            },
        )


def finish_run(
    snapshot_dir, final, partial, run_id, config, policy, lock, selection, gold_bytes, stop_after
) -> dict:
    catalog_path = snapshot_dir / "catalog.sqlite3"
    prepare_workspace(partial, catalog_path, config, lock, selection)
    check_index_lock(partial, config, lock)
    paused, completed = run_retrieval(partial, config, selection, stop_after)
    if paused:
        return {"status": "paused", "completed_queries": completed, "total_queries": len(selection)}
    retrievals = load_retrievals(partial, config, selection)
    identity = encoded([RETRIEVAL_VERSION, run_id, lock.model_dump(mode="json")]).decode()
    lexical_snapshot_id = str(uuid5(NAMESPACE_URL, identity))
    summary = export_outputs(
        partial, config, policy, selection, retrievals, lexical_snapshot_id, catalog_path
    )
    verify_outputs(partial, summary)
    write_retrieval_artifact(partial, retrievals)
    evaluation = evaluate_development_rankings(gold_bytes, to_ranking_set(retrievals), lock)
    write_json(partial / "evaluation_report.json", evaluation.model_dump(mode="json"))
    if read_snapshot(snapshot_dir) != lock.source_snapshot:
        raise LexicalRunError("Source snapshot changed during the run")
    write_json(
        partial / "run_summary.json",
        summary | {"retrieval_version": RETRIEVAL_VERSION, "evaluation_status": evaluation.status},
    )
    write_json(
        partial / "manifest.json",
        {
            "schema_version": RUN_SCHEMA,
            "status": "complete",
            "retrieval_version": RETRIEVAL_VERSION,
            "run_id": run_id,
            "snapshot_id": lexical_snapshot_id,
            "created_at": datetime.now(UTC).isoformat(),
            "lock": lock.model_dump(mode="json"),
            "summary": summary,
            "artifacts": artifact_digests(partial, excluded=("manifest.json",)),
        },
    )
    os.rename(partial, final)
    return (
        {"status": "complete", "run_id": run_id, "snapshot_id": lexical_snapshot_id}
        | summary
        | {"evaluation_status": evaluation.status}
    )


def verify_run(run_dir: Path) -> tuple[dict, LexicalExperimentLock]:
    run_dir = Path(run_dir).resolve()
    manifest = read_manifest(run_dir / "manifest.json")
    artifacts = manifest.get("artifacts")
    if (
        manifest.get("schema_version") != RUN_SCHEMA
        or manifest.get("status") != "complete"
        or not isinstance(artifacts, dict)
        or any(name not in artifacts for name in EVALUATION_ARTIFACTS)
    ):
        raise LexicalRunError("Directory is not a complete lexical run")
    for name, expected in artifacts.items():
        path = run_dir / name
        if path.resolve().parent != run_dir or not path.is_file():
            raise LexicalRunError("Run artifact is missing or escapes the run")
        if digest_file(path) != expected:
            raise LexicalRunError("Run artifact changed after publication")
    lock = LexicalExperimentLock.model_validate_json((run_dir / "lock.json").read_bytes())
    if lock.model_dump(mode="json") != manifest.get("lock"):
        raise LexicalRunError("Run lock does not match its manifest")
    return manifest, lock


def evaluate_run(run_dir: Path, gold_path: Path | None) -> EvaluationReport:
    gold_bytes = read_gold_bytes(gold_path)
    try:
        _, lock = verify_run(run_dir)
        with (Path(run_dir).resolve() / "lexical_retrievals.jsonl").open("rb") as stream:
            retrievals = [QueryRetrieval.model_validate_json(line) for line in stream]
        return evaluate_development_rankings(gold_bytes, to_ranking_set(retrievals), lock)
    except HANDLED_ERRORS as error:
        if isinstance(error, LexicalRunError):
            raise
        raise LexicalRunError("Run evaluation failed") from None
