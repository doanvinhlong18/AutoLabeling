"""V5 decision-first contracts; no inheritance from mandatory two-model results.

Source-valid claims are model claims, not independently verified product facts.
Human decisions live in a separate review store; these are immutable machine artifacts.
"""

from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import AnnotationContract, Label, Reason, contract_sha256
from entity_matching.annotation.evidence_contracts import EvidenceSpan
from entity_matching.lexical.contracts import Sha256

Alias = Literal["L0", "L1", "R0", "R1"]
UnknownCause = Literal[
    "missing_identity",
    "ambiguous_role",
    "internal_conflict",
    "policy_unclear",
    "insufficient_evidence",
]


class DiscriminatorClaim(AnnotationContract):
    source: Alias
    role: Literal[
        "brand",
        "product_type",
        "manufacturer_model",
        "material",
        "color",
        "mass",
        "volume",
        "length",
        "width",
        "thickness",
        "diameter",
        "nominal_diameter",
        "pack_count",
        "per_unit_quantity",
        "formulation_variant",
        "writing_medium",
        "tip_size",
        "ink_color",
        "thread_system",
        "container_type",
        "sellable_unit",
        "other_identity",
    ]
    quote: str = Field(min_length=1, max_length=200, repr=False)


class SourceDecision(AnnotationContract):
    label: Label
    reason_code: Reason
    evidence_ids: tuple[Alias, ...] = Field(min_length=2, max_length=4)
    discriminator: tuple[DiscriminatorClaim, DiscriminatorClaim] | None = Field(
        default=None, repr=False
    )
    unknown_cause: UnknownCause | None = None

    @model_validator(mode="after")
    def shape(self):
        expected = {
            "match": {"identity_supported"},
            "non_match": {"identity_conflict"},
            "unknown": {"insufficient_evidence", "evidence_conflict"},
        }
        if self.reason_code not in expected[self.label]:
            raise ValueError("Label and reason must agree")
        if len(set(self.evidence_ids)) != len(self.evidence_ids) or not {"L0", "R0"} <= set(
            self.evidence_ids
        ):
            raise ValueError("Cite both names once; references must be unique")
        if (self.label == "unknown") != (self.unknown_cause is not None):
            raise ValueError("Only unknown requires a model-reported cause")
        if (self.label == "non_match") != (self.discriminator is not None):
            raise ValueError("Only non_match requires a discriminator")
        if self.discriminator:
            a, b = self.discriminator
            if a.source[0] != "L" or b.source[0] != "R" or a.role != b.role:
                raise ValueError("Discriminator needs left/right claims of the same role")
            if not {a.source, b.source} <= set(self.evidence_ids):
                raise ValueError("Discriminator sources must be cited")
        return self


class BoundDiscriminatorClaim(AnnotationContract):
    claim: DiscriminatorClaim = Field(repr=False)
    span: EvidenceSpan = Field(repr=False)
    source_valid: Literal[True] = True
    role_verified: Literal[False] = False


class DecisionVerification(AnnotationContract):
    proposal_sha256: Sha256
    policy_sha256: Sha256
    source_valid: Literal[True] = True
    abstention_cause_status: Literal["not_applicable", "model_reported_unverified"]
    discriminator_claims: tuple[BoundDiscriminatorClaim, ...] = Field(
        default=(), max_length=2, repr=False
    )
    unverified: tuple[
        Literal["identity_semantics", "discriminator_role", "profile_unsupported"], ...
    ]
    warnings: tuple[Literal["scope_unverified", "unit_unavailable"], ...] = ()
    semantic_contradictions: tuple[
        Literal["equal_discriminator_values", "incompatible_quantity_dimension"], ...
    ] = ()
    label_truth_verified: Literal[False] = False

    @model_validator(mode="after")
    def flags(self):
        if len(self.discriminator_claims) not in {0, 2}:
            raise ValueError("Verification binds zero or two discriminator claims")
        for values in (self.unverified, self.warnings, self.semantic_contradictions):
            if len(set(values)) != len(values):
                raise ValueError("Verification flags must be unique")
        return self


class ReviewerAdvisory(AnnotationContract):
    action: Literal["keep", "challenge"]
    suggested_label: Label | None = None
    issue_code: (
        Literal[
            "missing_identity",
            "discriminator_issue",
            "internal_conflict",
            "policy_unclear",
            "extractor_gap",
            "scope_issue",
        ]
        | None
    ) = None
    refs: tuple[Alias, ...] = Field(default=(), max_length=4)

    @model_validator(mode="after")
    def shape(self):
        if self.action == "keep":
            if self.suggested_label is not None or self.issue_code is not None or self.refs:
                raise ValueError("Keep carries no challenge")
        elif self.issue_code is None or not self.refs:
            raise ValueError("Challenge requires an issue and source references")
        if len(set(self.refs)) != len(self.refs):
            raise ValueError("Advisory references must be unique")
        return self


class SourceLabelingResult(AnnotationContract):
    schema_version: Literal["candidate_labeling_result.v5"] = "candidate_labeling_result.v5"
    protocol: Literal["source_decision.v2"] = "source_decision.v2"
    item_sha256: Sha256
    execution_status: Literal["complete", "failed", "interrupted"]
    error_code: (
        Literal[
            "schema_invalid",
            "source_invalid",
            "provider_error",
            "output_truncated",
            "usage_unavailable_or_invalid",
            "model_mismatch",
            "budget_exhausted",
            "deadline_exceeded",
            "ambiguous_dispatch",
            "request_too_large",
            "controller_error",
        ]
        | None
    ) = None
    proposal: SourceDecision | None = Field(default=None, repr=False)
    verification: DecisionVerification | None = None
    chosen_machine_label: Label | None = None
    reviewer_status: Literal["not_requested", "completed", "failed"] = "not_requested"
    reviewer: ReviewerAdvisory | None = None
    human_review_status: Literal["not_reviewed"] = "not_reviewed"
    release_status: Literal["not_released"] = "not_released"
    gold_approved: Literal[False] = False
    cost_vnd: None = None

    @property
    def status(self):
        """Existing scheduler state; serialized execution status remains explicit."""
        return "review_ready" if self.execution_status == "complete" else self.execution_status

    @property
    def reason(self):
        return self.error_code or "complete"

    @model_validator(mode="after")
    def bindings(self):
        if (self.proposal is None) != (self.verification is None):
            raise ValueError("A proposal requires source verification")
        if self.proposal is not None:
            if self.verification.proposal_sha256 != contract_sha256(self.proposal):
                raise ValueError("Proposal verification binding failed")
            claims = self.proposal.discriminator or ()
            if tuple(c.claim for c in self.verification.discriminator_claims) != claims:
                raise ValueError("Discriminator verification binding failed")
            expected_cause = (
                "model_reported_unverified"
                if self.proposal.label == "unknown"
                else "not_applicable"
            )
            if self.verification.abstention_cause_status != expected_cause:
                raise ValueError("Abstention cause origin binding failed")
        if self.execution_status == "complete":
            if self.error_code is not None or self.proposal is None:
                raise ValueError("Completion requires a proposal and no execution error")
            if self.chosen_machine_label != self.proposal.label:
                raise ValueError("Advisory mode preserves the labeler decision")
        elif self.error_code is None or self.chosen_machine_label is not None:
            raise ValueError("Failed execution has an error and no chosen label")
        if (self.reviewer_status == "completed") != (self.reviewer is not None):
            raise ValueError("Only a completed reviewer has an advisory")
        if self.execution_status != "complete" and self.reviewer_status != "not_requested":
            raise ValueError("No reviewer before labeler completion")
        return self
