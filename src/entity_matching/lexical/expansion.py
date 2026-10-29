"""Versioned query expansion over an immutable catalog/index; no labels or model calls."""

import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from itertools import zip_longest
from pathlib import Path
from typing import Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field

from entity_matching.annotation.pool_profile import profile_candidate_pool
from entity_matching.catalog.contracts import BundleRecord, CandidatePair, PairBundle
from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.contracts import LexicalContract, LexicalExperimentConfig
from entity_matching.lexical.index import LexicalIndexError
from entity_matching.lexical.pairs import dedupe_pairs
from entity_matching.lexical.pipeline import (
    LexicalRunError,
    artifact_digests,
    export_outputs,
    lexical_code_digest,
    read_snapshot,
    sha256_of,
    verify_outputs,
    verify_run,
    write_json,
)
from entity_matching.lexical.retrieval import (
    LexicalRetrievalError,
    LexicalRetriever,
    QueryRetrieval,
)
from entity_matching.schemas import DomainPolicy


class ExpansionError(ValueError):
    """Sanitized expansion boundary; no raw rows or source identifiers."""


class ExpansionConfig(LexicalContract):
    schema_version: Literal["catalog_query_expansion.v1"] = "catalog_query_expansion.v1"
    seed: int = Field(ge=0)
    new_queries: int = Field(ge=1, le=5000)
    new_queries_per_stratum: int = Field(ge=1, le=1000)
    queries_per_company: int = Field(ge=1, le=50)
    minimum_unique_pairs: int = Field(ge=1, le=250000)
    selection: Literal["locked_company_hash_then_seeded_stratum_caps.v1"] = (
        "locked_company_hash_then_seeded_stratum_caps.v1"
    )


def _sources(snapshot, index_run, lexical, policy):
    manifest, lock = verify_run(index_run)
    source = read_snapshot(snapshot)
    if (
        source != lock.source_snapshot
        or sha256_of(lexical.model_dump(mode="json")) != lock.config_sha256
        or sha256_of(policy.model_dump()) != lock.policy_sha256
    ):
        raise ExpansionError("Expansion source binding failed")
    return {
        "source_snapshot": source.model_dump(mode="json"),
        "index_manifest_sha256": digest_file(index_run / "manifest.json")["sha256"],
        "index_sha256": manifest["artifacts"]["lexical.sqlite3"]["sha256"],
    }


def select_expansion_queries(snapshot, index_run, config):
    """Keep prior queries; cap new companies/size strata using locked selection hashes.

    This defines a candidate generation frame, not probability sampling of the
    corpus. Existing queries are grandfathered if they already exceed a company cap.
    """
    prior = [
        json.loads(line) for line in (index_run / "pilot_selection.jsonl").read_bytes().splitlines()
    ]
    prior_ids = {row["entity_id"] for row in prior}
    if len(prior_ids) != len(prior):
        raise ExpansionError("Repeated source queries")
    selected, companies, buckets = [], Counter(), defaultdict(list)
    with closing(read_only(snapshot / "catalog.sqlite3")) as catalog:
        for item in prior:
            row = catalog.execute(
                "SELECT scope_id,record_sha256 FROM records WHERE entity_id=?", (item["entity_id"],)
            ).fetchone()
            if row is None:
                raise ExpansionError("Source query missing")
            companies[row[0]] += 1
            selected.append(
                {
                    "position": len(selected),
                    "entity_id": item["entity_id"],
                    "stratum": item["stratum"],
                    "scope_id": row[0],
                    "record_sha256": row[1],
                    "origin": "prior",
                }
            )
        for scope, stratum in catalog.execute(
            "SELECT scope_id,stratum FROM scopes ORDER BY scope_id"
        ):
            allowance = max(0, config.queries_per_company - companies[scope])
            if not allowance:
                continue
            count = 0
            for entity, sha in catalog.execute(
                "SELECT entity_id,record_sha256 FROM records WHERE scope_id=? "
                "ORDER BY selection_hash,entity_id LIMIT ?",
                (scope, allowance + companies[scope]),
            ):
                if entity in prior_ids:
                    continue
                buckets[stratum].append(
                    (
                        sha256_of(["query-expansion.v1", config.seed, entity, sha]),
                        entity,
                        scope,
                        sha,
                    )
                )
                count += 1
                if count == allowance:
                    break
    for key in buckets:
        buckets[key] = sorted(buckets[key])[: config.new_queries_per_stratum]
    added = 0
    for offset in range(config.new_queries_per_stratum):
        for key in sorted(buckets):
            if offset >= len(buckets[key]) or added >= config.new_queries:
                continue
            _, entity, scope, sha = buckets[key][offset]
            selected.append(
                {
                    "position": len(selected),
                    "entity_id": entity,
                    "stratum": key,
                    "scope_id": scope,
                    "record_sha256": sha,
                    "origin": "new",
                }
            )
            added += 1
    if not added:
        raise ExpansionError("Source cannot supply additional queries")
    return selected


