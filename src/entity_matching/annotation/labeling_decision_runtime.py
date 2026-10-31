"""Labeler-only V5 execution using the existing durable, bounded call ledger."""

import time

from pydantic import ValidationError

from entity_matching.annotation.attribute_tools import ExtractionCache
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import EvidenceValidationError
from entity_matching.annotation.labeling_decision_contracts import (
    SourceDecision,
    SourceLabelingResult,
)
from entity_matching.annotation.labeling_decision_policy import (
    decision_sources,
    validate_decision_batch,
    verify_source_decision,
)
from entity_matching.annotation.labeling_diagnostics import validation_diagnostics
from entity_matching.annotation.labeling_runtime import StopLabeling, _context, encoded

PROMPT_VERSION = "candidate-source-decision.v2"
FORMAT = """Return only JSON, no markdown, explanation, confidence, tools or extra fields.
Keys: label(match/non_match/unknown), reason_code, evidence_ids.
Reasons: match=identity_supported, non_match=identity_conflict,
unknown=insufficient_evidence or evidence_conflict.
Cite L0 and R0; cite L1/R1 only when observed and actually used.
For non_match ONLY add discriminator: [{"source":"L0","role":"mass","quote":"500 g"},
{"source":"R0","role":"mass","quote":"700 g"}]. Quotes must be unique exact source substrings,
left then right with the same semantic role. This example is format only, not evidence.
Allowed roles: brand,product_type,manufacturer_model,material,color,mass,volume,length,width,
thickness,diameter,nominal_diameter,pack_count,per_unit_quantity,formulation_variant,
writing_medium,tip_size,ink_color,thread_system,container_type,sellable_unit,other_identity.
For unknown ONLY add unknown_cause: missing_identity,ambiguous_role,internal_conflict,
policy_unclear,insufficient_evidence. Do not send discriminator for match/unknown.
"""

ERROR_MAP = {
    "pair_call_cap": "budget_exhausted",
    "batch_budget_exhausted": "budget_exhausted",
    "pair_deadline_exceeded": "deadline_exceeded",
    "batch_stopped": "ambiguous_dispatch",
    "incomplete_response": "provider_error",
    "output_too_large": "provider_error",
    "schema_invalid": "schema_invalid",
    "source_invalid": "source_invalid",
    "provider_error": "provider_error",
    "output_truncated": "output_truncated",
    "usage_unavailable_or_invalid": "usage_unavailable_or_invalid",
    "model_mismatch": "model_mismatch",
    "request_too_large": "request_too_large",
    "job_budget_exhausted": "budget_exhausted",
    "job_time_cap": "deadline_exceeded",
    "operator_stop": "ambiguous_dispatch",
}


def run_source_pair(item, batch, config, provider, ledger, *, cache=None, clock=time.monotonic):
    started = clock()
    sha = contract_sha256(item)
    try:
        validate_decision_batch(batch, config)
        if config.reviewer_mode != "off":
            raise ValueError("Advisory runtime is not enabled")
        sources = decision_sources(item)
        # Retain the versioned record cache for controller diagnostics, but never
        # send the extracted inventory or promote it to semantic truth in the prompt.
        _context(item, batch, cache if cache is not None else ExtractionCache())
        messages = [
            {"role": "system", "content": batch.guideline + "\n" + FORMAT},
            {
                "role": "user",
                "content": encoded(
                    {
                        "evidence": [
                            {"id": alias, "status": source.status, "text": source.text}
                            for alias, source in sources.items()
                        ]
                    }
                ),
            },
        ]
        attempt = 0
        while True:
            attempt += 1
            remaining = config.pair_timeout_seconds - (clock() - started)
            if remaining <= 0:
                raise StopLabeling("pair_deadline_exceeded")
            diagnostics = []
            try:
                raw = ledger.dispatch(
                    sha,
                    "annotator",
                    messages,
                    provider,
                    min(config.call_timeout_seconds, remaining),
                    turn_attempt=attempt,
                    retry_remaining=config.max_technical_retries - (attempt - 1),
                )
                if clock() - started >= config.pair_timeout_seconds:
                    ledger.outcome("pair_deadline_exceeded")
                    raise StopLabeling("pair_deadline_exceeded")
                try:
                    proposal = SourceDecision.model_validate_json(raw)
                except ValidationError as error:
                    diagnostics = validation_diagnostics(error)
                    ledger.diagnostics(error, target="source_decision_schema")
                    ledger.outcome("schema_invalid")
                    raise StopLabeling("schema_invalid") from None
                break
            except StopLabeling as stop:
                retryable = stop.code in {"schema_invalid", "output_truncated"}
                if not retryable or attempt > config.max_technical_retries:
                    ledger.retry_outcome("retry_budget_exhausted" if retryable else "not_retryable")
                    raise
                ledger.retry_outcome("retry_scheduled")
                messages.append(
                    {
                        "role": "user",
                        "content": encoded(
                            {
                                "repair_code": stop.code,
                                "field_errors": diagnostics,
                                "instruction": "Correct the JSON shape using supplied evidence only.",
                            }
                        ),
                    }
                )
        try:
            verification = verify_source_decision(proposal, item, config.decision_policy_sha256)
        except EvidenceValidationError as error:
            ledger.diagnostics(error, target="source_decision_binding")
            ledger.outcome("source_invalid")
            ledger.retry_outcome("not_retryable")
            raise StopLabeling("source_invalid") from None
        ledger.outcome("accepted")
        ledger.retry_outcome("accepted")
        return SourceLabelingResult(
            item_sha256=sha,
            execution_status="complete",
            proposal=proposal,
            verification=verification,
            chosen_machine_label=proposal.label,
        ), False
    except StopLabeling as stop:
        return SourceLabelingResult(
            item_sha256=sha,
            execution_status="failed",
            error_code=ERROR_MAP.get(stop.code, "controller_error"),
        ), stop.halt
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        return SourceLabelingResult(
            item_sha256=sha,
            execution_status="failed",
            error_code="controller_error",
        ), True
