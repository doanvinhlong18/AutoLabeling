"""Paired Sonnet runs with a frozen baseline, bounded calls and durable checkpoints."""

import json
import re
import sqlite3
from collections import Counter
from contextlib import closing

from pydantic import ValidationError

from entity_matching.annotation.contracts import VersionedReference, contract_sha256
from entity_matching.annotation.evidence_contracts import EvidenceValidationError, text_sha256
from entity_matching.annotation.labeling_contracts import SourceLabelingConfig
from entity_matching.annotation.labeling_decision_contracts import SourceDecision
from entity_matching.annotation.labeling_decision_policy import (
    DECISION_POLICY_PIN,
    decision_policy_prompt,
    decision_sources,
    load_decision_policy,
    verify_source_decision,
)
from entity_matching.annotation.labeling_decision_runtime import FORMAT
from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.labeling_runtime import CallLedger, StopLabeling, encoded
from entity_matching.catalog.source import digest_file

from .setup import pilot_guideline
from .tools import ToolContext, intervention, normal, tokens

STAGES = ("baseline_1", "baseline_2", "agent")
EXTRA_GATEWAY_INPUT_RESERVE = 4096


def result(proposal=None, status="complete"):
    return {"status": status, "proposal": proposal.model_dump(mode="json") if proposal else None}


def _messages(sources, *, group=None, tool_facts=None, baseline=None):
    data = {
        "evidence": [
            {"id": alias, "status": source.status, "text": source.text}
            for alias, source in sources.items()
        ]
    }
    system = pilot_guideline()
    if tool_facts is not None:
        system = decision_policy_prompt(load_decision_policy(DECISION_POLICY_PIN), group)
        system += (
            "\nReview the unresolved decision with the supplied offline comparisons. "
            "A comparison is a measurement check, not proof of SKU identity. "
            "Use only the evidence provided. Keep unknown when facts are insufficient."
        )
        data.update(baseline=baseline, policy_group=group, comparisons=tool_facts)
    return [
        {"role": "system", "content": system + "\n" + FORMAT},
        {"role": "user", "content": encoded(data)},
    ]


def _dispatch(ledger, item, provider, role, messages):
    try:
        raw = ledger.dispatch(
            contract_sha256(item), role, messages, provider, ledger.config.call_timeout_seconds
        )
        proposal = SourceDecision.model_validate_json(raw)
        verification = verify_source_decision(proposal, item, DECISION_POLICY_PIN)
        if role == "agent" and verification.semantic_contradictions:
            ledger.outcome("source_invalid")
            return result(status="semantic_contradiction"), False
    except ValidationError:
        ledger.outcome("schema_invalid")
        return result(status="schema_invalid"), False
    except EvidenceValidationError:
        ledger.outcome("source_invalid")
        return result(status="source_invalid"), False
    except StopLabeling as stop:
        return result(status=stop.code), stop.halt
    ledger.outcome("accepted")
    return result(proposal), False


def _stage(root, name, manifest_pin, entries, provider, progress):
    entries = tuple(entries)
    if not entries:
        return {}, {"calls": 0}, False
    config = SourceLabelingConfig(
        decision_policy_sha256=DECISION_POLICY_PIN,
        max_calls=len(entries),
        max_total_tokens=5_000_000,
        max_technical_retries=0,
        pair_timeout_seconds=60,
    )
    role = "agent" if name == "agent" else "annotator"
    with closing(sqlite3.connect(root / (name + ".sqlite3"))) as db:
        ledger = CallLedger(db, config, extra_input_reserve_tokens=EXTRA_GATEWAY_INPUT_RESERVE)
        db.execute("CREATE TABLE IF NOT EXISTS binding(pin TEXT PRIMARY KEY)")
        db.execute("CREATE TABLE IF NOT EXISTS results(pair_sha TEXT PRIMARY KEY, result TEXT)")
        saved = db.execute("SELECT pin FROM binding").fetchall()
        if saved and saved != [(manifest_pin,)]:
            raise ValueError("Pilot checkpoint manifest mismatch")
        db.execute("INSERT OR IGNORE INTO binding VALUES (?)", (manifest_pin,))
        db.commit()
        saved = {key: json.loads(raw) for key, raw in db.execute("SELECT * FROM results")}
        attempted = {row[0] for row in db.execute("SELECT item_sha256 FROM calls")}
        eligible = {contract_sha256(item) for item, _ in entries}
        if not (saved.keys() | attempted) <= eligible:
            raise ValueError("Pilot checkpoint scope mismatch")
        progress(name, len(saved), len(entries))
        halt = False
        for item, messages in entries:
            key = contract_sha256(item)
            if key in saved:
                continue
            # Never automatically replay an attempt that may have been billed before an interruption.
            row, halt = (
                (result(status="interrupted_after_intent"), False)
                if key in attempted
                else _dispatch(ledger, item, provider, role, messages)
            )
            saved[key] = row
            db.execute("INSERT INTO results VALUES (?,?)", (key, encoded(row)))
            db.commit()
            if len(saved) % 10 == 0 or len(saved) == len(entries) or halt:
                progress(name, len(saved), len(entries))
            if halt:
                break
        usage = ledger.report()[role]
        usage["provider_seconds"] = db.execute(
            "SELECT COALESCE(SUM(elapsed_seconds), 0) FROM calls"
        ).fetchone()[0]
    return saved, usage, halt


