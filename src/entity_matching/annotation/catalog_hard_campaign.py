"""Pinned expanded campaign, bounded remaining calls, and selection-aware weak exports."""

import json
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from entity_matching.annotation.catalog_choice import ChoiceBatch, ChoiceTask
from entity_matching.annotation.catalog_choice_run import DB_NAME
from entity_matching.annotation.catalog_choice_teacher import TeacherBatch, TeacherReply
from entity_matching.annotation.catalog_hard_expansion import inspect_remaining
from entity_matching.annotation.contracts import contract_sha256
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import digest_file, encoded, read_only


def build_hard_campaign(base, output, base_policy, hard_policy, config):
    from entity_matching.annotation.catalog_choice_commands import _write_new

    output = Path(output)
    with exclusive_run(Path(base) / "teacher-run"), exclusive_run(output):
        original, remaining, strata, source = inspect_remaining(base, base_policy, config)
        if json.loads((output / "expansion.json").read_bytes()) != source:
            raise ValueError("Expansion source checkpoint changed")
        with closing(read_only(output / "retrieval.sqlite3")) as db:
            if (
                json.loads(db.execute("SELECT payload FROM binding WHERE id=1").fetchone()[0])
                != source
            ):
                raise ValueError("Expansion ledger binding mismatch")
            hits = {
                key: json.loads(value)
                for key, value in db.execute("SELECT task_id,payload FROM hits")
            }
        if hits.keys() != {task.task_id for task in remaining}:
            raise ValueError("Expansion must cover every remaining query")
        catalog = {entry.canonical_id: entry for entry in original.catalog}
        tasks = []
        prefix_changes = 0
        for task in remaining:
            codes = tuple(hit["canonical_id"] for hit in hits[task.task_id])
            if (
                len(codes) != 10
                or len(set(codes)) != 10
                or any(
                    code not in catalog
                    or catalog[code].record.scope_id == task.query.record.scope_id
                    for code in codes
                )
            ):
                raise ValueError("Expanded candidate identity or scope mismatch")
            prefix_changes += codes[:5] != task.candidate_ids
            tasks.append(ChoiceTask(task_id=task.task_id, query=task.query, candidate_ids=codes))
        # Interleave sampled clusters so an interrupted API run still spreads exposure.
        from entity_matching.annotation.catalog_choice_pilot import interleave_strata

        frame = interleave_strata(
            [{"task": task, "stratum": strata[task.task_id]} for task in tasks]
        )
        data = original.model_dump(mode="json", exclude={"tasks"})
        data.update(
            schema_version="catalog_choice_batch.v3",
            candidate_selection_mode="teacher_hard5.v1",
            retrieval_run_id="reverse_top10_teacher_hard5.v1." + source["source_batch_sha256"][:16],
            tasks=[item["task"].model_dump(mode="json") for item in frame],
        )
        batch = ChoiceBatch.model_validate_json(json.dumps(data))
        TeacherBatch(batch, hard_policy)
        if (output / "ready.json").exists():
            existing, manifest = validate_hard_campaign(output, hard_policy)
            if existing != batch:
                raise ValueError("Prepared hard batch changed")
            return manifest
        if any((output / name).exists() for name in ("batch.json", "hard-campaign.json")):
            raise ValueError("Incomplete hard preparation requires a fresh publication")
        _write_new(output / "batch.json", batch.model_dump_json(indent=2) + "\n")
        manifest = {
            "schema_version": "catalog_hard_campaign.v1",
            "source": source,
            "policy_sha256": contract_sha256(hard_policy),
            "batch_sha256": contract_sha256(batch),
            "batch_file": digest_file(output / "batch.json"),
            "retrieval_file": digest_file(output / "retrieval.sqlite3"),
            "tasks": len(tasks),
            "strata": len({json.dumps(strata[task.task_id]) for task in tasks}),
            "old_top5_prefix_changed": prefix_changes,
            "api_calls": 0,
        }
        _write_new(output / "hard-campaign.json", json.dumps(manifest, indent=2) + "\n")
        _write_new(
            output / "ready.json",
            json.dumps(
                {"tasks": len(tasks), "batch_sha256": contract_sha256(batch), "api_calls": 0}
            )
            + "\n",
        )
        return manifest


def validate_hard_campaign(directory, policy):
    root = Path(directory)
    manifest = json.loads((root / "hard-campaign.json").read_bytes())
    batch = ChoiceBatch.model_validate_json((root / "batch.json").read_bytes())
    ready = json.loads((root / "ready.json").read_bytes())
    source = manifest["source"]
    if (
        manifest["schema_version"] != "catalog_hard_campaign.v1"
        or ready
        != {"tasks": len(batch.tasks), "batch_sha256": contract_sha256(batch), "api_calls": 0}
        or manifest["batch_sha256"] != contract_sha256(batch)
        or manifest["batch_file"] != digest_file(root / "batch.json")
        or manifest["retrieval_file"] != digest_file(root / "retrieval.sqlite3")
        or manifest["policy_sha256"] != contract_sha256(policy)
        or source["source_ledger"]
        != digest_file(Path(source["source_directory"]) / "teacher-run" / DB_NAME)
        or source["new_call_budget"] != len(batch.tasks)
        or source["new_call_budget"] + source["source_attempts"] != source["total_call_budget"]
        or not 0 < len(batch.tasks) <= 10000
        or batch.candidate_selection_mode != "teacher_hard5.v1"
    ):
        raise ValueError("Hard campaign binding failed")
    TeacherBatch(batch, policy)
    return batch, manifest


