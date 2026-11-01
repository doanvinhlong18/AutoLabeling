"""Bounded reviewer wire contracts; semantic gates are controller-owned."""

from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.annotation.legacy.labeling_compact_contracts import (
    NoExplanationDecision,
    NoExplanationLabelingResult,
    ProfileAssessment,
)
from entity_matching.lexical.contracts import Sha256


class MinimalDecision(NoExplanationDecision):
    discriminator: tuple[str, str] | None = None
    unknown_cause: (
        Literal[
            "missing_identity",
            "ambiguous_role",
            "internal_conflict",
            "policy_unclear",
            "unsupported_profile",
            "extractor_gap",
            "insufficient_evidence",
        ]
        | None
    ) = None


class MinimalAgentTurn(AnnotationContract):
    action: Literal["keep", "revise"]
    label: Literal["match", "non_match", "unknown"] | None = None
    issue_code: (
        Literal[
            "unsupported_discriminator",
            "missing_identity",
            "role_issue",
            "extractor_gap",
            "policy_unclear",
            "internal_conflict",
            "scope_issue",
        ]
        | None
    ) = None
    refs: tuple[str, ...] = Field(default=(), max_length=4)
    field: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def patch_shape(self):
        if self.action == "keep":
            if (
                self.label is not None
                or self.issue_code is not None
                or self.refs
                or self.field is not None
            ):
                raise ValueError("Keep has no patch fields")
        elif self.label is None or self.issue_code is None:
            raise ValueError("Revise requires a label and issue code")
        if self.issue_code == "extractor_gap" and (self.field is None or not self.refs):
            raise ValueError("Extractor gap requires field and evidence references")
        if self.issue_code != "extractor_gap" and self.field is not None:
            raise ValueError("Only extractor gap carries a field")
        if len(set(self.refs)) != len(self.refs):
            raise ValueError("Patch references must be unique")
        return self


class RoleProof(AnnotationContract):
    ref: str
    side: Literal["left", "right"]
    original_key: str
    claimed_key: str
    source_valid: Literal[True] = True
    role_verified: bool
    reason_code: str


class DecisionGate(AnnotationContract):
    accepted: bool
    issue_codes: tuple[str, ...]
    role_proofs: tuple[RoleProof, ...]
    requirements: dict[Literal["left", "right"], tuple[str, ...]]
    requirements_sha256: Sha256
    coverage: ProfileAssessment
    discriminator_verified: bool = False
    label_truth_verified: Literal[False] = False


class ScopeAssessment(AnnotationContract):
    eligibility: Literal["in_scope", "out_of_scope", "scope_review"]
    side_states: dict[Literal["left", "right"], str]
    rule_ids: tuple[str, ...]
    policy_sha256: Sha256


class ShadowRoute(AnnotationContract):
    would_route: bool
    signals: tuple[str, ...]
    basis: Literal["before_agent_output"] = "before_agent_output"
    mode: Literal["shadow_all_eligible_proposals"] = "shadow_all_eligible_proposals"


class PatchAudit(AnnotationContract):
    action: Literal["keep", "revise"]
    requested_label: Literal["match", "non_match", "unknown"] | None = None
    issue_code: str | None = None
    refs: tuple[str, ...] = ()
    field: str | None = None
    applied: bool
    block_codes: tuple[str, ...] = ()


class MinimalLabelingResult(NoExplanationLabelingResult):
    schema_version: Literal["candidate_labeling_result.v4"] = "candidate_labeling_result.v4"
    protocol: Literal["compact_profile.minimal_review.v1"] = "compact_profile.minimal_review.v1"
    status: Literal["review_ready", "failed", "interrupted", "excluded"]
    initial_proposal: MinimalDecision | None = Field(default=None, repr=False)
    agent_proposal: MinimalDecision | None = Field(default=None, repr=False)
    scope: ScopeAssessment | None = None
    initial_gate: DecisionGate | None = None
    agent_gate: DecisionGate | None = None
    shadow_route: ShadowRoute | None = None
    patch_audit: PatchAudit | None = None

    @model_validator(mode="after")
    def minimal_bindings(self):
        if self.status == "review_ready" and any(
            v is None
            for v in (
                self.scope,
                self.initial_gate,
                self.agent_gate,
                self.shadow_route,
                self.patch_audit,
                self.initial_proposal,
                self.agent_proposal,
            )
        ):
            raise ValueError("Minimal review requires all controller assessments")
        if self.status == "excluded" and (
            self.initial is not None
            or self.scope is None
            or self.scope.eligibility != "out_of_scope"
        ):
            raise ValueError("Excluded requires out-of-scope proof and no judgment")
        return self
