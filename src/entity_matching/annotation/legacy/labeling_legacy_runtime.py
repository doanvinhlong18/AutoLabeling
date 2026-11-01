"""Legacy evidence.v1 tool loop; not imported by compact reviewer execution."""

import json
import time

from entity_matching.annotation.attribute_tools import ExtractionCache, compare_quantity_unit
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.evidence_contracts import text_sha256
from entity_matching.annotation.labeling_contracts import (
    AgentTurn,
    LabelingBatch,
    LabelingResult,
    Proposal,
    parse_labeling_config,
)
from entity_matching.annotation.labeling_runtime import (
    AGENT,
    SYSTEM,
    StopLabeling,
    _bind,
    _context,
    encoded,
)


def run_legacy_evidence_pair(
    item, batch, config, provider, ledger, *, cache=None, clock=time.monotonic, started=None
):
    item_sha = contract_sha256(item)
    initial = None
    started = clock() if started is None else started
    retries = 0
    try:
        batch = LabelingBatch.model_validate_json(batch.model_dump_json(warnings="error"))
        config = parse_labeling_config(config.model_dump_json(warnings="error"))
        if (
            provider.name != config.provider
            or (config.provider == "fixture" and batch.data_kind != "fabricated")
            or item not in batch.items
        ):
            raise StopLabeling("execution_binding_invalid", halt=True)
        aliases, facts, rules, payload = _context(item, batch, cache or ExtractionCache())

        def call(role, messages, model_type, *, turn_index=1):
            nonlocal retries
            attempt = 0
            while True:
                remaining = config.pair_timeout_seconds - (clock() - started)
                if remaining <= 0:
                    raise StopLabeling("pair_deadline_exceeded")
                try:
                    attempt += 1
                    raw = ledger.dispatch(
                        item_sha,
                        role,
                        messages,
                        provider,
                        min(config.call_timeout_seconds, remaining),
                        turn_index=turn_index,
                        turn_attempt=attempt,
                        retry_remaining=config.max_technical_retries - retries,
                    )
                    if clock() - started >= config.pair_timeout_seconds:
                        raise StopLabeling("pair_deadline_exceeded")
                    try:
                        return model_type.model_validate_json(raw)
                    except ValueError as error:
                        ledger.diagnostics(error, target="response_schema")
                        ledger.outcome("schema_invalid")
                        raise StopLabeling("schema_invalid") from None
                except StopLabeling as stop:
                    if (
                        stop.code not in {"schema_invalid", "output_truncated"}
                        or retries >= config.max_technical_retries
                    ):
                        ledger.retry_outcome(
                            "retry_budget_exhausted"
                            if stop.code in {"schema_invalid", "output_truncated"}
                            else "not_retryable"
                        )
                        raise
                    ledger.retry_outcome("retry_scheduled")
                    retries += 1
                    messages.append(
                        {
                            "role": "user",
                            "content": encoded(
                                {
                                    "repair_code": stop.code,
                                    "instruction": "Return corrected JSON matching the response schema. Do not invent evidence.",
                                }
                            ),
                        }
                    )

        messages = [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": encoded(payload | {"response_schema": Proposal.model_json_schema()}),
            },
        ]
        proposal = call("annotator", messages, Proposal)
        try:
            initial, initial_report = _bind(proposal, item, batch, aliases, facts, rules)
        except (ValueError, TypeError, KeyError) as error:
            ledger.diagnostics(error, target="analysis_binding")
            ledger.retry_outcome("not_retryable")
            ledger.outcome("source_invalid")
            raise StopLabeling("source_invalid") from None
        ledger.outcome("accepted")
        ledger.retry_outcome("accepted")
        agent_payload = payload | {
            "response_schema": AgentTurn.model_json_schema(),
            "tools": ["get_evidence", "extract_attributes", "compare_quantity_unit"]
            if config.max_tool_calls
            else [],
        }
        if config.agent_mode == "review":
            agent_payload["labeler_proposal"] = json.loads(proposal.model_dump_json())
            agent_payload["controller_flags"] = initial_report.model_dump(mode="json")
        messages = [
            {"role": "system", "content": SYSTEM + AGENT},
            {"role": "user", "content": encoded(agent_payload)},
        ]
        for step in range(config.max_agent_steps):
            tools = step  # Every preceding non-final Agent turn dispatched one tool.
            messages.append(
                {
                    "role": "user",
                    "content": encoded(
                        {
                            "steps_remaining": config.max_agent_steps - step,
                            "tools_remaining": max(0, config.max_tool_calls - tools),
                        }
                    ),
                }
            )
            action = call("agent", messages, AgentTurn, turn_index=step + 1)
            if action.action == "final":
                try:
                    final, report = _bind(action.proposal, item, batch, aliases, facts, rules)
                except (ValueError, TypeError, KeyError) as error:
                    ledger.diagnostics(error, target="analysis_binding")
                    ledger.retry_outcome("not_retryable")
                    ledger.outcome("source_invalid")
                    raise StopLabeling("source_invalid") from None
                ledger.outcome("accepted")
                ledger.retry_outcome("accepted")
                return LabelingResult(
                    item_sha256=item_sha,
                    status="review_ready",
                    reason="complete",
                    initial=initial,
                    agent=final,
                    validation=report,
                    review_action="keep"
                    if initial.decision.label == final.decision.label
                    else "revise",
                ), False
            if tools >= config.max_tool_calls:
                raise StopLabeling("tool_cap")
            if action.tool == "get_evidence":
                if action.evidence_id not in aliases:
                    raise StopLabeling("tool_denied")
                result = next(
                    e for e in payload["evidence"] if e["evidence_id"] == action.evidence_id
                )
            elif action.tool == "extract_attributes":
                result = payload["deterministic_facts"]
            else:
                a, b = ({f.name: f for f in record.facts}.get(action.attribute) for record in facts)
                result = (
                    compare_quantity_unit(a, b, item.evidence, rules).model_dump(mode="json")
                    if a is not None and b is not None
                    else {"relation": "not_comparable", "reason": "unavailable"}
                )
            ledger.outcome("tool_completed")
            ledger.retry_outcome("tool_completed")
            ledger.db.execute(
                "UPDATE calls SET tool_name=?,tool_attribute=?,tool_evidence_alias=?,tool_result_sha256=? WHERE seq=?",
                (
                    action.tool,
                    action.attribute,
                    action.evidence_id,
                    text_sha256(encoded(result)),
                    ledger.last_seq,
                ),
            )
            ledger.db.commit()
            messages.extend(
                [
                    {"role": "assistant", "content": action.model_dump_json()},
                    {
                        "role": "user",
                        "content": encoded({"tool_result": result, "identity_label": False}),
                    },
                ]
            )
        raise StopLabeling("agent_step_cap")
    except StopLabeling as stop:
        return LabelingResult(
            item_sha256=item_sha, status="failed", reason=stop.code, initial=initial
        ), stop.halt
    except (ValueError, TypeError, KeyError, AttributeError):
        return LabelingResult(
            item_sha256=item_sha,
            status="failed",
            reason="source_or_contract_invalid",
            initial=initial,
        ), False
