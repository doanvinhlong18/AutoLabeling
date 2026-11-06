"""Live development transport that keeps the sealed train and pilot inputs usable."""

import argparse
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from entity_matching.annotation import model_provider
from entity_matching.annotation.labeling_job_runtime import atomic_json
from entity_matching.annotation.labeling_pipeline import exclusive_run
from entity_matching.catalog.source import read_only
from entity_matching.development_pilot.benchmark import STAGES, run
from entity_matching.development_pilot.setup import load
from entity_matching.pilot_machine_export import export_resolved

ADAPTER_VERSION = "hhtech_development_messages.v2"
PILOT_TIMEOUT_SECONDS = 120
MAX_CONSECUTIVE_TRANSIENT = 3
MAX_TRANSIENT_PER_LAUNCH = 10
TRANSIENT_KINDS = frozenset(
    {"timeout", "connection_error", "protocol_error", "response_decode", "rate_limit", "overloaded"}
)
TRANSIENT_HTTP = frozenset({408, 429, 500, 502, 503, 504, 529})
FATAL_KINDS = frozenset({"authentication", "billing", "invalid_request", "response_shape"})
ENVELOPE_ERRORS = {
    "authentication_error": "authentication",
    "permission_error": "authentication",
    "billing_error": "billing",
    "insufficient_quota": "billing",
    "rate_limit_error": "rate_limit",
    "invalid_request_error": "invalid_request",
    "overloaded_error": "overloaded",
}


def decode_message(response):
    """Read answer text and account for all provider-reported tokens."""
    try:
        if isinstance(response.get("error"), dict):
            kind = ENVELOPE_ERRORS.get(response["error"].get("type"), "response_shape")
            raise model_provider.ProviderError("Gateway returned an error envelope", kind=kind)
        blocks, model, stop = (response[key] for key in ("content", "model", "stop_reason"))
        if not isinstance(blocks, list) or not isinstance(model, str) or not model:
            raise ValueError("Invalid message")
        parts = []
        for block in blocks:
            kind = block["type"]
            if kind in ("thinking", "redacted_thinking"):
                continue
            if kind != "text" or not isinstance(block["text"], str):
                raise ValueError("Unexpected response block")
            parts.append(block["text"])
        content = "".join(parts)
        if stop == "end_turn" and not content.strip():
            raise ValueError("Missing answer text")
        usage = response.get("usage") or {}
        input_tokens, output_tokens = (usage.get(key) for key in ("input_tokens", "output_tokens"))
        cache = [
            usage.get(key, 0) for key in ("cache_creation_input_tokens", "cache_read_input_tokens")
        ]
        if any(type(n) is not int or n < 0 for n in cache) or any(
            n is not None and (type(n) is not int or n < 0) for n in (input_tokens, output_tokens)
        ):
            raise ValueError("Invalid usage")
        total_input = input_tokens + sum(cache) if input_tokens is not None else None
        return model_provider.ModelReply(
            content=content,
            model=model,
            input_tokens=input_tokens if not any(cache) else None,
            output_tokens=output_tokens if not any(cache) else None,
            finish_reason="stop" if stop == "end_turn" else "incomplete",
            stop_reason=stop if isinstance(stop, str) else None,
            total_input_tokens=total_input,
            reported_output_tokens=output_tokens,
            cache_creation_input_tokens=cache[0],
            cache_read_input_tokens=cache[1],
        )
    except model_provider.ProviderError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError):
        raise model_provider.ProviderError(
            "Gateway response could not be read", kind="response_shape"
        ) from None


class PilotHHTechProvider(model_provider.HHTechProvider):
    def request_payload(self, *, model, system, conversation, max_tokens):
        return {
            "model": model,
            "system": system,
            "messages": conversation,
            "max_tokens": max_tokens,
            "stream": False,
            "thinking": {"type": "disabled"},
        }

    def _complete(self, *, model, messages, max_tokens, timeout, credential_var):
        key = os.environ.get(credential_var, "").strip()
        if not key:
            raise model_provider.ProviderError(
                "Provider credential is unavailable", kind="authentication"
            )
        system, conversation = [], []
        for message in messages:
            role, content = message["role"], message["content"]
            if not isinstance(content, str) or role not in {"system", "user", "assistant"}:
                raise model_provider.ProviderError("Only text messages are supported")
            if role == "system":
                system.append(content)
            else:
                conversation.append(message)
        if not conversation:
            raise model_provider.ProviderError("A conversation is required")
        response = model_provider._http_json(
            self.endpoint,
            self.request_payload(
                model=model,
                system="\n".join(system),
                conversation=conversation,
                max_tokens=max_tokens,
            ),
            max(timeout, PILOT_TIMEOUT_SECONDS),
            extra_headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
        )
        return decode_message(response)


def _progress(stage, complete, total):
    print(f"{stage}: {complete}/{total}", file=sys.stderr, flush=True)


