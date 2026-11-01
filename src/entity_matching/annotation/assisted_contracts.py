"""Separate machine proposals, Agent actions and assisted human review from blind v1."""

import hashlib
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from entity_matching.annotation.calibration_packets import DisplayEvidence
from entity_matching.annotation.contracts import (
    AnnotationContext,
    AnnotationContract,
    HumanJudgment,
    Label,
    Reason,
    ReviewTask,
    contract_sha256,
)
from entity_matching.lexical.contracts import Sha256
from entity_matching.schemas import Nonblank


class AssistedError(ValueError):
    """Public boundary errors must never contain source values or provider responses."""


def checked(value):
    return type(value).model_validate_json(value.model_dump_json())


class AssistedInput(AnnotationContract):
    schema_version: Literal["assisted_input.v1"] = "assisted_input.v1"
    data_kind: Literal["fabricated", "business"]
    context: AnnotationContext = Field(repr=False)
    task: ReviewTask = Field(repr=False)
    evidence: tuple[DisplayEvidence, ...] = Field(repr=False)
    guideline: Nonblank = Field(repr=False, max_length=24000)
    source_verification_reference: Nonblank = Field(repr=False)

    @model_validator(mode="after")
    def bindings(self):
        if self.context.purpose != "development":
            raise ValueError("Assisted pilot is development-only")
        if hashlib.sha256(self.guideline.encode()).hexdigest() != self.context.policy.policy_sha256:
            raise ValueError("Guideline bytes do not match the labeling policy")
        if (
            self.task.pair.candidate_snapshot_id != self.context.retrieval.candidate_snapshot_id
            or self.task.pair.retrieval_policy_version != self.context.retrieval.policy_version
            or len(self.evidence) != len(self.task.evidence)
            or {item.reference for item in self.evidence} != set(self.task.evidence)
        ):
            raise ValueError("Input evidence or retrieval lineage mismatch")
        for proof in self.evidence:
            if proof.value is not None and len(proof.value) > 8000:
                raise ValueError("Evidence value exceeds the pilot payload limit")
        return self

    def aliases(self):
        return {
            f"E{index}": proof
            for index, proof in enumerate(
                sorted(self.evidence, key=lambda item: item.reference.evidence_id), 1
            )
        }


class AssistedConfig(AnnotationContract):
    schema_version: Literal["assisted_config.v1"] = "assisted_config.v1"
    version: Nonblank
    provider: Literal["scripted", "deepseek", "ollama", "hhtech"]
    annotator_model: Nonblank
    agent_model: Nonblank
    max_agent_steps: int = Field(ge=1, le=8)
    max_tool_calls: int = Field(ge=0, le=6)
    max_retries: int = Field(ge=0, le=2)
    max_output_tokens: int = Field(ge=64, le=4096)
    max_request_bytes: int = Field(ge=1024, le=65536)
    max_total_tokens: int = Field(ge=128, le=500000)
    call_timeout_seconds: int = Field(ge=1, le=120)
    pair_timeout_seconds: int = Field(ge=1, le=1200)
    max_cost_usd: Decimal = Field(gt=0, le=100)
    max_run_cost_usd: Decimal = Field(gt=0, le=1000)
    input_usd_per_million: Decimal = Field(ge=0, le=1000)
    output_usd_per_million: Decimal = Field(ge=0, le=1000)
    pricing_reference: Nonblank


class ExecutionPermit(AnnotationContract):
    """Coordinator attestation, not authentication or proof of data-owner authority."""

    config_sha256: Sha256
    context_sha256: Sha256
    input_sha256: Sha256
    provider: Literal["deepseek", "ollama", "hhtech"]
    allowed_fields: tuple[Literal["raw.name"], Literal["trusted_unit_name"]]
    approved_by: Nonblank = Field(repr=False)
    approval_reference: Nonblank = Field(repr=False)


class Decision(AnnotationContract):
    label: Label
    reason_codes: tuple[Reason, ...]
    evidence_ids: tuple[Nonblank, ...]
    explanation: str = Field(max_length=600, repr=False)

    @model_validator(mode="after")
    def reasons(self):
        HumanJudgment(
            task_id="validation-only",
            label=self.label,
            reason_codes=self.reason_codes,
            evidence_ids=self.evidence_ids,
        )
        return self


class AgentAction(AnnotationContract):
    action: Literal["final", "tool"]
    decision: Decision | None
    tool: Literal["get_evidence", "compare_units"] | None
    evidence_id: Nonblank | None

    @model_validator(mode="after")
    def action_shape(self):
        if self.action == "final":
            if self.decision is None or self.tool is not None or self.evidence_id is not None:
                raise ValueError("Final actions contain only an explicit decision")
        elif (
            self.decision is not None
            or self.tool is None
            or (self.tool == "get_evidence") != (self.evidence_id is not None)
        ):
            raise ValueError("Tools require exact allowlisted arguments")
        return self


