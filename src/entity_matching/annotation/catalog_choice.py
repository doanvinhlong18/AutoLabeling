"""Contracts and label projection for offline catalog-choice review."""

from typing import Literal

from pydantic import Field, model_serializer, model_validator

from entity_matching.annotation.contracts import AnnotationContract, Purpose, contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.lexical.contracts import ScopedRecordReference, Sha256
from entity_matching.schemas import Nonblank

Decision = Literal["match", "none", "unresolved"]


class SourceRecord(AnnotationContract):
    record: ScopedRecordReference = Field(repr=False)
    fields: dict[Nonblank, Nonblank] = Field(repr=False)

    @model_validator(mode="after")
    def check_name(self):
        if "name" not in self.fields:
            raise ValueError("A source record needs name evidence")
        return self


class CatalogEntry(SourceRecord):
    canonical_id: Nonblank


class ChoiceQuery(AnnotationContract):
    task_id: Nonblank
    query: SourceRecord


class ChoiceTask(ChoiceQuery):
    candidate_ids: tuple[Nonblank, ...] = Field(min_length=5, max_length=10)

    @property
    def training_candidate_ids(self):
        return self.candidate_ids[:5]


class ChoiceBatch(AnnotationContract):
    schema_version: Literal[
        "catalog_choice_batch.v1", "catalog_choice_batch.v2", "catalog_choice_batch.v3"
    ]
    catalog_snapshot_id: Nonblank
    source_snapshot_id: Nonblank
    retrieval_run_id: Nonblank
    identity_policy_version: Nonblank
    purpose: Purpose
    catalog: tuple[CatalogEntry, ...] = Field(min_length=5, repr=False)
    tasks: tuple[ChoiceTask, ...] = Field(min_length=1, repr=False)
    catalog_identity_verified: bool | None = None
    candidate_selection_mode: Literal["teacher_hard5.v1"] | None = None

    @model_serializer(mode="wrap")
    def serialize_batch(self, handler):
        payload = handler(self)
        if self.catalog_identity_verified is None:
            payload.pop("catalog_identity_verified", None)
        if self.candidate_selection_mode is None:
            payload.pop("candidate_selection_mode", None)
        return payload

    @property
    def needs_exclusion_review(self):
        return self.catalog_identity_verified is False

    @model_validator(mode="after")
    def check_references(self):
        if (
            self.schema_version in {"catalog_choice_batch.v2", "catalog_choice_batch.v3"}
            and self.catalog_identity_verified is None
        ):
            raise ValueError("Version two requires explicit catalog identity verification status")
        if (self.schema_version == "catalog_choice_batch.v3") != (
            self.candidate_selection_mode is not None
        ):
            raise ValueError("Dynamic candidate selection needs an explicit version three batch")
        catalog_ids = {entry.canonical_id for entry in self.catalog}
        catalog_records = {entry.record.entity_id for entry in self.catalog}
        task_ids = {task.task_id for task in self.tasks}
        queries = {task.query.record.entity_id for task in self.tasks}
        if "NONE" in catalog_ids or len(catalog_ids) != len(self.catalog):
            raise ValueError("Catalog IDs must be distinct and cannot be reserved")
        if len(catalog_records) != len(self.catalog):
            raise ValueError("Catalog entries need distinct source records")
        if len(task_ids) != len(self.tasks) or len(queries) != len(self.tasks):
            raise ValueError("Task and query IDs must be unique in the batch")
        if catalog_records & queries:
            raise ValueError("A query cannot be its own catalog source")
        for task in self.tasks:
            candidates = set(task.candidate_ids)
            if len(candidates) != len(task.candidate_ids) or not candidates <= catalog_ids:
                raise ValueError(
                    "Each task needs five distinct entries with up to five extra entries"
                )
        return self


class ChoiceEvidence(AnnotationContract):
    canonical_id: Nonblank
    query_field: Nonblank
    catalog_field: Nonblank
    reason: Nonblank = Field(repr=False)


