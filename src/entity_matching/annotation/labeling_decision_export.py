"""V5 machine export only; assisted packets/import are a separate SYS-06 step."""

from collections import Counter
from datetime import datetime
from pathlib import Path

from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_contracts import parse_labeling_result
from entity_matching.annotation.labeling_decision_review import (
    export_decision_packets,
    stored_review_answers,
)
from entity_matching.annotation.labeling_observability import observation_report, stage_report
from entity_matching.annotation.labeling_review import human_review_report
from entity_matching.catalog.source import digest_file
from entity_matching.lexical.pipeline import write_json


def export_source_run(root, batch, config, db, ledger, *, stop_reason=None, workers=None):
    root = Path(root)
    rows = {
        sha: (status, result)
        for sha, status, result in db.execute("SELECT item_sha256,status,result FROM pairs")
    }
    results = [
        parse_labeling_result(rows[contract_sha256(item)][1])
        for item in batch.items
        if rows[contract_sha256(item)][1] is not None
    ]
    completed = [r for r in results if r.execution_status == "complete"]
    stages = stage_report(db, len(batch.items))
    stages["agent"] = {
        "execution_mode": "off_not_requested",
        "entered_pairs": 0,
        "quality_metrics": "NOT_APPLICABLE_REVIEWER_DISABLED",
    }
    usage = ledger.report()
    if usage["agent"]["calls"]:
        raise ValueError("Unexpected Agent dispatch in labeler-only checkpoint")
    created = datetime.fromisoformat(
        db.execute("SELECT value FROM meta WHERE key='created_at'").fetchone()[0]
    )
    pages = export_decision_packets(
        root,
        batch,
        results,
        created_at=created,
        execution_id=config.execution_id or "fixture-unscoped",
        origin_sha256=digest_file(root.parent / "manifest.json")["sha256"],
        server_reviews=stored_review_answers(db),
    )
    report = {
        "schema_version": "candidate_labeling_run_report.v5",
        "protocol": config.protocol,
        "execution_id": config.execution_id,
        "input_pairs": len(batch.items),
        "states": dict(Counter(s for s, _ in rows.values())),
        "execution_counts": dict(Counter(r.execution_status for r in results)),
        "final_labels": dict(Counter(r.chosen_machine_label for r in completed)),
        "failure_reasons": dict(
            Counter(r.error_code for r in results if r.execution_status != "complete")
        ),
        "unknown_causes_model_reported": dict(
            Counter(r.proposal.unknown_cause for r in completed if r.proposal.label == "unknown")
        ),
        "verification_unverified": dict(
            Counter(code for r in completed for code in r.verification.unverified)
        ),
        "semantic_contradictions": dict(
            Counter(code for r in completed for code in r.verification.semantic_contradictions)
        ),
        "verification_warnings": dict(
            Counter(code for r in completed for code in r.verification.warnings)
        ),
        "role_usage": usage,
        "stage_metrics": stages,
        "models": {"llm": config.annotator_model, "agent": None},
        "reviewer_mode": "off",
        "reviewer_calls": 0,
        "decision_policy_sha256": config.decision_policy_sha256,
        "policy_group": config.policy_group,
        "batch_sha256": contract_sha256(batch),
        "stop_reason": stop_reason,
        "workers": workers,
        "timing": observation_report(db),
        "cost_vnd": None,
        "billing": "external_meter_only",
        "label_accuracy": "NOT_EVALUATED_NO_INDEPENDENT_REFERENCE",
        "human_review": human_review_report(db),
        "human_review_status": "separate_human_store_machine_artifacts_immutable",
        "gold_pairs": 0,
        "review_export_status": "V5_ASSISTED_PACKETS_EXPORTED" if pages else "NO_COMPLETED_LABELS",
        "review_pages": pages,
        "end_to_end": {
            "denominator": len(batch.items),
            "labelled": len(completed),
            "not_completed": len(batch.items) - len(completed),
        },
    }
    # Intent/usage records contain hashes, diagnostics and counts, never raw replies.
    cursor = db.execute("SELECT * FROM calls ORDER BY seq")
    calls = [dict(zip([d[0] for d in cursor.description], row, strict=True)) for row in cursor]
    write_json(root / "results.json", [r.model_dump(mode="json") for r in results])
    write_json(root / "calls.json", calls)
    write_json(root / "report.json", report)
    names = ("results.json", "calls.json", "report.json")
    write_json(
        root / "machine_manifest.json",
        {
            "schema_version": "candidate_labeling_machine_export.v5",
            "batch_sha256": contract_sha256(batch),
            "config_sha256": contract_sha256(config),
            "artifacts": {name: digest_file(root / name) for name in names},
        },
    )
    return report
