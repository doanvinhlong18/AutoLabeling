"""HHtech DeepSeek transport with the validated decision contract from the probe."""

import time

from pydantic import ValidationError

from entity_matching.annotation.evidence_contracts import EvidenceValidationError
from entity_matching.annotation.labeling_decision_contracts import SourceDecision
from entity_matching.annotation.labeling_decision_policy import (
    DECISION_POLICY_PIN,
    decision_sources,
    verify_source_decision,
)
from entity_matching.annotation.model_provider import ProviderError, _http_json
from entity_matching.development_pilot.benchmark import _messages

MODEL = "deepseek-v4.1-flash"
ENDPOINT = "https://hhtechapi.net/v1/chat/completions"
OUTPUT_LIMIT = 512
TIMEOUT_SECONDS = 120


def payload(item):
    return {
        "model": MODEL,
        "messages": _messages(decision_sources(item)),
        "max_tokens": OUTPUT_LIMIT,
        "stream": False,
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
    }


def nonnegative(value):
    return value if type(value) is int and value >= 0 else None


def parse_reply(response, item):
    result = {"status": "response_shape", "proposal": None}
    try:
        model = response["model"]
        if model not in (MODEL, "deepseek-v4.1-flash-0910"):
            return result | {"status": "model_mismatch"}
        usage = response.get("usage") or {}
        cached = nonnegative(usage.get("prompt_cache_hit_tokens"))
        if cached is None and isinstance(usage.get("prompt_tokens_details"), dict):
            cached = nonnegative(usage["prompt_tokens_details"].get("cached_tokens"))
        result.update(
            model=model,
            input_tokens=nonnegative(usage.get("prompt_tokens")),
            output_tokens=nonnegative(usage.get("completion_tokens")),
            cache_read_tokens=cached,
        )
        choice = response["choices"][0]
        finish = choice["finish_reason"]
        result["finish_reason"] = (
            finish if finish in ("stop", "length", "content_filter", "tool_calls") else "other"
        )
        if finish != "stop":
            return result | {"status": "incomplete_response"}
        proposal = SourceDecision.model_validate_json(choice["message"]["content"])
        verified = verify_source_decision(proposal, item, DECISION_POLICY_PIN)
        if verified.semantic_contradictions:
            return result | {"status": "semantic_contradiction"}
        return result | {"status": "accepted", "proposal": proposal.model_dump(mode="json")}
    except ValidationError:
        return result | {"status": "schema_invalid"}
    except EvidenceValidationError:
        return result | {"status": "source_invalid"}
    except (IndexError, KeyError, TypeError, AttributeError):
        return result


def request(item, request_payload, key):
    start = time.monotonic()
    try:
        reply = _http_json(ENDPOINT, request_payload, TIMEOUT_SECONDS, key=key)
        result = parse_reply(reply, item)
    except ProviderError as error:
        result = {
            "status": "provider_error",
            "proposal": None,
            "error_kind": error.kind,
            "http_status": error.status_code,
        }
    return result | {"elapsed_seconds": round(time.monotonic() - start, 3)}
