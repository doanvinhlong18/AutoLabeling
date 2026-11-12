import hashlib
import json
import os
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from entity_matching.catalog.contracts import QuerySelection
from entity_matching.catalog.source import digest_file, encoded
from entity_matching.lexical.pipeline import (
    artifact_digests,
    export_outputs,
    read_snapshot,
    verify_outputs,
    write_json,
)
from entity_matching.schemas import DomainPolicy
from entity_matching.semantic.contracts import HybridCandidateConfig, HybridCandidateLock
from entity_matching.semantic.index import HybridIndexError, verify_hybrid_index
from entity_matching.semantic.retrieval import HybridRetriever, QueryRetrieval

RETRIEVAL_VERSION = "catalog_hybrid_semantic_v1"
RUN_SCHEMA = "hybrid_candidate_run.v1"
RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class HybridRunError(ValueError):
    pass


def _sha256(value) -> str:
    return hashlib.sha256(encoded(value)).hexdigest()


def _code_sha256() -> str:
    roots = [Path(__file__).resolve().parent, Path(__file__).resolve().parents[1] / "lexical"]
    files = sorted(path for root in roots for path in root.glob("*.py"))
    return _sha256([[str(path.relative_to(path.parents[1])), digest_file(path)] for path in files])


def _selection(path: Path, maximum: int) -> list[dict]:
    selected = []
    entities = set()
    positions = set()
    with path.open("rb") as stream:
        for line in stream:
            if len(selected) == maximum:
                break
            item = QuerySelection.model_validate_json(line)
            if item.entity_id in entities or item.position in positions:
                raise HybridRunError("Published query selection contains duplicates")
            entities.add(item.entity_id)
            positions.add(item.position)
            selected.append(
                {"position": item.position, "entity_id": item.entity_id, "stratum": item.stratum}
            )
    if len(selected) < maximum:
        raise HybridRunError("Published query selection is smaller than max_queries")
    return selected


def _open_results(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=DELETE")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS results ("
        "ordinal INTEGER PRIMARY KEY,position INTEGER UNIQUE,entity_id TEXT UNIQUE,payload TEXT NOT NULL)"
    )
    return connection


def _stored_retrievals(results: sqlite3.Connection) -> list[QueryRetrieval]:
    return [
        QueryRetrieval.model_validate_json(payload)
        for (payload,) in results.execute("SELECT payload FROM results ORDER BY ordinal")
    ]


def _unique_pairs(retrievals: list[QueryRetrieval]) -> int:
    return len(
        {
            tuple(sorted((retrieval.query_entity_id, candidate.entity_id)))
            for retrieval in retrievals
            for candidate in retrieval.candidates
        }
    )


def _run_retrieval(
    partial: Path,
    index_dir: Path,
    catalog_path: Path,
    index_config,
    config: HybridCandidateConfig,
    selection: list[dict],
    stop_after_queries: int | None,
    retriever_factory,
    progress_callback: Callable[[int, int, float], None] | None = None,
) -> tuple[bool, int, int]:
    with closing(_open_results(partial / "results.sqlite3")) as results:
        stored = list(
            results.execute("SELECT ordinal,position,entity_id FROM results ORDER BY ordinal")
        )
        expected = [
            (ordinal, item["position"], item["entity_id"])
            for ordinal, item in enumerate(selection[: len(stored)])
        ]
        if stored != expected:
            raise HybridRunError("Candidate checkpoint is not a prefix of the query selection")
        retrievals = _stored_retrievals(results)
        unique = _unique_pairs(retrievals)
        if unique >= config.minimum_unique_pairs:
            return False, len(retrievals), unique
        session = 0
        started = time.monotonic()
        if progress_callback is not None:
            progress_callback(len(retrievals), len(selection), 0.0)
        with retriever_factory(index_dir, catalog_path, index_config, config) as retriever:
            for ordinal, item in enumerate(selection[len(stored) :], start=len(stored)):
                if stop_after_queries is not None and session >= stop_after_queries:
                    return True, ordinal, unique
                retrieval = retriever.retrieve(item["entity_id"])
                results.execute(
                    "INSERT INTO results VALUES (?,?,?,?)",
                    (ordinal, item["position"], item["entity_id"], retrieval.model_dump_json()),
                )
                results.commit()
                retrievals.append(retrieval)
                session += 1
                completed = ordinal + 1
                if progress_callback is not None:
                    progress_callback(completed, len(selection), time.monotonic() - started)
                if completed % config.query_batch_size == 0 or completed == len(selection):
                    unique = _unique_pairs(retrievals)
                    write_json(
                        partial / "progress.json",
                        {
                            "status": "retrieving",
                            "completed_queries": completed,
                            "max_queries": config.max_queries,
                            "unique_pairs": unique,
                            "minimum_unique_pairs": config.minimum_unique_pairs,
                        },
                    )
                    if unique >= config.minimum_unique_pairs:
                        return False, completed, unique
        raise HybridRunError("Query budget ended before the minimum unique pair target")


