"""Offline candidate work preparation; no provider execution or human/gold approval."""

import json
import os
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.calibration_packets import candidate_reference
from entity_matching.annotation.contracts import (
    AnnotationContract,
    PairReference,
    Purpose,
    VersionedReference,
    contract_sha256,
)
from entity_matching.annotation.evidence_contracts import EvidenceText, text_sha256
from entity_matching.annotation.reserved_sampling import (
    ReservedFrame,
    ReservedPlan,
    inspect_reserved_plan,
)
from entity_matching.annotation.sampling import (
    FramePair,
    GroupingLink,
    SamplingConfig,
    SamplingError,
)
from entity_matching.catalog.contracts import PairBundle
from entity_matching.catalog.source import digest_file, read_only
from entity_matching.lexical.contracts import ScopedRecordReference
from entity_matching.lexical.expansion import verify_expanded_pool
from entity_matching.lexical.pipeline import artifact_digests, write_json

LANES = {"train": "assisted_review", "development": "blind_reference", "held_out": "blind_test"}


def _report(counts, total, source_pin):
    return {
        "schema_version": "gold_candidate_workset_report.v1",
        "status": "PREPARED_NOT_EXECUTABLE",
        "candidate_pairs": total,
        "selected_by_purpose": dict(counts),
        "review_lanes": LANES,
        "human_reviewed_pairs": 0,
        "gold_pairs": 0,
        "api_calls": 0,
        "source_expansion_manifest_sha256": source_pin,
        "identity_disjointness": "not_established_by_record_and_lexical_grouping",
    }


class PreparedWorkItem(AnnotationContract):
    schema_version: Literal["gold_candidate_work_item.v1"] = "gold_candidate_work_item.v1"
    pair: PairReference = Field(repr=False)
    purpose: Purpose
    review_lane: Literal["assisted_review", "blind_reference", "blind_test"]
    evidence: tuple[EvidenceText, ...] = Field(min_length=4, max_length=4, repr=False)
    execution_status: Literal["blocked_pending_policy_protocol_budget"] = (
        "blocked_pending_policy_protocol_budget"
    )
    release_status: Literal["not_released"] = "not_released"

    @model_validator(mode="after")
    def bindings(self):
        if self.review_lane != LANES[self.purpose]:
            raise ValueError("Review lane differs from purpose")
        records = (self.pair.left, self.pair.right)
        expected = {(r.entity_id, f) for r in records for f in ("raw.name", "trusted_unit_name")}
        if {(e.record.entity_id, e.field) for e in self.evidence} != expected:
            raise ValueError("Work evidence differs from pair")
        if len({e.evidence_id for e in self.evidence}) != 4:
            raise ValueError("Work evidence references repeat")
        for source in self.evidence:
            if source.record not in records or (
                source.field == "raw.name" and source.status != "observed"
            ):
                raise ValueError("Work evidence source binding failed")
        return self


