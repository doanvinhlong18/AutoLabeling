import json
from copy import deepcopy

import pytest
from annotation_fixtures import (
    judgment_payload,
    packet_payload,
    release_payload,
    revision_payload,
    second_task_payload,
    submission_payload,
)
from pydantic import ValidationError

from entity_matching.annotation.contracts import (
    AnnotationContractError,
    GoldReleaseManifest,
    HumanJudgment,
    ReleaseArtifact,
    ReviewPacket,
    ReviewRevision,
    ReviewSubmission,
    contract_sha256,
    parse_contract,
    validate_submission,
)


def load(payload, schema=ReviewPacket):
    return parse_contract(json.dumps(payload).encode(), schema)


def test_packet_round_trip_preserves_distinct_source_and_candidate_lineage():
    packet = load(packet_payload())
    assert parse_contract(packet.model_dump_json().encode(), ReviewPacket) == packet
    assert (
        packet.context.source_snapshot.snapshot_id != packet.context.retrieval.candidate_snapshot_id
    )
    assert packet.context.purpose == "development"
    assert len(packet.tasks[0].evidence) == 3
    with pytest.raises(ValidationError):
        packet.reviewer_id = "fabricated-other"


@pytest.mark.parametrize(
    "field", ["source_id", "task_type", "matching_scope", "pair_direction", "purpose"]
)
def test_context_requires_explicit_task_scope_and_purpose(field):
    payload = packet_payload()
    payload["context"].pop(field)
    with pytest.raises(AnnotationContractError):
        load(payload)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("task_type", "business_mapping"),
        ("matching_scope", "within_company"),
        ("pair_direction", "directed"),
        ("purpose", "latest"),
    ],
)
def test_unsupported_task_is_not_silently_reinterpreted(field, value):
    payload = packet_payload()
    payload["context"][field] = value
    with pytest.raises(AnnotationContractError):
        load(payload)


def test_provisional_policy_and_missing_compatibility_are_rejected():
    payload = packet_payload()
    payload["context"]["policy"]["provisional"] = True
    with pytest.raises(AnnotationContractError):
        load(payload)
    payload = packet_payload()
    payload["context"].pop("policy_compatibility_reference")
    with pytest.raises(AnnotationContractError):
        load(payload)
    payload["context"]["retrieval"]["policy_version"] = payload["context"]["policy"][
        "policy_version"
    ]
    payload["tasks"][0]["pair"]["retrieval_policy_version"] = payload["context"]["policy"][
        "policy_version"
    ]
    assert load(payload).context.policy_compatibility_reference is None


@pytest.mark.parametrize("field", ["scope_id", "record_sha256", "entity_id"])
def test_each_pair_record_requires_scope_identity_and_hash(field):
    payload = packet_payload()
    payload["tasks"][0]["pair"]["left"].pop(field)
    with pytest.raises(AnnotationContractError):
        load(payload)


@pytest.mark.parametrize("case", ["self", "same_scope", "reverse", "bad_hash"])
def test_invalid_pair_references_fail_closed(case):
    payload = packet_payload()
    pair = payload["tasks"][0]["pair"]
    if case == "self":
        pair["right"]["entity_id"] = pair["left"]["entity_id"]
    elif case == "same_scope":
        pair["right"]["scope_id"] = pair["left"]["scope_id"]
    elif case == "reverse":
        pair["left"], pair["right"] = pair["right"], pair["left"]
    else:
        pair["left"]["record_sha256"] = "invalid"
    with pytest.raises(AnnotationContractError):
        load(payload)


@pytest.mark.parametrize("case", ["foreign_record", "stale_hash", "duplicate", "missing_name"])
def test_evidence_must_belong_to_pair_and_supply_both_observed_names(case):
    payload = packet_payload()
    evidence = payload["tasks"][0]["evidence"]
    if case == "foreign_record":
        evidence[0]["entity_id"] = "fabricated-foreign-record"
    elif case == "stale_hash":
        evidence[0]["record_sha256"] = "9" * 64
    elif case == "duplicate":
        evidence.append(deepcopy(evidence[0]))
    else:
        evidence[0]["status"] = "untrusted"
    with pytest.raises(AnnotationContractError):
        load(payload)


@pytest.mark.parametrize("field", ["candidate_snapshot_id", "retrieval_policy_version"])
def test_task_retrieval_lineage_must_match_packet(field):
    payload = packet_payload()
    payload["tasks"][0]["pair"][field] = "fabricated-other"
    with pytest.raises(AnnotationContractError):
        load(payload)


@pytest.mark.parametrize("case", ["duplicate_task", "duplicate_pair", "scope_drift", "hash_drift"])
def test_packet_rejects_duplicate_tasks_pairs_and_cross_task_record_drift(case):
    payload = packet_payload()
    second = second_task_payload()
    if case == "duplicate_task":
        second["task_id"] = payload["tasks"][0]["task_id"]
    elif case == "duplicate_pair":
        second["pair"] = deepcopy(payload["tasks"][0]["pair"])
        second["evidence"] = deepcopy(payload["tasks"][0]["evidence"])
    elif case == "scope_drift":
        second["pair"]["left"]["scope_id"] = "fabricated-scope-c"
    else:
        second["pair"]["left"]["record_sha256"] = "9" * 64
        second["evidence"][0]["record_sha256"] = "9" * 64
    payload["tasks"].append(second)
    with pytest.raises(AnnotationContractError):
        load(payload)


