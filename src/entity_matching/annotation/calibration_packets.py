"""Source-backed development calibration packets; no labels or gold publication."""

import hashlib
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from entity_matching.annotation.contracts import (
    AnnotationContext,
    AnnotationContract,
    EvidenceReference,
    PairReference,
    ReviewPacket,
    ReviewTask,
    contract_sha256,
)
from entity_matching.annotation.handoff import HandoffError, inspect_handoff
from entity_matching.annotation.sampling import FramePair, GroupingLink, _groups
from entity_matching.catalog.contracts import BundleRecord, CandidatePair
from entity_matching.catalog.pipeline import code_digest
from entity_matching.catalog.source import digest_file, read_only
from entity_matching.lexical.contracts import ApprovedLabelingPolicy, ScopedRecordReference, Sha256
from entity_matching.lexical.pipeline import LexicalRunError, read_snapshot, verify_run
from entity_matching.schemas import Nonblank


class CalibrationPacketError(ValueError):
    pass


class CalibrationProtocol(AnnotationContract):
    schema_version: Literal["development_calibration_protocol.v1"]
    protocol_version: Nonblank
    approval_scope: Literal["guideline_and_development_calibration_only"]
    approval_reference: Nonblank
    approved_by: Nonblank
    recorded_at: AwareDatetime
    purpose: Literal["development"]
    sample_pairs: int = Field(ge=1, le=50)
    seed: int = Field(ge=0)
    selection: Literal["balanced_rank_unit_strata_hash.v1"]
    reviewer_ids: tuple[Literal["reviewer-01"], Literal["reviewer-02"]]
    baseline_manifest_sha256: Sha256
    retrieval_manifest_sha256: Sha256
    guideline_sha256: Sha256
    policy: ApprovedLabelingPolicy
    policy_compatibility_reference: Nonblank

    @model_validator(mode="after")
    def approval_bindings(self) -> "CalibrationProtocol":
        if (
            self.policy.policy_sha256 != self.guideline_sha256
            or self.policy.approved_by != self.approved_by
            or self.policy.approval_reference != self.approval_reference
        ):
            raise ValueError("Calibration policy must bind the exact guideline and approval")
        return self


class SelectedCalibrationPair(AnnotationContract):
    pair: PairReference
    stratum: Nonblank
    group_sha256: Sha256
    stratum_population: int = Field(ge=1)
    stratum_sample_size: int = Field(ge=1)


class CalibrationPlan(AnnotationContract):
    schema_version: Literal["development_calibration_plan.v1"] = "development_calibration_plan.v1"
    context: AnnotationContext
    protocol_sha256: Sha256
    frame_sha256: Sha256
    grouping_links_sha256: Sha256
    selected: tuple[SelectedCalibrationPair, ...] = Field(min_length=1)
    reserved_development_records: tuple[ScopedRecordReference, ...] = Field(min_length=2)
    reserved_group_sha256s: tuple[Sha256, ...] = Field(min_length=1)
    probability_scope: Literal["conditional_on_calibration_frame_and_stratum"]
    identity_disjointness: Literal["not_established_by_heuristic_grouping"]

    @model_validator(mode="after")
    def calibration_only(self) -> "CalibrationPlan":
        if self.context.purpose != "development":
            raise ValueError("Calibration must remain development-only")
        pairs = [(item.pair.left.entity_id, item.pair.right.entity_id) for item in self.selected]
        if len(set(pairs)) != len(pairs):
            raise ValueError("Calibration cannot repeat a pair")
        reserved = {record.entity_id: record for record in self.reserved_development_records}
        if len(reserved) != len(self.reserved_development_records) or set(
            self.reserved_group_sha256s
        ) != {item.group_sha256 for item in self.selected}:
            raise ValueError("Development reservations must cover exactly the selected groups")
        for item in self.selected:
            if item.stratum_sample_size > item.stratum_population:
                raise ValueError("Calibration stratum quota exceeds its population")
            if any(
                reserved.get(record.entity_id) != record
                for record in (item.pair.left, item.pair.right)
            ):
                raise ValueError("Calibration pair records must be reserved for development")
        return self