def expansion_frame(expanded, snapshot, reservations, reservation_source):
    """Caller verifies expansion first. Reconcile refs and construct rank/unit strata.

    Exact lexical links are conservative grouping, never positive labels. Returning
    only IDs and hashes prevents persisting raw grouping text into planning config.
    """
    try:
        expanded, snapshot = Path(expanded), Path(snapshot)
        pairs, records, lexical_keys = [], {}, defaultdict(list)
        with closing(read_only(snapshot / "catalog.sqlite3")) as catalog:
            for line in (expanded / "pair_bundles.jsonl").open("rb"):
                bundle = PairBundle.model_validate_json(line)
                pair = candidate_reference(bundle.pair)
                for ref in (pair.left, pair.right):
                    if ref.entity_id in records:
                        if records[ref.entity_id] != ref:
                            raise ValueError
                        continue
                    row = catalog.execute(
                        "SELECT scope_id,record_sha256,lexical FROM records WHERE entity_id=?",
                        (ref.entity_id,),
                    ).fetchone()
                    if row is None or row[:2] != (ref.scope_id, ref.record_sha256):
                        raise ValueError
                    records[ref.entity_id] = ref
                    if row[2]:
                        lexical_keys[row[2]].append(ref.entity_id)
                rank = min(h["rank"] for h in bundle.pair.retrieval)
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
                        e.field == "trusted_unit_name" and e.status == "observed"
                        for e in record.evidence
                    )
                    for record in (bundle.left, bundle.right)
                )
                pairs.append(FramePair(pair=pair, stratum=f"{bucket}_trusted{trusted}"))
        refs = {}
        for raw in reservations:
            ref = ScopedRecordReference.model_validate_json(raw.model_dump_json())
            if records.get(ref.entity_id) != ref:
                raise ValueError
            refs[ref.entity_id] = ref
        frame = ReservedFrame(
            candidate_snapshot_id=pairs[0].pair.candidate_snapshot_id,
            retrieval_policy_version=pairs[0].pair.retrieval_policy_version,
            pairs=tuple(pairs),
            development_reservations=tuple(refs[k] for k in sorted(refs)),
            reservation_source=VersionedReference.model_validate_json(
                reservation_source.model_dump_json()
            ),
        )
        links = tuple(
            sorted(
                (
                    GroupingLink(
                        basis="exact_lexical_key",
                        record_ids=tuple(sorted(values)),
                        provenance_sha256=text_sha256(
                            json.dumps(
                                ["expanded-lexical-group.v1", sorted(values)], ensure_ascii=False
                            )
                        ),
                    )
                    for values in lexical_keys.values()
                    if len(values) > 1
                ),
                key=contract_sha256,
            )
        )
        return frame, links
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise SamplingError("Expanded work frame reconciliation failed") from None


def _work_items(expanded, frame, plan):
    by_id = {a.pair.pair.pair_id: a for a in plan.assignments}
    if len(by_id) != len(frame.pairs):
        raise ValueError
    seen = set()
    with (Path(expanded) / "pair_bundles.jsonl").open("rb") as stream:
        for line in stream:
            bundle = PairBundle.model_validate_json(line)
            pair = candidate_reference(bundle.pair)
            assignment = by_id[pair.pair_id]
            if assignment.pair.pair != pair or pair.pair_id in seen:
                raise ValueError
            seen.add(pair.pair_id)
            if not assignment.selected:
                continue
            evidence = []
            for ref, record in ((pair.left, bundle.left), (pair.right, bundle.right)):
                for source in record.evidence:
                    if source.field not in {"raw.name", "trusted_unit_name"}:
                        raise ValueError
                    expected = (
                        record.name if source.field == "raw.name" else record.trusted_unit_name
                    )
                    if source.record_sha256 != ref.record_sha256 or source.value != expected:
                        raise ValueError
                    evidence.append(
                        EvidenceText(
                            evidence_id=source.evidence_id,
                            record=ref,
                            field=source.field,
                            status=source.status,
                            text=source.value,
                            text_sha256=text_sha256(source.value)
                            if source.value is not None
                            else None,
                        )
                    )
            yield PreparedWorkItem(
                pair=pair,
                purpose=assignment.purpose,
                review_lane=LANES[assignment.purpose],
                evidence=tuple(evidence),
            )
    if set(by_id) != seen:
        raise ValueError