def _last_call(root, stage):
    if stage not in STAGES:
        return None
    path = root / "run" / f"{stage}.sqlite3"
    if not path.is_file():
        return None
    with closing(read_only(path)) as db:
        row = db.execute(
            "SELECT seq,code,http_status,provider_error_kind,stop_reason,"
            "(SELECT COUNT(*) FROM calls WHERE code='accepted') "
            "FROM calls ORDER BY seq DESC LIMIT 1"
        ).fetchone()
    return (
        dict(
            zip(
                (
                    "seq",
                    "code",
                    "http_status",
                    "provider_error_kind",
                    "stop_reason",
                    "accepted_calls",
                ),
                row,
            )
        )
        if row
        else None
    )


def checkpoint_status(root, pair_count):
    stages = {}
    for stage in STAGES:
        path = root / "run" / f"{stage}.sqlite3"
        counts, calls, unfinished = {}, 0, 0
        if path.is_file():
            with closing(read_only(path)) as db:
                db.execute("BEGIN")
                tables = {
                    row[0]
                    for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
                }
                if "results" in tables:
                    counts = dict(
                        db.execute(
                            "SELECT json_extract(result,'$.status'),COUNT(*) FROM results GROUP BY 1"
                        )
                    )
                if "calls" in tables:
                    calls, unfinished = db.execute(
                        "SELECT COUNT(*), COALESCE(SUM(status='dispatch_intent'),0) FROM calls"
                    ).fetchone()
        processed = sum(counts.values())
        stages[stage] = {
            "checkpoint": str(path) if path.is_file() else None,
            "processed": processed,
            "valid_labels": counts.get("complete", 0),
            "remaining": pair_count - processed if stage != "agent" else None,
            "calls": calls,
            "unsettled_intents": unfinished,
            "result_counts": counts,
            "last_call": _last_call(root, stage) if calls else None,
        }
    export_path = root / "run/resolved-machine.json"
    return {
        "status": "checkpoint_status",
        "selected_pairs": pair_count,
        "stages": stages,
        "export": str(export_path) if export_path.is_file() else None,
        "api_calls_this_command": 0,
    }


def _transient(call):
    return (
        call
        and call["code"] == "provider_error"
        and call["provider_error_kind"] not in FATAL_KINDS
        and (
            call["provider_error_kind"] in TRANSIENT_KINDS or call["http_status"] in TRANSIENT_HTTP
        )
    )


def run_resilient(root, items, selection, provider, *, sleep=time.sleep):
    return execute_with_recovery(
        root, lambda: run(root, items, selection, provider, progress=_progress), sleep=sleep
    )


def execute_with_recovery(root, execute, *, sleep=time.sleep):
    """Continue at the next checkpoint after a bounded transient outage."""
    transient = consecutive = 0
    previous_stage = None
    while True:
        watermark = {stage: _last_call(root, stage) or {} for stage in STAGES}
        report = execute()
        if report["status"] != "stopped":
            return report | {"transient_stops_this_launch": transient}
        stage = report["phase"]
        last = _last_call(root, stage)
        prior = watermark[stage]
        if last is None or last["seq"] <= prior.get("seq", 0):
            return report | {"stop_reason": "checkpoint_stop_without_dispatch", "last_call": last}
        if not _transient(last):
            return report | {"stop_reason": "non_transient_failure", "last_call": last}
        if stage != previous_stage or last["accepted_calls"] > prior.get("accepted_calls", 0):
            consecutive = 0
        consecutive += 1
        transient += 1
        previous_stage = stage
        if consecutive >= MAX_CONSECUTIVE_TRANSIENT or transient >= MAX_TRANSIENT_PER_LAUNCH:
            return report | {
                "stop_reason": "provider_circuit_open",
                "last_call": last,
                "transient_stops_this_launch": transient,
                "consecutive_transient_stops": consecutive,
            }
        delay = 2**consecutive
        print(
            f"{stage}: saved transient failure ({last['provider_error_kind']}); "
            f"continuing at the next pair in {delay}s.",
            file=sys.stderr,
            flush=True,
        )
        sleep(delay)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    try:
        launch = json.loads(Path("configs/annotation/development_pilot.v1.json").read_bytes())
        root = Path(launch["output"]).resolve()
        if root.parent != Path("artifacts").resolve() or not root.name.startswith(
            "development-pilot-"
        ):
            raise ValueError("Pilot output must use its separate artifacts directory")
        if not root.is_dir():
            print("Run the offline pilot setup first.", file=sys.stderr)
            return 2
        if args.status:
            _, items, _ = load(root, launch)
            print(json.dumps(checkpoint_status(root, len(items)), ensure_ascii=False, indent=2))
            return 0
        if not all(
            PilotHHTechProvider.role_credential_available(role) for role in ("annotator", "agent")
        ):
            print(
                "Set API_KEY_LLM and API_KEY_AGENT before running the live pilot.", file=sys.stderr
            )
            return 2
        with exclusive_run(root.with_name(root.name + ".lock")):
            _, items, selection = load(root, launch)
            report = run_resilient(root, items, selection, PilotHHTechProvider())
            report["provider_adapter"] = ADAPTER_VERSION
            if report["status"] != "stopped":
                atomic_json(root / "run/report.json", report)
                report["export"] = export_resolved(root, items, selection)
    except KeyboardInterrupt:
        print("Pilot interrupted. Run the same command to resume.", file=sys.stderr)
        return 130
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error):
        print("Pilot validation or storage failed. Check the local checkpoint.", file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "stopped" else 0


if __name__ == "__main__":
    sys.exit(main())
