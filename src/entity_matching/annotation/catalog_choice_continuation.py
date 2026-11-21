"""Preserve paid pilot attempts and budget a separate, disjoint continuation batch."""

import json
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.catalog_choice import ChoiceBatch
from entity_matching.annotation.catalog_choice_provider import DeepSeekTeacherProvider
from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.catalog_choice_teacher import TeacherBatch
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.catalog.source import digest_file, read_only


def inspect_source(directory, policy, target_total):
    root = Path(directory).resolve()
    batch = ChoiceBatch.model_validate_json((root / "batch.json").read_bytes())
    context = TeacherBatch(batch, policy)
    ledger = root / "teacher-run" / DB_NAME
    with closing(read_only(ledger)) as db:
        binding = json.loads(db.execute("SELECT value FROM binding WHERE id=1").fetchone()[0])
        attempted = {row[0] for row in db.execute("SELECT task_id FROM attempts")}
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Source checkpoint is invalid")
    if (
        binding["batch_sha256"] != context.batch_hash
        or binding["prompt_version"] != context.prompt_version
        or binding["policy"] != policy.binding()
        or binding["provider"] != DeepSeekTeacherProvider.name
        or binding["model"] != DeepSeekTeacherProvider.model
        or binding.get("call_budget") != target_total
        or not attempted <= context.tasks.keys()
        or not 0 < len(attempted) < target_total <= 10000
    ):
        raise ValueError("Source checkpoint cannot fund this continuation")
    excluded = {context.tasks[key].query.record.entity_id for key in attempted}
    return (
        batch,
        {
            "source_root": str(root),
            "source_batch_sha256": context.batch_hash,
            "source_ledger_digest": digest_file(ledger),
            "source_attempts": len(attempted),
            "target_total_calls": target_total,
            "new_call_budget": target_total - len(attempted),
        },
        excluded,
    )


def validate_new_batch(batch, original, source_info, excluded):
    if (
        len(batch.tasks) != source_info["new_call_budget"]
        or batch.catalog != original.catalog
        or batch.catalog_snapshot_id != original.catalog_snapshot_id
        or batch.source_snapshot_id != original.source_snapshot_id
        or batch.identity_policy_version != original.identity_policy_version
        or batch.purpose != original.purpose
        or batch.catalog_identity_verified != original.catalog_identity_verified
        or any(task.query.record.entity_id in excluded for task in batch.tasks)
    ):
        raise ValueError("Continuation must have disjoint queries and unchanged source context")


def validate_continuation(directory, policy):
    root = Path(directory)
    campaign = json.loads((root / "continuation.json").read_bytes())
    if campaign.get("schema_version") != "catalog_choice_continuation.v1":
        raise ValueError("Unsupported continuation")
    original, source_info, excluded = inspect_source(
        campaign["source"]["source_root"], policy, campaign["source"]["target_total_calls"]
    )
    if source_info != campaign["source"]:
        raise ValueError("Source checkpoint changed after continuation preparation")
    batch = ChoiceBatch.model_validate_json((root / "batch.json").read_bytes())
    ready = json.loads((root / "ready.json").read_bytes())
    if (
        contract_sha256(batch) != campaign["new_batch_sha256"]
        or ready["batch_sha256"] != campaign["new_batch_sha256"]
        or ready["tasks"] != source_info["new_call_budget"]
        or digest_file(root / "retrieval.json") != campaign["retrieval_digest"]
    ):
        raise ValueError("Continuation artifact binding failed")
    validate_new_batch(batch, original, source_info, excluded)
    return batch, campaign
