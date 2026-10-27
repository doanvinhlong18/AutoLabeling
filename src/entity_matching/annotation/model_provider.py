"""Minimal JSON providers. Fixed remote host or loopback only; no raw diagnostics."""

import json
import os
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException

from entity_matching.annotation.assisted_contracts import AssistedError


@dataclass(frozen=True)
class ModelReply:
    content: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str = "stop"


class ProviderError(AssistedError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProviderError("Provider redirects are not allowed")


def _http_json(url, payload, timeout, *, key=None):
    headers = {"Content-Type": "application/json"}
    if key is not None:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode(), headers=headers, method="POST"
    )
    # Do not inherit a proxy that might forward API credentials or business payloads.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(1024 * 1024 + 1)
            if len(body) > 1024 * 1024:
                raise ProviderError("Provider response exceeds the limit")
        return json.loads(body)
    except (ValueError, TypeError, OSError, HTTPException):
        raise ProviderError("Model request failed") from None


class DeepSeekProvider:
    name = "deepseek"

    def complete(self, *, model, messages, max_tokens, timeout):
        # Key is read only when explicitly running this provider, never logged or persisted.
        key = os.environ.get("DEEPSEEK_API_KEY")
        if not key:
            raise ProviderError("Provider credential is unavailable")
        if model not in {"deepseek-flash", "deepseek-v4-pro"}:
            raise ProviderError("Provider model is not allowlisted")
        try:
            response = _http_json(
                "https://api.deepseek.com/chat/completions",
                {
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "thinking": {"type": "disabled"},
                    "temperature": 0,
                    "stream": False,
                    "response_format": {"type": "json_object"},
                },
                timeout,
                key=key,
            )
            choice = response["choices"][0]
            usage = response.get("usage") or {}
            return ModelReply(
                choice["message"]["content"],
                response["model"],
                usage.get("prompt_tokens"),
                usage.get("completion_tokens"),
                choice["finish_reason"],
            )
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError):
            raise ProviderError("Model response could not be read") from None


class OllamaProvider:
    name = "ollama"

    def complete(self, *, model, messages, max_tokens, timeout):
        if ":cloud" in model or model.endswith("-cloud"):
            raise ProviderError("Local provider cannot use cloud models")
        try:
            response = _http_json(
                "http://127.0.0.1:11434/api/chat",
                {
                    "model": model,
                    "messages": messages,
                    "format": "json",
                    "stream": False,
                    "think": False,
                    "options": {"num_predict": max_tokens, "temperature": 0},
                },
                timeout,
            )
            return ModelReply(
                response["message"]["content"],
                response["model"],
                response.get("prompt_eval_count"),
                response.get("eval_count"),
                response.get("done_reason", "unknown") if response.get("done") else "incomplete",
            )
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError):
            raise ProviderError("Local model response could not be read") from None


class ScriptedProvider:
    """Fabricated replay, not a model. Real inputs are blocked by the controller."""

    name = "scripted"

    def __init__(self, responses):
        self._responses = iter(responses)
        self.requests = []

    def complete(self, *, model, messages, max_tokens, timeout):
        self.requests.append({"model": model, "messages": messages, "max_tokens": max_tokens})
        try:
            response = next(self._responses)
        except StopIteration:
            raise ProviderError("Fabricated replay is exhausted") from None
        if isinstance(response, Exception):
            raise response
        if isinstance(response, ModelReply):
            return response
        return ModelReply(json.dumps(response, ensure_ascii=False), model, 100, 40)
