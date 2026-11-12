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


BUCKET_NAMES = (
    "exact_signature_control",
    "lexical_collision",
    "semantic_bridge",
    "channel_disagreement",
    "hybrid_consensus_nonexact",
    "mid_rank_boundary",
    "coverage_control",
)


class BucketCaps(LexicalContract):
    max_selected_pairs_per_query: int = Field(default=30, ge=1)
    max_selected_pairs_per_record: int = Field(default=20, ge=1)
    max_pairs_per_exact_cluster: int = Field(default=50, ge=1)
    max_pairs_per_company_pair: int = Field(default=200, ge=1)


class HybridBucketedCandidateConfig(LexicalContract):
    schema_version: Literal["catalog_hybrid_bucketed_candidates.v2"] = (
        "catalog_hybrid_bucketed_candidates.v2"
    )
    method: Literal["bm25_dual_channel_semantic_rrf"] = "bm25_dual_channel_semantic_rrf"
    minimum_raw_unique_pairs: int = Field(default=400_000, ge=1)
    selected_pair_target: int = Field(default=100_000, ge=1)
    max_queries: int = Field(default=8_217, ge=1)
    minimum_processed_queries: int = Field(default=0, ge=0)
    queries_per_company: int = Field(default=20, ge=1)
    query_batch_size: int = Field(default=100, ge=1)
    per_channel_k: int = Field(default=150, ge=1)
    raw_output_k: int = Field(default=250, ge=1)
    semantic_initial_hits: int = Field(default=400, ge=1)
    semantic_max_hits: int = Field(default=3_200, ge=1)
    rrf_constant: int = Field(default=60, ge=1)
    search_threads: int = Field(default=6, ge=1, le=64)
    selection_seed: int = 20261111
    allow_bucket_backfill: Literal[False] = False
    bucket_targets: dict[str, int] = Field(
        default_factory=lambda: {
            "exact_signature_control": 5_000,
            "hybrid_consensus_nonexact": 15_000,
            "semantic_bridge": 25_000,
            "lexical_collision": 25_000,
            "channel_disagreement": 15_000,
            "mid_rank_boundary": 10_000,
            "coverage_control": 5_000,
        }
    )
    caps: BucketCaps = Field(default_factory=BucketCaps)

    @model_validator(mode="after")
    def check_budget(self) -> "HybridBucketedCandidateConfig":
        if (
            set(self.bucket_targets) != set(BUCKET_NAMES)
            or any(type(value) is not int or value < 0 for value in self.bucket_targets.values())
            or sum(self.bucket_targets.values()) != self.selected_pair_target
        ):
            raise ValueError("Bucket quotas must be nonnegative and sum to the selected target")
        if (
            self.minimum_raw_unique_pairs < self.selected_pair_target
            or self.minimum_processed_queries > self.max_queries
            or self.max_queries * self.raw_output_k < self.minimum_raw_unique_pairs
            or self.raw_output_k > self.per_channel_k * 3
            or self.semantic_initial_hits < self.per_channel_k
            or self.semantic_max_hits < self.semantic_initial_hits
        ):
            raise ValueError("Invalid raw retrieval or semantic hit budget")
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


class HybridBucketedCandidateLock(HybridCandidateLock):
    schema_version: Literal["catalog_hybrid_candidate_lock.v2"] = "catalog_hybrid_candidate_lock.v2"
    attribute_rules_version: Nonblank
    attribute_rules_sha256: Sha256


class HybridBucketedQuerySetLock(HybridBucketedCandidateLock):
    schema_version: Literal["catalog_hybrid_candidate_query_set_lock.v1"] = (
        "catalog_hybrid_candidate_query_set_lock.v1"
    )
    query_set_manifest_sha256: Sha256