def _checkpoint(connection, selection, lexical):
    stored = {}
    expected = {row["position"]: row for row in selection}
    for position, payload in connection.execute("SELECT position,payload FROM results"):
        row = expected[position]
        result = QueryRetrieval.model_validate_json(payload)
        if (
            result.query_entity_id != row["entity_id"]
            or result.query_scope_id != row["scope_id"]
            or result.method != lexical.method
            or result.k != lexical.output_k
        ):
            raise ExpansionError("Expansion checkpoint binding failed")
        stored[position] = result
    return stored


def expand_candidate_pool(
    snapshot,
    index_run,
    output,
    config,
    lexical,
    policy,
    *,
    resume=False,
    stop_after_new_queries=None,
):
    """Fresh immutable pool with per-query SQLite checkpoints; no source writes."""
    snapshot, index_run, output = (Path(p).resolve() for p in (snapshot, index_run, output))
    partial = output.with_name(output.name + ".partial")
    try:
        config = ExpansionConfig.model_validate_json(config.model_dump_json())
        lexical = LexicalExperimentConfig.model_validate_json(lexical.model_dump_json())
        policy = DomainPolicy.model_validate_json(policy.model_dump_json())
        if (
            policy.task_type != "identity_matching"
            or output.exists()
            or output.name.endswith(".partial")
        ):
            raise ValueError
        for source in (snapshot, index_run):
            if output == source or source in output.parents or output in source.parents:
                raise ValueError
        source_lock = _sources(snapshot, index_run, lexical, policy)
        selection = select_expansion_queries(snapshot, index_run, config)
        lock = source_lock | {
            "config_sha256": sha256_of(config.model_dump(mode="json")),
            "lexical_sha256": sha256_of(lexical.model_dump(mode="json")),
            "policy_sha256": sha256_of(policy.model_dump()),
            "code_sha256": lexical_code_digest(),
            "selection_sha256": sha256_of(selection),
        }
        if resume:
            if json.loads((partial / "lock.json").read_bytes()) != lock:
                raise ValueError
            if json.loads((partial / "selection.json").read_bytes()) != selection:
                raise ValueError
        else:
            if partial.exists():
                raise ValueError
            partial.mkdir(parents=True)
            for name, value in (
                ("lock.json", lock),
                ("selection.json", selection),
                ("config.json", config.model_dump(mode="json")),
                ("lexical_config.json", lexical.model_dump(mode="json")),
                ("policy.json", policy.model_dump()),
            ):
                write_json(partial / name, value)
        prior = {
            item.query_entity_id: item
            for item in (
                QueryRetrieval.model_validate_json(line)
                for line in (index_run / "lexical_retrievals.jsonl").read_bytes().splitlines()
            )
        }
        with closing(sqlite3.connect(partial / "results.sqlite3")) as results:
            results.execute(
                "CREATE TABLE IF NOT EXISTS results(position INTEGER PRIMARY KEY,payload TEXT NOT NULL)"
            )
            stored = _checkpoint(results, selection, lexical)
            added = 0
            with LexicalRetriever(index_run, lexical) as retriever:
                for row in selection:
                    if row["position"] in stored:
                        continue
                    if (
                        row["origin"] == "new"
                        and stop_after_new_queries is not None
                        and added >= stop_after_new_queries
                    ):
                        write_json(
                            partial / "progress.json",
                            {
                                "status": "paused",
                                "completed_queries": len(stored),
                                "total_queries": len(selection),
                            },
                        )
                        return {
                            "status": "paused",
                            "completed_queries": len(stored),
                            "total_queries": len(selection),
                        }
                    result = (
                        prior[row["entity_id"]]
                        if row["origin"] == "prior"
                        else retriever.retrieve(row["entity_id"])
                    )
                    results.execute(
                        "INSERT INTO results VALUES (?,?)",
                        (row["position"], result.model_dump_json()),
                    )
                    results.commit()
                    stored[row["position"]] = result
                    added += row["origin"] == "new"
                    write_json(
                        partial / "progress.json",
                        {
                            "status": "retrieving",
                            "completed_queries": len(stored),
                            "total_queries": len(selection),
                        },
                    )
            retrievals = [stored[i] for i in range(len(selection))]
        snapshot_id = str(uuid5(NAMESPACE_URL, encoded(["candidate-expansion.v1", lock]).decode()))
        summary = export_outputs(
            partial,
            lexical,
            policy,
            selection,
            retrievals,
            snapshot_id,
            snapshot / "catalog.sqlite3",
        )
        verify_outputs(partial, summary)
        with (partial / "lexical_retrievals.jsonl").open("wb") as stream:
            for result in retrievals:
                stream.write(result.model_dump_json().encode() + b"\n")
        profile = profile_candidate_pool(partial / "candidate_pairs.jsonl")
        write_json(partial / "pool_profile.json", profile)
        if summary["unique_pairs"] < config.minimum_unique_pairs:
            raise ExpansionError("Expanded pool has insufficient unique pairs")
        if _sources(snapshot, index_run, lexical, policy) != source_lock:
            raise ValueError
        write_json(
            partial / "progress.json",
            {
                "status": "complete",
                "completed_queries": len(selection),
                "total_queries": len(selection),
            },
        )
        write_json(
            partial / "manifest.json",
            {
                "schema_version": "candidate_expansion_run.v1",
                "status": "complete",
                "snapshot_id": snapshot_id,
                "lock": lock,
                "summary": summary,
                "artifacts": artifact_digests(partial, excluded=("manifest.json",)),
                "api_calls": 0,
            },
        )
        verify_expanded_pool(partial, snapshot, index_run)
        os.rename(partial, output)
        return summary | {
            "status": "complete",
            "manifest_sha256": digest_file(output / "manifest.json")["sha256"],
            "api_calls": 0,
        }
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        sqlite3.Error,
        LexicalRunError,
        LexicalIndexError,
        LexicalRetrievalError,
    ):
        raise ExpansionError("Candidate expansion failed; no new complete pool published") from None


