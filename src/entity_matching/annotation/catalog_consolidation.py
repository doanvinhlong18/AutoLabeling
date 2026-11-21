"""Consolidate validated weak labels by scoped identity and pin one bounded retry plan."""

import json
from collections import Counter
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.catalog_choice import ChoiceBatch
from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.catalog_choice_teacher import (
    TeacherBatch,
    TeacherPolicy,
    TeacherReply,
)
from entity_matching.catalog.source import digest_file, read_only


def save_json(path, payload):
    path = Path(path)
    partial = path.with_suffix(path.suffix + ".partial")
    partial.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def write_rows(path, rows):
    partial = Path(str(path) + ".partial")
    with partial.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    partial.replace(path)


def consolidate(sources, output, *, expected_queries, plan_name="retry-plan.json"):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    contexts = {}
    latest = {}
    groups = {}
    insufficient = {}
    accepted = set()
    uncertain = set()
    hashes = {}
    source_reports = []
    batch_info = {}
    overlaps = 0
    for source in sources:
        root = Path(source["batch_directory"]).resolve()
        run_root = Path(source["run_directory"]).resolve()
        ledger = run_root / "teacher-run" / DB_NAME
        before = digest_file(ledger)
        with closing(read_only(ledger)) as db:
            if db.execute("pragma quick_check").fetchone()[0] != "ok":
                raise ValueError("Source ledger integrity failed")
            binding = json.loads(db.execute("select value from binding where id=1").fetchone()[0])
            rows = db.execute("select task_id,status,reply from attempts order by rowid").fetchall()
        key = (str(root), json.dumps(binding["policy"], sort_keys=True))
        if key not in contexts:
            batch = ChoiceBatch.model_validate_json((root / "batch.json").read_bytes())
            policy = TeacherPolicy.model_validate(binding["policy"])
            contexts[key] = TeacherBatch(batch, policy)
        context = contexts[key]
        if (
            binding["batch_sha256"] != context.batch_hash
            or binding["policy"] != context.policy.binding()
            or binding["prompt_version"] != context.prompt_version
        ):
            raise ValueError("Source batch/policy/prompt binding mismatch")
        batch_key = context.batch_hash
        batch_info[batch_key] = {
            "batch_directory": str(root),
            "batch_sha256": batch_key,
            "batch_file": digest_file(root / "batch.json"),
            "policy": context.policy.model_dump(mode="json"),
        }
        for task_id, status, body in rows:
            task = context.tasks[task_id]
            record = task.query.record
            query_key = (record.scope_id, record.entity_id)
            if hashes.setdefault(query_key, record.record_sha256) != record.record_sha256:
                raise ValueError("Source identity content changed")
            ref = {
                "batch_sha256": batch_key,
                "task_id": task_id,
                "source_run": source["name"],
                "status": status,
            }
            latest[query_key] = ref
            if status == "in_flight":
                uncertain.add(query_key)
            if status != "accepted":
                continue
            proposal = context.proposal(
                context.request(task_id), TeacherReply.model_validate_json(body), binding["model"]
            )
            accepted.add(query_key)
            selected = proposal.get("training_candidate_ids", list(task.training_candidate_ids))
            if len(selected) != 5:
                insufficient[query_key] = {**ref, "reason": "insufficient_five_candidates"}
                continue
            if query_key in groups:
                overlaps += 1
                continue
            assessments = {r["canonical_id"]: r for r in proposal["assessments"]}
            group = {
                "schema_version": "catalog_consolidated_group.v1",
                "task_id": task_id,
                "query": task.query.model_dump(mode="json"),
                "candidates": [
                    {
                        **context.catalog[code].model_dump(mode="json"),
                        "assessment": assessments[code],
                    }
                    for code in selected
                ],
                "review_candidate_ids": list(task.candidate_ids),
                "proposal": proposal,
                "decision": "REVIEW"
                if proposal["answer"] is None
                else "NONE"
                if proposal["answer"] == "NONE"
                else "SELECT",
                "none_reason": "all_selected_excluded" if proposal["answer"] == "NONE" else None,
                "label_status": "weak_machine_proposal",
                "review_status": "pending",
                "provenance": {
                    **ref,
                    "source_ledger": str(ledger),
                    "selection_mode": context.policy.selection_mode or "fixed_top5",
                    "request_settings": binding.get("request_settings"),
                },
            }
            groups[query_key] = group
        if digest_file(ledger) != before:
            raise ValueError("Source changed during consolidation")
        source_reports.append(
            {
                **source,
                "ledger": before,
                "batch_file": digest_file(root / "batch.json"),
                "attempts": dict(Counter(s for _, s, _ in rows)),
            }
        )
    if len(latest) != expected_queries:
        raise ValueError("Consolidation query population mismatch")
    retry_by_batch = {key: [] for key in batch_info}
    excluded = []
    manual = []
    for key, ref in latest.items():
        if key in groups:
            continue
        if key in uncertain:
            excluded.append({**ref, "reason": "uncertain_delivery_reconcile_before_retry"})
        elif key in insufficient:
            retry_by_batch[insufficient[key]["batch_sha256"]].append(insufficient[key])
        elif ref["status"] in {"provider_error", "invalid_response", "incomplete_response"}:
            retry_by_batch[ref["batch_sha256"]].append({**ref, "reason": ref["status"]})
        else:
            manual.append({**ref, "reason": "manual_investigation"})
    batches = []
    for key, items in retry_by_batch.items():
        if items:
            batches.append(
                {
                    **batch_info[key],
                    "task_ids": [r["task_id"] for r in items],
                    "call_budget": len(items),
                    "reasons": dict(Counter(r["reason"] for r in items)),
                }
            )
    plan = {
        "schema_version": "catalog_consolidated_retry.v1",
        "expected_unique_queries": expected_queries,
        "source_runs": source_reports,
        "batches": batches,
        "call_budget": sum(b["call_budget"] for b in batches),
        "uncertain_excluded": excluded,
        "manual_excluded": manual,
        "max_new_attempts_per_query": 1,
    }
    plan_path = output / plan_name
    if (
        plan_name == "retry-plan.json"
        and plan_path.exists()
        and json.loads(plan_path.read_bytes()) != plan
    ):
        raise ValueError("Pinned consolidated retry plan changed")
    save_json(plan_path, plan)
    input_name = (
        "retry_queries.jsonl" if plan_name == "retry-plan.json" else "remaining_retry_queries.jsonl"
    )
    by_hash = {context.batch_hash: context for context in contexts.values()}

    def retry_inputs():
        for part in batches:
            context = by_hash[part["batch_sha256"]]
            for task_id in part["task_ids"]:
                task, candidates = context.candidate_records(task_id)
                yield {
                    "schema_version": "catalog_retry_input.v1",
                    "batch_sha256": part["batch_sha256"],
                    "task_id": task_id,
                    "query": task.query.model_dump(mode="json"),
                    "candidates": [entry.model_dump(mode="json") for entry in candidates.values()],
                    "input_candidate_count": len(candidates),
                    "label_status": "pending_retry",
                }

    write_rows(output / input_name, retry_inputs())
    pair_states = Counter()
    decisions = Counter(g["decision"] for g in groups.values())

    def pairs():
        for group in groups.values():
            for row in group["candidates"]:
                state = row["assessment"]["state"]
                pair_states[state] += 1
                yield {
                    "task_id": group["task_id"],
                    "query": group["query"],
                    "candidate": row,
                    "label": 1 if state == "supported" else 0 if state == "excluded" else None,
                    "label_status": "weak_machine_proposal",
                    "review_status": "pending",
                    "provenance": group["provenance"],
                }

    write_rows(output / "training_groups.jsonl", groups.values())
    write_rows(output / "training_pairs.jsonl", pairs())
    write_rows(
        output / "review_groups.jsonl",
        (ref for key, ref in insufficient.items() if key not in groups),
    )
    write_rows(output / "uncertain_requests.jsonl", excluded)
    summary = {
        "schema_version": "catalog_consolidated_release.v1",
        "unique_queries": len(latest),
        "accepted_unique_queries": len(accepted),
        "training_groups": len(groups),
        "training_pairs": len(groups) * 5,
        "group_decisions": dict(decisions),
        "pair_states": dict(pair_states),
        "accepted_insufficient_five": len(accepted - groups.keys()),
        "retry_candidates": plan["call_budget"],
        "uncertain_excluded": len(excluded),
        "duplicate_accepted_query_observations": overlaps,
        "human_gold_verified": False,
        "sources": source_reports,
        "files": {
            name: digest_file(output / name)
            for name in [
                "training_groups.jsonl",
                "training_pairs.jsonl",
                "review_groups.jsonl",
                "uncertain_requests.jsonl",
                input_name,
            ]
        },
    }
    save_json(output / "manifest.json", summary)
    return summary, plan