class DisplayEvidence(AnnotationContract):
    reference: EvidenceReference
    value: str | None = Field(repr=False)

    @model_validator(mode="after")
    def observed_values_only(self) -> "DisplayEvidence":
        if (self.reference.status == "observed") != (self.value is not None):
            raise ValueError("Only observed evidence may expose a value")
        return self


class DisplayRecord(AnnotationContract):
    record: ScopedRecordReference
    quality_flags: tuple[str, ...]
    evidence: tuple[DisplayEvidence, ...]

    @model_validator(mode="after")
    def references_match_record(self) -> "DisplayRecord":
        if (
            len(self.evidence) != 2
            or {item.reference.field for item in self.evidence} != {"raw.name", "trusted_unit_name"}
            or len({item.reference.evidence_id for item in self.evidence}) != 2
        ):
            raise ValueError("Display records need unique name/unit evidence")
        for item in self.evidence:
            if (
                item.reference.entity_id != self.record.entity_id
                or item.reference.record_sha256 != self.record.record_sha256
            ):
                raise ValueError("Display evidence reference mismatch")
            if item.reference.field == "raw.name" and (
                item.reference.status != "observed" or not item.value or not item.value.strip()
            ):
                raise ValueError("Display records need observed names")
        return self


def _json(value):
    if isinstance(value, AnnotationContract):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _sha(value):
    return hashlib.sha256(_json(value).encode()).hexdigest()


def candidate_reference(pair: CandidatePair) -> PairReference:
    return PairReference(
        pair_id=pair.pair_id,
        candidate_snapshot_id=pair.snapshot_id,
        retrieval_policy_version=pair.policy_version,
        left=ScopedRecordReference(
            entity_id=pair.left_entity_id,
            scope_id=pair.left_scope_id,
            record_sha256=pair.left_record_sha256,
        ),
        right=ScopedRecordReference(
            entity_id=pair.right_entity_id,
            scope_id=pair.right_scope_id,
            record_sha256=pair.right_record_sha256,
        ),
    )