def verify_expanded_pool(directory, snapshot, index_run, *, expected_manifest_sha256=None):
    """Independent source/bundle/direction reconciliation; never certify label truth."""
    try:
        root, snapshot, index_run = (Path(p).resolve() for p in (directory, snapshot, index_run))
        manifest = json.loads((root / "manifest.json").read_bytes())
        if (
            expected_manifest_sha256 is not None
            and digest_file(root / "manifest.json")["sha256"] != expected_manifest_sha256
        ):
            raise ValueError
        if (
            manifest["schema_version"] != "candidate_expansion_run.v1"
            or manifest["status"] != "complete"
        ):
            raise ValueError
        required = {
            "config.json",
            "lexical_config.json",
            "policy.json",
            "selection.json",
            "candidate_pairs.jsonl",
            "pair_bundles.jsonl",
            "lexical_retrievals.jsonl",
            "retrieval_hits.jsonl",
            "pool_profile.json",
            "lock.json",
        }
        if not required <= set(manifest["artifacts"]):
            raise ValueError
        for name, expected in manifest["artifacts"].items():
            path = root / name
            if path.resolve().parent != root or digest_file(path) != expected:
                raise ValueError
        lexical = LexicalExperimentConfig.model_validate_json(
            (root / "lexical_config.json").read_bytes()
        )
        config = ExpansionConfig.model_validate_json((root / "config.json").read_bytes())
        policy = DomainPolicy.model_validate_json((root / "policy.json").read_bytes())
        sources = _sources(snapshot, index_run, lexical, policy)
        selection = select_expansion_queries(snapshot, index_run, config)
        lock = manifest["lock"]
        if (
            json.loads((root / "lock.json").read_bytes()) != lock
            or any(lock[key] != value for key, value in sources.items())
            or lock["config_sha256"] != sha256_of(config.model_dump(mode="json"))
            or lock["lexical_sha256"] != sha256_of(lexical.model_dump(mode="json"))
            or lock["policy_sha256"] != sha256_of(policy.model_dump())
            or lock["selection_sha256"] != sha256_of(selection)
            or json.loads((root / "selection.json").read_bytes()) != selection
        ):
            raise ValueError
        retrievals = [
            QueryRetrieval.model_validate_json(line)
            for line in (root / "lexical_retrievals.jsonl").read_bytes().splitlines()
        ]
        for row, result in zip(selection, retrievals, strict=True):
            if (
                result.query_entity_id != row["entity_id"]
                or result.query_scope_id != row["scope_id"]
                or result.method != lexical.method
                or result.k != lexical.output_k
            ):
                raise ValueError
        with closing(read_only(snapshot / "catalog.sqlite3")) as catalog:
            cache = {}

            def record(entity):
                if entity not in cache:
                    row = catalog.execute(
                        "SELECT scope_id,record_sha256,raw_name,trusted_unit_name,flags,evidence FROM records WHERE entity_id=?",
                        (entity,),
                    ).fetchone()
                    if row is None:
                        raise ValueError
                    cache[entity] = (
                        row[0],
                        BundleRecord(
                            entity_id=entity,
                            record_sha256=row[1],
                            name=row[2],
                            trusted_unit_name=row[3],
                            quality_flags=json.loads(row[4]),
                            evidence=json.loads(row[5]),
                        ),
                    )
                return cache[entity]

            with (
                (root / "candidate_pairs.jsonl").open("rb") as pairs,
                (root / "pair_bundles.jsonl").open("rb") as bundles,
            ):
                count = 0
                for deduped, pair_line, bundle_line in zip_longest(
                    dedupe_pairs(retrievals), pairs, bundles
                ):
                    if deduped is None or pair_line is None or bundle_line is None:
                        raise ValueError
                    pair = CandidatePair.model_validate_json(pair_line)
                    bundle = PairBundle.model_validate_json(bundle_line)
                    left_scope, left = record(deduped.left_entity_id)
                    right_scope, right = record(deduped.right_entity_id)
                    if deduped.left_scope_id != left_scope or deduped.right_scope_id != right_scope:
                        raise ValueError
                    directions = [
                        d.model_dump(exclude={"channels"})
                        for d in sorted(
                            deduped.directions,
                            key=lambda d: (d.query_entity_id, d.target_entity_id),
                        )
                    ]
                    expected_id = str(
                        uuid5(
                            NAMESPACE_URL,
                            encoded(
                                [
                                    "candidate_pair.v1",
                                    manifest["snapshot_id"],
                                    policy.policy_version,
                                    left.entity_id,
                                    right.entity_id,
                                ]
                            ).decode(),
                        )
                    )
                    expected_pair = CandidatePair(
                        pair_id=expected_id,
                        snapshot_id=manifest["snapshot_id"],
                        policy_version=policy.policy_version,
                        left_entity_id=left.entity_id,
                        right_entity_id=right.entity_id,
                        left_scope_id=left_scope,
                        right_scope_id=right_scope,
                        left_record_sha256=left.record_sha256,
                        right_record_sha256=right.record_sha256,
                        retrieval=directions,
                    )
                    if (
                        pair != expected_pair
                        or bundle.pair != pair
                        or bundle.left != left
                        or bundle.right != right
                    ):
                        raise ValueError
                    count += 1
        summary = manifest["summary"]
        with (root / "retrieval_hits.jsonl").open("rb") as stream:
            for row, retrieval in zip(selection, retrievals, strict=True):
                for candidate in retrieval.candidates:
                    expected_hit = {
                        "query_position": row["position"],
                        "query_entity_id": retrieval.query_entity_id,
                        "target_entity_id": candidate.entity_id,
                        "rank": candidate.rank,
                        "score": candidate.score,
                        "score_direction": "lower_is_better",
                    }
                    if json.loads(next(stream)) != expected_hit:
                        raise ValueError
            if stream.read().strip():
                raise ValueError
        verify_outputs(root, summary)
        if (
            count != summary["unique_pairs"]
            or count < config.minimum_unique_pairs
            or summary["queries"] != len(selection)
        ):
            raise ValueError
        profile = profile_candidate_pool(root / "candidate_pairs.jsonl")
        if json.loads((root / "pool_profile.json").read_bytes()) != json.loads(encoded(profile)):
            raise ValueError
        if _sources(snapshot, index_run, lexical, policy) != sources:
            raise ValueError
        return {
            "status": "PASS",
            "unique_pairs": count,
            "queries": len(selection),
            "source_integrity": "PASS",
            "label_quality": "NOT_EVALUATED",
            "api_calls": 0,
        }
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        StopIteration,
        sqlite3.Error,
        LexicalRunError,
    ):
        raise ExpansionError("Expanded pool verification failed") from None