class ChoiceJudgment(AnnotationContract):
    task_id: Nonblank
    decision: Decision
    canonical_id: Nonblank | None
    evidence: tuple[ChoiceEvidence, ...]
    reason: Nonblank = Field(repr=False)
    machine_proposal_sha256: Sha256 | None = None
    catalog_gap_evidence: Nonblank | None = Field(default=None, repr=False)
    reviewed_exclusions: tuple[ChoiceEvidence, ...] = ()

    @model_validator(mode="after")
    def check_catalog_gap(self):
        if self.catalog_gap_evidence is not None and self.decision != "none":
            raise ValueError("Catalog absence requires NONE within the list")
        return self


class ChoiceSubmission(AnnotationContract):
    schema_version: Literal["catalog_choice_submission.v1"]
    batch_sha256: Sha256
    reviewer_id: Nonblank
    judgments: tuple[ChoiceJudgment, ...] = Field(min_length=1, repr=False)


def _validated_judgments(batch_hash, tasks, catalog, submission):
    if submission.batch_sha256 != batch_hash:
        raise ValueError("Submission belongs to a different batch")
    judgments = {item.task_id: item for item in submission.judgments}
    if len(judgments) != len(submission.judgments) or not judgments.keys() <= tasks.keys():
        raise ValueError("Submission has duplicate or unassigned tasks")
    for key, item in judgments.items():
        task = tasks[key]
        if item.decision == "match":
            if item.canonical_id not in catalog:
                raise ValueError("Match must select a valid catalog entry")
            expected_ids = {item.canonical_id}
        else:
            if item.canonical_id is not None:
                raise ValueError("Only match can name a catalog entry")
            expected_ids = set(task.training_candidate_ids) if item.decision == "none" else set()
        submitted_ids = {ref.canonical_id for ref in item.evidence}
        if expected_ids != submitted_ids or len(submitted_ids) != len(item.evidence):
            raise ValueError("Decision needs evidence for every affected catalog entry")
        excluded_ids = {ref.canonical_id for ref in item.reviewed_exclusions}
        if (
            len(excluded_ids) != len(item.reviewed_exclusions)
            or not excluded_ids <= set(task.candidate_ids)
            or item.canonical_id in excluded_ids
            or (item.decision != "match" and excluded_ids)
        ):
            raise ValueError("Reviewed exclusions must concern distinct alternative candidates")
        for ref in (*item.evidence, *item.reviewed_exclusions):
            if ref.query_field not in task.query.fields:
                raise ValueError("Evidence field is absent from the query")
            if ref.catalog_field not in catalog[ref.canonical_id].fields:
                raise ValueError("Evidence field is absent from the catalog record")
    return judgments


def _field_reference(record, field):
    value = record.fields[field]
    return {
        "record": record.record.model_dump(mode="json"),
        "field": field,
        "start": 0,
        "end": len(value),
        "text_sha256": text_sha256(value),
    }


