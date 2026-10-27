"""Fabricated inputs/approvals/decisions; never business labels or live model responses."""

import hashlib
import json

from annotation_fixtures import context_payload, task_payload

from entity_matching.annotation.assisted_contracts import AssistedConfig, AssistedInput


def fake_input():
    guideline = "Fabricated SKU policy. Missing evidence remains unknown."
    context = context_payload()
    context["policy"]["policy_sha256"] = hashlib.sha256(guideline.encode()).hexdigest()
    task = task_payload()
    return AssistedInput.model_validate_json(
        json.dumps(
            {
                "data_kind": "fabricated",
                "context": context,
                "task": task,
                "evidence": [
                    {
                        "reference": proof,
                        "value": None
                        if proof["status"] != "observed"
                        else "Fabricated pen 0.5 mm"
                        if "left" in proof["evidence_id"]
                        else "Fabricated pen 0.7 mm",
                    }
                    for proof in task["evidence"]
                ],
                "guideline": guideline,
                "source_verification_reference": "fabricated-source-check",
            }
        )
    )


def fake_config(**changes):
    return AssistedConfig.model_validate_json(
        json.dumps(
            {
                "version": "fabricated-assisted.v1",
                "provider": "scripted",
                "annotator_model": "fabricated-annotator",
                "agent_model": "fabricated-agent",
                "max_agent_steps": 4,
                "max_tool_calls": 2,
                "max_retries": 0,
                "max_output_tokens": 512,
                "max_request_bytes": 32000,
                "max_total_tokens": 50000,
                "call_timeout_seconds": 30,
                "pair_timeout_seconds": 180,
                "max_cost_usd": "0.5",
                "max_run_cost_usd": "2",
                "input_usd_per_million": "0.3",
                "output_usd_per_million": "1.2",
                "pricing_reference": "fabricated-pricing-not-billing",
                **changes,
            }
        )
    )


def decision(label="unknown", evidence_ids=None):
    return {
        "label": label,
        "reason_codes": [
            {
                "match": "identity_supported",
                "non_match": "identity_conflict",
                "unknown": "insufficient_evidence",
            }[label]
        ],
        "evidence_ids": evidence_ids or ["E1", "E2"],
        "explanation": "Fabricated decision for software verification only.",
    }


def final(label="unknown"):
    return {"action": "final", "decision": decision(label), "tool": None, "evidence_id": None}


def tool(name="get_evidence", evidence_id="E1"):
    return {"action": "tool", "decision": None, "tool": name, "evidence_id": evidence_id}
