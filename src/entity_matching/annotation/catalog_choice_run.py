"""Bounded live teacher runs with one durable attempt per task."""

import json
import sqlite3
import time
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from pathlib import Path

from pydantic import ValidationError

from entity_matching.annotation.catalog_choice_teacher import (
    TeacherBatch,
    TeacherPolicy,
    TeacherReply,
    TeacherValidationError,
)
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.annotation.model_provider import ProviderError

MODEL = "claude-sonnet-5-5"
MAX_OUTPUT_TOKENS = 1200
TIMEOUT = 60
DB_NAME = "catalog-choice-teacher.sqlite3"


def _transient(metrics):
    return metrics.get("error_kind") in {
        "timeout",
        "connection_error",
        "protocol_error",
        "rate_limit",
        "overloaded",
    } or (
        metrics.get("error_kind") == "http_error"
        and metrics.get("http_status")
        in {
            408,
            429,
            500,
            502,
            503,
            504,
        }
    )


def _deferred_row_error(metrics):
    return _transient(metrics) or metrics.get("error_kind") in {
        "response_shape",
        "response_decode",
        "response_too_large",
    }


def _assess_request(context, request, provider, model, max_output_tokens, timeout):
    started = time.monotonic()
    status, body, stop_reason = "accepted", None, None
    metrics = {}
    try:
        result = provider.complete(
            model=model,
            messages=[message.model_dump() for message in request.messages],
            max_tokens=max_output_tokens,
            timeout=timeout,
        )
        metrics.update(
            input_tokens=result.total_input_tokens
            if result.total_input_tokens is not None
            else result.input_tokens,
            output_tokens=result.reported_output_tokens
            if result.reported_output_tokens is not None
            else result.output_tokens,
            cache_read_input_tokens=result.cache_read_input_tokens,
            cache_creation_input_tokens=result.cache_creation_input_tokens,
            response_model=result.response_model or result.model,
            reasoning_tokens=result.reasoning_tokens,
            finish_reason=result.stop_reason or result.finish_reason,
            reasoning_content_present=result.reasoning_content_present,
        )
        reported_output = metrics["output_tokens"]
        metrics["reported_output_exceeds_request"] = (
            reported_output is not None and reported_output > max_output_tokens
        )
        if getattr(provider, "require_no_reasoning", False) and (
            (result.reasoning_tokens or 0) > 0 or result.reasoning_content_present is True
        ):
            stop_reason = "unexpected_reasoning"
        if result.model != model:
            status = stop_reason = "model_mismatch"
        elif result.finish_reason != "stop":
            status = "incomplete_response"
        else:
            response = TeacherReply.model_validate_json(result.content)
            context.proposal(request, response, model)
            body = response.model_dump_json()
    except ProviderError as error:
        status = "provider_error"
        metrics.update(error_kind=error.kind, http_status=error.status_code)
        stop_reason = error.kind
    except ValidationError as error:
        status = "invalid_response"
        metrics["validation_error_types"] = sorted(
            {item["type"] for item in error.errors(include_input=False)}
        )
    except TeacherValidationError as error:
        status = "invalid_response"
        metrics["validation_error_types"] = ["source_or_request_binding"]
        metrics["validation_error_code"] = error.code
    except ValueError:
        status = "invalid_response"
        metrics["validation_error_types"] = ["source_or_request_binding"]
        metrics["validation_error_code"] = "unclassified_binding_failure"
    except Exception as error:  # noqa: BLE001 - Drain the run without exposing provider payloads.
        status = stop_reason = "worker_error"
        metrics["exception_type"] = type(error).__name__
    metrics["elapsed_seconds"] = round(time.monotonic() - started, 3)
    return status, body, metrics, stop_reason