def build_choice_export(batch, submissions, adjudication=None):
    if batch.candidate_selection_mode is not None:
        raise ValueError(
            "Dynamic selection needs a selection-aware export; fixed-top-five export is not allowed"
        )
    batch_hash = contract_sha256(batch)
    tasks = {task.task_id: task for task in batch.tasks}
    catalog = {entry.canonical_id: entry for entry in batch.catalog}
    reviewers = [item.reviewer_id.strip().casefold() for item in submissions]
    if not 1 <= len(reviewers) <= 2 or len(set(reviewers)) != len(reviewers):
        raise ValueError("Supply one or two distinct initial reviewers")
    if batch.purpose == "held_out" and len(reviewers) != 2:
        raise ValueError("Held-out batches need two initial reviewers")
    if batch.purpose == "held_out" and any(
        item.machine_proposal_sha256 is not None
        for sub in (*submissions, adjudication)
        if sub is not None
        for item in sub.judgments
    ):
        raise ValueError("Held-out batches require blind review")
    decisions = [_validated_judgments(batch_hash, tasks, catalog, sub) for sub in submissions]
    disagreements = {
        task_id
        for task_id in tasks
        if all(task_id in review for review in decisions)
        and len(
            {
                (item.decision, item.canonical_id, item.catalog_gap_evidence is not None)
                for review in decisions
                for item in (review[task_id],)
            }
        )
        > 1
    }
    resolved = {}
    if adjudication is not None:
        if adjudication.reviewer_id.strip().casefold() in reviewers:
            raise ValueError("Adjudication needs a different reviewer")
        resolved = _validated_judgments(batch_hash, tasks, catalog, adjudication)
        if not resolved.keys() <= disagreements:
            raise ValueError("Adjudication must address disagreements only")

    payload = {
        "schema_version": "catalog_choice_export.v1",
        "batch_sha256": batch_hash,
        "context": batch.model_dump(mode="json", exclude={"catalog", "tasks"}),
        "reviews": [sub.model_dump(mode="json") for sub in submissions],
        "adjudication": adjudication.model_dump(mode="json") if adjudication else None,
        "groups": [],
        "pairs": [],
    }
    for task_id, task in tasks.items():
        initial = [review.get(task_id) for review in decisions]
        judgment = resolved.get(task_id)
        if all(initial) and task_id not in disagreements:
            judgment = initial[0]
        status = "pending"
        if task_id in disagreements:
            status = "adjudication_required"
        answer = None
        catalog_status = "unverified"
        none_reason = None
        references = []
        exclusions = []
        if judgment:
            status = "unresolved" if judgment.decision == "unresolved" else "completed"
            sources = (
                [(adjudication.reviewer_id, judgment)]
                if task_id in resolved
                else zip((sub.reviewer_id for sub in submissions), initial, strict=True)
            )
            for reviewer_id, source in sources:
                exclusions.append({ref.canonical_id for ref in source.reviewed_exclusions})
                references.extend(
                    {
                        "reviewer_id": reviewer_id,
                        "canonical_id": ref.canonical_id,
                        "query": _field_reference(task.query, ref.query_field),
                        "candidate": _field_reference(catalog[ref.canonical_id], ref.catalog_field),
                    }
                    for ref in (*source.evidence, *source.reviewed_exclusions)
                )
            if status == "completed":
                code = judgment.canonical_id
                answer = code if code in task.training_candidate_ids else "NONE"
                if code is not None:
                    catalog_status = "retrieval_miss" if answer == "NONE" else "present"
                    if answer == "NONE":
                        none_reason = "retrieval_miss"
                elif judgment.catalog_gap_evidence is not None:
                    catalog_status = "absent_confirmed"
                    none_reason = "catalog_gap"
                else:
                    none_reason = "all_excluded"
        candidates = [
            {"canonical_id": code, "rank": rank, "record": catalog[code].record.model_dump()}
            for rank, code in enumerate(task.training_candidate_ids, 1)
        ]
        pair_start = len(payload["pairs"])
        payload["groups"].append(
            {
                "task_id": task_id,
                "query": task.query.record.model_dump(),
                "candidates": candidates,
                "review_candidate_ids": list(task.candidate_ids),
                "review_status": status,
                "catalog_status": catalog_status,
                "verified_canonical_id": judgment.canonical_id if judgment else None,
                "answer": answer,
                "none_reason": none_reason,
                "decisive_review": "adjudication"
                if task_id in resolved
                else ("initial" if judgment else None),
                "evidence_refs": references,
            }
        )
        if answer is not None:
            excluded_ids = set.intersection(*exclusions) if exclusions else set()
            for candidate in candidates:
                code = candidate["canonical_id"]
                if (
                    (len(task.candidate_ids) == 5 and not batch.needs_exclusion_review)
                    or judgment.decision == "none"
                    or code == judgment.canonical_id
                    or code in excluded_ids
                ):
                    payload["pairs"].append(
                        {
                            "task_id": task_id,
                            **candidate,
                            "label": int(code == judgment.canonical_id),
                        }
                    )
        payload["groups"][-1]["training_ready"] = len(payload["pairs"]) - pair_start == 5
        payload["groups"][-1]["pair_projection"] = (
            "verified_catalog_identity"
            if len(task.candidate_ids) == 5 and not batch.needs_exclusion_review
            else "individual_evidence"
        )
    return payload
