"""Publish a completed development pilot's resolved machine labels without a review gate."""

import json
import sys
from collections import Counter
from pathlib import Path

from entity_matching.annotation.labeling_decision_contracts import SourceDecision
from entity_matching.annotation.labeling_decision_policy import (
    DECISION_POLICY_PIN,
    decision_sources,
    verify_source_decision,
)
from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import digest_file
from entity_matching.development_pilot.setup import load


def export_resolved(root, items, selection):
    predictions_path = root / "run/predictions.json"
    report = json.loads((root / "run/report.json").read_bytes())
    manifest_pin = digest_file(root / "manifest.json")["sha256"]
    if (
        report["status"] != "completed"
        or report["purpose"] != "development"
        or report["manifest_sha256"] != manifest_pin
        or report["predictions"] != digest_file(predictions_path)
    ):
        raise ValueError("Pilot must have completed predictions bound to its manifest")
    predictions = json.loads(predictions_path.read_bytes())
    if len(predictions) != len(items) or len(items) != report["pairs"]:
        raise ValueError("Pilot predictions do not cover the complete selection")

    rows, counts = [], Counter()
    record_ids, catalog_ids = {}, {}
    for position, (item, selected, prediction) in enumerate(
        zip(items, selection, predictions, strict=True), start=1
    ):
        if (
            item.purpose != "development"
            or item.pair.pair_id != selected["pair_id"]
            or item.pair.pair_id != prediction["pair_id"]
            or selected["stratum"] != prediction["stratum"]
        ):
            raise ValueError("Pilot prediction scope mismatch")
        final = prediction["rule_agent"]
        proposal = final["proposal"]
        if proposal is None:
            counts["filtered" if final["status"] == "filtered" else "technical_failure"] += 1
            continue
        decision = SourceDecision.model_validate_json(json.dumps(proposal))
        verification = verify_source_decision(decision, item, DECISION_POLICY_PIN)
        counts[decision.label] += 1
        if decision.label == "unknown":
            continue
        label_source = (
            "agent"
            if prediction["agent_result"] == final
            else "rule"
            if final["status"] == "rule"
            else "llm"
        )
        evidence = decision_sources(item)
        sides = {}
        for alias, side in (("L", "left"), ("R", "right")):
            name, unit = (evidence[alias + slot] for slot in ("0", "1"))
            ref = name.record
            sides[side] = {
                "record_id": record_ids.setdefault(ref.entity_id, f"R{len(record_ids) + 1:05d}"),
                "catalog_id": catalog_ids.setdefault(ref.scope_id, f"C{len(catalog_ids) + 1:05d}"),
                "name": name.text,
                "unit": unit.text,
                "unit_status": unit.status,
            }
        rows.append(
            {
                "pair_id": f"P{position:05d}",
                **sides,
                "label": decision.label,
                "label_source": label_source,
                "stratum": selected["stratum"],
                "inclusion_probability": selected["inclusion_probability"],
                "semantic_contradictions": list(verification.semantic_contradictions),
            }
        )
    summary = {
        "status": "machine_export_ready",
        "path": "run/resolved-machine.json",
        "candidates": len(predictions),
        "exported": len(rows),
        "counts": {
            key: counts[key]
            for key in ("match", "non_match", "unknown", "filtered", "technical_failure")
        },
        "api_calls_for_export": 0,
    }
    atomic_json(
        root / summary["path"],
        {
            "metadata": {
                "schema_version": "development_resolved_machine_dataset.v1",
                "purpose": "development",
                "scope": "cross_company_catalog_to_catalog_same_sellable_sku_and_pack",
                "acceptance_basis": "operator_accepts_pipeline_labels_without_blind_review",
                "label_quality_status": "no_human_reference_required_for_this_export",
                "source_manifest_sha256": manifest_pin,
                "source_predictions_sha256": report["predictions"]["sha256"],
                "provider_adapter": report.get("provider_adapter"),
                "decision_policy_sha256": DECISION_POLICY_PIN,
                "counts": summary["counts"],
                "inclusion_probability_scope": "conditional_on_frozen_pilot_sampling_stage_and_frame",
            },
            "records": rows,
        },
    )
    return summary


def main():
    try:
        launch = json.loads(Path("configs/annotation/development_pilot.v1.json").read_bytes())
        root = Path(launch["output"]).resolve(strict=True)
        if root.parent != Path("artifacts").resolve() or not root.name.startswith(
            "development-pilot-"
        ):
            raise ValueError("Pilot export requires its development output directory")
        with exclusive_run(root.with_name(root.name + ".lock")):
            _, items, selection = load(root, launch)
            summary = export_resolved(root, items, selection)
    except (OSError, ValueError, KeyError, TypeError):
        print(
            "Pilot export failed: completed, manifest-bound predictions are required.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