def prepare_workset(
    output,
    expanded,
    snapshot,
    index_run,
    frame,
    plan,
    config,
    *,
    expected_expansion_sha256,
    grouping_links=(),
    expected_pairs=10000,
):
    try:
        output, expanded = Path(output).resolve(), Path(expanded).resolve()
        partial = output.with_name(output.name + ".partial")
        if output.exists() or partial.exists() or output.name.endswith(".partial"):
            raise ValueError
        for source in (expanded, Path(snapshot).resolve(), Path(index_run).resolve()):
            if output == source or source in output.parents or output in source.parents:
                raise ValueError
        verify_expanded_pool(
            expanded, snapshot, index_run, expected_manifest_sha256=expected_expansion_sha256
        )
        inspect_reserved_plan(plan, frame, config, grouping_links=grouping_links)
        if sum(a.selected for a in plan.assignments) != expected_pairs:
            raise ValueError
        output.parent.mkdir(parents=True, exist_ok=True)
        partial.mkdir()
        write_json(partial / "frame.json", frame.model_dump(mode="json"))
        write_json(partial / "plan.json", plan.model_dump(mode="json"))
        write_json(partial / "config.json", config.model_dump(mode="json"))
        write_json(
            partial / "grouping_links.json",
            [link.model_dump(mode="json") for link in grouping_links],
        )
        counts = Counter()
        streams = {purpose: (partial / (purpose + ".jsonl")).open("wb") for purpose in LANES}
        try:
            for item in _work_items(expanded, frame, plan):
                streams[item.purpose].write(item.model_dump_json().encode() + b"\n")
                counts[item.purpose] += 1
        finally:
            for stream in streams.values():
                stream.close()
        if sum(counts.values()) != expected_pairs:
            raise ValueError
        report = _report(counts, expected_pairs, expected_expansion_sha256)
        write_json(partial / "report.json", report)
        write_json(
            partial / "manifest.json",
            {
                "schema_version": "gold_candidate_workset.v1",
                "status": "PREPARED_NOT_EXECUTABLE",
                "source_expansion_manifest_sha256": expected_expansion_sha256,
                "expected_pairs": expected_pairs,
                "artifacts": artifact_digests(partial, excluded=("manifest.json",)),
            },
        )
        pin = digest_file(partial / "manifest.json")["sha256"]
        verify_workset(partial, expanded, snapshot, index_run, expected_manifest_sha256=pin)
        os.rename(partial, output)
        return report | {"manifest_sha256": pin}
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        raise SamplingError("Workset preparation failed; no complete workset published") from None


def verify_workset(directory, expanded, snapshot, index_run, *, expected_manifest_sha256):
    try:
        root = Path(directory).resolve()
        if digest_file(root / "manifest.json")["sha256"] != expected_manifest_sha256:
            raise ValueError
        manifest = json.loads((root / "manifest.json").read_bytes())
        if (
            manifest["schema_version"] != "gold_candidate_workset.v1"
            or manifest["status"] != "PREPARED_NOT_EXECUTABLE"
        ):
            raise ValueError
        required = {
            "frame.json",
            "plan.json",
            "config.json",
            "grouping_links.json",
            "report.json",
            *(p + ".jsonl" for p in LANES),
        }
        if set(manifest["artifacts"]) != required:
            raise ValueError
        for name, expected in manifest["artifacts"].items():
            path = root / name
            if path.resolve().parent != root or digest_file(path) != expected:
                raise ValueError
        verify_expanded_pool(
            expanded,
            snapshot,
            index_run,
            expected_manifest_sha256=manifest["source_expansion_manifest_sha256"],
        )
        frame = ReservedFrame.model_validate_json((root / "frame.json").read_bytes())
        plan = ReservedPlan.model_validate_json((root / "plan.json").read_bytes())
        config = SamplingConfig.model_validate_json((root / "config.json").read_bytes())
        links = tuple(
            GroupingLink.model_validate_json(json.dumps(value))
            for value in json.loads((root / "grouping_links.json").read_bytes())
        )
        expected_frame, expected_links = expansion_frame(
            expanded, snapshot, frame.development_reservations, frame.reservation_source
        )
        if frame != expected_frame or links != expected_links:
            raise ValueError
        inspect_reserved_plan(plan, frame, config, grouping_links=links)
        streams = {purpose: (root / (purpose + ".jsonl")).open("rb") for purpose in LANES}
        counts = Counter()
        try:
            for item in _work_items(expanded, frame, plan):
                stored = PreparedWorkItem.model_validate_json(next(streams[item.purpose]))
                if item != stored:
                    raise ValueError
                counts[item.purpose] += 1
            if any(stream.read().strip() for stream in streams.values()):
                raise ValueError
        finally:
            for stream in streams.values():
                stream.close()
        report = json.loads((root / "report.json").read_bytes())
        if sum(counts.values()) != manifest["expected_pairs"] or report != _report(
            counts, sum(counts.values()), manifest["source_expansion_manifest_sha256"]
        ):
            raise ValueError
        return {
            "status": "PASS_PREPARATION_ONLY",
            "candidate_pairs": sum(counts.values()),
            "selected_by_purpose": dict(counts),
            "api_calls": 0,
            "gold_pairs": 0,
        }
    except (ValueError, TypeError, KeyError, OSError, AttributeError, StopIteration):
        raise SamplingError("Workset verification failed") from None
