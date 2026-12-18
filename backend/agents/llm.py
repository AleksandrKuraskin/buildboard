"""Google Gemini API client (`google-genai` SDK) for BuildBoard AI agents.

Configuration via Django settings / environment variables:
  - GEMINI_API_KEY (or GOOGLE_API_KEY)
  - GEMINI_DEFAULT_MODEL (default: gemini-3.8-flash)
  - GEMINI_TIMEOUT_SECONDS (default: 30)
  - GEMINI_MODELS (per-agent model mapping with GEMINI_MODEL_<AGENT> overrides)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from django.conf import settings
from google import genai
from google.genai import errors, types


class AIConfigurationError(RuntimeError):
    """Raised when an AI agent is invoked without a Gemini API key configured."""


class LLMRequestError(RuntimeError):
    """Raised when the Gemini API returns an error or invalid response."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class ToolCall:
    """Normalized representation of a Gemini function call."""

    name: str
    args: dict[str, Any] = field(default_factory=dict)
    id: str | None = None


@dataclass
class LLMResponse:
    """Normalized single-turn response from Gemini."""

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw_content: types.Content | None = None


def get_model_for_agent(agent_name: str) -> str:
    """Resolve the configured Gemini model ID for a specific agent use case."""
    models_map: dict[str, str] = getattr(settings, "GEMINI_MODELS", {})
    default_model: str = getattr(settings, "GEMINI_DEFAULT_MODEL", "gemini-3.8-flash")
    return models_map.get(agent_name, default_model)


def build_tool_declaration(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str] | None = None,
) -> types.FunctionDeclaration:
    """Build a native Gemini FunctionDeclaration using standard JSON Schema."""
    schema: dict[str, Any] = {
        "type": "object",
        "properties": properties,
    }
    if required:
        schema["required"] = required
    return types.FunctionDeclaration(
        name=name,
        description=description,
        parameters_json_schema=schema,
    )


class LLMClient:
    """Google Gemini API client with native function calling and structured JSON output."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
    ):
        self.api_key = (
            api_key if api_key is not None else getattr(settings, "GEMINI_API_KEY", "")
        )
        self.model = (
            model
            if model is not None
            else getattr(settings, "GEMINI_DEFAULT_MODEL", "gemini-3.8-flash")
        )
        self.timeout = (
            timeout
            if timeout is not None
            else int(getattr(settings, "GEMINI_TIMEOUT_SECONDS", 30))
        )
        self._client: genai.Client | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _get_client(self) -> genai.Client:
        if not self.is_configured:
            raise AIConfigurationError(
                "No Gemini API key configured. Set GEMINI_API_KEY (or GOOGLE_API_KEY) "
                "in your environment to run BuildBoard AI agents."
            )
        if self._client is None:
            self._client = genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(timeout=self.timeout * 1000),
            )
        return self._client

    def generate(
        self,
        *,
        contents: list[types.Content],
        system_instruction: str | None = None,
        tools: list[types.FunctionDeclaration] | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
        response_schema: Any = None,
    ) -> LLMResponse:
        """Execute a single Gemini generate_content turn."""
        client = self._get_client()

        config_kwargs: dict[str, Any] = {
            "temperature": temperature,
        }
        if system_instruction:
            config_kwargs["system_instruction"] = system_instruction

        if tools:
            config_kwargs["tools"] = [types.Tool(function_declarations=tools)]
            config_kwargs["automatic_function_calling"] = (
                types.AutomaticFunctionCallingConfig(disable=True)
            )
        elif json_mode or response_schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            if response_schema is not None:
                config_kwargs["response_schema"] = response_schema

        config = types.GenerateContentConfig(**config_kwargs)

        try:
            response = client.models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
        except errors.APIError as exc:
            raise LLMRequestError(
                f"Gemini API error ({exc.code}): {exc.message}",
                status_code=exc.code,
            ) from exc
        except Exception as exc:
            raise LLMRequestError(f"Gemini request failed: {exc}") from exc

        raw_content = (
            response.candidates[0].content
            if response.candidates and response.candidates[0].content is not None
            else None
        )
        function_calls = response.function_calls or []
        tool_calls = [
            ToolCall(
                id=fc.id,
                name=fc.name or "",
                args=dict(fc.args or {}),
            )
            for fc in function_calls
        ]
        text = "" if tool_calls else (response.text or "")
        return LLMResponse(text=text, tool_calls=tool_calls, raw_content=raw_content)


GeminiClient = LLMClient