def _select_calibration(context, frame, protocol, *, grouping_links):
    """Select one calibration batch; reserve entire connected components for development."""
    context = AnnotationContext.model_validate_json(context.model_dump_json())
    protocol = CalibrationProtocol.model_validate_json(protocol.model_dump_json())
    if (
        context.purpose != "development"
        or context.policy != protocol.policy
        or context.protocol.sha256 != contract_sha256(protocol)
        or context.protocol.version != protocol.protocol_version
        or context.source_snapshot.manifest_sha256 != protocol.baseline_manifest_sha256
        or context.retrieval.manifest_sha256 != protocol.retrieval_manifest_sha256
        or context.policy_compatibility_reference != protocol.policy_compatibility_reference
    ):
        raise CalibrationPacketError("Calibration context does not match its scoped approval")
    ordered = tuple(
        sorted(
            (FramePair.model_validate_json(item.model_dump_json()) for item in frame),
            key=lambda item: item.pair.pair_id,
        )
    )
    grouping_links = tuple(
        GroupingLink.model_validate_json(link.model_dump_json()) for link in grouping_links
    )
    pairs, records, pair_ids = set(), {}, set()
    for item in ordered:
        pair = item.pair
        key = pair.left.entity_id, pair.right.entity_id
        if (
            key in pairs
            or pair.pair_id in pair_ids
            or pair.candidate_snapshot_id != context.retrieval.candidate_snapshot_id
            or pair.retrieval_policy_version != context.retrieval.policy_version
        ):
            raise CalibrationPacketError("Calibration frame identity drift")
        pairs.add(key)
        pair_ids.add(pair.pair_id)
        for record in (pair.left, pair.right):
            if records.setdefault(record.entity_id, record) != record:
                raise CalibrationPacketError("Calibration record reference drift")
    groups = _groups(ordered, records, grouping_links)
    strata = defaultdict(list)
    for item in ordered:
        strata[item.stratum].append(item)
    if len(ordered) < protocol.sample_pairs:
        raise CalibrationPacketError("Calibration frame cannot satisfy the requested size")
    quotas = Counter()
    stratum_order = sorted(
        strata, key=lambda key: (_sha(["calibration_stratum.v1", protocol.seed, key]), key)
    )
    remaining = protocol.sample_pairs
    while remaining:
        for stratum in stratum_order:
            if remaining and quotas[stratum] < len(strata[stratum]):
                quotas[stratum] += 1
                remaining -= 1
    chosen = []
    for stratum in sorted(strata):
        candidates = sorted(
            strata[stratum],
            key=lambda item: (
                _sha(["calibration_pair.v1", protocol.seed, item.pair.model_dump(mode="json")]),
                item.pair.pair_id,
            ),
        )
        chosen.extend(
            SelectedCalibrationPair(
                pair=item.pair,
                stratum=stratum,
                group_sha256=groups[item.pair.left.entity_id],
                stratum_population=len(candidates),
                stratum_sample_size=quotas[stratum],
            )
            for item in candidates[: quotas[stratum]]
        )
    chosen.sort(key=lambda item: item.pair.pair_id)
    reserved = {item.group_sha256 for item in chosen}
    return CalibrationPlan(
        context=context,
        protocol_sha256=contract_sha256(protocol),
        frame_sha256=_sha([item.model_dump(mode="json") for item in ordered]),
        grouping_links_sha256=_sha(sorted(contract_sha256(link) for link in grouping_links)),
        selected=tuple(chosen),
        reserved_development_records=tuple(
            records[key] for key in sorted(records) if groups[key] in reserved
        ),
        reserved_group_sha256s=tuple(sorted(reserved)),
        probability_scope="conditional_on_calibration_frame_and_stratum",
        identity_disjointness="not_established_by_heuristic_grouping",
    )


def select_calibration(context, frame, protocol, *, grouping_links):
    try:
        return _select_calibration(context, frame, protocol, grouping_links=grouping_links)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise CalibrationPacketError("Calibration sample planning failed") from None


def _source_frame(snapshot, run, context):
    records, lexical_keys, frame = {}, defaultdict(list), []
    with closing(read_only(snapshot / "catalog.sqlite3")) as catalog:
        for line in (run / "candidate_pairs.jsonl").read_bytes().splitlines():
            candidate = CandidatePair.model_validate_json(line)
            pair = candidate_reference(candidate)
            for reference in (pair.left, pair.right):
                if reference.entity_id in records:
                    continue
                row = catalog.execute(
                    "SELECT scope_id,record_sha256,raw_name,trusted_unit_name,flags,evidence,lexical FROM records WHERE entity_id=?",
                    (reference.entity_id,),
                ).fetchone()
                if row is None or row[:2] != (reference.scope_id, reference.record_sha256):
                    raise CalibrationPacketError("Calibration source record mismatch")
                record = BundleRecord(
                    entity_id=reference.entity_id,
                    record_sha256=row[1],
                    name=row[2],
                    trusted_unit_name=row[3],
                    quality_flags=json.loads(row[4]),
                    evidence=json.loads(row[5]),
                )
                proofs = []
                if {item.field for item in record.evidence} != {
                    "raw.name",
                    "trusted_unit_name",
                } or len(record.evidence) != 2:
                    raise CalibrationPacketError("Unsupported source evidence fields")
                for item in record.evidence:
                    expected = record.name if item.field == "raw.name" else record.trusted_unit_name
                    if (
                        item.value != expected
                        or item.record_sha256 != reference.record_sha256
                        or (
                            item.field == "raw.name"
                            and (
                                item.status != "observed"
                                or item.start != 0
                                or item.end != len(record.name)
                            )
                        )
                    ):
                        raise CalibrationPacketError("Source evidence does not replay")
                    proofs.append(
                        DisplayEvidence(
                            reference=EvidenceReference(
                                evidence_id=item.evidence_id,
                                entity_id=reference.entity_id,
                                record_sha256=reference.record_sha256,
                                field=item.field,
                                status=item.status,
                            ),
                            value=item.value,
                        )
                    )
                records[reference.entity_id] = DisplayRecord(
                    record=reference,
                    quality_flags=tuple(record.quality_flags),
                    evidence=tuple(proofs),
                )
                if row[6]:
                    lexical_keys[row[6]].append(reference.entity_id)
            rank = min(item["rank"] for item in candidate.retrieval)
            bucket = (
                "rank1"
                if rank == 1
                else "rank2_10"
                if rank <= 10
                else "rank11_20"
                if rank <= 20
                else "rank21_50"
            )
            trusted = sum(
                any(
                    item.reference.field == "trusted_unit_name"
                    and item.reference.status == "observed"
                    for item in records[reference.entity_id].evidence
                )
                for reference in (pair.left, pair.right)
            )
            frame.append(FramePair(pair=pair, stratum=f"{bucket}_trusted{trusted}"))
    links = tuple(
        GroupingLink(
            basis="exact_lexical_key",
            record_ids=tuple(sorted(values)),
            provenance_sha256=_sha(
                ["source_lexical_key.v1", context.source_snapshot.catalog_sha256, sorted(values)]
            ),
        )
        for values in lexical_keys.values()
        if len(values) > 1
    )
    return tuple(frame), records, links


