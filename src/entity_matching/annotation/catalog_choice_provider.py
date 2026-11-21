"""DeepSeek teacher transport using the gateway configured for the existing wave."""

import os

from entity_matching.annotation.model_provider import ModelReply, ProviderError, _http_json
from entity_matching.deepseek_wave.provider import ENDPOINT, MODEL, nonnegative


class DeepSeekTeacherProvider:
    name = "hhtech-deepseek"
    model = MODEL
    timeout_seconds = 180
    response_models = frozenset((MODEL, MODEL + "-0910"))

    @staticmethod
    def credential_available():
        return bool(os.environ.get("API_KEY_LLM", "").strip())

    @staticmethod
    def request_binding():
        return {
            "adapter_version": "catalog_choice_deepseek.v2",
            "endpoint": ENDPOINT,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "disabled"},
            "reasoning_effort": "none",
        }

    def complete(self, *, model, messages, max_tokens, timeout):
        if model != self.model:
            raise ProviderError("Teacher model is not allowlisted", kind="invalid_request")
        key = os.environ.get("API_KEY_LLM", "").strip()
        if not key:
            raise ProviderError("Teacher credential is unavailable", kind="authentication")
        settings = self.request_binding()
        controls = {
            name: settings[name]
            for name in ("response_format", "thinking", "reasoning_effort")
            if name in settings
        }
        response = _http_json(
            ENDPOINT,
            {
                "model": model,
                "messages": messages,
                "max_tokens": max_tokens,
                "stream": False,
                **controls,
            },
            timeout,
            key=key,
        )
        try:
            if isinstance(response.get("error"), dict):
                error = response["error"]
                code = str(error.get("code") or error.get("type") or "").lower()
                kind = {
                    "401": "authentication",
                    "invalid_api_key": "authentication",
                    "authentication_error": "authentication",
                    "402": "billing",
                    "insufficient_quota": "billing",
                    "billing_error": "billing",
                    "model_not_found": "invalid_request",
                    "invalid_request_error": "invalid_request",
                }.get(code, "response_shape")
                raise ProviderError("Gateway returned an error", kind=kind)
            actual_model = response["model"]
            if actual_model not in self.response_models:
                raise ProviderError("Gateway returned an unexpected model", kind="invalid_request")
            choices = response["choices"]
            if not isinstance(choices, list) or len(choices) != 1:
                raise ValueError("Expected a single completion")
            choice = choices[0]
            message = choice["message"]
            content = message["content"]
            complete = choice["finish_reason"] == "stop"
            if (
                message.get("role") != "assistant"
                or message.get("tool_calls")
                or (content is not None and not isinstance(content, str))
                or (complete and (content is None or not content.strip()))
            ):
                raise ValueError("Expected plain assistant content")
            usage = response.get("usage") or {}
            if not isinstance(usage, dict):
                raise TypeError("Invalid usage")
            cached = nonnegative(usage.get("prompt_cache_hit_tokens"))
            details = usage.get("prompt_tokens_details")
            if cached is None and isinstance(details, dict):
                cached = nonnegative(details.get("cached_tokens"))
            completion_details = usage.get("completion_tokens_details") or {}
            return ModelReply(
                content or "",
                model,
                nonnegative(usage.get("prompt_tokens")),
                nonnegative(usage.get("completion_tokens")),
                finish_reason="stop" if complete else "incomplete",
                stop_reason=choice["finish_reason"]
                if isinstance(choice["finish_reason"], str)
                else None,
                reasoning_content_present=bool(message.get("reasoning_content")),
                cache_read_input_tokens=cached,
                response_model=actual_model,
                reasoning_tokens=nonnegative(completion_details.get("reasoning_tokens"))
                if isinstance(completion_details, dict)
                else None,
            )
        except ProviderError:
            raise
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise ProviderError(
                "Gateway response could not be read", kind="response_shape"
            ) from None


class DeepSeekThinkingOnlyProvider(DeepSeekTeacherProvider):
    """Explicit thinking toggle without the gateway's optional effort field."""

    require_no_reasoning = True

    @staticmethod
    def request_binding():
        return {
            "adapter_version": "catalog_choice_deepseek.thinking_only.v1",
            "endpoint": ENDPOINT,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "disabled"},
            "require_no_reasoning": True,
        }


class DeepSeekReasoningProvider(DeepSeekTeacherProvider):
    """Explicit reasoning mode, bound separately from the legacy disabled profile."""

    @staticmethod
    def request_binding():
        return {
            "adapter_version": "catalog_choice_deepseek.reasoning_enabled.v1",
            "endpoint": ENDPOINT,
            "response_format": {"type": "json_object"},
            "thinking": {"type": "enabled"},
        }
