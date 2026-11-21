"""Pin a single retry pass to completed source attempts; uncertain outcomes stay excluded."""

import json
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.catalog_choice_teacher import TeacherBatch
from entity_matching.annotation.catalog_hard_campaign import validate_hard_campaign
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import digest_file, read_only

ELIGIBLE = frozenset({"provider_error", "incomplete_response", "invalid_response"})


def prepare_retry(parent, directory, policy):
    parent, directory = Path(parent).resolve(), Path(directory).resolve()
    if parent == directory:
        raise ValueError("Retry output must be separate")
    with exclusive_run(parent / "recovery-supervisor"), exclusive_run(parent / "teacher-run"):
        batch, campaign = validate_hard_campaign(parent, policy)
        context = TeacherBatch(batch, policy)
        source = parent / "teacher-run" / DB_NAME
        with closing(read_only(source)) as db:
            if db.execute("pragma quick_check").fetchone()[0] != "ok":
                raise ValueError("Source ledger failed verification")
            binding = json.loads(db.execute("select value from binding where id=1").fetchone()[0])
            rows = db.execute("select task_id,status from attempts order by rowid").fetchall()
        if (
            binding["batch_sha256"] != context.batch_hash
            or binding["policy"] != policy.binding()
            or binding.get("prompt_version") != context.prompt_version
            or binding.get("call_budget") != len(batch.tasks)
            or {task for task, _ in rows} != set(context.tasks)
        ):
            raise ValueError("Retry requires a completed, bound source pass")
        tasks = [task for task, status in rows if status in ELIGIBLE]
        if not tasks:
            raise ValueError("No eligible retry tasks")
        plan = {
            "schema_version": "catalog_choice_retry.v1",
            "pass_number": 2,
            "parent_directory": str(parent),
            "batch_sha256": context.batch_hash,
            "source_ledger": digest_file(source),
            "source_binding": binding,
            "retry_task_ids": tasks,
            "excluded_uncertain_ids": [task for task, status in rows if status == "in_flight"],
            "call_budget": len(tasks),
            "max_attempts_per_task_in_this_pass": 1,
            "source_campaign_sha256": campaign["batch_sha256"],
        }
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "retry-plan.json"
        with exclusive_run(directory / "prepare"):
            if path.exists():
                if json.loads(path.read_bytes()) != plan:
                    raise ValueError("Retry plan or source ledger changed")
            else:
                partial = path.with_suffix(".json.partial")
                partial.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
                partial.replace(path)
        return batch, plan


def prepare_continuation(parent, directory, base_plan, request_settings):
    """Change transport only for never-sent tasks, retaining the existing pass budget."""
    parent, directory = Path(parent).resolve(), Path(directory).resolve()
    if parent == directory:
        raise ValueError("Continuation output must be separate")
    source = parent / "teacher-run" / DB_NAME
    with exclusive_run(parent / "recovery-supervisor"), exclusive_run(parent / "teacher-run"):
        with closing(read_only(source)) as db:
            binding = json.loads(db.execute("select value from binding where id=1").fetchone()[0])
            attempted = {r[0] for r in db.execute("select task_id from attempts")}
        expected = {**base_plan["source_binding"], "call_budget": base_plan["call_budget"]}
        if binding != expected or not attempted <= set(base_plan["retry_task_ids"]):
            raise ValueError("Continuation source binding or tasks mismatch")
        tasks = [task for task in base_plan["retry_task_ids"] if task not in attempted]
        if not tasks:
            raise ValueError("No never-sent queries remain")
        plan = {
            **base_plan,
            "schema_version": "catalog_choice_retry_continuation.v1",
            "continuation_source_directory": str(parent),
            "continuation_source_ledger": digest_file(source),
            "prior_pass_attempts": len(attempted),
            "combined_pass_call_budget": base_plan["call_budget"],
            "source_binding": {**base_plan["source_binding"], "request_settings": request_settings},
            "retry_task_ids": tasks,
            "call_budget": len(tasks),
        }
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "retry-plan.json"
        if path.exists() and json.loads(path.read_bytes()) != plan:
            raise ValueError("Continuation source or plan changed")
        if not path.exists():
            path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        return plan
