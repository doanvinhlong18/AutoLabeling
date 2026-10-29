import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from entity_matching.annotation.contracts import VersionedReference
from entity_matching.annotation.evidence_contracts import (
    AttributeComparison,
    AttributeFact,
    EvidenceAnalysis,
    EvidenceDecision,
    EvidenceSpan,
    EvidenceText,
    EvidenceValidationError,
    ExtractionCacheKey,
    PairWorkflowState,
    PolicyChange,
    RecordAttributes,
    SamplingInclusion,
    resolve_span,
    text_sha256,
    validate_analysis_sources,
)
from entity_matching.lexical.contracts import ScopedRecordReference


def record(side):
    return ScopedRecordReference(
        entity_id="fabricated-record-" + side,
        scope_id="fabricated-scope-" + side,
        record_sha256=("a" if side == "a" else "b") * 64,
    )


def reference(version="fabricated.v1", hash_char="c"):
    return VersionedReference(version=version, sha256=hash_char * 64)


def source(side="a", text="🧪 FBR-A M500 0,5 mm"):
    return EvidenceText(
        evidence_id="fabricated-name-" + side,
        record=record(side),
        field="raw.name",
        status="observed",
        text=text,
        text_sha256=text_sha256(text),
    )


def span(item, quote="M500"):
    start = item.text.index(quote)
    return EvidenceSpan(
        evidence_id=item.evidence_id,
        text_sha256=item.text_sha256,
        start=start,
        end=start + len(quote),
    )


def analysis():
    sources = (source(), source("b"))
    facts = tuple(
        RecordAttributes(
            record=item.record,
            facts=(
                AttributeFact(
                    name="manufacturer_model", status="observed", value="M500", spans=(span(item),)
                ),
            ),
        )
        for item in sources
    )
    result = EvidenceAnalysis(
        purpose="development",
        policy=reference(),
        extractor=reference("extractor.v0"),
        left=facts[0],
        right=facts[1],
        comparisons=(AttributeComparison(attribute="manufacturer_model", relation="equal"),),
        decision=EvidenceDecision(
            label="unknown",
            reason_codes=("insufficient_evidence",),
            evidence_ids=tuple(item.evidence_id for item in sources),
            explanation="Fabricated example; matching model alone is insufficient.",
        ),
    )
    return result, sources


def test_source_roundtrip_and_unicode_offsets_are_exact():
    item = source(text="🧪 FBR-A bo\u0323\u0302t M500")
    proof = span(item)
    assert resolve_span(proof, {item.evidence_id: item}) == "M500"
    assert proof.start == 14  # Code points include emoji as one, combining marks separately.
    assert EvidenceText.model_validate_json(item.model_dump_json()) == item
    assert item.text not in repr(item)


@pytest.mark.parametrize(
    "change",
    [
        {"text_sha256": "f" * 64},
        {"status": "missing"},
        {"status": "untrusted"},
    ],
)
def test_source_cannot_assert_wrong_hash_or_unavailable_text(change):
    payload = json.loads(source().model_dump_json()) | change
    with pytest.raises(ValidationError) as error:
        EvidenceText.model_validate_json(json.dumps(payload))
    assert "FBR-A" not in str(error.value)


@pytest.mark.parametrize(
    "change",
    [
        {"start": -1},
        {"end": 0},
        {"start": 5, "end": 5},
        {"start": 6, "end": 5},
    ],
)
def test_empty_or_reverse_spans_rejected(change):
    payload = json.loads(span(source()).model_dump_json()) | change
    with pytest.raises(ValidationError):
        EvidenceSpan.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(
    "change",
    [
        {"end": 500},
        {"text_sha256": "f" * 64},
        {"evidence_id": "fabricated-outside"},
    ],
)
def test_public_span_failures_are_sanitized(change):
    item = source()
    bad = span(item).model_copy(update=change)
    with pytest.raises(EvidenceValidationError) as error:
        resolve_span(bad, {item.evidence_id: item})
    assert str(error.value) == "Evidence span verification failed"


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "missing", "value": "invented"},
        {"status": "ambiguous", "value": None},
        {"status": "observed", "value": "M500"},
        {"status": "derived", "value": "500"},
    ],
)
def test_fact_requires_correct_status_provenance(payload):
    with pytest.raises(ValidationError):
        AttributeFact.model_validate_json(json.dumps({"name": "mass", **payload}))


def test_missing_ambiguous_and_derived_remain_distinct():
    proof = span(source())
    assert AttributeFact(name="mass", status="missing", value=None).value is None
    assert AttributeFact(name="mass", status="ambiguous", value=None, spans=(proof,)).value is None
    derived = AttributeFact(
        name="mass",
        status="derived",
        value="0.5",
        spans=(proof,),
        transformation=reference("fabricated-transform.v1"),
    )
    assert derived.transformation.version == "fabricated-transform.v1"


def test_analysis_verifies_exact_sources_and_preserves_old_contracts():
    item, sources = analysis()
    assert validate_analysis_sources(item, sources) == item
    assert item.schema_version == "evidence_analysis.v1"
    assert item.decision.label == "unknown"


