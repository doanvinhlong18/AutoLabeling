"""Versioned evidence analysis foundations; no provider calls or release authority.

These contracts are separate from sealed assisted/blind v1 artifacts. Structural
validation and source spans do not establish attribute semantics or label truth.
"""

import hashlib
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.contracts import (
    AnnotationContract,
    HumanJudgment,
    Label,
    Purpose,
    Reason,
    VersionedReference,
    contract_sha256,
)
from entity_matching.lexical.contracts import ScopedRecordReference, Sha256
from entity_matching.schemas import Nonblank

AttributeName = Literal[
    "brand",
    "product_type",
    "manufacturer_model",
    "internal_code",
    "material",
    "size",
    "length",
    "diameter",
    "mass",
    "volume",
    "color",
    "pack_count",
    "per_unit_quantity",
    "unit",
]


class EvidenceValidationError(ValueError):
    """Sanitized boundary error: never includes text, identifiers, or model output."""

    def __init__(self, message, *, diagnostic_code="source_unknown", field_path=()):
        super().__init__(message)
        self.diagnostic_code = diagnostic_code
        self.field_path = tuple(field_path)


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class EvidenceText(AnnotationContract):
    schema_version: Literal["evidence_text.v1"] = "evidence_text.v1"
    evidence_id: Nonblank = Field(repr=False)
    record: ScopedRecordReference = Field(repr=False)
    field: Literal["raw.name", "trusted_unit_name"]
    status: Literal["observed", "missing", "untrusted"]
    text: str | None = Field(repr=False)
    text_sha256: Sha256 | None
    text_version: Literal["raw_unicode_codepoints.v1"] = "raw_unicode_codepoints.v1"

    @model_validator(mode="after")
    def source_binding(self):
        if self.status == "observed":
            if not self.text or self.text_sha256 != text_sha256(self.text):
                raise ValueError("Observed text requires an exact content hash")
        elif self.text is not None or self.text_sha256 is not None:
            raise ValueError("Unavailable evidence cannot assert text or a text hash")
        return self


class EvidenceSpan(AnnotationContract):
    evidence_id: Nonblank = Field(repr=False)
    text_sha256: Sha256
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def bounds(self):
        if self.end <= self.start:
            raise ValueError("Spans must be nonempty half-open intervals")
        return self


class AttributeFact(AnnotationContract):
    name: AttributeName
    status: Literal["observed", "derived", "missing", "ambiguous"]
    value: Nonblank | None = Field(repr=False)
    spans: tuple[EvidenceSpan, ...] = Field(default=(), repr=False)
    transformation: VersionedReference | None = None

    @model_validator(mode="after")
    def fact_shape(self):
        if len(set(self.spans)) != len(self.spans):
            raise ValueError("Attribute spans must not repeat")
        if self.status == "missing":
            if self.value is not None or self.spans or self.transformation is not None:
                raise ValueError("Missing facts have no value, spans, or transformation")
        elif self.status == "ambiguous":
            if self.value is not None or not self.spans or self.transformation is not None:
                raise ValueError("Ambiguity cites source spans without asserting a value")
        elif self.status == "observed":
            if self.value is None or len(self.spans) != 1 or self.transformation is not None:
                raise ValueError("Observed facts require one exact source span")
        elif self.value is None or not self.spans or self.transformation is None:
            raise ValueError("Derived facts require input spans and a versioned transformation")
        return self


class RecordAttributes(AnnotationContract):
    record: ScopedRecordReference = Field(repr=False)
    facts: tuple[AttributeFact, ...] = Field(repr=False)

    @model_validator(mode="after")
    def unique_fields(self):
        names = [fact.name for fact in self.facts]
        if len(names) != len(set(names)):
            raise ValueError("An attribute may appear only once per record")
        return self


class AttributeComparison(AnnotationContract):
    attribute: AttributeName
    relation: Literal["equal", "different", "not_comparable"]
    # A policy reference is a claim to validate, not a model-granted hard constraint.
    policy_rule_id: Nonblank | None = None


class EvidenceDecision(AnnotationContract):
    label: Label
    reason_codes: tuple[Reason, ...] = Field(min_length=1)
    evidence_ids: tuple[Nonblank, ...] = Field(min_length=2, repr=False)
    explanation: str = Field(max_length=600, repr=False)

    @model_validator(mode="after")
    def label_reasons(self):
        HumanJudgment(
            task_id="structural-validation-only",
            label=self.label,
            reason_codes=self.reason_codes,
            evidence_ids=self.evidence_ids,
        )
        return self


