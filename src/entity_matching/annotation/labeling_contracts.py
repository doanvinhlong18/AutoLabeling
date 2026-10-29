"""Candidate labeling launch/results, separate from legacy assisted development artifacts."""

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
