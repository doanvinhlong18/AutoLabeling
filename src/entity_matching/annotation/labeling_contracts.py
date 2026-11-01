"""Candidate labeling launch/results, separate from legacy assisted development artifacts."""

import json
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.attribute_tools import ConsistencyPolicy, ValidationReport
from entity_matching.annotation.contracts import AnnotationContract, VersionedReference
from entity_matching.annotation.evidence_contracts import (
    AttributeName,
    EvidenceAnalysis,
    text_sha256,
)
from entity_matching.annotation.evidence_rehearsal import RehearsalProposal
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.lexical.contracts import Sha256

Proposal = RehearsalProposal


class LabelingConfig(AnnotationContract):
    schema_version: Literal["candidate_labeling_config.v1"] = "candidate_labeling_config.v1"
    provider: Literal["hhtech", "fixture"] = "hhtech"
    annotator_model: Literal["claude-sonnet-5-5"] = "claude-sonnet-5-5"
    agent_model: Literal["claude-opus-5-5"] = "claude-opus-5-5"
    agent_mode: Literal["review", "independent"] = "review"
    max_pairs: int = Field(default=50, ge=1, le=100)
    max_calls: int = Field(default=250, ge=1, le=500)
    max_total_tokens: int = Field(default=1000000, ge=1, le=5000000)
    max_output_tokens: int = Field(default=2048, ge=128, le=4096)
    max_request_bytes: int = Field(default=64000, ge=1024, le=65536)
    max_pair_calls: int = Field(default=5, ge=2, le=8)
    max_agent_steps: int = Field(default=3, ge=1, le=4)
    max_tool_calls: int = Field(default=2, ge=0, le=3)
    max_technical_retries: int = Field(default=1, ge=0, le=1)
    call_timeout_seconds: int = Field(default=60, ge=1, le=120)
    pair_timeout_seconds: int = Field(default=300, ge=1, le=900)
    max_consecutive_failures: int = Field(default=3, ge=1, le=10)
    accounting_mode: Literal["external_meter_request_token_capped"] = (
        "external_meter_request_token_capped"
    )


class OptimizedLabelingConfig(LabelingConfig):
    """Explicit v2; serialized v1 configs and their contract hashes remain unchanged."""

    schema_version: Literal["candidate_labeling_config.v2"] = "candidate_labeling_config.v2"
    annotator_model: Literal["claude-haiku-5-5", "claude-sonnet-5-5"] = "claude-sonnet-5-5"
    agent_model: Literal["claude-sonnet-5-5", "claude-opus-5-5"] = "claude-opus-5-5"
    protocol: Literal["evidence.v1", "compact_profile.v1"] = "evidence.v1"
    execution_id: str | None = Field(
        default=None, min_length=3, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]+$"
    )
    profile_config_sha256: Sha256 | None = None
    annotator_output_tokens: int | None = Field(default=None, ge=128, le=4096)
    agent_output_tokens: int | None = Field(default=None, ge=128, le=4096)

    @model_validator(mode="after")
    def role_limits(self):
        if any(
            value is not None and value > self.max_output_tokens
            for value in (self.annotator_output_tokens, self.agent_output_tokens)
        ):
            raise ValueError("Role output caps must fit the shared output cap")
        if self.protocol in {
            "compact_profile.v1",
            "compact_profile.no_explanation.v1",
            "compact_profile.minimal_review.v1",
        } and (
            self.profile_config_sha256 is None
            or self.max_tool_calls != 0
            or self.max_agent_steps != 1
            or self.agent_mode != "review"
        ):
            raise ValueError(
                "Compact review requires pinned profiles and one final-only Agent turn"
            )
        return self


class NoExplanationLabelingConfig(OptimizedLabelingConfig):
    schema_version: Literal["candidate_labeling_config.v3"] = "candidate_labeling_config.v3"
    protocol: Literal["compact_profile.no_explanation.v1"] = "compact_profile.no_explanation.v1"


class MinimalLabelingConfig(OptimizedLabelingConfig):
    agent_model: Literal["claude-sonnet-5-5", "claude-opus-5-5"] = "claude-sonnet-5-5"
    schema_version: Literal["candidate_labeling_config.v4"] = "candidate_labeling_config.v4"
    protocol: Literal["compact_profile.minimal_review.v1"] = "compact_profile.minimal_review.v1"
    minimal_policy_sha256: Sha256
    scope_mode: Literal["shadow", "enforce"] = "shadow"
    router_mode: Literal["shadow"] = "shadow"