def _load_prefix(partial: Path, selection: list[dict], completed: int, config):
    chosen = selection[:completed]
    with closing(_open_results(partial / "results.sqlite3")) as results:
        retrievals = _stored_retrievals(results)
    if len(retrievals) != completed:
        raise HybridRunError("Candidate checkpoint count does not match completion state")
    for item, retrieval in zip(chosen, retrievals, strict=True):
        if (
            item["entity_id"] != retrieval.query_entity_id
            or retrieval.method != config.method
            or retrieval.k != config.output_k
        ):
            raise HybridRunError("Candidate checkpoint differs from the configured run")
    return chosen, retrievals


def _start_partial(partial: Path, lock: HybridCandidateLock, resume: bool) -> None:
    expected = lock.model_dump(mode="json")
    if resume:
        try:
            stored = json.loads((partial / "lock.json").read_bytes())
        except (OSError, ValueError):
            raise HybridRunError("No valid hybrid candidate checkpoint was found") from None
        if stored != expected:
            raise HybridRunError("Source, index, config, policy or code changed; resume refused")
        return
    if partial.exists():
        raise HybridRunError("Partial candidate run exists; resume or choose a new run ID")
    partial.mkdir(parents=True)
    write_json(partial / "lock.json", expected)


def _run_paths(root: Path, run_id: str) -> tuple[Path, Path]:
    if not RUN_ID_PATTERN.match(run_id):
        raise HybridRunError("Run ID is not a safe directory name")
    namespace = Path(root).resolve() / RETRIEVAL_VERSION
    return namespace / run_id, namespace / (run_id + ".partial")


