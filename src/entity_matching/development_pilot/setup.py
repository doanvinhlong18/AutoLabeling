"""Immutable pilot preparation and reviewer-specific blind packets."""

import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from entity_matching.annotation.calibration_packets import DisplayEvidence, DisplayRecord
from entity_matching.annotation.contracts import (
    AnnotationContext,
    EvidenceReference,
    ReviewPacket,
    ReviewTask,
    contract_sha256,
)
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_decision_policy import (
    DECISION_POLICY_PIN,
    decision_policy_prompt,
    load_decision_policy,
)
from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.labeling_pipeline import implementation_sha256
from entity_matching.annotation.review_form import render_guideline, render_review_form
from entity_matching.annotation.workset import PreparedWorkItem
from entity_matching.catalog.source import digest_file

from .sampling import ORDER, augment, checked, read_frame, sample

SCHEMA = "development_pilot.v1"
REVIEWERS = ("reviewer-01", "reviewer-02")


def implementation_pin():
    pins = [implementation_sha256()]
    for path in sorted(Path(__file__).parent.glob("*.py")):
        pins.append(text_sha256(path.read_text(encoding="utf-8")))
    return text_sha256(json.dumps(pins))


def pilot_guideline():
    return decision_policy_prompt(load_decision_policy(DECISION_POLICY_PIN))


def task_id(pair_id):
    return "task-" + text_sha256("development-review:" + pair_id)


def packet_for(context, items, reviewer, created_at):
    if context.purpose != "development" or any(item.purpose != "development" for item in items):
        raise ValueError("Only development work items are accepted by this benchmark")
    records = {}
    tasks = []
    for item in items:
        references = []
        for record in (item.pair.left, item.pair.right):
            evidence = tuple(
                DisplayEvidence(
                    reference=EvidenceReference(
                        evidence_id=e.evidence_id,
                        entity_id=record.entity_id,
                        record_sha256=record.record_sha256,
                        field=e.field,
                        status=e.status,
                    ),
                    value=e.text,
                )
                for e in sorted(item.evidence, key=lambda source: source.field)
                if e.record == record
            )
            display = DisplayRecord(record=record, quality_flags=(), evidence=evidence)
            if records.setdefault(record.entity_id, display) != display:
                raise ValueError("Pilot review evidence mismatch")
            references.extend(proof.reference for proof in evidence)
        opaque = task_id(item.pair.pair_id)
        tasks.append(
            ReviewTask(
                task_id=opaque,
                pair=item.pair.model_copy(update={"pair_id": opaque}),
                evidence=tuple(references),
            )
        )
    tasks.sort(key=lambda task: text_sha256(reviewer + ":" + task.task_id))
    packet = ReviewPacket(
        schema_version="annotation_packet.v1",
        packet_id="packet-"
        + text_sha256(reviewer + contract_sha256(context) + created_at.isoformat()),
        context=context,
        review_mode="blind_reference",
        reviewer_id=reviewer,
        created_at=created_at,
        tasks=tuple(tasks),
    )
    return packet, tuple(records.values())


def write_review(root, context, items, reviewer, created_at):
    packet, records = packet_for(context, items, reviewer, created_at)
    root.mkdir()
    atomic_json(root / "packet.json", packet.model_dump(mode="json"))
    (root / "review.html").write_text(render_review_form(packet, records), encoding="utf-8")
    (root / "guideline.html").write_text(render_guideline(pilot_guideline()), encoding="utf-8")
    return packet


