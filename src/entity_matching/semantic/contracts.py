from typing import Annotated, Literal

from pydantic import Field, model_validator

from entity_matching.lexical.contracts import (
    LexicalContract,
    LexicalExperimentConfig,
    Sha256,
    SourceSnapshotLock,
)
from entity_matching.schemas import Nonblank

GitRevision = Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]


class SemanticModelConfig(LexicalContract):
    model_id: Literal["intfloat/multilingual-e5-small"]
    revision: GitRevision
    backend: Literal["onnx"] = "onnx"
    quantization: Literal["avx2"] = "avx2"
    dimension: Literal[384] = 384
    max_sequence_length: int = Field(default=128, ge=8, le=512)
    batch_size: int = Field(default=256, ge=1, le=2048)
    passage_prefix: Literal["passage: "] = "passage: "
    query_prefix: Literal["query: "] = "query: "


class HybridIndexConfig(LexicalContract):
    schema_version: Literal["catalog_hybrid_index.v1"] = "catalog_hybrid_index.v1"
    source_snapshot_schema: Literal["baseline_snapshot.v1"] = "baseline_snapshot.v1"
    lexical: LexicalExperimentConfig
    model: SemanticModelConfig
    metric: Literal["cos"] = "cos"
    dtype: Literal["i8"] = "i8"
    connectivity: int = Field(default=16, ge=8, le=64)
    expansion_add: int = Field(default=128, ge=16, le=1024)
    expansion_search: int = Field(default=128, ge=16, le=1024)
    checkpoint_records: int = Field(default=100_000, ge=1_000, le=1_000_000)
    add_threads: Literal[1] = 1


class HybridCandidateConfig(LexicalContract):
    schema_version: Literal["catalog_hybrid_candidates.v1"] = "catalog_hybrid_candidates.v1"
    method: Literal["bm25_dual_channel_semantic_rrf"] = "bm25_dual_channel_semantic_rrf"
    query_selection: Literal["published_position_order.v1"] = "published_position_order.v1"
    minimum_unique_pairs: int = Field(default=100_000, ge=1)
    max_queries: int = Field(default=3_000, ge=1, le=100_000)
    query_batch_size: int = Field(default=100, ge=1, le=1_000)
    per_channel_k: int = Field(default=50, ge=1, le=1_000)
    semantic_initial_hits: int = Field(default=200, ge=1, le=100_000)
    semantic_max_hits: int = Field(default=3_200, ge=1, le=100_000)
    output_k: int = Field(default=50, ge=1, le=1_000)
    rrf_constant: int = Field(default=60, ge=1, le=10_000)
    search_threads: int = Field(default=6, ge=1, le=64)

    @model_validator(mode="after")
    def check_budget(self) -> "HybridCandidateConfig":
        if self.semantic_initial_hits < self.per_channel_k:
            raise ValueError("Initial semantic search must cover semantic top-k")
        if self.semantic_max_hits < self.semantic_initial_hits:
            raise ValueError("Maximum semantic search must cover initial search")
        if self.minimum_unique_pairs > self.max_queries * self.output_k:
            raise ValueError("Pair target exceeds the theoretical query budget")
        return self


class SemanticModelManifest(LexicalContract):
    schema_version: Literal["semantic_model_artifact.v1"] = "semantic_model_artifact.v1"
    status: Literal["complete"] = "complete"
    model_id: Nonblank
    revision: GitRevision
    backend: Literal["onnx"]
    quantization: Literal["avx2"]
    dimension: int = Field(ge=1)
    max_sequence_length: int = Field(ge=1)
    onnx_file: Nonblank
    artifacts: dict[str, dict]


class HybridIndexLock(LexicalContract):
    schema_version: Literal["catalog_hybrid_index_lock.v1"] = "catalog_hybrid_index_lock.v1"
    source_snapshot: SourceSnapshotLock
    config_sha256: Sha256
    code_sha256: Sha256
    model_manifest_sha256: Sha256


class HybridCandidateLock(LexicalContract):
    schema_version: Literal["catalog_hybrid_candidate_lock.v1"] = "catalog_hybrid_candidate_lock.v1"
    source_snapshot: SourceSnapshotLock
    index_manifest_sha256: Sha256
    config_sha256: Sha256
    code_sha256: Sha256
    policy_version: Nonblank
    policy_sha256: Sha256
