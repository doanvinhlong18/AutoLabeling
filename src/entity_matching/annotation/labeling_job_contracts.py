"""Pinned multi-batch job configuration; does not authorize a paid execution."""

import json
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.annotation.labeling_contracts import SourceLabelingConfig


class LabelingJobConfig(AnnotationContract):
    schema_version: Literal["candidate_labeling_job_config.v1"] = "candidate_labeling_job_config.v1"
    job_id: str = Field(min_length=3, max_length=40, pattern=r"^[a-z0-9][a-z0-9_-]+$")
    expected_pairs: int = Field(ge=1, le=30000)
    seed: int = Field(ge=0, le=2147483647)
    batch_size: int = Field(ge=1, le=100)
    workers: int = Field(ge=1, le=4)
    max_calls: int = Field(ge=1, le=90000)
    max_total_tokens: int = Field(ge=1, le=1000000000)
    max_retry_calls: int = Field(ge=0, le=30000)
    max_processing_seconds: int = Field(ge=1, le=604800)
    labeler: SourceLabelingConfig

    @model_validator(mode="after")
    def limits(self):
        if self.labeler.reviewer_mode != "off" or self.batch_size > self.labeler.max_pairs:
            raise ValueError("Job requires labeler-only and a supported batch size")
        return self


class ResilientJobConfig(LabelingJobConfig):
    schema_version: Literal["candidate_labeling_job_config.v2"] = "candidate_labeling_job_config.v2"
    provider_error_mode: Literal["isolate_and_circuit_break"] = "isolate_and_circuit_break"
    max_consecutive_provider_errors: int = Field(default=5, ge=2, le=20)
    max_provider_errors: int = Field(default=100, ge=1, le=1000)
    provider_cooldown_seconds: int = Field(default=2, ge=0, le=30)


def parse_labeling_job_config(value):
    version = json.loads(value).get("schema_version")
    if version == "candidate_labeling_job_config.v1":
        return LabelingJobConfig.model_validate_json(value)
    if version == "candidate_labeling_job_config.v2":
        return ResilientJobConfig.model_validate_json(value)
    raise ValueError("Unsupported job config version")