def export_hard_run(
    directory, policy, *, teacher_directory=None, output_directory=None, expected_call_budget=None
):
    root = Path(directory)
    batch, campaign = validate_hard_campaign(root, policy)
    context = TeacherBatch(batch, policy)
    ledger = (Path(teacher_directory) if teacher_directory else root / "teacher-run") / DB_NAME
    expected_budget = len(batch.tasks) if expected_call_budget is None else expected_call_budget
    if not 0 < expected_budget <= len(batch.tasks):
        raise ValueError("Invalid export call budget")
    if not ledger.exists():
        return {"accepted": 0, "training_groups": 0, "training_pairs": 0}
    with closing(read_only(ledger)) as db:
        binding = json.loads(db.execute("SELECT value FROM binding WHERE id=1").fetchone()[0])
        if (
            binding["batch_sha256"] != context.batch_hash
            or binding["policy"] != policy.binding()
            or binding.get("call_budget") != expected_budget
        ):
            raise ValueError("Hard export teacher binding failed")
        counts = dict(db.execute("SELECT status,count(*) FROM attempts GROUP BY status"))
        rows = db.execute(
            "SELECT task_id,reply FROM attempts WHERE status='accepted' ORDER BY rowid"
        ).fetchall()
    destination = Path(output_directory) if output_directory else root
    destination.mkdir(parents=True, exist_ok=True)
    groups = []
    buckets = defaultdict(list)
    review = []
    for task_id, body in rows:
        task = context.tasks[task_id]
        proposal = context.proposal(
            context.request(task_id), TeacherReply.model_validate_json(body), binding["model"]
        )
        selected = proposal["training_candidate_ids"]
        if len(selected) != 5:
            review.append(
                {
                    "task_id": task_id,
                    "reason": "insufficient_distinct_candidates",
                    "proposal": proposal,
                }
            )
            continue
        by_code = {item["canonical_id"]: item for item in proposal["assessments"]}
        candidates = [
            {**context.catalog[code].model_dump(mode="json"), "assessment": by_code[code]}
            for code in selected
        ]
        group = {
            "schema_version": "catalog_hard5_group.v1",
            "task_id": task_id,
            "query": task.query.model_dump(mode="json"),
            "candidates": candidates,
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
        }
        signature = encoded(
            [
                task.query.record.scope_id,
                task.query.fields,
                sorted((code, context.catalog[code].fields) for code in selected),
            ]
        )
        buckets[signature].append(group)
    aliases = []
    for items in buckets.values():
        state_sets = {
            encoded(
                sorted(
                    (row["canonical_id"], row["assessment"]["state"]) for row in group["candidates"]
                )
            )
            for group in items
        }
        if len(state_sets) > 1:
            review.extend(
                {
                    "task_id": item["task_id"],
                    "reason": "conflicting_duplicate_selected_input",
                    "proposal": item["proposal"],
                }
                for item in items
            )
            continue
        groups.append(items[0])
        aliases.extend(
            {
                "task_id": item["task_id"],
                "alias_of": items[0]["task_id"],
                "reason": "duplicate_selected_model_input",
            }
            for item in items[1:]
        )
    pairs = []
    for group in groups:
        for row in group["candidates"]:
            state = row["assessment"]["state"]
            pairs.append(
                {
                    "task_id": group["task_id"],
                    "query": group["query"],
                    "candidate": row,
                    "label": 1 if state == "supported" else 0 if state == "excluded" else None,
                    "label_status": "weak_machine_proposal",
                    "review_status": "pending",
                }
            )
    for name, values in [
        ("training_groups.jsonl", groups),
        ("training_pairs.jsonl", pairs),
        ("review_groups.jsonl", review),
        ("selected_aliases.jsonl", aliases),
    ]:
        partial = destination / (name + ".partial")
        with partial.open("w", encoding="utf-8") as stream:
            for value in values:
                stream.write(json.dumps(value, ensure_ascii=False) + "\n")
        partial.replace(destination / name)
    report = {
        "attempts": counts,
        "accepted": len(rows),
        "training_groups": len(groups),
        "training_pairs": len(pairs),
        "selected_input_aliases": len(aliases),
        "review_groups": len(review),
        "group_decisions": dict(Counter(group["decision"] for group in groups)),
        "groups_with_review_decision": sum(group["decision"] == "REVIEW" for group in groups),
        "pair_states": dict(Counter(row["candidate"]["assessment"]["state"] for row in pairs)),
        "batch_sha256": context.batch_hash,
        "source_attempts": campaign["source"]["source_attempts"],
    }
    (destination / "export-summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
