"""Bounded recovery on unsent queries; failed or uncertain requests are never replayed."""

import json
import time
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from entity_matching.annotation.catalog_choice_run import (
    DB_NAME,
    _deferred_row_error,
    _transient,
    run_teacher,
)
from entity_matching.annotation.contracts import AnnotationContract
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import read_only


class OvernightPolicy(AnnotationContract):
    schema_version: Literal["catalog_choice_overnight.v1"]
    max_recoveries: int = Field(ge=1, le=100)
    max_consecutive_error_waves: int = Field(ge=1, le=10)
    initial_backoff_seconds: int = Field(ge=1, le=300)
    max_backoff_seconds: int = Field(ge=1, le=600)
    invalid_window_size: int = Field(ge=10, le=200)
    invalid_window_limit: int = Field(ge=1, le=200)

    @model_validator(mode="after")
    def check_limits(self):
        if (
            self.initial_backoff_seconds > self.max_backoff_seconds
            or self.invalid_window_limit > self.invalid_window_size
        ):
            raise ValueError("Invalid overnight limits")
        return self


def _attempt_rows(directory, after=0):
    path = Path(directory) / DB_NAME
    if not path.exists():
        return []
    with closing(read_only(path)) as db:
        return db.execute(
            "SELECT rowid,status,metrics FROM attempts WHERE rowid>? ORDER BY rowid", (after,)
        ).fetchall()


def run_overnight(
    batch, policy, directory, provider, *, overnight_policy, sleep=time.sleep, **kwargs
):
    if kwargs.get("call_budget") is None:
        raise ValueError("Overnight mode requires a durable call budget")
    max_calls = kwargs["max_calls"]
    callback = kwargs.get("on_progress")
    total_calls = recoveries = consecutive = 0
    probe = False
    with exclusive_run(Path(directory) / "overnight-supervisor"):
        policy_file = Path(directory) / "overnight-policy.json"
        payload = overnight_policy.model_dump(mode="json")
        if policy_file.exists() and json.loads(policy_file.read_bytes()) != payload:
            raise ValueError("Run is bound to another overnight policy")
        if not policy_file.exists():
            policy_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        while True:
            rows = _attempt_rows(directory)
            previous_row = rows[-1][0] if rows else 0
            previous_calls = total_calls

            def progress(update, previous_calls=previous_calls, probe=probe, recoveries=recoveries):
                if callback is not None:
                    callback(
                        {
                            **update,
                            "calls_this_run": previous_calls + update["calls_this_run"],
                            "completed_this_run": previous_calls + update["completed_this_run"],
                            "phase": update.get("phase", "probe" if probe else "labeling"),
                            "recoveries": recoveries,
                        }
                    )

            settings = {
                **kwargs,
                "max_calls": min(1 if probe else max_calls, max_calls - total_calls),
                "concurrency": 1 if probe else kwargs.get("concurrency", 1),
                "on_progress": progress,
                "invalid_window_size": overnight_policy.invalid_window_size,
                "invalid_window_limit": overnight_policy.invalid_window_limit,
            }
            result = run_teacher(batch, policy, directory, provider, **settings)
            total_calls += result["calls_this_run"]
            result = {**result, "calls_this_run": total_calls, "recoveries": recoveries}
            new_rows = _attempt_rows(directory, previous_row)
            errors = [
                json.loads(metrics) for _, status, metrics in new_rows if status == "provider_error"
            ]
            recoverable = (
                _deferred_row_error if kwargs.get("continue_on_label_errors") else _transient
            )
            fatal = any(
                status in {"worker_error", "model_mismatch"} for _, status, _ in new_rows
            ) or any(not recoverable(metrics) for metrics in errors)
            if fatal:
                return {**result, "stop_reason": "fatal_provider_error"}
            if result["stop_reason"] in {
                "interrupted",
                "invalid_response_window",
                "paused_by_user",
            }:
                return result
            if (
                total_calls >= max_calls
                or sum(result["attempts"].values()) >= kwargs["call_budget"]
                or not new_rows
            ):
                return result
            if result["stop_reason"] is None:
                if not probe:
                    return result
                probe = False
                consecutive = 0
                continue
            if not errors or not all(_transient(metrics) for metrics in errors):
                return result
            accepted = any(status == "accepted" for _, status, _ in new_rows)
            consecutive = 0 if accepted else consecutive + 1
            if consecutive >= overnight_policy.max_consecutive_error_waves:
                return {**result, "stop_reason": "consecutive_provider_errors"}
            if recoveries >= overnight_policy.max_recoveries:
                return {**result, "stop_reason": "recovery_limit"}
            delay = min(
                overnight_policy.initial_backoff_seconds * 2 ** max(0, consecutive - 1),
                overnight_policy.max_backoff_seconds,
            )
            recoveries += 1
            if callback is not None:
                callback(
                    {
                        **result,
                        "phase": "cooldown",
                        "recoveries": recoveries,
                        "backoff_seconds": delay,
                        "in_flight": 0,
                    }
                )
            try:
                sleep(delay)
            except KeyboardInterrupt:
                return {**result, "stop_reason": "interrupted", "recoveries": recoveries}
            probe = not accepted