def validate_judgment(item: AssistedInput, judgment: HumanJudgment):
    if judgment.task_id != item.task.task_id:
        raise AssistedError("Judgment task binding failed")
    available = {proof.reference.evidence_id: proof.reference for proof in item.evidence}
    cited = [available.get(key) for key in judgment.evidence_ids]
    if any(proof is None for proof in cited):
        raise AssistedError("Judgment evidence binding failed")
    names = {
        proof.entity_id
        for proof in cited
        if proof.field == "raw.name" and proof.status == "observed"
    }
    if names != {item.task.pair.left.entity_id, item.task.pair.right.entity_id} or (
        judgment.label != "unknown" and any(proof.status != "observed" for proof in cited)
    ):
        raise AssistedError("Judgment observed evidence is insufficient")


def validate_decision(item: AssistedInput, decision: Decision):
    aliases = item.aliases()
    if any(key not in aliases for key in decision.evidence_ids):
        raise AssistedError("Machine evidence binding failed")
    validate_judgment(
        item,
        HumanJudgment(
            task_id=item.task.task_id,
            label=decision.label,
            reason_codes=decision.reason_codes,
            evidence_ids=tuple(aliases[key].reference.evidence_id for key in decision.evidence_ids),
        ),
    )


class CallTrace(AnnotationContract):
    role: Literal["annotator", "agent"]
    request_sha256: Sha256
    response_sha256: Sha256 | None
    requested_model: Nonblank
    response_model: Nonblank | None
    status: Literal["received", "provider_error"]
    input_tokens: int | None = Field(ge=0)
    output_tokens: int | None = Field(ge=0)
    cost_usd: Decimal | None = Field(ge=0)
    reserved_usd: Decimal = Field(ge=0)
    elapsed_seconds: float = Field(ge=0, allow_inf_nan=False)


class ToolTrace(AnnotationContract):
    action: AgentAction
    result_sha256: Sha256


class AssistedResult(AnnotationContract):
    schema_version: Literal["assisted_result.v1"] = "assisted_result.v1"
    input_sha256: Sha256
    config_sha256: Sha256
    status: Literal["review_ready", "failed"]
    reason: Literal[
        "complete",
        "provider_error",
        "invalid_output",
        "budget_exhausted",
        "deadline_exceeded",
        "tool_denied",
        "step_limit",
        "usage_invalid",
    ]
    initial: Decision | None = Field(repr=False)
    agent: Decision | None = Field(repr=False)
    calls: tuple[CallTrace, ...]
    tools: tuple[ToolTrace, ...]
    accounted_cost_usd: Decimal = Field(ge=0)
    elapsed_seconds: float = Field(ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def completion(self):
        if (self.status == "review_ready") != (self.reason == "complete"):
            raise ValueError("Run status and reason mismatch")
        if self.status == "review_ready" and (self.initial is None or self.agent is None):
            raise ValueError("Review needs both machine stages")
        if self.status == "failed" and self.agent is not None:
            raise ValueError("Failed runs have no accepted Agent decision")
        return self


class AssistedPacket(AnnotationContract):
    schema_version: Literal["assisted_review_packet.v1"] = "assisted_review_packet.v1"
    reviewer_id: Nonblank = Field(repr=False)
    created_at: AwareDatetime
    inputs: tuple[AssistedInput, ...] = Field(min_length=1, repr=False)
    results: tuple[AssistedResult, ...] = Field(min_length=1, repr=False)

    @model_validator(mode="after")
    def binding(self):
        if len(self.inputs) != len(self.results):
            raise ValueError("Packet input/result count mismatch")
        task_ids = set()
        context = self.inputs[0].context
        for item, result in zip(self.inputs, self.results, strict=True):
            if (
                contract_sha256(item) != result.input_sha256
                or result.status != "review_ready"
                or item.task.task_id in task_ids
                or item.context != context
            ):
                raise ValueError("Assisted packet binding failed")
            task_ids.add(item.task.task_id)
            validate_decision(item, result.initial)
            validate_decision(item, result.agent)
        return self


class AssistedHumanReview(AnnotationContract):
    result_sha256: Sha256
    judgment: HumanJudgment = Field(repr=False)


class AssistedSubmission(AnnotationContract):
    schema_version: Literal["assisted_review_submission.v1"] = "assisted_review_submission.v1"
    packet_sha256: Sha256
    reviewer_id: Nonblank = Field(repr=False)
    submitted_at: AwareDatetime
    reviews: tuple[AssistedHumanReview, ...] = Field(min_length=1, repr=False)


def validate_assisted_submission(packet: AssistedPacket, submission: AssistedSubmission):
    packet, submission = checked(packet), checked(submission)
    if (
        submission.packet_sha256 != contract_sha256(packet)
        or submission.reviewer_id != packet.reviewer_id
        or submission.submitted_at < packet.created_at
    ):
        raise AssistedError("Assisted reviewer assignment or packet binding failed")
    tasks = {
        item.task.task_id: (item, result)
        for item, result in zip(packet.inputs, packet.results, strict=True)
    }
    seen = set()
    for review in submission.reviews:
        key = review.judgment.task_id
        if key not in tasks or key in seen:
            raise AssistedError("Assisted review contains repeated or unassigned tasks")
        item, result = tasks[key]
        if review.result_sha256 != contract_sha256(result):
            raise AssistedError("Assisted review exposure binding failed")
        validate_judgment(item, review.judgment)
        seen.add(key)