def filtered(sources):
    """Candidate gate used in the experiment; all pairs still receive both baselines."""
    return all(sources[a].status != "observed" for a in ("L1", "R1")) and any(
        len(tokens(sources[a].text)) <= 1 and not re.search(r"\d", sources[a].text)
        for a in ("L0", "R0")
    )


def _rule_and_route(item, baseline, tools):
    sources, comparisons, group = tools.compare(item)
    if filtered(sources):
        return result(status="filtered"), None
    proposal = baseline["proposal"]
    if proposal is None:
        return baseline, None
    rule = intervention(sources, comparisons, group)
    if rule is not None:
        check = verify_source_decision(rule, item, DECISION_POLICY_PIN)
        if not check.semantic_contradictions:
            return result(rule, status="rule"), None
    if proposal["label"] != "unknown":
        return baseline, None
    comparable = [
        value
        for value in comparisons
        if value["attribute"] != "unit"
        or (
            value["relation"] == "equal"
            and len({normal(claim["quote"]) for claim in value["sources"]}) == 2
        )
    ]
    cause = proposal["unknown_cause"]
    can_help = cause in {"policy_unclear", "ambiguous_role", "insufficient_evidence"} and (
        comparable or (group and cause == "policy_unclear")
    )
    messages = (
        _messages(sources, group=group, tool_facts=comparable, baseline=proposal)
        if can_help
        else None
    )
    return baseline, messages


def run(root, items, selection, provider, *, progress=lambda *_: None):
    if any(item.purpose != "development" for item in items):
        raise ValueError("Only development work items are accepted by this benchmark")
    run_root = root / "run"
    run_root.mkdir(exist_ok=True)
    manifest_pin = digest_file(root / "manifest.json")["sha256"]
    keys = [contract_sha256(item) for item in items]
    baseline_entries = [(item, _messages(decision_sources(item))) for item in items]
    baseline, usage_1, halt = _stage(
        run_root, STAGES[0], manifest_pin, baseline_entries, provider, progress
    )
    if halt or len(baseline) != len(items):
        return {
            "status": "stopped",
            "phase": STAGES[0],
            "completed": len(baseline),
            "usage": usage_1,
        }
    replay, usage_2, halt = _stage(
        run_root, STAGES[1], manifest_pin, baseline_entries, provider, progress
    )
    if halt or len(replay) != len(items):
        return {"status": "stopped", "phase": STAGES[1], "completed": len(replay), "usage": usage_2}
    tools = ToolContext(
        VersionedReference(version="pilot.v1", sha256=text_sha256(pilot_guideline()))
    )
    rule, queue = {}, []
    for item, key in zip(items, keys, strict=True):
        rule[key], request = _rule_and_route(item, baseline[key], tools)
        if request is not None:
            queue.append((item, request))
    agent, usage_3, halt = _stage(run_root, STAGES[2], manifest_pin, queue, provider, progress)
    if halt or len(agent) != len(queue):
        return {"status": "stopped", "phase": STAGES[2], "completed": len(agent), "usage": usage_3}
    rows = []
    for key, selected in zip(keys, selection, strict=True):
        advisory = agent.get(key)
        rows.append(
            {
                "pair_id": selected["pair_id"],
                "stratum": selected["stratum"],
                "baseline_1": baseline[key],
                "baseline_2": replay[key],
                "rule_only": rule[key],
                "rule_agent": advisory if advisory and advisory["proposal"] else rule[key],
                "agent_result": advisory,
            }
        )
    summary = {
        "status": "completed",
        "purpose": "development",
        "manifest_sha256": manifest_pin,
        "pairs": len(rows),
        "routed_agent": len(queue),
        "filtered": sum(row["rule_only"]["status"] == "filtered" for row in rows),
        "usage": dict(zip(STAGES, (usage_1, usage_2, usage_3), strict=True)),
        "technical_status_by_stage": {
            stage: dict(Counter(value["status"] for value in stage_rows.values()))
            for stage, stage_rows in zip(STAGES, (baseline, replay, agent), strict=True)
        },
    }
    atomic_json(run_root / "predictions.json", rows)
    summary["predictions"] = digest_file(run_root / "predictions.json")
    atomic_json(run_root / "report.json", summary)
    return summary