class EvidenceAnalysis(AnnotationContract):
    schema_version: Literal["evidence_analysis.v1"] = "evidence_analysis.v1"
    purpose: Purpose
    policy: VersionedReference
    extractor: VersionedReference
    left: RecordAttributes = Field(repr=False)
    right: RecordAttributes = Field(repr=False)
    comparisons: tuple[AttributeComparison, ...]
    decision: EvidenceDecision = Field(repr=False)

    @model_validator(mode="after")
    def pair_and_comparisons(self):
        if self.left.record.entity_id >= self.right.record.entity_id:
            raise ValueError("Pair records must be distinct and canonically ordered")
        if self.left.record.scope_id == self.right.record.scope_id:
            raise ValueError("Cross-company analysis requires distinct explicit scopes")
        names = [comparison.attribute for comparison in self.comparisons]
        if len(names) != len(set(names)):
            raise ValueError("Comparisons must not repeat attributes")
        left = {fact.name: fact for fact in self.left.facts}
        right = {fact.name: fact for fact in self.right.facts}
        for comparison in self.comparisons:
            a, b = left.get(comparison.attribute), right.get(comparison.attribute)
            if a is None or b is None:
                raise ValueError("Comparisons require facts on both sides")
            if comparison.relation != "not_comparable" and (
                a.status in {"missing", "ambiguous"} or b.status in {"missing", "ambiguous"}
            ):
                raise ValueError("Unavailable attributes cannot assert equality or difference")
        return self


def resolve_span(span: EvidenceSpan, sources: dict[str, EvidenceText]) -> str:
    """Resolve on original Unicode code points, without normalization or byte offsets."""
    try:
        span = EvidenceSpan.model_validate_json(span.model_dump_json())
        if span.evidence_id not in sources:
            raise EvidenceValidationError(
                "Evidence span verification failed",
                diagnostic_code="source_alias",
                field_path=("evidence_id",),
            )
        source = EvidenceText.model_validate_json(sources[span.evidence_id].model_dump_json())
        if (
            source.status != "observed"
            or source.text is None
            or span.text_sha256 != source.text_sha256
            or span.end > len(source.text)
        ):
            code, path = (
                ("source_status", "evidence_id")
                if source.status != "observed" or source.text is None
                else ("source_hash", "text_sha256")
                if span.text_sha256 != source.text_sha256
                else ("source_span", "end")
            )
            raise EvidenceValidationError(
                "Evidence span verification failed", diagnostic_code=code, field_path=(path,)
            )
        return source.text[span.start : span.end]
    except EvidenceValidationError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError):
        raise EvidenceValidationError("Evidence span verification failed") from None


def validate_analysis_sources(analysis: EvidenceAnalysis, evidence: tuple[EvidenceText, ...]):
    """Validate bindings/exact quotes. Does NOT certify transforms, policy, or labels."""
    try:
        analysis = EvidenceAnalysis.model_validate_json(analysis.model_dump_json())
        evidence = tuple(EvidenceText.model_validate_json(e.model_dump_json()) for e in evidence)
        sources = {e.evidence_id: e for e in evidence}
        records = {r.record.entity_id: r.record for r in (analysis.left, analysis.right)}
        if len(sources) != len(evidence) or any(
            records.get(e.record.entity_id) != e.record for e in evidence
        ):
            raise EvidenceValidationError(
                "Analysis source verification failed",
                diagnostic_code="source_record",
                field_path=("evidence",),
            )
        for side, record in (("left", analysis.left), ("right", analysis.right)):
            for fact_index, fact in enumerate(record.facts):
                path = (side, "facts", fact_index)
                for span_index, span in enumerate(fact.spans):
                    span_path = path + ("spans", span_index)
                    try:
                        quote = resolve_span(span, sources)
                    except EvidenceValidationError as error:
                        raise EvidenceValidationError(
                            "Analysis source verification failed",
                            diagnostic_code=error.diagnostic_code,
                            field_path=span_path + error.field_path,
                        ) from None
                    if sources[span.evidence_id].record != record.record:
                        raise EvidenceValidationError(
                            "Analysis source verification failed",
                            diagnostic_code="source_side",
                            field_path=span_path + ("evidence_id",),
                        )
                    if fact.status == "observed" and fact.value != quote:
                        raise EvidenceValidationError(
                            "Analysis source verification failed",
                            diagnostic_code="source_value",
                            field_path=path + ("value",),
                        )
        for index, key in enumerate(analysis.decision.evidence_ids):
            if key not in sources:
                raise EvidenceValidationError(
                    "Analysis source verification failed",
                    diagnostic_code="source_alias",
                    field_path=("decision", "evidence_ids", index),
                )
        cited = [sources[key] for key in analysis.decision.evidence_ids]
        if {
            e.record.entity_id for e in cited if e.field == "raw.name" and e.status == "observed"
        } != set(records):
            raise EvidenceValidationError(
                "Analysis source verification failed",
                diagnostic_code="source_names",
                field_path=("decision", "evidence_ids"),
            )
        if analysis.decision.label != "unknown" and any(e.status != "observed" for e in cited):
            raise EvidenceValidationError(
                "Analysis source verification failed",
                diagnostic_code="source_status",
                field_path=("decision", "evidence_ids"),
            )
    except EvidenceValidationError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError):
        raise EvidenceValidationError("Analysis source verification failed") from None
    return analysis