def prepare(root, launch):
    quotas = launch["quotas"]
    if launch["schema_version"] != "development_pilot_launch.v1" or quotas != dict(
        zip(ORDER, (150, 60, 75, 75), strict=True)
    ):
        raise ValueError("Unexpected pilot launch contract")
    workset, expansion = (Path(launch[key]).resolve() for key in ("workset", "expansion"))
    if any(
        root.is_relative_to(source) or source.is_relative_to(root)
        for source in (workset, expansion)
    ):
        raise ValueError("Pilot output must be separate from source")
    items, groups, source, expansion_pin = read_frame(workset, launch["workset_pin"], expansion)
    items, channels = augment(items)
    selected, populations = sample(items, channels, groups, quotas, launch["seed"])
    if not selected:
        raise ValueError("Pilot frame is empty")
    selected_items = [items[row["pair_id"]] for row in selected]
    pair = selected_items[0].pair
    guideline = pilot_guideline()
    context = AnnotationContext(
        source_id=source["snapshot_id"],
        source_snapshot=source,
        retrieval={
            "retrieval_version": "development_multichannel_pilot.v1",
            "run_id": "development-pilot-360-v1",
            "manifest_sha256": expansion_pin,
            "candidate_snapshot_id": pair.candidate_snapshot_id,
            "policy_version": pair.retrieval_policy_version,
        },
        task_type="identity_matching",
        matching_scope="cross_company",
        pair_direction="unordered",
        purpose="development",
        policy={
            "policy_version": "sku_decision_policy.v2",
            "policy_sha256": text_sha256(guideline),
            "domain": "material_goods",
            "task_type": "identity_matching",
            "identity_level": "sellable_sku",
            "provisional": False,
            "approved_by": "pilot-operator",
            "approval_reference": "development-protocol.K54",
        },
        protocol={"version": SCHEMA, "sha256": implementation_pin()},
        policy_compatibility_reference="development-protocol.K54",
    )
    partial = root.with_name(root.name + ".partial")
    partial.mkdir(parents=True)
    paths = ["selection.json", "items.json", "context.json"]
    atomic_json(partial / "selection.json", selected)
    atomic_json(partial / "items.json", [item.model_dump(mode="json") for item in selected_items])
    atomic_json(partial / "context.json", context.model_dump(mode="json"))
    created_at = datetime.now(UTC)
    for reviewer in REVIEWERS:
        write_review(partial / reviewer, context, selected_items, reviewer, created_at)
        paths.extend(
            reviewer + "/" + name for name in ("packet.json", "review.html", "guideline.html")
        )
    found = Counter(row["stratum"] for row in selected)
    manifest = {
        "schema_version": SCHEMA,
        "purpose": "development",
        "launch": launch,
        "implementation_sha256": implementation_pin(),
        "source_expansion_sha256": expansion_pin,
        "decision_policy_sha256": DECISION_POLICY_PIN,
        "frame_population": populations,
        "selected": {key: found[key] for key in ORDER},
        "shortfalls": {key: quotas[key] - found[key] for key in ORDER},
        "channel_pairs": dict(Counter(c for values in channels.values() for c in values)),
        "channel_exclusive_pairs": dict(
            Counter(next(iter(v)) for v in channels.values() if len(v) == 1)
        ),
        "artifacts": {name: digest_file(partial / name) for name in paths},
        "held_out_protection": "record_and_known_group_exclusions_identity_overlap_requires_review",
    }
    atomic_json(partial / "manifest.json", manifest)
    os.rename(partial, root)
    return manifest, selected_items, selected


def load(root, launch):
    manifest = json.loads((root / "manifest.json").read_bytes())
    if (
        manifest["schema_version"] != SCHEMA
        or manifest["purpose"] != "development"
        or manifest["launch"] != launch
        or manifest["implementation_sha256"] != implementation_pin()
        or manifest["decision_policy_sha256"] != DECISION_POLICY_PIN
    ):
        raise ValueError("Pilot manifest binding failed")
    for name, digest in manifest["artifacts"].items():
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError("Pilot artifact escapes its output")
        checked(path, digest)
    items = [
        PreparedWorkItem.model_validate_json(json.dumps(row))
        for row in json.loads((root / "items.json").read_bytes())
    ]
    selected = json.loads((root / "selection.json").read_bytes())
    if (
        any(item.purpose != "development" for item in items)
        or [item.pair.pair_id for item in items] != [row["pair_id"] for row in selected]
        or len({item.pair.pair_id for item in items}) != len(items)
    ):
        raise ValueError("Pilot development selection mismatch")
    return manifest, items, selected
