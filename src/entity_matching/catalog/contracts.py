from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from entity_matching.schemas import Nonblank, StrictModel


class BaselineConfig(StrictModel):
    schema_version: Literal["catalog_baseline.v1"] = "catalog_baseline.v1"
    adapter: Literal["catalog_jsonl"] = "catalog_jsonl"
    matching_scope: Literal["cross_company"] = "cross_company"
    method: Literal["bm25_name_only"] = "bm25_name_only"
    tokenizer: Literal["unicode61 remove_diacritics 0"] = "unicode61 remove_diacritics 0"
    seed: int = 42
    top_k: int = Field(default=10, ge=1, le=10)
    max_queries: int = Field(default=10000, ge=1, le=10000)
    queries_per_stratum: int = Field(default=2000, ge=1, le=2000)
    queries_per_company: int = Field(default=200, ge=1, le=200)
    checkpoint_queries: int = Field(default=100, ge=1, le=100)
    batch_size: int = Field(default=2000, ge=1, le=10000)
    dataset_dir: Path | None = None


class FileDigest(StrictModel):
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    bytes: int = Field(ge=0)


class EntityCounts(StrictModel):
    input_rows: int = Field(ge=0)
    accepted_rows: int = Field(ge=0)
    quarantined_rows: int = Field(ge=0)
    missing_unit_references: int = Field(ge=0)

    @model_validator(mode="after")
    def reconcile(self):
        if self.input_rows != self.accepted_rows + self.quarantined_rows:
            raise ValueError("Source disposition counts do not reconcile")
        return self


class CloneManifest(StrictModel):
    schema_version: Literal["clone.v1"]
    status: Literal["complete"]
    run_id: Nonblank
    started_at: Nonblank
    finished_at: Nonblank
    source: dict
    source_id: Nonblank
    entity_namespace: UUID
    isolation: Nonblank
    tls_certificate_verified: bool
    filters: dict
    tables: list[dict]
    entities: EntityCounts
    tax_inputs: dict | None
    warnings: list[str]
    files: dict[str, FileDigest]


class RecordQuality(StrictModel):
    schema_version: Literal["catalog_quality.v1"] = "catalog_quality.v1"
    entity_id: Nonblank
    record_sha256: Nonblank
    flags: list[str]
    eligible_for_name_retrieval: Literal[True] = True
    eligible_for_unit_evidence: bool


class SourceEvidence(StrictModel):
    evidence_id: Nonblank
    record_sha256: Nonblank
    field: Nonblank
    value: str | None
    status: Literal["observed", "missing", "untrusted"]
    source_table: Nonblank
    source_column: Nonblank
    source_row_id: str | None
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)
    extractor_version: Literal["observed.v1"] = "observed.v1"

    @model_validator(mode="after")
    def check_span(self):
        if self.status == "observed" and self.value is None:
            raise ValueError("Observed evidence needs a value")
        if self.status != "observed" and self.value is not None:
            raise ValueError("Untrusted or missing evidence cannot assert a value")
        if (self.start is None) != (self.end is None):
            raise ValueError("Both span offsets are required")
        if self.start is not None and self.end < self.start:
            raise ValueError("Invalid evidence span")
        return self


class QuerySelection(StrictModel):
    position: int = Field(ge=0)
    entity_id: Nonblank
    stratum: int = Field(ge=0, le=4)
    selection_sha256: Nonblank


class CandidatePair(StrictModel):
    schema_version: Literal["candidate_pair.v1"] = "candidate_pair.v1"
    pair_id: Nonblank
    snapshot_id: Nonblank
    task: Literal["identity_matching"] = "identity_matching"
    policy_version: Nonblank
    left_entity_id: Nonblank
    right_entity_id: Nonblank
    left_scope_id: Nonblank
    right_scope_id: Nonblank
    left_record_sha256: Nonblank
    right_record_sha256: Nonblank
    retrieval: list[dict]
    label: None = None
    label_status: Literal["unlabeled"] = "unlabeled"

    @model_validator(mode="after")
    def cross_company(self):
        if self.left_scope_id == self.right_scope_id:
            raise ValueError("Same-company pair is forbidden")
        if self.left_entity_id >= self.right_entity_id:
            raise ValueError("Pair IDs must be distinct and sorted")
        return self


class BundleRecord(StrictModel):
    entity_id: Nonblank
    record_sha256: Nonblank
    name: Nonblank
    trusted_unit_name: str | None
    quality_flags: list[str]
    evidence: list[SourceEvidence]


class PairBundle(StrictModel):
    schema_version: Literal["pair_bundle.v1"] = "pair_bundle.v1"
    pair: CandidatePair
    left: BundleRecord
    right: BundleRecord

    @model_validator(mode="after")
    def check_references(self):
        for record, entity_id, record_hash in (
            (self.left, self.pair.left_entity_id, self.pair.left_record_sha256),
            (self.right, self.pair.right_entity_id, self.pair.right_record_sha256),
        ):
            if record.entity_id != entity_id or record.record_sha256 != record_hash:
                raise ValueError("Bundle record reference mismatch")
            if any(item.record_sha256 != record_hash for item in record.evidence):
                raise ValueError("Bundle evidence version mismatch")
        return self
