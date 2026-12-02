"""OpenAI-compatible synchronous HTTP backend for one-task demonstrations."""

from __future__ import annotations

import json
import os
import socket
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request
import urllib.request

from agentos.kernel.config import HTTP_MAX_TOKENS, HTTP_TIMEOUT_S
from agentos.kernel.context import ContextSnapshot
from agentos.kernel.types import ErrorClass
from agentos.llm.base import ActionParseError, LlmResult, parse_action

BASE_URL_ENV = "AGENTOS_LLM_BASE_URL"
API_KEY_ENV = "AGENTOS_LLM_API_KEY"
MODEL_ENV = "AGENTOS_LLM_MODEL"


class HttpConfigurationError(ValueError):
    """Required HTTP backend configuration is missing or invalid."""


class HttpBackend:
    """Synchronous OpenAI-compatible chat completion adapter."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_s: int = HTTP_TIMEOUT_S,
        max_tokens: int = HTTP_MAX_TOKENS,
    ) -> None:
        values = {
            BASE_URL_ENV: base_url if base_url is not None else os.getenv(BASE_URL_ENV),
            API_KEY_ENV: api_key if api_key is not None else os.getenv(API_KEY_ENV),
            MODEL_ENV: model if model is not None else os.getenv(MODEL_ENV),
        }
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise HttpConfigurationError("missing required environment variables: " + ", ".join(missing))
        if timeout_s <= 0:
            raise HttpConfigurationError("timeout_s must be positive")
        if max_tokens <= 0:
            raise HttpConfigurationError("max_tokens must be positive")

        self.base_url = str(values[BASE_URL_ENV]).rstrip("/")
        self.api_key = str(values[API_KEY_ENV])
        self.model = str(values[MODEL_ENV])
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens

    def generate(self, snap: ContextSnapshot) -> LlmResult:
        payload = {
            "model": self.model,
            "messages": [{"role": message.role, "content": message.content} for message in snap.messages],
            "max_tokens": self.max_tokens,
        }
        request = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                body = response.read()
        except HTTPError as error:
            error_class = (
                ErrorClass.LLM_RESOURCE
                if error.code in (408, 429) or 500 <= error.code <= 599
                else ErrorClass.LLM_HTTP
            )
            return self._error(error_class, started)
        except (TimeoutError, socket.timeout):
            return self._error(ErrorClass.LLM_RESOURCE, started)
        except URLError as error:
            reason = error.reason
            error_class = (
                ErrorClass.LLM_RESOURCE
                if isinstance(reason, (TimeoutError, socket.timeout))
                else ErrorClass.LLM_HTTP
            )
            return self._error(error_class, started)
        except (OSError, ValueError):
            return self._error(ErrorClass.LLM_HTTP, started)

        elapsed_ms = max(0, int((time.monotonic() - started) * 1000))
        try:
            data = json.loads(body)
            text = data["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError("completion content is not text")
        except (json.JSONDecodeError, KeyError, TypeError, IndexError):
            return LlmResult("", 0, elapsed_ms, ErrorClass.LLM_PARSE, None)

        usage = data.get("usage")
        total_tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        tokens = _token_count(total_tokens, text)
        text = text.replace(self.api_key, "[REDACTED]")
        try:
            action = parse_action(text)
        except ActionParseError:
            return LlmResult(text, tokens, elapsed_ms, ErrorClass.LLM_PARSE, None)
        return LlmResult(text, tokens, elapsed_ms, ErrorClass.NONE, action)

    @staticmethod
    def _error(error_class: ErrorClass, started: float) -> LlmResult:
        elapsed_ms = max(0, int((time.monotonic() - started) * 1000))
        return LlmResult("", 0, elapsed_ms, error_class, None)


def _token_count(total_tokens: Any, text: str) -> int:
    try:
        if total_tokens is not None:
            count = int(total_tokens)
            if count >= 0:
                return count
    except (TypeError, ValueError):
        pass
    return len(text) // 4