def run_teacher(
    batch,
    policy,
    directory,
    provider,
    *,
    max_calls,
    task_ids=(),
    model=MODEL,
    call_budget=None,
    max_output_tokens=MAX_OUTPUT_TOKENS,
    concurrency=1,
    on_progress=None,
    invalid_window_limit=None,
    invalid_window_size=50,
    validation_after_rowid=0,
    continue_on_label_errors=False,
):
    context = TeacherBatch(batch, policy)
    allowed = set(task_ids)
    if (
        not allowed <= context.tasks.keys()
        or max_calls < 1
        or (call_budget is not None and call_budget < 1)
        or not 256 <= max_output_tokens <= 16384
        or not 1 <= concurrency <= 100
        or type(validation_after_rowid) is not int
        or validation_after_rowid < 0
        or type(continue_on_label_errors) is not bool
        or (
            invalid_window_limit is not None
            and not 1 <= invalid_window_limit <= invalid_window_size
        )
    ):
        raise ValueError("Invalid teacher run selection")
    binding = {
        "batch_sha256": context.batch_hash,
        "prompt_version": context.prompt_version,
        "policy": policy.binding(),
        "provider": provider.name,
        "model": model,
        "max_output_tokens": max_output_tokens,
    }
    if context.rules_hash is not None:
        binding["attribute_rules_sha256"] = context.rules_hash
    if call_budget is not None:
        binding["call_budget"] = call_budget
    if hasattr(provider, "request_binding"):
        binding["request_settings"] = provider.request_binding()
    timeout = getattr(provider, "timeout_seconds", TIMEOUT)
    if timeout != TIMEOUT:
        binding["timeout_seconds"] = timeout
    path = Path(directory) / DB_NAME
    calls = 0
    completed = 0
    run_started = time.monotonic()
    stop_reason = None
    dispatch_after = 0.0
    effective_concurrency = concurrency
    rate_limit_waves = 0
    with exclusive_run(directory), closing(sqlite3.connect(path)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS binding (id INTEGER PRIMARY KEY, value TEXT)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS attempts "
                "(task_id TEXT PRIMARY KEY, status TEXT NOT NULL, reply TEXT, metrics TEXT)"
            )
            db.execute("INSERT OR IGNORE INTO binding VALUES (1, ?)", (json.dumps(binding),))
            if (
                json.loads(db.execute("SELECT value FROM binding WHERE id=1").fetchone()[0])
                != binding
            ):
                raise ValueError("Run is bound to another batch, policy or model")
        attempted = {row[0] for row in db.execute("SELECT task_id FROM attempts")}
        counts = Counter(status for (status,) in db.execute("SELECT status FROM attempts"))
        if (
            validation_after_rowid
            > db.execute("SELECT coalesce(max(rowid),0) FROM attempts").fetchone()[0]
        ):
            raise ValueError("Validation recovery boundary exceeds the durable ledger")
        window = deque(
            (
                row[0]
                for row in db.execute(
                    "SELECT status FROM attempts WHERE status<>'in_flight' AND rowid>? "
                    "ORDER BY rowid DESC LIMIT ?",
                    (validation_after_rowid, invalid_window_size),
                ).fetchall()[::-1]
            ),
            maxlen=invalid_window_size,
        )

        def window_failed():
            return (
                not continue_on_label_errors
                and invalid_window_limit is not None
                and sum(status in {"invalid_response", "incomplete_response"} for status in window)
                >= invalid_window_limit
            )

        if window_failed():
            stop_reason = "invalid_response_window"
        tasks = iter(
            task_id
            for task_id in context.tasks
            if task_id not in attempted and (not allowed or task_id in allowed)
        )
        limit = max_calls
        if call_budget is not None:
            limit = min(limit, max(0, call_budget - len(attempted)))
        exhausted = False
        pending = {}
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            while pending or (not exhausted and not stop_reason and calls < limit):
                if (Path(directory) / "PAUSE_REQUESTED.json").exists():
                    stop_reason = "paused_by_user"
                while (
                    not stop_reason
                    and not exhausted
                    and calls < limit
                    and len(pending) < effective_concurrency
                    and time.monotonic() >= dispatch_after
                ):
                    if (Path(directory) / "PAUSE_REQUESTED.json").exists():
                        stop_reason = "paused_by_user"
                        break
                    task_id = next(tasks, None)
                    if task_id is None:
                        exhausted = True
                        break
                    request = context.request(task_id)
                    # Reserve in the main thread before any billable work starts.
                    with db:
                        db.execute(
                            "INSERT INTO attempts VALUES (?, 'in_flight', NULL, NULL)", (task_id,)
                        )
                    calls += 1
                    counts["in_flight"] += 1
                    future = executor.submit(
                        _assess_request,
                        context,
                        request,
                        provider,
                        model,
                        max_output_tokens,
                        timeout,
                    )
                    pending[future] = task_id
                if not pending:
                    delay = dispatch_after - time.monotonic()
                    if delay > 0 and not stop_reason and not exhausted and calls < limit:
                        if on_progress is not None:
                            on_progress(
                                {
                                    "phase": "cooldown",
                                    "backoff_seconds": round(delay, 1),
                                    "concurrency": concurrency,
                                    "effective_concurrency": effective_concurrency,
                                    "calls_this_run": calls,
                                    "completed_this_run": completed,
                                    "in_flight": 0,
                                    "attempts": dict(counts),
                                    "elapsed_seconds": round(time.monotonic() - run_started, 1),
                                }
                            )
                        try:
                            time.sleep(min(30, delay))
                        except KeyboardInterrupt:
                            stop_reason = "interrupted"
                        continue
                    break
                try:
                    finished, _ = wait(pending, timeout=30, return_when=FIRST_COMPLETED)
                except KeyboardInterrupt:
                    stop_reason = "interrupted"
                    continue
                for future in finished:
                    task_id = pending.pop(future)
                    status, body, metrics, failure = future.result()
                    with db:
                        db.execute(
                            "UPDATE attempts SET status=?, reply=?, metrics=? WHERE task_id=?",
                            (status, body, json.dumps(metrics), task_id),
                        )
                    completed += 1
                    counts["in_flight"] -= 1
                    counts[status] += 1
                    window.append(status)
                    defer_failure = (
                        continue_on_label_errors
                        and status == "provider_error"
                        and _deferred_row_error(metrics)
                    )
                    if defer_failure and (
                        metrics.get("error_kind") == "rate_limit"
                        or metrics.get("http_status") == 429
                    ):
                        if time.monotonic() >= dispatch_after:
                            rate_limit_waves += 1
                            effective_concurrency = max(1, effective_concurrency // 2)
                        delay = min(300, 30 * 2 ** min(rate_limit_waves - 1, 4))
                        dispatch_after = max(dispatch_after, time.monotonic() + delay)
                    if failure and stop_reason is None and not defer_failure:
                        stop_reason = failure
                    if window_failed() and stop_reason is None:
                        stop_reason = "invalid_response_window"
                    if on_progress is not None:
                        on_progress(
                            {
                                "concurrency": concurrency,
                                "effective_concurrency": effective_concurrency,
                                "calls_this_run": calls,
                                "completed_this_run": completed,
                                "in_flight": len(pending),
                                "attempts": {key: value for key, value in counts.items() if value},
                                "elapsed_seconds": round(time.monotonic() - run_started, 1),
                            }
                        )
                if not finished and on_progress is not None:
                    on_progress(
                        {
                            "concurrency": concurrency,
                            "effective_concurrency": effective_concurrency,
                            "calls_this_run": calls,
                            "completed_this_run": completed,
                            "in_flight": len(pending),
                            "attempts": {key: value for key, value in counts.items() if value},
                            "elapsed_seconds": round(time.monotonic() - run_started, 1),
                        }
                    )
        counts = Counter(status for (status,) in db.execute("SELECT status FROM attempts"))
    return {"calls_this_run": calls, "attempts": dict(counts), "stop_reason": stop_reason}


def review_proposals(batch, directory, task_ids=()):
    if batch.purpose == "held_out":
        raise ValueError("Held-out review cannot display machine proposals")
    path = (Path(directory) / DB_NAME).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        binding = json.loads(db.execute("SELECT value FROM binding WHERE id=1").fetchone()[0])
        policy = TeacherPolicy.model_validate(binding["policy"])
        context = TeacherBatch(batch, policy)
        if (
            binding["batch_sha256"] != context.batch_hash
            or binding["prompt_version"] != context.prompt_version
            or binding.get("attribute_rules_sha256") != context.rules_hash
        ):
            raise ValueError("Machine proposals are from another batch or policy")
        rows = db.execute("SELECT task_id, reply FROM attempts WHERE status='accepted'").fetchall()
    return {
        task_id: context.proposal(
            context.request(task_id),
            TeacherReply.model_validate_json(body),
            binding["model"],
        )
        for task_id, body in rows
        if not task_ids or task_id in task_ids
    }


def review_proposals_from_runs(batch, directories, task_ids=()):
    proposals = {}
    for directory in directories:
        for task_id, proposal in review_proposals(batch, directory, task_ids).items():
            if task_id in proposals and proposals[task_id] != proposal:
                raise ValueError("Conflicting machine proposals require an explicit run selection")
            proposals[task_id] = proposal
    return proposals
