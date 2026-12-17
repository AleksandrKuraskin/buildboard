"""Zero-dependency OpenAI-compatible Chat Completions + Tool Calling client for BuildBoard agents.

Works with any OpenAI-compatible provider (OpenAI, Google Gemini OpenAI-compat endpoint,
OpenRouter, Groq, Ollama, vLLM) via environment settings:
  - LLM_API_KEY (or OPENAI_API_KEY / GEMINI_API_KEY)
  - LLM_BASE_URL (default: https://api.openai.com/v1)
  - LLM_MODEL (default: gpt-4o-mini)
  - LLM_TIMEOUT_SECONDS (default: 25)
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from django.conf import settings


class AIConfigurationError(RuntimeError):
    """Raised when an AI agent is invoked without an LLM API key configured."""


class LLMRequestError(RuntimeError):
    """Raised when the upstream LLM API returns an error or invalid response."""


class LLMClient:
    """Client for chat completions with native tool-calling support."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
    ):
        self.api_key = api_key if api_key is not None else getattr(settings, "LLM_API_KEY", "")
        self.base_url = (
            base_url
            if base_url is not None
            else getattr(settings, "LLM_BASE_URL", "https://api.openai.com/v1")
        ).rstrip("/")
        self.model = model if model is not None else getattr(settings, "LLM_MODEL", "gpt-4o-mini")
        self.timeout = (
            timeout if timeout is not None else int(getattr(settings, "LLM_TIMEOUT_SECONDS", 25))
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        """Execute a single Chat Completions call and return the assistant message dict."""
        if not self.is_configured:
            raise AIConfigurationError(
                "No LLM API key configured. Set LLM_API_KEY (or OPENAI_API_KEY / GEMINI_API_KEY) "
                "in your environment to run BuildBoard AI agents."
            )

        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": temperature,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        elif json_mode:
            payload["response_format"] = {"type": "json_object"}

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url=f"{self.base_url}/chat/completions",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            return raw["choices"][0]["message"]
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise LLMRequestError(f"LLM HTTP {exc.code}: {body}") from exc
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError) as exc:
            raise LLMRequestError(f"LLM request failed: {exc}") from exc
