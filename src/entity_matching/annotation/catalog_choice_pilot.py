"""Two-pass pilot retrieval over a verified snapshot and representative handoff."""

import hashlib
import heapq
import sqlite3
import time
from collections import Counter
from contextlib import ExitStack, closing
from fractions import Fraction
from pathlib import Path

from entity_matching.annotation.catalog_choice import (
    CatalogEntry,
    ChoiceBatch,
    ChoiceTask,
    SourceRecord,
)
from entity_matching.annotation.catalog_choice_handoff import (
    preflight_handoff,
    prepare_representative_frame,
    verified_representatives,
)
from entity_matching.catalog.source import digest_file, encoded, read_only
from entity_matching.lexical.index import create_schema
from entity_matching.lexical.retrieval import channel_hits, fuse_channels
from entity_matching.semantic.contracts import HybridCandidateConfig, HybridIndexConfig
from entity_matching.semantic.retrieval import HybridRetriever
from entity_matching.semantic.topk import stable_smallest_indices

METHOD = "representative_roundtrip_hybrid_exact_reference.v1"
SEED_ORDER = "weighted_interleaved_strata.v1"


def interleave_strata(samples):
    """Spread every prefix across strata while retaining sampled membership and order."""
    groups = {}
    for sample in samples:
        groups.setdefault(sample["stratum"], []).append(sample)
    queue = [(Fraction(0), index, 0, group) for index, group in enumerate(groups.values())]
    heapq.heapify(queue)
    ordered = []
    while queue:
        _, index, position, group = heapq.heappop(queue)
        ordered.append(group[position])
        position += 1
        if position < len(group):
            heapq.heappush(queue, (Fraction(position, len(group)), index, position, group))
    return ordered


def _rows_by_ids(connection, ids, columns):
    result = {}
    for offset in range(0, len(ids), 400):
        chunk = ids[offset : offset + 400]
        placeholders = ",".join("?" for _ in chunk)
        for row in connection.execute(
            f"SELECT {columns} FROM records WHERE entity_id IN ({placeholders})", chunk
        ):
            result[row["entity_id"]] = row
    if len(result) != len(ids):
        raise ValueError("Source records are missing")
    return result


def _source_record(row):
    return SourceRecord(
        record={
            "entity_id": row["entity_id"],
            "scope_id": row["scope_id"],
            "record_sha256": row["record_sha256"],
        },
        fields={
            "name": row["raw_name"],
            **({"trusted_unit_name": row["trusted_unit_name"]} if row["trusted_unit_name"] else {}),
        },
    )


class ReferenceRetriever:
    """Use the baseline's decoded i8 vectors and views within the reference population."""

    def __init__(self, representatives, catalog_rows, lexical_rows, hybrid):
        import numpy as np

        self.entries = []
        self.scopes = []
        self.lexical = sqlite3.connect(":memory:")
        self.hybrid = hybrid
        create_schema(self.lexical, hybrid.index_config.lexical.tokenizer)
        vectors = []
        rows = sorted(representatives, key=lambda row: row["representative_id"])
        for offset in range(0, len(rows), 1000):
            chunk = rows[offset : offset + 1000]
            keys = [catalog_rows[row["source_id"]]["rowid"] for row in chunk]
            block = hybrid.semantic.get(keys, dtype="f32")
            block = np.asarray(block, dtype=np.float32)
            if block.shape != (len(chunk), hybrid.index_config.model.dimension):
                raise ValueError("Baseline reference vectors have an invalid shape")
            norms = np.linalg.norm(block, axis=1, keepdims=True)
            if not np.isfinite(block).all() or (norms <= 0).any():
                raise ValueError("Baseline reference vectors are invalid")
            vectors.append(block / norms)
            for representative in chunk:
                row = catalog_rows[representative["source_id"]]
                view = lexical_rows[representative["source_id"]]
                if (
                    row["scope_id"] != representative["scope_id"]
                    or view["scope_id"] != row["scope_id"]
                    or view["record_sha256"] != row["record_sha256"]
                ):
                    raise ValueError("Reference source and retrieval views disagree")
                source = _source_record(row)
                entry = CatalogEntry(
                    canonical_id=representative["representative_id"],
                    record=source.record,
                    fields=source.fields,
                )
                self.entries.append(entry)
                self.scopes.append(row["scope_id"])
                self.lexical.execute(
                    "INSERT INTO records VALUES (?,?,?,?,?)",
                    (
                        entry.canonical_id,
                        row["scope_id"],
                        row["record_sha256"],
                        view["preserving"],
                        view["folded"],
                    ),
                )
        for table in ("preserving_names", "folded_names"):
            self.lexical.execute(f"INSERT INTO {table}({table}) VALUES('rebuild')")
        self.vectors = np.concatenate(vectors)
        self.scopes = np.asarray(self.scopes)

    def close(self):
        self.lexical.close()

    def retrieve(self, row):
        import numpy as np

        view = self.hybrid.lexical.execute(
            "SELECT preserving,folded FROM records WHERE entity_id=?", (row["entity_id"],)
        ).fetchone()
        if view is None:
            raise ValueError("Raw query has no baseline views")
        k = self.hybrid.run_config.per_channel_k
        channels = {
            channel: channel_hits(self.lexical, channel, row["scope_id"], text, k)
            for channel, text in zip(("accent_preserving", "accent_folded"), view, strict=True)
        }
        query = self.hybrid.encoder.encode_queries([row["semantic_text"]])[0]
        norm = np.linalg.norm(query)
        if not np.isfinite(query).all() or norm <= 0:
            raise ValueError("Raw query vector is invalid")
        distances = np.maximum(0, 1 - self.vectors @ (query / norm))
        distances[self.scopes == row["scope_id"]] = np.inf
        order = stable_smallest_indices(distances, k)
        channels["semantic"] = [
            (self.entries[int(i)].canonical_id, float(distances[i]))
            for i in order
            if np.isfinite(distances[i])
        ]
        return fuse_channels(channels, self.hybrid.run_config.rrf_constant, 10)


