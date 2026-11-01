"""Current V5 labeler contract and immutable train batch."""

import json
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.attribute_tools import ConsistencyPolicy
from entity_matching.annotation.contracts import AnnotationContract, VersionedReference
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.lexical.contracts import Sha256


class SourceLabelingConfig(AnnotationContract):
    schema_version: Literal["candidate_labeling_config.v5"] = "candidate_labeling_config.v5"
    provider: Literal["hhtech", "fixture"] = "hhtech"
    annotator_model: Literal["claude-sonnet-5-5"] = "claude-sonnet-5-5"
    agent_model: Literal["claude-sonnet-5-5"] = "claude-sonnet-5-5"
    agent_mode: Literal["review"] = "review"
    max_pairs: int = Field(default=50, ge=1, le=100)
    max_calls: int = Field(default=250, ge=1, le=500)
    max_total_tokens: int = Field(default=1000000, ge=1, le=5000000)
    max_output_tokens: int = Field(default=512, ge=128, le=4096)
    max_request_bytes: int = Field(default=12000, ge=1024, le=65536)
    max_pair_calls: int = Field(default=5, ge=2, le=8)
    max_agent_steps: Literal[1] = 1
    max_tool_calls: Literal[0] = 0
    max_technical_retries: int = Field(default=1, ge=0, le=1)
    call_timeout_seconds: int = Field(default=60, ge=1, le=120)
    pair_timeout_seconds: int = Field(default=300, ge=1, le=900)
    max_consecutive_failures: int = Field(default=3, ge=1, le=10)
    accounting_mode: Literal["external_meter_request_token_capped"] = (
        "external_meter_request_token_capped"
    )
    protocol: Literal["source_decision.v2"] = "source_decision.v2"
    execution_id: str | None = Field(
        default=None, min_length=3, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]+$"
    )
    profile_config_sha256: None = None
    annotator_output_tokens: int | None = Field(default=None, ge=128, le=4096)
    agent_output_tokens: int | None = Field(default=None, ge=128, le=4096)
    decision_policy_sha256: Sha256
    reviewer_mode: Literal["off", "advisory"] = "off"
    policy_group: Literal["beverage", "writing_instrument", "pipe"] | None = None

    @model_validator(mode="after")
    def role_limits(self):
        if any(
            v is not None and v > self.max_output_tokens
            for v in (self.annotator_output_tokens, self.agent_output_tokens)
        ):
            raise ValueError("Role output caps must fit the shared output cap")
        return self


def parse_labeling_config(value):
    if json.loads(value).get("schema_version") != "candidate_labeling_config.v5":
        raise ValueError("Only current V5 labeling config is supported")
    return SourceLabelingConfig.model_validate_json(value)


def output_token_limit(config, role):
    value = config.annotator_output_tokens if role == "annotator" else config.agent_output_tokens
    return value if value is not None else config.max_output_tokens


def parse_labeling_result(value):
    from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult

    if json.loads(value).get("schema_version") != "candidate_labeling_result.v5":
        raise ValueError("Only current V5 labeling result is supported")
    return SourceLabelingResult.model_validate_json(value)


class LabelingBatch(AnnotationContract):
    schema_version: Literal["candidate_labeling_batch.v1"] = "candidate_labeling_batch.v1"
    data_kind: Literal["business", "fabricated"]
    source_workset_manifest_sha256: Sha256
    guideline: str = Field(min_length=1, max_length=24000, repr=False)
    policy: ConsistencyPolicy
    extractor: VersionedReference
    attribute_rules_sha256: Sha256
    items: tuple[PreparedWorkItem, ...] = Field(min_length=1, max_length=100, repr=False)
    authorization_scope: Literal["user_launched_train_annotation_only"] = (
        "user_launched_train_annotation_only"
    )

    @model_validator(mode="after")
    def bindings(self):
        if text_sha256(self.guideline) != self.policy.reference.sha256:
            raise ValueError("Guideline binding failed")
        identities = set()
        records = {}
        for item in self.items:
            if item.purpose != "train" or item.review_lane != "assisted_review":
                raise ValueError("Machine labeling batches are train-only")
            pair = item.pair
            identity = pair.left.entity_id, pair.right.entity_id
            if identity in identities:
                raise ValueError("Repeated batch pair")
            identities.add(identity)
            for ref in (pair.left, pair.right):
                if records.setdefault(ref.entity_id, ref) != ref:
                    raise ValueError("Batch source record drift")
                if self.data_kind == "fabricated" and not ref.scope_id.startswith("fabricated-"):
                    raise ValueError("Fixture batch needs fabricated scopes")
        return self
