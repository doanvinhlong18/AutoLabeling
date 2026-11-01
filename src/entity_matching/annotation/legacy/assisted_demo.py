"""Reproducible fabricated software demonstration; scripted decisions are NOT model quality."""

import hashlib
import json
from pathlib import Path

from entity_matching.annotation.assisted_contracts import (
    AssistedConfig,
    AssistedError,
    AssistedInput,
)
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.legacy.assisted_evaluation import (
    AssistedReference,
    ReferenceJudgment,
)
from entity_matching.annotation.legacy.assisted_io import AssistedBatch, publish_assisted_run
from entity_matching.annotation.model_provider import ScriptedProvider


def _sha(value):
    return hashlib.sha256(value.encode()).hexdigest()


def fabricated_inputs(cases):
    guideline = """Fabricated sellable-SKU policy for a software demonstration only.
Brand/model/size/color/pack distinctions matter when evidence supports them. Missing data
is unknown. Same name or unit alone is not proof of identity. No business approval is implied."""
    context = {
        "source_id": "fabricated-source",
        "source_snapshot": {
            "snapshot_schema": "baseline_snapshot.v1",
            "snapshot_status": "complete",
            "snapshot_id": "fabricated-snapshot",
            "manifest_sha256": "a" * 64,
            "catalog_sha256": "b" * 64,
            "query_selection_sha256": "c" * 64,
        },
        "retrieval": {
            "retrieval_version": "fabricated-lexical.v1",
            "run_id": "fabricated-run",
            "manifest_sha256": "d" * 64,
            "candidate_snapshot_id": "fabricated-candidates",
            "policy_version": "fabricated-policy.v1",
        },
        "task_type": "identity_matching",
        "matching_scope": "cross_company",
        "pair_direction": "unordered",
        "purpose": "development",
        "policy": {
            "policy_version": "fabricated-policy.v1",
            "policy_sha256": _sha(guideline),
            "domain": "material_goods",
            "task_type": "identity_matching",
            "identity_level": "sellable_sku",
            "provisional": False,
            "approved_by": "fabricated-approver",
            "approval_reference": "fabricated-only-not-business",
        },
        "protocol": {"version": "fabricated-assisted.v1", "sha256": "e" * 64},
    }
    items = []
    for index, case in enumerate(cases):
        records, evidence = {}, []
        for side in ("left", "right"):
            suffix = "a" if side == "left" else "b"
            record = {
                "entity_id": f"fabricated-{index:02d}-{suffix}",
                "scope_id": "fabricated-scope-" + suffix,
                "record_sha256": _sha(json.dumps(case[side], sort_keys=True)),
            }
            records[side] = record
            for field in ("raw.name", "trusted_unit_name"):
                value = case[side].get("name" if field == "raw.name" else field)
                evidence.append(
                    {
                        "reference": {
                            "evidence_id": f"fabricated-{index:02d}-{suffix}-{field}",
                            "entity_id": record["entity_id"],
                            "record_sha256": record["record_sha256"],
                            "field": field,
                            "status": "observed" if value is not None else "missing",
                        },
                        "value": value,
                    }
                )
        payload = {
            "data_kind": "fabricated",
            "context": context,
            "task": {
                "task_id": f"fabricated-task-{index:02d}",
                "pair": {
                    "pair_id": f"fabricated-pair-{index:02d}",
                    "candidate_snapshot_id": "fabricated-candidates",
                    "retrieval_policy_version": "fabricated-policy.v1",
                    **records,
                },
                "evidence": [e["reference"] for e in evidence],
            },
            "evidence": evidence,
            "guideline": guideline,
            "source_verification_reference": "fabricated-fixture-bytes-only",
        }
        items.append(AssistedInput.model_validate_json(json.dumps(payload)))
    return tuple(items)


def fabricated_demo(output: Path, cases_path: Path):
    try:
        source = json.loads(cases_path.read_bytes())
        if (
            source["schema_version"] != "fabricated_calibration_cases.v1"
            or source["is_synthetic"] is not True
            or source["purpose"] != "guideline_design_only"
        ):
            raise ValueError("Demo requires explicitly fabricated cases")
        cases = source["cases"]
        inputs = fabricated_inputs(cases)
        config = AssistedConfig.model_validate_json(
            json.dumps(
                {
                    "version": "fabricated-assisted-demo.v1",
                    "provider": "scripted",
                    "annotator_model": "scripted-not-llm",
                    "agent_model": "scripted-not-agent",
                    "max_agent_steps": 4,
                    "max_tool_calls": 2,
                    "max_retries": 0,
                    "max_output_tokens": 512,
                    "max_request_bytes": 32000,
                    "max_total_tokens": 50000,
                    "call_timeout_seconds": 30,
                    "pair_timeout_seconds": 180,
                    "max_cost_usd": "0.02",
                    "max_run_cost_usd": "1",
                    "input_usd_per_million": "0.30",
                    "output_usd_per_million": "1.20",
                    "pricing_reference": "fabricated-token-replay-at-configured-rates-not-billed",
                }
            )
        )
        responses = []
        for index, (case, item) in enumerate(zip(cases, inputs, strict=True)):
            truth = case["expected_label"]
            initial = "unknown" if index == 0 else "match" if index == 6 else truth
            reviewed = "non_match" if index == 1 else "unknown" if index == 7 else truth
            aliases = [
                key for key, proof in item.aliases().items() if proof.reference.field == "raw.name"
            ]

            def proposal(label, aliases=aliases):
                return {
                    "label": label,
                    "reason_codes": [
                        {
                            "match": "identity_supported",
                            "non_match": "identity_conflict",
                            "unknown": "insufficient_evidence",
                        }[label]
                    ],
                    "evidence_ids": aliases,
                    "explanation": "Nhãn theo kịch bản giả để kiểm phần mềm; không phải model thật.",
                }

            responses.append(proposal(initial))
            if index % 4 == 0:
                responses.append(
                    {
                        "action": "tool",
                        "tool": "get_evidence",
                        "evidence_id": aliases[0],
                        "decision": None,
                    }
                )
            responses.append(
                {
                    "action": "final",
                    "tool": None,
                    "evidence_id": None,
                    "decision": proposal(reviewed),
                }
            )
        reference = AssistedReference(
            purpose="development",
            origin="fabricated_expected",
            context_sha256=contract_sha256(inputs[0].context),
            provenance_reference="fabricated-cases-not-independent-model-evaluation",
            judgments=tuple(
                ReferenceJudgment(input_sha256=contract_sha256(item), label=case["expected_label"])
                for item, case in zip(inputs, cases, strict=True)
            ),
        )
        return publish_assisted_run(
            output,
            AssistedBatch(inputs=inputs),
            config,
            ScriptedProvider(responses),
            reference=reference,
        )
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        raise AssistedError("Fabricated assisted demonstration failed") from None
