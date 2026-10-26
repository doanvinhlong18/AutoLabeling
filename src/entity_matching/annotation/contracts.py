"""Reference-only contracts for a blind, human-reviewed catalog identity workflow.

Validation establishes structural consistency, not human approval or label correctness.
Catalog existence, access control and append-only storage remain runtime obligations.
"""

import hashlib
import json
from pathlib import PurePosixPath
from typing import Annotated, Literal, TypeVar

from pydantic import AwareDatetime, ConfigDict, Field, ValidationError, model_validator

from entity_matching.catalog.contracts import FileDigest
from entity_matching.lexical.contracts import (
    ApprovedLabelingPolicy,
    ScopedRecordReference,
    Sha256,
    SourceSnapshotLock,
)
from entity_matching.schemas import Nonblank, StrictModel

Label = Literal["match", "non_match", "unknown"]
Purpose = Literal["train", "development", "held_out"]
Reason = Literal[
    "identity_supported", "identity_conflict", "insufficient_evidence", "evidence_conflict"
]
References = Annotated[tuple[Nonblank, ...], Field(min_length=1)]
ArtifactRole = Literal[
    "judgments", "unresolved", "review_revisions", "split_assignments", "quality_report"
]
RELEASE_ROLES = {
    "judgments",
    "unresolved",
    "review_revisions",
    "split_assignments",
    "quality_report",
}


class AnnotationContract(StrictModel):
    model_config = ConfigDict(hide_input_in_errors=True, frozen=True)


class VersionedReference(AnnotationContract):
    version: Nonblank
    sha256: Sha256


class RetrievalReference(AnnotationContract):
    retrieval_version: Nonblank
    run_id: Nonblank = Field(repr=False)
    manifest_sha256: Sha256
    candidate_snapshot_id: Nonblank = Field(repr=False)
    policy_version: Nonblank


class AnnotationContext(AnnotationContract):
    source_id: Nonblank = Field(repr=False)
    source_snapshot: SourceSnapshotLock = Field(repr=False)
    retrieval: RetrievalReference = Field(repr=False)
    task_type: Literal["identity_matching"]
    matching_scope: Literal["cross_company"]
    pair_direction: Literal["unordered"]
    purpose: Purpose
    policy: ApprovedLabelingPolicy = Field(repr=False)
    protocol: VersionedReference
    policy_compatibility_reference: Nonblank | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def check_policy_binding(self) -> "AnnotationContext":
        if (
            self.retrieval.policy_version != self.policy.policy_version
            and self.policy_compatibility_reference is None
        ):
            raise ValueError(
                "Different retrieval and labeling policies need a compatibility reference"
            )
        return self


class PairReference(AnnotationContract):
    pair_id: Nonblank = Field(repr=False)
    candidate_snapshot_id: Nonblank = Field(repr=False)
    retrieval_policy_version: Nonblank
    left: ScopedRecordReference = Field(repr=False)
    right: ScopedRecordReference = Field(repr=False)

    @model_validator(mode="after")
    def check_pair(self) -> "PairReference":
        if self.left.entity_id >= self.right.entity_id:
            raise ValueError("Pair records must be distinct and ordered")
        if self.left.scope_id == self.right.scope_id:
            raise ValueError("Same-company pairs are forbidden")
        return self


class EvidenceReference(AnnotationContract):
    evidence_id: Nonblank = Field(repr=False)
    entity_id: Nonblank = Field(repr=False)
    record_sha256: Sha256
    field: Literal["raw.name", "trusted_unit_name"]
    status: Literal["observed", "missing", "untrusted"]


class ReviewTask(AnnotationContract):
    task_id: Nonblank = Field(repr=False)
    pair: PairReference = Field(repr=False)
    evidence: tuple[EvidenceReference, ...] = Field(min_length=2, repr=False)

    @model_validator(mode="after")
    def check_evidence(self) -> "ReviewTask":
        records = {record.entity_id: record for record in (self.pair.left, self.pair.right)}
        seen = set()
        observed_names = set()
        for evidence in self.evidence:
            record = records.get(evidence.entity_id)
            if record is None or record.record_sha256 != evidence.record_sha256:
                raise ValueError("Evidence must reference the correct pair records and hashes")
            if evidence.evidence_id in seen:
                raise ValueError("Evidence references must be unique within a task")
            seen.add(evidence.evidence_id)
            if evidence.field == "raw.name" and evidence.status == "observed":
                observed_names.add(evidence.entity_id)
        if observed_names != set(records):
            raise ValueError("Both records need observed name evidence")
        return self


