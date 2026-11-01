"""Compact provider wire types, separate from sealed rich evidence contracts."""

from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import AnnotationContract, Label, Reason
from entity_matching.annotation.evidence_contracts import EvidenceSpan
from entity_matching.annotation.labeling_contracts import LabelingResult
from entity_matching.lexical.contracts import Sha256


class CompactClaim(AnnotationContract):
    side: Literal["left", "right"]
    key: str = Field(min_length=1, max_length=80)
    source: Literal["L0", "L1", "R0", "R1"] | None = None
    quote: str | None = Field(default=None, min_length=1, max_length=200, repr=False)
    fact_id: str | None = Field(default=None, min_length=1, max_length=16)

    @model_validator(mode="before")
    @classmethod
    def quote_triplet(cls, value):
        if isinstance(value, (list, tuple)):
            if (
                len(value) != 3
                or not isinstance(value[0], str)
                or value[0] not in {"L0", "L1", "R0", "R1"}
            ):
                raise ValueError(
                    "Quote triplets require an allowed source, attribute key and quote"
                )
            source, key, quote = value
            return {
                "side": "left" if source.startswith("L") else "right",
                "source": source,
                "key": key,
                "quote": quote,
            }
        return value

    @model_validator(mode="after")
    def reference_shape(self):
        if self.fact_id is not None:
            if self.source is not None or self.quote is not None:
                raise ValueError("Use a fact ID or a source quote, not both")
        elif self.source is None or self.quote is None:
            raise ValueError("A new attribute needs a source and an exact quote")
        return self


class CompactDecision(AnnotationContract):
    label: Label
    reason_code: Reason
    evidence_ids: tuple[Literal["L0", "L1", "R0", "R1"], ...] = Field(min_length=2, max_length=4)
    explanation: str = Field(min_length=1, max_length=400, repr=False)
    attributes: tuple[CompactClaim, ...] = Field(default=(), max_length=40, repr=False)

    @model_validator(mode="after")
    def decision_shape(self):
        expected = {
            "match": {"identity_supported"},
            "non_match": {"identity_conflict"},
            "unknown": {"insufficient_evidence", "evidence_conflict"},
        }
        if self.reason_code not in expected[self.label]:
            raise ValueError("Label and reason must agree")
        keys = [(a.side, a.key) for a in self.attributes]
        if len(keys) != len(set(keys)):
            raise ValueError("An attribute appears once per side")
        if not {"L0", "R0"} <= set(self.evidence_ids):
            raise ValueError("Cite both observed source names")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("Evidence references must not repeat")
        return self


class CompactAgentTurn(AnnotationContract):
    action: Literal["keep", "revise"]
    explanation: str = Field(default="", max_length=400, repr=False)
    proposal: CompactDecision | None = None

    @model_validator(mode="after")
    def action_shape(self):
        if (self.action == "revise") != (self.proposal is not None):
            raise ValueError("Only revise carries a replacement decision")
        return self


class NoExplanationDecision(AnnotationContract):
    label: Label
    reason_code: Reason
    evidence_ids: tuple[Literal["L0", "L1", "R0", "R1"], ...] = Field(min_length=2, max_length=4)
    attributes: tuple[CompactClaim, ...] = Field(default=(), max_length=40, repr=False)

    @model_validator(mode="after")
    def decision_shape(self):
        return CompactDecision.decision_shape(self)


class NoExplanationAgentTurn(AnnotationContract):
    action: Literal["keep", "revise"]
    proposal: NoExplanationDecision | None = None

    @model_validator(mode="after")
    def action_shape(self):
        return CompactAgentTurn.action_shape(self)


class BoundProfileFact(AnnotationContract):
    side: Literal["left", "right"]
    key: str
    value: str = Field(repr=False)
    span: EvidenceSpan = Field(repr=False)
    origin: Literal["deterministic", "model_quote"]


class ProfileAssessment(AnnotationContract):
    profile_sha256: Sha256
    profile_id: str | None
    resolution: Literal["identified", "unsupported", "ambiguous", "different_profiles"]
    left_subtype: str | None
    right_subtype: str | None
    facts: tuple[BoundProfileFact, ...] = Field(repr=False)
    required_not_verified: dict[Literal["left", "right"], tuple[str, ...]]
    issues: tuple[str, ...]
    identity_coverage_complete: bool
    label_truth_verified: Literal[False] = False


class CompactLabelingResult(LabelingResult):
    schema_version: Literal["candidate_labeling_result.v2"] = "candidate_labeling_result.v2"
    protocol: Literal["compact_profile.v1"] = "compact_profile.v1"
    initial_profile: ProfileAssessment | None = Field(default=None, repr=False)
    agent_profile: ProfileAssessment | None = Field(default=None, repr=False)
    routing: Literal["human_review", "policy_review"] = "human_review"

    @model_validator(mode="after")
    def profile_bindings(self):
        if (self.initial is None) != (self.initial_profile is None) or (
            (self.agent is None) != (self.agent_profile is None)
        ):
            raise ValueError("Every compact judgment must bind its profile assessment")
        if self.status == "review_ready" and (
            self.initial_profile is None or self.agent_profile is None
        ):
            raise ValueError("Compact review requires both bound profile assessments")
        return self


class NoExplanationLabelingResult(CompactLabelingResult):
    schema_version: Literal["candidate_labeling_result.v3"] = "candidate_labeling_result.v3"
    protocol: Literal["compact_profile.no_explanation.v1"] = "compact_profile.no_explanation.v1"
    explanation_origin: Literal["not_requested"] = "not_requested"

    @model_validator(mode="after")
    def no_generated_explanations(self):
        for analysis in (self.initial, self.agent):
            if analysis is not None and analysis.decision.explanation != "":
                raise ValueError("This protocol does not carry generated explanations")
        return self
