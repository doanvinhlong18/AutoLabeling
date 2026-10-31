"""Minimal JSON providers. Fixed remote host or loopback only; no raw diagnostics."""

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPResponse, HTTPSConnection, parse_headers
from typing import ClassVar

from entity_matching.annotation.assisted_contracts import AssistedError


@dataclass(frozen=True)
class ModelReply:
    content: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str = "stop"
    stop_reason: str | None = None
    total_input_tokens: int | None = None
    reported_output_tokens: int | None = None
    cache_creation_input_tokens: int | None = None
    cache_read_input_tokens: int | None = None


PROVIDER_ERROR_KINDS = frozenset(
    {
        "unknown",
        "http_error",
        "timeout",
        "connection_error",
        "protocol_error",
        "response_decode",
        "response_shape",
        "response_too_large",
        "redirect",
        "authentication",
        "billing",
        "rate_limit",
        "invalid_request",
        "overloaded",
    }
)


class ProviderError(AssistedError):
    def __init__(self, message, *, status_code=None, kind="unknown"):
        super().__init__(message)
        self.status_code = status_code
        self.kind = kind if isinstance(kind, str) and kind in PROVIDER_ERROR_KINDS else "unknown"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProviderError("Provider redirects are not allowed", kind="redirect")


class _InterimResponse(HTTPResponse):
    """Consume 1xx headers on the SAME request, with an absolute header deadline.

    CPython's HTTPResponse.begin only skips 100. Some gateways heartbeat with
    102 Processing before the final status; treating 102 as final loses the reply.
    """

    def __init__(self, sock, *args, **kwargs):
        self._gateway_socket = sock
        timeout = sock.gettimeout()
        self._gateway_deadline = time.monotonic() + timeout if timeout is not None else None
        super().__init__(sock, *args, **kwargs)

    def _read_status(self):
        for _ in range(32):
            if self._gateway_deadline is not None:
                remaining = self._gateway_deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Gateway response deadline exceeded")
                self._gateway_socket.settimeout(remaining)
            version, status, reason = super()._read_status()
            if not 100 <= status < 200:
                return version, status, reason
            if status == 101:
                raise HTTPException("Protocol switching is not supported")
            parse_headers(self.fp)
        raise HTTPException("Too many informational responses")


class _GatewayHTTPSConnection(HTTPSConnection):
    response_class = _InterimResponse


class _GatewayHTTPConnection(HTTPConnection):
    response_class = _InterimResponse


class _GatewayHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(
            _GatewayHTTPSConnection, req, context=self._context, check_hostname=self._check_hostname
        )


class _GatewayHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_GatewayHTTPConnection, req)


def _http_json(url, payload, timeout, *, key=None, extra_headers=None):
    headers = {"Content-Type": "application/json"}
    headers.update(extra_headers or {})
    if key is not None:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode(), headers=headers, method="POST"
    )
    # Do not inherit a proxy that might forward API credentials or business payloads.
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirect(),
        _GatewayHTTPSHandler(),
        _GatewayHTTPHandler(),
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read(1024 * 1024 + 1)
            if len(body) > 1024 * 1024:
                raise ProviderError(
                    "Provider response exceeds the limit", kind="response_too_large"
                )
            response_status = getattr(response, "status", None)
        try:
            return json.loads(body)
        except (ValueError, TypeError):
            raise ProviderError(
                "Model response could not be decoded",
                status_code=response_status,
                kind="response_decode",
            ) from None
    except ProviderError:
        raise
    except urllib.error.HTTPError as error:
        raise ProviderError(
            "Model request failed", status_code=error.code, kind="http_error"
        ) from None
    except TimeoutError:
        raise ProviderError("Model request timed out", kind="timeout") from None
    except urllib.error.URLError as error:
        kind = "timeout" if isinstance(error.reason, TimeoutError) else "connection_error"
        raise ProviderError("Model connection failed", kind=kind) from None
    except HTTPException:
        raise ProviderError("Model response protocol failed", kind="protocol_error") from None
    except OSError:
        raise ProviderError("Model connection failed", kind="connection_error") from None
    except (ValueError, TypeError):
        raise ProviderError("Model request failed", kind="unknown") from None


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