class ReviewPacket(AnnotationContract):
    schema_version: Literal["annotation_packet.v1"]
    packet_id: Nonblank = Field(repr=False)
    context: AnnotationContext = Field(repr=False)
    review_mode: Literal["blind_reference"]
    reviewer_id: Nonblank = Field(repr=False)
    created_at: AwareDatetime
    tasks: tuple[ReviewTask, ...] = Field(min_length=1, repr=False)

    @model_validator(mode="after")
    def check_tasks(self) -> "ReviewPacket":
        task_ids = set()
        pairs = set()
        record_refs = {}
        for task in self.tasks:
            pair = task.pair
            if (
                pair.candidate_snapshot_id != self.context.retrieval.candidate_snapshot_id
                or pair.retrieval_policy_version != self.context.retrieval.policy_version
            ):
                raise ValueError("Task retrieval lineage does not match the packet")
            key = (pair.left.entity_id, pair.right.entity_id)
            if task.task_id in task_ids or key in pairs:
                raise ValueError("Task identifiers and unordered pairs must be unique")
            task_ids.add(task.task_id)
            pairs.add(key)
            for record in (pair.left, pair.right):
                previous = record_refs.setdefault(record.entity_id, record)
                if previous != record:
                    raise ValueError("Record scope and hash must stay consistent across tasks")
        return self


class HumanJudgment(AnnotationContract):
    task_id: Nonblank = Field(repr=False)
    label: Label
    reason_codes: tuple[Reason, ...] = Field(min_length=1)
    evidence_ids: References = Field(repr=False)

    @model_validator(mode="after")
    def check_reasons(self) -> "HumanJudgment":
        allowed = {
            "match": {"identity_supported"},
            "non_match": {"identity_conflict"},
            "unknown": {"insufficient_evidence", "evidence_conflict"},
        }
        if not set(self.reason_codes) <= allowed[self.label]:
            raise ValueError("Judgment reasons must agree with the label")
        if len(set(self.reason_codes)) != len(self.reason_codes):
            raise ValueError("Judgment reasons must be unique")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("Cited evidence references must be unique")
        return self


class ReviewSubmission(AnnotationContract):
    schema_version: Literal["annotation_submission.v1"]
    packet_id: Nonblank = Field(repr=False)
    packet_sha256: Sha256
    reviewer_id: Nonblank = Field(repr=False)
    submitted_at: AwareDatetime
    judgments: tuple[HumanJudgment, ...] = Field(min_length=1, repr=False)

    @model_validator(mode="after")
    def check_duplicates(self) -> "ReviewSubmission":
        ids = [item.task_id for item in self.judgments]
        if len(ids) != len(set(ids)):
            raise ValueError("A submission cannot repeat a task judgment")
        return self


class ReviewRevision(AnnotationContract):
    schema_version: Literal["annotation_revision.v1"]
    revision_id: Nonblank = Field(repr=False)
    previous_revision_id: Nonblank | None = Field(repr=False)
    kind: Literal["initial", "correction"]
    packet_sha256: Sha256
    context_sha256: Sha256
    pair_sha256: Sha256
    submission_sha256: Sha256
    reviewer_id: Nonblank = Field(repr=False)
    recorded_at: AwareDatetime
    judgment: HumanJudgment = Field(repr=False)

    @model_validator(mode="after")
    def check_history(self) -> "ReviewRevision":
        if (self.kind == "initial") != (self.previous_revision_id is None):
            raise ValueError("Only a correction must reference its previous revision")
        if self.previous_revision_id == self.revision_id:
            raise ValueError("A revision cannot reference itself as predecessor")
        return self