@pytest.mark.parametrize("kind", ["other_record", "invented_value", "name_citation", "hash"])
def test_cross_record_or_invented_evidence_is_blocked(kind):
    item, sources = analysis()
    data = json.loads(item.model_dump_json())
    if kind == "other_record":
        data["left"]["facts"][0]["spans"][0] = json.loads(span(sources[1]).model_dump_json())
    elif kind == "invented_value":
        data["left"]["facts"][0]["value"] = "invented-private-value"
    elif kind == "name_citation":
        data["decision"]["evidence_ids"] = [sources[0].evidence_id, "fabricated-outside"]
    else:
        data["left"]["record"]["record_sha256"] = "f" * 64
    changed = EvidenceAnalysis.model_validate_json(json.dumps(data))
    with pytest.raises(EvidenceValidationError) as error:
        validate_analysis_sources(changed, sources)
    assert "private" not in str(error.value)


def test_missing_facts_are_not_different_or_equal():
    item, _ = analysis()
    data = json.loads(item.model_dump_json())
    data["left"]["facts"][0] = {"name": "manufacturer_model", "status": "missing", "value": None}
    with pytest.raises(ValidationError):
        EvidenceAnalysis.model_validate_json(json.dumps(data))
    data["comparisons"][0]["relation"] = "not_comparable"
    assert EvidenceAnalysis.model_validate_json(json.dumps(data))


def test_same_scope_and_duplicate_attributes_rejected():
    item, _ = analysis()
    data = json.loads(item.model_dump_json())
    data["right"]["record"]["scope_id"] = data["left"]["record"]["scope_id"]
    with pytest.raises(ValidationError):
        EvidenceAnalysis.model_validate_json(json.dumps(data))
    data = json.loads(item.model_dump_json())
    data["left"]["facts"] *= 2
    with pytest.raises(ValidationError):
        EvidenceAnalysis.model_validate_json(json.dumps(data))


def test_cache_invalidates_text_record_unit_policy_extractor_changes():
    key = ExtractionCacheKey(
        record_sha256="a" * 64,
        name_text_sha256="b" * 64,
        unit_text_sha256=None,
        unit_status="missing",
        extractor=reference(),
        extractor_config_sha256="d" * 64,
        policy_sha256="e" * 64,
    )
    changes = [
        {"record_sha256": "f" * 64},
        {"name_text_sha256": "f" * 64},
        {"unit_status": "untrusted"},
        {"extractor": reference("extractor.v2")},
        {"extractor_config_sha256": "f" * 64},
        {"policy_sha256": "f" * 64},
    ]
    assert all(key.model_copy(update=change).digest() != key.digest() for change in changes)


def test_execution_complete_is_not_human_or_release_approval():
    state = PairWorkflowState(
        execution_status="complete",
        human_review_status="not_reviewed",
        release_status="not_released",
        routing="human_review",
        label="unknown",
    )
    for change in (
        {"execution_status": "failed"},
        {"release_status": "approved"},
        {"label": None},
    ):
        with pytest.raises(ValidationError):
            PairWorkflowState.model_validate_json(
                json.dumps(json.loads(state.model_dump_json()) | change)
            )


def test_sampling_has_explicit_population_purpose_and_probability():
    sample = SamplingInclusion(
        frame=reference(),
        population="candidate_pool",
        purpose="development",
        stratum="fabricated-stratum",
        design_version="fabricated-srs.v1",
        seed=42,
        inclusion_probability=Decimal("0.25"),
    )
    assert sample.weight() == 4
    for probability in ("0", "1.1", "NaN"):
        data = json.loads(sample.model_dump_json()) | {"inclusion_probability": probability}
        with pytest.raises(ValidationError):
            SamplingInclusion.model_validate_json(json.dumps(data))


def test_policy_changes_require_rereview_or_documented_editorial_compatibility():
    change = {
        "previous": reference(),
        "current": reference("guideline.v2", "d"),
        "change_kind": "semantic",
        "impact_scope": "entire_partition",
        "compatibility_status": "requires_review",
    }
    assert PolicyChange(**change).compatibility_status == "requires_review"
    with pytest.raises(ValidationError):
        PolicyChange(**(change | {"compatibility_status": "compatible"}))
    editorial = change | {"change_kind": "editorial", "compatibility_status": "compatible"}
    with pytest.raises(ValidationError):
        PolicyChange(**editorial)
    assert PolicyChange(**(editorial | {"impact_review_reference": "fabricated-impact-review"}))
    with pytest.raises(ValidationError):
        PolicyChange(
            **(
                editorial
                | {"impact_review_reference": "fabricated-impact-review", "held_out_exposed": True}
            )
        )


def test_fixture_catalog_and_protocol_are_explicitly_draft_offline():
    fixture = json.loads(Path("tests/fixtures/evidence_annotation_cases.v1.json").read_bytes())
    assert fixture["is_synthetic"] is True and len(fixture["cases"]) == 12
    assert {c["expected"]["label"] for c in fixture["cases"]} == {"match", "non_match", "unknown"}
    assert len({c["case_id"] for c in fixture["cases"]}) == 12
    protocol = json.loads(Path("configs/annotation/gold_10k_protocol.draft.json").read_bytes())
    assert protocol["decision_state"] == "NOT_SET"
    assert protocol["min_match_pairs"] is None
    assert protocol["model_execution"]["api_calls_enabled"] is False
    assert protocol["review_protocol"]["adjudicator"] is None
    for schema in (
        EvidenceText,
        EvidenceAnalysis,
        PairWorkflowState,
        PolicyChange,
        SamplingInclusion,
    ):
        assert schema.model_json_schema()["additionalProperties"] is False