class ExtractionCacheKey(AnnotationContract):
    schema_version: Literal["extraction_cache_key.v1"] = "extraction_cache_key.v1"
    record_sha256: Sha256
    # Ordered by field by the caller; both name/unit hashes including missing are explicit.
    name_text_sha256: Sha256
    unit_text_sha256: Sha256 | None
    unit_status: Literal["observed", "missing", "untrusted"]
    text_version: Literal["raw_unicode_codepoints.v1"] = "raw_unicode_codepoints.v1"
    extractor: VersionedReference
    extractor_config_sha256: Sha256
    policy_sha256: Sha256

    @model_validator(mode="after")
    def unit_binding(self):
        if (self.unit_status == "observed") != (self.unit_text_sha256 is not None):
            raise ValueError("Unit cache identity must preserve observed/unavailable state")
        return self

    def digest(self):
        return contract_sha256(self)


class PairWorkflowState(AnnotationContract):
    schema_version: Literal["pair_workflow_state.v1"] = "pair_workflow_state.v1"
    execution_status: Literal["pending", "complete", "failed", "blocked"]
    human_review_status: Literal["not_reviewed", "reviewed", "disputed", "unresolved"]
    release_status: Literal["not_released", "hold", "approved"]
    routing: Literal["machine_complete", "human_review", "policy_review"]
    label: Label | None
    qa_report_sha256: Sha256 | None = None
    approval_reference: Nonblank | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def state_constraints(self):
        if self.execution_status != "complete" and self.label is not None:
            raise ValueError("Execution failure or pending work cannot assert a label")
        if self.execution_status == "complete" and self.label is None:
            raise ValueError("Completed execution needs an explicit semantic judgment")
        if self.routing == "policy_review" and self.release_status == "approved":
            raise ValueError("Unresolved policy cannot approve a release")
        if self.release_status == "approved" and (
            self.execution_status != "complete"
            or self.human_review_status != "reviewed"
            or self.label not in {"match", "non_match"}
            or self.qa_report_sha256 is None
            or self.approval_reference is None
        ):
            raise ValueError("Resolved human review and QA/approval references are required")
        return self


class SamplingInclusion(AnnotationContract):
    schema_version: Literal["sampling_inclusion.v1"] = "sampling_inclusion.v1"
    frame: VersionedReference
    population: Literal["corpus_pairs", "candidate_pool"]
    purpose: Purpose
    stratum: Nonblank
    design_version: Nonblank
    seed: int
    inclusion_probability: Decimal = Field(gt=0, le=1, allow_inf_nan=False)

    def weight(self):
        return Decimal(1) / self.inclusion_probability


class PolicyChange(AnnotationContract):
    schema_version: Literal["policy_change.v1"] = "policy_change.v1"
    previous: VersionedReference
    current: VersionedReference
    change_kind: Literal["editorial", "semantic"]
    impact_scope: Literal["identified_subset", "entire_partition"]
    affected_attributes: tuple[AttributeName, ...] = ()
    compatibility_status: Literal["not_established", "compatible", "requires_review"]
    impact_review_reference: Nonblank | None = Field(default=None, repr=False)
    held_out_exposed: bool = False

    @model_validator(mode="after")
    def change_constraints(self):
        if (
            self.previous.version == self.current.version
            or self.previous.sha256 == self.current.sha256
        ):
            raise ValueError("A policy change needs distinct versioned bytes")
        if self.compatibility_status == "compatible" and (
            self.change_kind != "editorial" or self.impact_review_reference is None
        ):
            raise ValueError("Only reviewed editorial changes can declare compatibility")
        if self.change_kind == "semantic" and self.compatibility_status != "requires_review":
            raise ValueError("Semantic changes require re-review before a new release")
        if self.held_out_exposed and self.compatibility_status == "compatible":
            raise ValueError("Held-out exposure requires evaluation impact review")
        return self