@pytest.mark.parametrize("extra", ["model_proposal", "true_label", "raw_row"])
def test_blind_reference_packets_forbid_model_and_gold_fields(extra):
    payload = packet_payload() | {extra: "PRIVATE-COMPANY-MARKER"}
    with pytest.raises(AnnotationContractError) as caught:
        load(payload)
    assert "PRIVATE-COMPANY-MARKER" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_unknown_is_explicit_and_never_defaulted_to_negative():
    packet = load(packet_payload())
    payload = submission_payload(packet)
    payload["judgments"][0]["evidence_ids"].append("fabricated-task-one-right-unit")
    submission = load(payload, ReviewSubmission)
    validate_submission(packet, submission)
    assert submission.judgments[0].label == "unknown"
    assert "non_match" not in submission.model_dump_json()
    payload["judgments"][0].pop("label")
    with pytest.raises(AnnotationContractError):
        load(payload, ReviewSubmission)


@pytest.mark.parametrize("label", [None, False, 0, "MATCH", "no_hit"])
def test_judgment_rejects_null_coercion_and_retrieval_outcomes(label):
    payload = judgment_payload() | {"label": label}
    with pytest.raises(AnnotationContractError):
        load(payload, HumanJudgment)


@pytest.mark.parametrize("label", ["match", "non_match"])
def test_resolved_judgments_cannot_cite_untrusted_unit(label):
    packet = load(packet_payload())
    payload = submission_payload(packet, label)
    payload["judgments"][0]["evidence_ids"].append("fabricated-task-one-right-unit")
    with pytest.raises(AnnotationContractError):
        validate_submission(packet, load(payload, ReviewSubmission))


@pytest.mark.parametrize(
    "case", ["packet", "digest", "reviewer", "time", "task", "evidence", "one_side"]
)
def test_submission_rejects_tamper_wrong_assignment_and_incomplete_evidence(case):
    packet = load(packet_payload())
    payload = submission_payload(packet)
    if case == "packet":
        payload["packet_id"] = "fabricated-other"
    elif case == "digest":
        payload["packet_sha256"] = "0" * 64
    elif case == "reviewer":
        payload["reviewer_id"] = "fabricated-other"
    elif case == "time":
        payload["submitted_at"] = "2026-10-26T08:59:59+07:00"
    elif case == "task":
        payload["judgments"][0]["task_id"] = "fabricated-unassigned"
    elif case == "evidence":
        payload["judgments"][0]["evidence_ids"].append("fabricated-foreign-evidence")
    else:
        payload["judgments"][0]["evidence_ids"].pop()
    with pytest.raises(AnnotationContractError) as caught:
        validate_submission(packet, load(payload, ReviewSubmission))
    assert "fabricated-" not in str(caught.value)


def test_partial_submissions_are_allowed_but_duplicate_or_foreign_task_evidence_is_not():
    payload = packet_payload()
    payload["tasks"].append(second_task_payload())
    packet = load(payload)
    submission = submission_payload(packet)
    validate_submission(packet, load(submission, ReviewSubmission))
    submission["judgments"].append(deepcopy(submission["judgments"][0]))
    with pytest.raises(AnnotationContractError):
        load(submission, ReviewSubmission)
    submission = submission_payload(packet)
    submission["judgments"][0]["evidence_ids"].append("fabricated-task-two-left-name")
    with pytest.raises(AnnotationContractError):
        validate_submission(packet, load(submission, ReviewSubmission))


def test_canonical_digest_is_order_independent_and_changes_with_source_or_purpose():
    payload = packet_payload()
    packet = load(payload)
    assert contract_sha256(packet) == contract_sha256(load(dict(reversed(list(payload.items())))))
    submission = load(submission_payload(packet), ReviewSubmission)
    payload["context"]["source_snapshot"]["catalog_sha256"] = "8" * 64
    with pytest.raises(AnnotationContractError):
        validate_submission(load(payload), submission)
    payload = packet_payload()
    payload["context"]["purpose"] = "held_out"
    with pytest.raises(AnnotationContractError):
        validate_submission(load(payload), submission)


@pytest.mark.parametrize("label", ["match", "non_match", "unknown"])
def test_resolved_and_unknown_judgments_round_trip_without_label_conversion(label):
    packet = load(packet_payload())
    submission = load(submission_payload(packet, label), ReviewSubmission)
    validate_submission(packet, submission)
    assert (
        parse_contract(submission.model_dump_json().encode(), ReviewSubmission).judgments[0].label
        == label
    )