def _packet(plan, records, reviewer_id, created_at):
    tasks = []
    for item in plan.selected:
        if any(
            records[reference.entity_id].record != reference
            for reference in (item.pair.left, item.pair.right)
        ):
            raise CalibrationPacketError("Packet display record drift")
        proofs = tuple(
            proof.reference
            for reference in (item.pair.left, item.pair.right)
            for proof in records[reference.entity_id].evidence
        )
        tasks.append(
            ReviewTask(
                task_id="task-"
                + _sha([contract_sha256(plan.context), item.pair.model_dump(mode="json")]),
                pair=item.pair,
                evidence=proofs,
            )
        )
    tasks.sort(
        key=lambda task: (_sha(["reviewer_order.v1", reviewer_id, task.task_id]), task.task_id)
    )
    return ReviewPacket(
        schema_version="annotation_packet.v1",
        packet_id="packet-" + _sha([contract_sha256(plan), reviewer_id, created_at.isoformat()]),
        context=plan.context,
        review_mode="blind_reference",
        reviewer_id=reviewer_id,
        created_at=created_at,
        tasks=tuple(tasks),
    )


def _write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(_json(value) + "\n")


def prepare_calibration(
    snapshot_dir: Path,
    run_dir: Path,
    output: Path,
    protocol: CalibrationProtocol,
    *,
    guideline_path: Path,
    created_at: datetime,
) -> dict:
    try:
        from entity_matching.annotation.review_form import render_guideline, render_review_form

        protocol = CalibrationProtocol.model_validate_json(protocol.model_dump_json())
        implementation = code_digest()
        if created_at.tzinfo is None or created_at < protocol.recorded_at:
            raise CalibrationPacketError("Calibration creation time is invalid")
        snapshot, run, output = (
            Path(snapshot_dir).resolve(strict=True),
            Path(run_dir).resolve(strict=True),
            Path(output).resolve(),
        )
        partial = output.with_name(output.name + ".partial")
        if (
            output.exists()
            or partial.exists()
            or output.name.casefold().endswith(".partial")
            or any(
                output == source or source in output.parents or output in source.parents
                for source in (snapshot, run)
            )
        ):
            raise CalibrationPacketError("Calibration output must be fresh and separate")
        guideline = Path(guideline_path).read_bytes()
        if hashlib.sha256(guideline).hexdigest() != protocol.guideline_sha256:
            raise CalibrationPacketError("Approved guideline bytes changed")
        inspect_handoff(snapshot, run)
        source = read_snapshot(snapshot)
        manifest, lock = verify_run(run)
        if (
            source.manifest_sha256 != protocol.baseline_manifest_sha256
            or digest_file(run / "manifest.json")["sha256"] != protocol.retrieval_manifest_sha256
        ):
            raise CalibrationPacketError("Calibration inputs differ from approved scope")
        source_path = snapshot / "source_lock.json"
        baseline_manifest = json.loads((snapshot / "manifest.json").read_bytes())
        if (
            source_path.resolve().parent != snapshot
            or digest_file(source_path) != baseline_manifest["artifacts"]["source_lock.json"]
        ):
            raise CalibrationPacketError("Source identity metadata does not match its lock")
        context = AnnotationContext(
            source_id=json.loads(source_path.read_bytes())["source_id"],
            source_snapshot=source,
            retrieval={
                "retrieval_version": manifest["retrieval_version"],
                "run_id": manifest["run_id"],
                "manifest_sha256": protocol.retrieval_manifest_sha256,
                "candidate_snapshot_id": manifest["snapshot_id"],
                "policy_version": lock.policy_version,
            },
            task_type="identity_matching",
            matching_scope="cross_company",
            pair_direction="unordered",
            purpose="development",
            policy=protocol.policy,
            protocol={"version": protocol.protocol_version, "sha256": contract_sha256(protocol)},
            policy_compatibility_reference=protocol.policy_compatibility_reference,
        )
        frame, records, links = _source_frame(snapshot, run, context)
        plan = select_calibration(context, frame, protocol, grouping_links=links)
        selected_records = {
            reference.entity_id
            for item in plan.selected
            for reference in (item.pair.left, item.pair.right)
        }
        display = tuple(records[key] for key in sorted(selected_records))
        partial.mkdir(parents=True)
        _write(partial / "plan.json", plan)
        registry = {}
        for reviewer in protocol.reviewer_ids:
            packet = _packet(plan, records, reviewer, created_at)
            directory = partial / reviewer
            directory.mkdir()
            _write(directory / "packet.json", packet)
            _write(
                directory / "evidence.json", [record.model_dump(mode="json") for record in display]
            )
            (directory / "review.html").write_text(
                render_review_form(packet, display), encoding="utf-8"
            )
            (directory / "guideline.html").write_text(
                render_guideline(guideline.decode("utf-8")), encoding="utf-8"
            )
            registry[reviewer] = contract_sha256(packet)
        report = {
            "status": "complete",
            "purpose": "development",
            "sample_pairs": len(plan.selected),
            "reviewers": 2,
            "reserved_development_records": len(plan.reserved_development_records),
            "reserved_groups": len(plan.reserved_group_sha256s),
            "stratum_sample_sizes": dict(
                sorted(Counter(item.stratum for item in plan.selected).items())
            ),
            "review_state": "awaiting_human_judgments",
            "labels_created": 0,
            "identity_disjointness": plan.identity_disjointness,
        }
        _write(partial / "report.json", report)
        if (
            read_snapshot(snapshot) != source
            or verify_run(run)[0] != manifest
            or code_digest() != implementation
        ):
            raise CalibrationPacketError("Calibration source changed during preparation")
        artifacts = {
            path.relative_to(partial).as_posix(): digest_file(path)
            for path in sorted(partial.rglob("*"))
            if path.is_file()
        }
        release = {
            "schema_version": "calibration_packet_release.v1",
            "status": "complete",
            "purpose": "development",
            "created_at": created_at.isoformat(),
            "protocol_sha256": contract_sha256(protocol),
            "code_sha256": implementation,
            "baseline_manifest_sha256": protocol.baseline_manifest_sha256,
            "retrieval_manifest_sha256": protocol.retrieval_manifest_sha256,
            "packet_sha256s": registry,
            "artifacts": artifacts,
        }
        _write(partial / "manifest.json", release)
        if output.exists():
            raise CalibrationPacketError("Calibration output already exists")
        os.rename(partial, output)
        return report | {"manifest_sha256": digest_file(output / "manifest.json")["sha256"]}
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error, HandoffError, LexicalRunError):
        raise CalibrationPacketError("Calibration packet preparation failed") from None