class ReleaseArtifact(AnnotationContract):
    role: ArtifactRole
    relative_path: Nonblank = Field(max_length=240, repr=False)
    digest: FileDigest

    @model_validator(mode="after")
    def check_path(self) -> "ReleaseArtifact":
        value = self.relative_path
        path = PurePosixPath(value)
        if (
            any(char in value for char in ("\\", ":", "\x00"))
            or any(ord(char) < 32 for char in value)
            or path.is_absolute()
            or not path.parts
            or str(path) != value
            or any(
                part in {".", ".."}
                or part.endswith((".partial", ".", " "))
                or part.split(".", 1)[0].upper()
                in {
                    "CON",
                    "PRN",
                    "AUX",
                    "NUL",
                    *[f"COM{i}" for i in range(1, 10)],
                    *[f"LPT{i}" for i in range(1, 10)],
                }
                for part in path.parts
            )
        ):
            raise ValueError("Artifact paths must be confined relative POSIX paths")
        return self


class ReleaseApproval(AnnotationContract):
    approved_by: Nonblank = Field(repr=False)
    approval_reference: Nonblank = Field(repr=False)
    approved_at: AwareDatetime


class GoldReleaseManifest(AnnotationContract):
    schema_version: Literal["annotation_gold_release.v1"]
    status: Literal["complete"]
    dataset_version: Nonblank
    run_id: Nonblank = Field(repr=False)
    context: AnnotationContext = Field(repr=False)
    split_manifest: VersionedReference
    qa_approval: ReleaseApproval = Field(repr=False)
    resolved_pairs: int = Field(ge=1)
    match_pairs: int = Field(ge=0)
    non_match_pairs: int = Field(ge=0)
    unresolved_pairs: int = Field(ge=0)
    artifacts: tuple[ReleaseArtifact, ...] = Field(repr=False)

    @model_validator(mode="after")
    def reconcile(self) -> "GoldReleaseManifest":
        if self.match_pairs + self.non_match_pairs != self.resolved_pairs:
            raise ValueError("Resolved counts must exclude unknown judgments and reconcile")
        roles = [artifact.role for artifact in self.artifacts]
        paths = [artifact.relative_path.casefold() for artifact in self.artifacts]
        if set(roles) != RELEASE_ROLES or len(roles) != len(RELEASE_ROLES):
            raise ValueError("Each required release artifact role must appear exactly once")
        if len(set(paths)) != len(paths):
            raise ValueError("Release artifact paths must be unique")
        return self


class AnnotationContractError(ValueError):
    """Sanitized boundary error: never include the rejected payload or its repr."""


ContractType = TypeVar("ContractType", bound=AnnotationContract)


def parse_contract(raw: bytes, schema: type[ContractType]) -> ContractType:
    try:
        return schema.model_validate_json(raw)
    except (ValidationError, TypeError, ValueError, UnicodeError):
        raise AnnotationContractError("Annotation payload does not satisfy its contract") from None


def contract_sha256(value: AnnotationContract) -> str:
    payload = json.dumps(
        value.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def validate_submission(packet: ReviewPacket, submission: ReviewSubmission) -> None:
    """Check a submission against a trusted packet; no I/O or label promotion."""
    if (
        packet.packet_id != submission.packet_id
        or contract_sha256(packet) != submission.packet_sha256
        or packet.reviewer_id != submission.reviewer_id
        or submission.submitted_at < packet.created_at
    ):
        raise AnnotationContractError("Submission does not match its assigned packet")
    tasks = {task.task_id: task for task in packet.tasks}
    for judgment in submission.judgments:
        task = tasks.get(judgment.task_id)
        if task is None:
            raise AnnotationContractError("Submission contains an unassigned task")
        evidence = {item.evidence_id: item for item in task.evidence}
        cited = [evidence.get(ref) for ref in judgment.evidence_ids]
        if any(item is None for item in cited):
            raise AnnotationContractError("Submission cites evidence outside its assigned task")
        observed_names = {
            item.entity_id
            for item in cited
            if item.field == "raw.name" and item.status == "observed"
        }
        if observed_names != {task.pair.left.entity_id, task.pair.right.entity_id}:
            raise AnnotationContractError("Judgment must cite observed names of both records")
        if judgment.label != "unknown" and any(item.status != "observed" for item in cited):
            raise AnnotationContractError("Resolved judgments cannot rely on untrusted evidence")
