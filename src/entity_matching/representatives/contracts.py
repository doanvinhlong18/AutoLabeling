from typing import Literal

from pydantic import Field, model_validator

from entity_matching.schemas import Nonblank, StrictModel

Sha256 = str


class RepresentativeError(ValueError):
    pass


class SourceSnapshotLock(StrictModel):
    snapshot_schema: Literal["baseline_snapshot.v1"]
    snapshot_status: Literal["complete"]
    snapshot_id: Nonblank
    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    catalog_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    query_selection_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class SemanticModelConfig(StrictModel):
    model_id: Literal["intfloat/multilingual-e5-small"]
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    backend: Literal["onnx"] = "onnx"
    quantization: Literal["avx2"] = "avx2"
    dimension: int = Field(default=384, ge=1)
    max_sequence_length: int = Field(default=128, ge=8, le=512)
    batch_size: int = Field(default=256, ge=1, le=2048)
    passage_prefix: Literal["passage: "] = "passage: "
    query_prefix: Literal["query: "] = "query: "


class RepresentativeIndexConfig(StrictModel):
    schema_version: Literal["catalog_hybrid_index.v1"]
    source_snapshot_schema: Literal["baseline_snapshot.v1"]
    lexical: dict
    model: SemanticModelConfig
    metric: Literal["cos"] = "cos"
    dtype: Literal["i8"] = "i8"
    connectivity: int = Field(default=16, ge=8, le=64)
    expansion_add: int = Field(default=128, ge=16, le=1024)
    expansion_search: int = Field(default=128, ge=16, le=1024)
    checkpoint_records: int = Field(default=100_000, ge=1_000, le=1_000_000)
    add_threads: Literal[1] = 1


class RepresentativeIndexLock(StrictModel):
    schema_version: Literal["catalog_hybrid_index_lock.v1"]
    source_snapshot: SourceSnapshotLock
    config_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    code_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    model_manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class RepresentativeConfig(StrictModel):
    schema_version: Literal["representative_catalog.v2"] = "representative_catalog.v2"
    matching_scope: Literal["cross_company"] = "cross_company"
    normalization: Literal["nfc_casefold_whitespace.v1"] = "nfc_casefold_whitespace.v1"
    representation: Literal["normalized_name_float32.v1"] = "normalized_name_float32.v1"
    budget: int = Field(default=10000, ge=1)
    cluster_count: int = Field(default=256, ge=1, le=1024)
    seed: int = 20261117
    batch_size: int = Field(default=256, ge=1, le=4096)
    # None fits every vector; an explicit limit retains the historical sampled mode.
    fit_sample_size: int | None = Field(default=None, ge=1, le=65536)
    iterations: int = Field(default=10, ge=1, le=100)
    candidate_pool_size: int = Field(default=1024, ge=1, le=65536)
    evaluation_sample_size: int = Field(default=1024, ge=1, le=32768)
    max_records: int | None = Field(default=None, ge=1)
    size_exponent: float = Field(default=0.5, ge=0, le=1)
    dispersion_exponent: float = Field(default=1, ge=0, le=2)
    dispersion_floor: float = Field(default=0.05, gt=0, le=1)
    embedding_weight: float = Field(default=0.42, ge=0, le=1)
    lexical_weight: float = Field(default=0.21, ge=0, le=1)
    numeric_weight: float = Field(default=0.13, ge=0, le=1)
    code_weight: float = Field(default=0.08, ge=0, le=1)
    outlier_penalty: float = Field(default=0.1, ge=0, le=1)
    outlier_distance: float = Field(default=0.8, ge=0, le=2)
    ngram_weight: float = Field(default=0.08, ge=0, le=1)
    unit_weight: float = Field(default=0.08, ge=0, le=1)
    completeness_penalty: float = Field(default=0.1, ge=0, le=1)
    frequency_weight: float = Field(default=0.05, ge=0, le=1)
    minimum_tokens: int = Field(default=2, ge=1, le=20)
    long_name_characters: int = Field(default=512, ge=1)

    @model_validator(mode="after")
    def weights(self):
        if sum((self.embedding_weight, self.lexical_weight,
                self.numeric_weight, self.code_weight,
                self.ngram_weight, self.unit_weight)) <= 0:
            raise ValueError("At least one diversity weight must be positive")
        return self