def load_calibration_release(
    directory: Path, protocol: CalibrationProtocol, *, expected_manifest_sha256: Sha256
):
    """Coordinator loader: expected manifest digest must come from a trusted checkpoint."""
    try:
        protocol = CalibrationProtocol.model_validate_json(protocol.model_dump_json())
        root = Path(directory).resolve(strict=True)
        manifest_path = root / "manifest.json"
        if (
            root.name.casefold().endswith(".partial")
            or manifest_path.resolve(strict=True).parent != root
            or digest_file(manifest_path)["sha256"] != expected_manifest_sha256
        ):
            raise CalibrationPacketError("Calibration manifest anchor mismatch")
        release = json.loads(manifest_path.read_bytes())
        if (
            release["schema_version"] != "calibration_packet_release.v1"
            or release["status"] != "complete"
            or release["purpose"] != "development"
            or release["protocol_sha256"] != contract_sha256(protocol)
            or release["baseline_manifest_sha256"] != protocol.baseline_manifest_sha256
            or release["retrieval_manifest_sha256"] != protocol.retrieval_manifest_sha256
        ):
            raise CalibrationPacketError("Calibration release scope mismatch")
        expected_files = {"plan.json", "report.json"} | {
            f"{reviewer}/{name}"
            for reviewer in protocol.reviewer_ids
            for name in ("packet.json", "evidence.json", "review.html", "guideline.html")
        }
        if set(release["artifacts"]) != expected_files:
            raise CalibrationPacketError("Calibration artifact inventory mismatch")
        contents = {}
        for name, expected in release["artifacts"].items():
            path = root / name
            if not path.resolve(strict=True).is_relative_to(root) or not path.is_file():
                raise CalibrationPacketError("Calibration artifact digest or confinement failed")
            contents[name] = path.read_bytes()
            if {
                "sha256": hashlib.sha256(contents[name]).hexdigest(),
                "bytes": len(contents[name]),
            } != expected:
                raise CalibrationPacketError("Calibration artifact digest mismatch")
        plan = CalibrationPlan.model_validate_json(contents["plan.json"])
        if (
            plan.protocol_sha256 != contract_sha256(protocol)
            or plan.context.protocol.sha256 != contract_sha256(protocol)
            or plan.context.policy != protocol.policy
            or len(plan.selected) != protocol.sample_pairs
        ):
            raise CalibrationPacketError("Calibration plan scope mismatch")
        packets = []
        for reviewer in protocol.reviewer_ids:
            packet = ReviewPacket.model_validate_json(contents[f"{reviewer}/packet.json"])
            display = [
                DisplayRecord.model_validate_json(_json(item))
                for item in json.loads(contents[f"{reviewer}/evidence.json"])
            ]
            records = {item.record.entity_id: item for item in display}
            if len(records) != len(display):
                raise CalibrationPacketError("Duplicate display records")
            expected = _packet(
                plan, records, reviewer, datetime.fromisoformat(release["created_at"])
            )
            if (
                packet != expected
                or contract_sha256(packet) != release["packet_sha256s"][reviewer]
                or set(records)
                != {
                    reference.entity_id
                    for item in plan.selected
                    for reference in (item.pair.left, item.pair.right)
                }
            ):
                raise CalibrationPacketError("Calibration packet/evidence binding failed")
            packets.append(packet)
        if digest_file(manifest_path)["sha256"] != expected_manifest_sha256:
            raise CalibrationPacketError("Calibration release changed during verification")
        return plan, tuple(packets)
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        raise CalibrationPacketError("Calibration release verification failed") from None