class HHTechProvider:
    """Anthropic Messages gateway; credentials never enter payloads or run files."""

    name = "hhtech"
    endpoint = "https://hhtechapi.net/v1/messages"
    credential_vars: ClassVar[dict[str, str]] = {
        "claude-sonnet-5-5": "API_KEY_LLM",
        "claude-opus-5-5": "API_KEY_AGENT",
    }
    models = frozenset(credential_vars)
    role_models: ClassVar[dict[str, frozenset[str]]] = {
        "annotator": frozenset({"claude-haiku-5-5", "claude-sonnet-5-5"}),
        "agent": frozenset({"claude-sonnet-5-5", "claude-opus-5-5"}),
    }
    role_credential_vars: ClassVar[dict[str, str]] = {
        "annotator": "API_KEY_LLM",
        "agent": "API_KEY_AGENT",
    }

    @classmethod
    def credential_available(cls, model):
        return bool(os.environ.get(cls.credential_vars[model], "").strip())

    def complete(self, *, model, messages, max_tokens, timeout):
        if model not in self.models:
            raise ProviderError("Provider model is not allowlisted")
        return self._complete(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            timeout=timeout,
            credential_var=self.credential_vars[model],
        )

    @classmethod
    def role_credential_available(cls, role):
        if role not in cls.role_credential_vars:
            raise ProviderError("Provider role is not allowlisted")
        return bool(os.environ.get(cls.role_credential_vars[role], "").strip())

    def complete_for_role(self, *, role, model, messages, max_tokens, timeout):
        if role not in self.role_models or model not in self.role_models[role]:
            raise ProviderError("Provider model/role binding is not allowlisted")
        return self._complete(
            model=model,
            messages=messages,
            max_tokens=max_tokens,
            timeout=timeout,
            credential_var=self.role_credential_vars[role],
        )

    def _complete(self, *, model, messages, max_tokens, timeout, credential_var):
        key = os.environ.get(credential_var, "").strip()
        if not key:
            raise ProviderError("Provider credential is unavailable", kind="authentication")
        try:
            system, conversation = [], []
            for message in messages:
                if not isinstance(message["content"], str):
                    raise TypeError("Only text messages are supported")
                if message["role"] == "system":
                    system.append(message["content"])
                elif message["role"] in {"user", "assistant"}:
                    conversation.append(message)
                else:
                    raise ValueError("Unsupported message role")
            if not conversation:
                raise ValueError("A conversation is required")
            response = _http_json(
                self.endpoint,
                {
                    "model": model,
                    "system": "\n\n".join(system),
                    "messages": conversation,
                    "max_tokens": max_tokens,
                    "stream": False,
                },
                timeout,
                extra_headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            )
            if isinstance(response, dict) and isinstance(response.get("error"), dict):
                kind = {
                    "authentication_error": "authentication",
                    "permission_error": "authentication",
                    "billing_error": "billing",
                    "insufficient_quota": "billing",
                    "rate_limit_error": "rate_limit",
                    "invalid_request_error": "invalid_request",
                    "overloaded_error": "overloaded",
                }.get(response["error"].get("type"), "response_shape")
                raise ProviderError("Gateway returned an error envelope", kind=kind)
            blocks = response["content"]
            if not isinstance(blocks, list) or not blocks:
                raise ValueError("Missing text response")
            # No thinking blocks, tool_use, or partial responses may become decisions.
            if any(block["type"] != "text" for block in blocks):
                raise ValueError("Unexpected response block")
            content = "".join(block["text"] for block in blocks)
            if not content or not isinstance(response["model"], str) or not response["model"]:
                raise ValueError("Missing response content or model")
            usage = response.get("usage") or {}
            counts = [usage.get("input_tokens"), usage.get("output_tokens")]
            if any(n is not None and (type(n) is not int or n < 0) for n in counts):
                raise ValueError("Invalid usage")
            cache_counts = [
                usage.get(name, 0)
                for name in ("cache_creation_input_tokens", "cache_read_input_tokens")
            ]
            if any(type(n) is not int or n < 0 for n in cache_counts):
                raise ValueError("Invalid cache usage")
            total_input = counts[0] + sum(cache_counts) if counts[0] is not None else None
            reported_output = counts[1]
            # Cached input may have separate prices; preserve unknown accounting rather
            # than undercount a bill using the generic two-rate runtime.
            if any(
                usage.get(field, 0) != 0
                for field in ("cache_creation_input_tokens", "cache_read_input_tokens")
            ):
                counts = [None, None]
            return ModelReply(
                content,
                response["model"],
                *counts,
                "stop" if response["stop_reason"] == "end_turn" else "incomplete",
                stop_reason=response["stop_reason"]
                if isinstance(response["stop_reason"], str)
                else None,
                total_input_tokens=total_input,
                reported_output_tokens=reported_output,
                cache_creation_input_tokens=cache_counts[0],
                cache_read_input_tokens=cache_counts[1],
            )
        except ProviderError:
            raise
        except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError):
            raise ProviderError(
                "Gateway response could not be read", kind="response_shape"
            ) from None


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