def build_hybrid_candidates(
    snapshot_dir: Path,
    index_dir: Path,
    experiments_root: Path,
    run_id: str,
    config: HybridCandidateConfig,
    policy: DomainPolicy,
    *,
    resume: bool = False,
    stop_after_queries: int | None = None,
    retriever_factory=HybridRetriever,
    progress_callback: Callable[[int, int, float], None] | None = None,
) -> dict:
    snapshot = Path(snapshot_dir).resolve()
    index_root = Path(index_dir).resolve()
    final, partial = _run_paths(experiments_root, run_id)
    try:
        if final.exists():
            raise HybridRunError("Complete hybrid candidate run already exists")
        source_lock = read_snapshot(snapshot)
        _index_manifest, index_lock, index_config = verify_hybrid_index(index_root)
        if index_lock.source_snapshot != source_lock:
            raise HybridRunError("Hybrid index was built from a different snapshot")
        lock = HybridCandidateLock(
            source_snapshot=source_lock,
            index_manifest_sha256=digest_file(index_root / "manifest.json")["sha256"],
            config_sha256=_sha256(config.model_dump(mode="json")),
            code_sha256=_code_sha256(),
            policy_version=policy.policy_version,
            policy_sha256=_sha256(policy.model_dump()),
        )
        final.parent.mkdir(parents=True, exist_ok=True)
        _start_partial(partial, lock, resume)
        selection = _selection(snapshot / "query_selection.jsonl", config.max_queries)
        paused, completed, unique = _run_retrieval(
            partial,
            index_root,
            snapshot / "catalog.sqlite3",
            index_config,
            config,
            selection,
            stop_after_queries,
            retriever_factory,
            progress_callback,
        )
        if paused:
            return {
                "status": "paused",
                "completed_queries": completed,
                "max_queries": config.max_queries,
                "unique_pairs": unique,
            }
        chosen, retrievals = _load_prefix(partial, selection, completed, config)
        with (partial / "pilot_selection.jsonl").open("wb") as stream:
            for item in chosen:
                stream.write(encoded(item) + b"\n")
        identity = encoded([RETRIEVAL_VERSION, run_id, lock.model_dump(mode="json")]).decode()
        snapshot_id = str(uuid5(NAMESPACE_URL, identity))
        summary = export_outputs(
            partial,
            config,
            policy,
            chosen,
            retrievals,
            snapshot_id,
            snapshot / "catalog.sqlite3",
        )
        if summary["unique_pairs"] < config.minimum_unique_pairs:
            raise HybridRunError("Published output is below the configured pair target")
        verify_outputs(partial, summary)
        with (partial / "hybrid_retrievals.jsonl").open("wb") as stream:
            for retrieval in retrievals:
                stream.write(retrieval.model_dump_json().encode() + b"\n")
        if read_snapshot(snapshot) != source_lock:
            raise HybridRunError("Source snapshot changed during candidate generation")
        if digest_file(index_root / "manifest.json")["sha256"] != lock.index_manifest_sha256:
            raise HybridRunError("Hybrid index changed during candidate generation")
        write_json(
            partial / "run_summary.json",
            summary
            | {
                "retrieval_version": RETRIEVAL_VERSION,
                "minimum_unique_pairs": config.minimum_unique_pairs,
                "query_batch_size": config.query_batch_size,
            },
        )
        write_json(
            partial / "manifest.json",
            {
                "schema_version": RUN_SCHEMA,
                "status": "complete",
                "retrieval_version": RETRIEVAL_VERSION,
                "run_id": run_id,
                "snapshot_id": snapshot_id,
                "created_at": datetime.now(UTC).isoformat(),
                "retrieval_contract": {"method": config.method, "k": config.output_k},
                "lock": lock.model_dump(mode="json"),
                "summary": summary,
                "artifacts": artifact_digests(partial, excluded=("manifest.json",)),
            },
        )
        os.rename(partial, final)
        return {"status": "complete", "run_id": run_id, "snapshot_id": snapshot_id} | summary
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        if partial.is_dir():
            write_json(
                partial / "failure.json",
                {
                    "status": "failed_attempt",
                    "occurred_at": datetime.now(UTC).isoformat(),
                    "error_type": type(error).__name__,
                    "message": "Hybrid candidate run failed; no complete run published",
                },
            )
        if isinstance(error, (HybridRunError, HybridIndexError)):
            raise HybridRunError(str(error)) from None
        raise HybridRunError("Hybrid candidate run failed; no complete run published") from None


def verify_candidate_run(run_dir: Path):
    root = Path(run_dir).resolve()
    try:
        manifest = json.loads((root / "manifest.json").read_bytes())
        if (
            manifest.get("schema_version") != RUN_SCHEMA
            or manifest.get("status") != "complete"
            or manifest.get("retrieval_version") != RETRIEVAL_VERSION
        ):
            raise HybridRunError("Directory is not a complete hybrid candidate run")
        contract = manifest.get("retrieval_contract")
        if (
            not isinstance(contract, dict)
            or set(contract) != {"method", "k"}
            or contract["method"] != "bm25_dual_channel_semantic_rrf"
            or type(contract["k"]) is not int
            or contract["k"] < 1
        ):
            raise HybridRunError("Hybrid retrieval contract is invalid")
        artifacts = manifest.get("artifacts")
        required = {"candidate_pairs.jsonl", "pair_bundles.jsonl", "retrieval_hits.jsonl"}
        if not isinstance(artifacts, dict) or not required <= set(artifacts):
            raise HybridRunError("Hybrid candidate manifest lacks handoff artifacts")
        for name, expected in artifacts.items():
            path = (root / name).resolve()
            if path.parent != root or not path.is_file() or digest_file(path) != expected:
                raise HybridRunError("Hybrid candidate artifact integrity mismatch")
        lock = HybridCandidateLock.model_validate_json(encoded(manifest.get("lock")))
        return manifest, lock
    except (OSError, ValueError, KeyError, TypeError):
        raise HybridRunError("Cannot verify hybrid candidate run") from None