@pytest.mark.parametrize(
    "case", ["naive_time", "wrong_reason", "duplicate_reason", "duplicate_evidence"]
)
def test_submission_metadata_requires_audit_time_and_consistent_reasons(case):
    packet = load(packet_payload())
    payload = submission_payload(packet)
    decision = payload["judgments"][0]
    if case == "naive_time":
        payload["submitted_at"] = "2026-10-26T09:10:00"
    elif case == "wrong_reason":
        decision["reason_codes"] = ["identity_conflict"]
    elif case == "duplicate_reason":
        decision["reason_codes"] *= 2
    else:
        decision["evidence_ids"].append(decision["evidence_ids"][0])
    with pytest.raises(AnnotationContractError):
        load(payload, ReviewSubmission)


def test_revision_requires_an_explicit_previous_revision_for_corrections():
    payload = revision_payload()
    initial = load(payload, ReviewRevision)
    assert initial.judgment.label == "unknown"
    with pytest.raises(AnnotationContractError):
        load(payload | {"kind": "correction"}, ReviewRevision)
    correction = payload | {
        "kind": "correction",
        "revision_id": "fabricated-revision-two",
        "previous_revision_id": initial.revision_id,
    }
    assert load(correction, ReviewRevision).previous_revision_id == initial.revision_id
    with pytest.raises(AnnotationContractError):
        load(correction | {"previous_revision_id": correction["revision_id"]}, ReviewRevision)
    with pytest.raises(AnnotationContractError):
        load(payload | {"previous_revision_id": "fabricated-earlier"}, ReviewRevision)


@pytest.mark.parametrize("purpose", ["train", "development", "held_out"])
def test_release_preserves_purpose_and_unknown_as_separate_count(purpose):
    payload = release_payload()
    payload["context"]["purpose"] = purpose
    release = load(payload, GoldReleaseManifest)
    assert release.resolved_pairs == release.match_pairs + release.non_match_pairs
    assert release.unresolved_pairs == 1
    assert release.context.purpose == purpose
    assert parse_contract(release.model_dump_json().encode(), GoldReleaseManifest) == release


@pytest.mark.parametrize(
    "case",
    ["count", "zero", "float_count", "missing_role", "duplicate_role", "duplicate_path", "partial"],
)
def test_release_rejects_inconsistent_counts_artifacts_or_status(case):
    payload = release_payload()
    if case == "count":
        payload["resolved_pairs"] += payload["unresolved_pairs"]
    elif case == "zero":
        payload["resolved_pairs"] = payload["match_pairs"] = payload["non_match_pairs"] = 0
    elif case == "float_count":
        payload["match_pairs"] = 1.0
    elif case == "missing_role":
        payload["artifacts"].pop()
    elif case == "duplicate_role":
        payload["artifacts"].append(deepcopy(payload["artifacts"][0]))
    elif case == "duplicate_path":
        payload["artifacts"][1]["relative_path"] = payload["artifacts"][0]["relative_path"].upper()
    else:
        payload["status"] = "partial"
    with pytest.raises(AnnotationContractError):
        load(payload, GoldReleaseManifest)


@pytest.mark.parametrize(
    "path",
    [
        "../private",
        "/absolute",
        "C:/private",
        "..\\private",
        "a/../b",
        "a//b",
        "./a",
        ".",
        "a.partial/b",
        "a\nfile",
        "NUL.txt",
        "COM1",
        "file.",
        "file ",
    ],
)
def test_release_artifact_paths_are_confined_without_silent_normalization(path):
    payload = release_payload()["artifacts"][0] | {"relative_path": path}
    with pytest.raises(AnnotationContractError):
        load(payload, ReleaseArtifact)


@pytest.mark.parametrize("raw", [b"not-json PRIVATE-ROW", b"\xff PRIVATE-ROW", b"null", b"[]"])
def test_untrusted_json_errors_do_not_expose_raw_payload_or_chained_exception(raw):
    with pytest.raises(AnnotationContractError) as caught:
        parse_contract(raw, ReviewPacket)
    assert "PRIVATE-ROW" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_candidate_schema_still_refuses_all_nonnull_judgment_labels():
    from entity_matching.catalog.contracts import CandidatePair

    pair = packet_payload()["tasks"][0]["pair"]
    payload = {
        "pair_id": pair["pair_id"],
        "snapshot_id": pair["candidate_snapshot_id"],
        "policy_version": pair["retrieval_policy_version"],
        "left_entity_id": pair["left"]["entity_id"],
        "right_entity_id": pair["right"]["entity_id"],
        "left_scope_id": pair["left"]["scope_id"],
        "right_scope_id": pair["right"]["scope_id"],
        "left_record_sha256": pair["left"]["record_sha256"],
        "right_record_sha256": pair["right"]["record_sha256"],
        "retrieval": [],
    }
    candidate = CandidatePair.model_validate(payload)
    assert candidate.label is None and candidate.label_status == "unlabeled"
    for label in ("match", "non_match", "unknown"):
        with pytest.raises(ValidationError):
            CandidatePair.model_validate(payload | {"label": label})
