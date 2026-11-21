"""Read-only adapter for the verified Long handoff and existing hybrid baseline."""

import gc
import json
import sqlite3
from contextlib import ExitStack, closing
from pathlib import Path

from entity_matching.annotation.catalog_choice import CatalogEntry, ChoiceBatch
from entity_matching.annotation.catalog_choice_handoff import (
    preflight_handoff,
    prepare_representative_frame,
    verified_representatives,
)
from entity_matching.annotation.catalog_choice_pilot import (
    ReferenceRetriever,
    _rows_by_ids,
    _source_record,
    interleave_strata,
)
from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.foundation import normalize_name
from entity_matching.catalog.source import digest_file, read_only
from entity_matching.semantic.contracts import HybridCandidateConfig, HybridIndexConfig
from entity_matching.semantic.retrieval import HybridRetriever

COLUMNS = "rowid,entity_id,scope_id,record_sha256,raw_name,trusted_unit_name,semantic_text"


def bind_catalog_evidence(entry, source):
    """Accept Long's known unit display normalization, preserve original snapshot evidence."""
    if (
        entry.record != source.record
        or entry.fields["name"] != source.fields["name"]
        or set(entry.fields) != set(source.fields)
        or normalize_name(entry.fields.get("trusted_unit_name", ""))[1]
        != normalize_name(source.fields.get("trusted_unit_name", ""))[1]
    ):
        raise ValueError("Catalog fields disagree with immutable source")
    return CatalogEntry(canonical_id=entry.canonical_id, **source.model_dump())