class SourceLabelingConfig(OptimizedLabelingConfig):
    """Decision-first opt-in; no profile/regex acceptance gate inherited from v4."""

    schema_version: Literal["candidate_labeling_config.v5"] = "candidate_labeling_config.v5"
    protocol: Literal["source_decision.v2"] = "source_decision.v2"
    agent_model: Literal["claude-sonnet-5-5"] = "claude-sonnet-5-5"
    annotator_model: Literal["claude-sonnet-5-5"] = "claude-sonnet-5-5"
    decision_policy_sha256: Sha256
    reviewer_mode: Literal["off", "advisory"] = "off"
    policy_group: Literal["beverage", "writing_instrument", "pipe"] | None = None
    max_agent_steps: Literal[1] = 1
    max_tool_calls: Literal[0] = 0
    agent_mode: Literal["review"] = "review"
    profile_config_sha256: None = None
    max_output_tokens: int = Field(default=512, ge=128, le=4096)
    max_request_bytes: int = Field(default=12000, ge=1024, le=65536)


def parse_labeling_config(value):
    version = json.loads(value).get("schema_version")
    if version == "candidate_labeling_config.v1":
        return LabelingConfig.model_validate_json(value)
    if version == "candidate_labeling_config.v2":
        return OptimizedLabelingConfig.model_validate_json(value)
    if version == "candidate_labeling_config.v3":
        return NoExplanationLabelingConfig.model_validate_json(value)
    if version == "candidate_labeling_config.v4":
        return MinimalLabelingConfig.model_validate_json(value)
    if version == "candidate_labeling_config.v5":
        return SourceLabelingConfig.model_validate_json(value)
    raise ValueError("Unsupported labeling config version")


def output_token_limit(config, role):
    if isinstance(config, OptimizedLabelingConfig):
        value = (
            config.annotator_output_tokens if role == "annotator" else config.agent_output_tokens
        )
        if value is not None:
            return value
    return config.max_output_tokens


def parse_labeling_result(value):
    version = json.loads(value).get("schema_version")
    if version == "candidate_labeling_result.v1":
        return LabelingResult.model_validate_json(value)
    if version == "candidate_labeling_result.v2":
        from entity_matching.annotation.legacy.labeling_compact_contracts import (
            CompactLabelingResult,
        )

        return CompactLabelingResult.model_validate_json(value)
    if version == "candidate_labeling_result.v3":
        from entity_matching.annotation.legacy.labeling_compact_contracts import (
            NoExplanationLabelingResult,
        )

        return NoExplanationLabelingResult.model_validate_json(value)
    if version == "candidate_labeling_result.v4":
        from entity_matching.annotation.legacy.labeling_minimal_contracts import (
            MinimalLabelingResult,
        )

        return MinimalLabelingResult.model_validate_json(value)
    if version == "candidate_labeling_result.v5":
        from entity_matching.annotation.labeling_decision_contracts import SourceLabelingResult

        return SourceLabelingResult.model_validate_json(value)
    raise ValueError("Unsupported labeling result version")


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


class AgentTurn(AnnotationContract):
    action: Literal["final", "tool"]
    proposal: Proposal | None = None
    tool: Literal["get_evidence", "extract_attributes", "compare_quantity_unit"] | None = None
    evidence_id: str | None = None
    attribute: AttributeName | None = None

    @model_validator(mode="after")
    def shape(self):
        if self.action == "final":
            if self.proposal is None or any(
                v is not None for v in (self.tool, self.evidence_id, self.attribute)
            ):
                raise ValueError("Final action has proposal only")
        elif self.proposal is not None or self.tool is None:
            raise ValueError("Tool action has no proposal")
        elif (self.tool == "get_evidence") != (self.evidence_id is not None) or (
            self.tool == "compare_quantity_unit"
        ) != (self.attribute is not None):
            raise ValueError("Tool arguments differ from allowlist")
        return self


class LabelingResult(AnnotationContract):
    schema_version: Literal["candidate_labeling_result.v1"] = "candidate_labeling_result.v1"
    item_sha256: Sha256
    status: Literal["review_ready", "failed", "interrupted"]
    reason: str
    initial: EvidenceAnalysis | None = Field(default=None, repr=False)
    agent: EvidenceAnalysis | None = Field(default=None, repr=False)
    validation: ValidationReport | None = None
    review_action: Literal["keep", "revise"] | None = None
    cost_usd: None = None
    gold_approved: Literal[False] = False

    @model_validator(mode="after")
    def completion(self):
        if self.status == "review_ready":
            if (
                self.initial is None
                or self.agent is None
                or self.validation is None
                or self.review_action is None
            ):
                raise ValueError("Review needs both machine judgments")
        elif self.agent is not None or self.review_action is not None:
            raise ValueError("Failed/interrupted results have no final machine judgment")
        return self
