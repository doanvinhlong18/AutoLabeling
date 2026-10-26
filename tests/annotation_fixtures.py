"""Fabricated references only; these are not business rows or real approvals."""

from copy import deepcopy

from entity_matching.annotation.contracts import ReviewPacket, contract_sha256


def context_payload():
    return {
        "source_id": "fabricated-source",
        "source_snapshot": {
            "snapshot_schema": "baseline_snapshot.v1",
            "snapshot_status": "complete",
            "snapshot_id": "fabricated-source-snapshot",
            "manifest_sha256": "a" * 64,
            "catalog_sha256": "b" * 64,
            "query_selection_sha256": "c" * 64,
        },
        "retrieval": {
            "retrieval_version": "fabricated-retrieval.v1",
            "run_id": "fabricated-retrieval-run",
            "manifest_sha256": "d" * 64,
            "candidate_snapshot_id": "fabricated-candidate-snapshot",
            "policy_version": "fabricated-retrieval-policy.v1",
        },
        "task_type": "identity_matching",
        "matching_scope": "cross_company",
        "pair_direction": "unordered",
        "purpose": "development",
        "policy": {
            "policy_version": "fabricated-labeling-policy.v1",
            "policy_sha256": "e" * 64,
            "domain": "material_goods",
            "task_type": "identity_matching",
            "identity_level": "sellable_sku",
            "provisional": False,
            "approved_by": "fabricated-policy-reviewer",
            "approval_reference": "fabricated-policy-approval",
        },
        "protocol": {"version": "fabricated-protocol.v1", "sha256": "f" * 64},
        "policy_compatibility_reference": "fabricated-policy-compatibility",
    }


def task_payload(task_id="fabricated-task-one", right_id="fabricated-record-b"):
    left = {
        "entity_id": "fabricated-record-a",
        "scope_id": "fabricated-scope-a",
        "record_sha256": "1" * 64,
    }
    right = {
        "entity_id": right_id,
        "scope_id": "fabricated-scope-b",
        "record_sha256": "2" * 64,
    }
    return {
        "task_id": task_id,
        "pair": {
            "pair_id": task_id + "-pair",
            "candidate_snapshot_id": "fabricated-candidate-snapshot",
            "retrieval_policy_version": "fabricated-retrieval-policy.v1",
            "left": left,
            "right": right,
        },
        "evidence": [
            {
                "evidence_id": task_id + "-left-name",
                "entity_id": left["entity_id"],
                "record_sha256": left["record_sha256"],
                "field": "raw.name",
                "status": "observed",
            },
            {
                "evidence_id": task_id + "-right-name",
                "entity_id": right["entity_id"],
                "record_sha256": right["record_sha256"],
                "field": "raw.name",
                "status": "observed",
            },
            {
                "evidence_id": task_id + "-right-unit",
                "entity_id": right["entity_id"],
                "record_sha256": right["record_sha256"],
                "field": "trusted_unit_name",
                "status": "untrusted",
            },
        ],
    }


def packet_payload():
    return {
        "schema_version": "annotation_packet.v1",
        "packet_id": "fabricated-packet",
        "context": context_payload(),
        "review_mode": "blind_reference",
        "reviewer_id": "fabricated-reviewer-one",
        "created_at": "2026-10-26T09:00:00+07:00",
        "tasks": [task_payload()],
    }


def judgment_payload(label="unknown", task_id="fabricated-task-one"):
    return {
        "task_id": task_id,
        "label": label,
        "reason_codes": [
            {
                "match": "identity_supported",
                "non_match": "identity_conflict",
                "unknown": "insufficient_evidence",
            }[label]
        ],
        "evidence_ids": [task_id + "-left-name", task_id + "-right-name"],
    }


def submission_payload(packet: ReviewPacket, label="unknown"):
    return {
        "schema_version": "annotation_submission.v1",
        "packet_id": packet.packet_id,
        "packet_sha256": contract_sha256(packet),
        "reviewer_id": packet.reviewer_id,
        "submitted_at": "2026-10-26T09:10:00+07:00",
        "judgments": [judgment_payload(label)],
    }


def revision_payload():
    return {
        "schema_version": "annotation_revision.v1",
        "revision_id": "fabricated-revision-one",
        "previous_revision_id": None,
        "kind": "initial",
        "packet_sha256": "1" * 64,
        "context_sha256": "2" * 64,
        "pair_sha256": "3" * 64,
        "submission_sha256": "4" * 64,
        "reviewer_id": "fabricated-reviewer-one",
        "recorded_at": "2026-10-26T09:12:00+07:00",
        "judgment": judgment_payload(),
    }


def release_payload():
    roles = ("judgments", "unresolved", "review_revisions", "split_assignments", "quality_report")
    return {
        "schema_version": "annotation_gold_release.v1",
        "status": "complete",
        "dataset_version": "fabricated-gold.v1",
        "run_id": "fabricated-gold-run",
        "context": context_payload(),
        "split_manifest": {"version": "fabricated-split.v1", "sha256": "5" * 64},
        "qa_approval": {
            "approved_by": "fabricated-auditor",
            "approval_reference": "fabricated-release-approval",
            "approved_at": "2026-10-26T10:00:00+07:00",
        },
        "resolved_pairs": 2,
        "match_pairs": 1,
        "non_match_pairs": 1,
        "unresolved_pairs": 1,
        "artifacts": [
            {
                "role": role,
                "relative_path": role + ".jsonl",
                "digest": {"sha256": "6" * 64, "bytes": 1},
            }
            for role in roles
        ],
    }


def second_task_payload():
    return deepcopy(task_payload("fabricated-task-two", "fabricated-record-c"))