class RoundtripSource:
    def __init__(self, directory, snapshot_dir, index_dir, config, progress=None):
        self.stack = ExitStack()
        self.reference = None
        self._parent_retriever_parked = False
        self.index_directory = Path(index_dir)
        self.catalog_path = Path(snapshot_dir) / "catalog.sqlite3"
        try:
            if progress:
                progress({"phase": "preflight", "labeling_api_calls": 0})
            report = preflight_handoff(directory, snapshot_dir, index_dir)
            if not report["ready_for_retrieval"]:
                raise ValueError("Source preflight failed")
            manifest, self.representatives = verified_representatives(directory)
            frame = prepare_representative_frame(directory, len(self.representatives), config.seed)
            self.seeds = [
                {
                    "entry": CatalogEntry(
                        canonical_id=row["representative_id"],
                        record=row["record"],
                        fields=row["fields"],
                    ),
                    "stratum": row["stratum"],
                }
                for row in interleave_strata(frame["selected"])
            ]
            self.catalog = self.stack.enter_context(
                closing(read_only(Path(snapshot_dir) / "catalog.sqlite3"))
            )
            self.catalog.row_factory = sqlite3.Row
            self.lexical = self.stack.enter_context(
                closing(read_only(Path(index_dir) / "lexical.sqlite3"))
            )
            self.lexical.row_factory = sqlite3.Row
            lineage = self.stack.enter_context(
                closing(read_only(Path(directory) / "lineage.sqlite3"))
            )
            self.blocked_ids = {
                row[0]
                for row in lineage.execute(
                    "SELECT s.entity_id FROM sources s JOIN selected p USING(input_key)"
                )
            }
            self.exposed_ids = set()
            histories = []
            for history in config.history_runs:
                root = Path(history).resolve()
                self.stack.enter_context(exclusive_run(root / "teacher-run"))
                batch = ChoiceBatch.model_validate_json((root / "batch.json").read_bytes())
                with closing(read_only(root / "teacher-run" / DB_NAME)) as db:
                    binding = json.loads(
                        db.execute("SELECT value FROM binding WHERE id=1").fetchone()[0]
                    )
                    attempted = {row[0] for row in db.execute("SELECT task_id FROM attempts")}
                tasks = {task.task_id: task for task in batch.tasks}
                if (
                    binding["batch_sha256"] != contract_sha256(batch)
                    or batch.source_snapshot_id != manifest["snapshot_id"]
                    or not attempted <= tasks.keys()
                ):
                    raise ValueError("History is not bound to the source snapshot")
                self.exposed_ids.update(tasks[key].query.record.entity_id for key in attempted)
                histories.append(
                    {
                        "batch": contract_sha256(batch),
                        "ledger": digest_file(root / "teacher-run" / DB_NAME),
                    }
                )
            self.binding = {
                "method": "full_catalog_forward5_reverse5_hybrid.v1",
                "catalog_population": len(self.seeds),
                "catalog_evidence": "snapshot_original_text.v1",
                "representatives": digest_file(Path(directory) / "manifest.json"),
                "snapshot": digest_file(Path(snapshot_dir) / "manifest.json"),
                "index": digest_file(Path(index_dir) / "manifest.json"),
                "histories": histories,
            }
            ids = [row["source_id"] for row in self.representatives]
            self.source_rows = _rows_by_ids(self.catalog, ids, COLUMNS)
            self.lexical_rows = _rows_by_ids(
                self.lexical, ids, "entity_id,scope_id,record_sha256,preserving,folded"
            )
            for seed in self.seeds:
                entry = seed["entry"]
                seed["entry"] = bind_catalog_evidence(
                    entry, _source_record(self.source_rows[entry.record.entity_id])
                )
            if progress:
                progress(
                    {
                        "phase": "loading_hybrid_index",
                        "catalog_total": len(self.seeds),
                        "clusters": len({seed["stratum"] for seed in self.seeds}),
                        "labeling_api_calls": 0,
                    }
                )
            index_config = HybridIndexConfig.model_validate_json(
                (Path(index_dir) / "index_config.json").read_bytes()
            )
            run_config = HybridCandidateConfig(
                minimum_unique_pairs=1,
                max_queries=len(self.seeds),
                per_channel_k=100,
                semantic_initial_hits=400,
                semantic_max_hits=6400,
                output_k=300,
                rrf_constant=index_config.lexical.rrf_constant,
            )
            self.hybrid = self.stack.enter_context(
                HybridRetriever(
                    Path(index_dir),
                    Path(snapshot_dir) / "catalog.sqlite3",
                    index_config,
                    run_config,
                )
            )
        except BaseException:
            self.stack.close()
            raise

    def close(self):
        self.stack.close()

    def park_parent_retriever(self):
        """Release unused parent model/index during process-backed forward retrieval."""
        if self._parent_retriever_parked:
            return
        if self.reference is not None:
            raise ValueError("Cannot release a retriever while reverse retrieval is active")
        self.hybrid.close()
        self.hybrid.encoder = None
        self.hybrid.semantic = None
        self._parent_retriever_parked = True
        gc.collect()

    def restore_parent_retriever(self):
        if not getattr(self, "_parent_retriever_parked", False):
            return
        self.hybrid = self.stack.enter_context(
            HybridRetriever(
                self.index_directory,
                self.catalog_path,
                self.hybrid.index_config,
                self.hybrid.run_config,
            )
        )
        self._parent_retriever_parked = False

    def forward(self, seed):
        self.restore_parent_retriever()
        entry = seed["entry"]
        retrieved = self.hybrid.retrieve(entry.record.entity_id)
        eligible = [
            hit
            for hit in retrieved.candidates
            if hit.entity_id not in self.blocked_ids and hit.scope_id != entry.record.scope_id
        ][:5]
        rows = (
            _rows_by_ids(self.catalog, [hit.entity_id for hit in eligible], COLUMNS)
            if eligible
            else {}
        )
        return [
            {
                "record": _source_record(rows[hit.entity_id]),
                "rank": hit.rank,
                "channels": {
                    key: value.model_dump(mode="json") for key, value in hit.channels.items()
                },
            }
            for hit in eligible
        ]

    def reverse(self, raw, *, top_k=5):
        if top_k not in (5, 10):
            raise ValueError("Reverse retrieval supports five or ten candidates")
        self.restore_parent_retriever()
        if self.reference is None:
            self.reference = self.stack.enter_context(
                closing(
                    ReferenceRetriever(
                        self.representatives, self.source_rows, self.lexical_rows, self.hybrid
                    )
                )
            )
        row = _rows_by_ids(self.catalog, [raw.record.entity_id], COLUMNS)[raw.record.entity_id]
        if _source_record(row) != raw:
            raise ValueError("Reverse query evidence changed")
        return [
            {
                "canonical_id": hit.entity_id,
                "channels": {
                    key: value.model_dump(mode="json") for key, value in hit.channels.items()
                },
            }
            for hit in self.reference.retrieve(row)[:top_k]
        ]