def _pick_query(candidates, excluded, seen, rows, seed_name):
    eligible = [
        candidate
        for candidate in candidates
        if candidate.entity_id not in excluded and candidate.entity_id not in seen
    ]
    if not eligible:
        return None
    variants = [
        candidate
        for candidate in eligible
        if " ".join(rows[candidate.entity_id]["raw_name"].casefold().split()) != seed_name
    ]
    return (variants or eligible)[0]


def prepare_pilot(
    directory,
    snapshot_dir,
    index_dir,
    policy,
    *,
    limit=20,
    seed=20261120,
    retriever_factory=HybridRetriever,
    excluded_query_ids=(),
    on_progress=None,
):
    started = time.monotonic()
    excluded_query_ids = set(excluded_query_ids)

    def emit(phase, **counts):
        if on_progress is not None:
            on_progress(
                {
                    "phase": phase,
                    "target_queries": limit,
                    "elapsed_seconds": round(time.monotonic() - started, 1),
                    **counts,
                }
            )

    emit("preflight")
    report = preflight_handoff(directory, snapshot_dir, index_dir)
    if not report["ready_for_retrieval"]:
        raise ValueError("Handoff is not ready for retrieval")
    manifest, representatives = verified_representatives(directory)
    seed_count = min(len(representatives), limit * 3)
    frame = prepare_representative_frame(directory, seed_count, seed)
    frame["selected"] = interleave_strata(frame["selected"])
    emit("loading_index_and_reference", seed_reserve=seed_count)
    config = HybridIndexConfig.model_validate_json(
        (Path(index_dir) / "index_config.json").read_bytes()
    )
    run_config = HybridCandidateConfig(
        minimum_unique_pairs=1,
        max_queries=seed_count,
        per_channel_k=100,
        semantic_initial_hits=400,
        semantic_max_hits=6400,
        output_k=300,
        rrf_constant=config.lexical.rrf_constant,
    )
    source_columns = (
        "rowid,entity_id,scope_id,record_sha256,raw_name,trusted_unit_name,semantic_text"
    )
    with ExitStack() as stack:
        catalog = stack.enter_context(closing(read_only(Path(snapshot_dir) / "catalog.sqlite3")))
        catalog.row_factory = sqlite3.Row
        lexical = stack.enter_context(closing(read_only(Path(index_dir) / "lexical.sqlite3")))
        lexical.row_factory = sqlite3.Row
        lineage = stack.enter_context(closing(read_only(Path(directory) / "lineage.sqlite3")))
        excluded = {
            value
            for (value,) in lineage.execute(
                "SELECT s.entity_id FROM sources s JOIN selected p USING(input_key)"
            )
        }
        ids = [row["source_id"] for row in representatives]
        source_rows = _rows_by_ids(catalog, ids, source_columns)
        lexical_rows = _rows_by_ids(
            lexical, ids, "entity_id,scope_id,record_sha256,preserving,folded"
        )
        hybrid = stack.enter_context(
            retriever_factory(
                Path(index_dir), Path(snapshot_dir) / "catalog.sqlite3", config, run_config
            )
        )
        reference = stack.enter_context(
            closing(ReferenceRetriever(representatives, source_rows, lexical_rows, hybrid))
        )
        tasks, trace = [], []
        seen = set(excluded_query_ids)
        counts = Counter()
        covered = set()
        last_update = 0
        emit("retrieving", completed_queries=0, seed_clusters_covered=0)
        for sample in frame["selected"]:
            if len(tasks) == limit:
                break
            seed_id = sample["record"]["entity_id"]
            retrieval = hybrid.retrieve(seed_id)
            candidates = [
                hit
                for hit in retrieval.candidates
                if hit.entity_id not in excluded and hit.entity_id not in seen
            ]
            counts["first_pass_queries"] += 1
            now = time.monotonic()
            if counts["first_pass_queries"] % 25 == 0 or now - last_update >= 30:
                emit(
                    "retrieving",
                    completed_queries=len(tasks),
                    seed_clusters_covered=len(covered),
                    seeds_tried=counts["first_pass_queries"],
                )
                last_update = now
            if not candidates:
                counts["no_eligible_raw_query"] += 1
                continue
            rows = _rows_by_ids(catalog, [hit.entity_id for hit in candidates], source_columns)
            seed_name = " ".join(sample["fields"]["name"].casefold().split())
            picked = _pick_query(candidates, excluded, seen, rows, seed_name)
            row = rows[picked.entity_id]
            if row["scope_id"] == sample["record"]["scope_id"]:
                raise ValueError("First pass returned a same-scope query")
            hits = reference.retrieve(row)
            if len(hits) < 10:
                counts["insufficient_reference_hits"] += 1
                continue
            task_id = hashlib.sha256(
                encoded([manifest["snapshot_id"], row["entity_id"], row["record_sha256"]])
            ).hexdigest()[:24]
            tasks.append(
                ChoiceTask(
                    task_id=task_id,
                    query=_source_record(row),
                    candidate_ids=tuple(hit.entity_id for hit in hits),
                )
            )
            seen.add(picked.entity_id)
            covered.add(sample["stratum"])
            counts["second_pass_queries"] += 1
            trace.append(
                {
                    "task_id": task_id,
                    "seed_record": sample["record"],
                    "query_record": tasks[-1].query.record.model_dump(mode="json"),
                    "stratum": sample["stratum"],
                    "seed_sampling_probability": sample["sampling_probability"],
                    "sampling_frame": "retrieval_enriched",
                    "first_pass_rank": picked.rank,
                    "first_pass_channels": {
                        key: value.model_dump(mode="json") for key, value in picked.channels.items()
                    },
                    "query_differs_from_seed_name": (
                        " ".join(row["raw_name"].casefold().split()) != seed_name
                    ),
                    "second_pass_hits": [
                        {
                            "canonical_id": hit.entity_id,
                            "channels": {
                                key: value.model_dump(mode="json")
                                for key, value in hit.channels.items()
                            },
                        }
                        for hit in hits
                    ],
                }
            )
        if len(tasks) != limit:
            raise ValueError("Could not produce the requested number of eligible pilot queries")
        if limit >= report["clusters"] and len(covered) != report["clusters"]:
            raise ValueError("Not every seed stratum produced an eligible query")
        batch = ChoiceBatch(
            schema_version="catalog_choice_batch.v2",
            catalog_snapshot_id=manifest["snapshot_id"],
            source_snapshot_id=manifest["snapshot_id"],
            retrieval_run_id=METHOD
            + "."
            + hashlib.sha256(
                encoded(
                    [
                        digest_file(Path(directory) / "manifest.json"),
                        seed,
                        limit,
                        seed_count,
                        SEED_ORDER,
                        sorted(excluded_query_ids),
                    ]
                )
            ).hexdigest()[:16],
            identity_policy_version=policy.identity_policy_version,
            purpose="development",
            catalog=tuple(reference.entries),
            tasks=tuple(tasks),
            catalog_identity_verified=False,
        )
        provenance = {
            "schema_version": "catalog_choice_pilot_retrieval.v1",
            "method": METHOD,
            "source": manifest["source"],
            "representative_manifest": frame["representative_manifest"],
            "reference_entries": len(reference.entries),
            "excluded_source_records": len(excluded),
            "query_limit": limit,
            "seed": seed,
            "seed_order": SEED_ORDER,
            "seed_probability_basis": "reserve_frame_only",
            "derived_query_inclusion_probability": None,
            "seed_clusters_available": report["clusters"],
            "seed_clusters_covered": len(covered),
            "excluded_prior_query_count": len(excluded_query_ids),
            "first_pass_config": run_config.model_dump(mode="json"),
            "reference_vector_origin": "decoded_published_i8",
            "reference_semantic_search": "exact_cosine",
            "counts": dict(counts),
            "trace": trace,
            "ready_for_teacher": True,
        }
        emit("prepared", completed_queries=len(tasks), seed_clusters_covered=len(covered))
    return batch, provenance
