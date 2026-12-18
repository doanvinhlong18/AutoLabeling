from typing import Literal

from pydantic import Field, model_validator

from entity_matching.schemas import StrictModel


class RepresentativeError(ValueError):
    pass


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
    retrieval_queries: int = Field(default=0, ge=0, le=1000)
    retrieval_top_k: int = Field(default=10, ge=1, le=1000)

    @model_validator(mode="after")
    def weights(self):
        if sum((self.embedding_weight, self.lexical_weight,
                self.numeric_weight, self.code_weight,
                self.ngram_weight, self.unit_weight)) <= 0:
            raise ValueError("At least one diversity weight must be positive")
        return self
