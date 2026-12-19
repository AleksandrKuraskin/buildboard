"""Google Gemini API client (`google-genai` SDK) for BuildBoard AI agents.

Configuration via Django settings / environment variables:
  - GEMINI_API_KEY (or GOOGLE_API_KEY)
  - GEMINI_DEFAULT_MODEL (default: gemini-3.8-flash)
  - GEMINI_TIMEOUT_SECONDS (default: 90)
  - GEMINI_CALCULATOR_TIMEOUT_SECONDS (default: 180)
  - GEMINI_MODELS (per-agent model mapping with GEMINI_MODEL_<AGENT> overrides)
  - GEMINI_TIMEOUTS (per-agent timeout mapping)
"""

from __future__ import annotations

from collections.abc import Iterator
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
    """Normalized single-turn response from Gemini (including optional thought summaries)."""

    text: str = ""
    thoughts: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw_content: types.Content | None = None


def get_model_for_agent(agent_name: str) -> str:
    """Resolve the configured Gemini model ID for a specific agent use case."""
    models_map: dict[str, str] = getattr(settings, "GEMINI_MODELS", {})
    default_model: str = getattr(settings, "GEMINI_DEFAULT_MODEL", "gemini-3.8-flash")
    return models_map.get(agent_name, default_model)


def get_timeout_for_agent(agent_name: str) -> int:
    """Resolve the configured HTTP deadline (seconds) for a specific agent use case."""
    timeouts_map: dict[str, int] = getattr(settings, "GEMINI_TIMEOUTS", {})
    default_timeout = int(getattr(settings, "GEMINI_TIMEOUT_SECONDS", 90))
    return int(timeouts_map.get(agent_name, default_timeout))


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


def _extract_parts_text_and_thoughts(content: types.Content | None) -> tuple[str, str]:
    """Separate Gemini thought summary parts (`part.thought == True`) from normal output text."""
    if content is None or not getattr(content, "parts", None):
        return "", ""
    answer_chunks: list[str] = []
    thought_chunks: list[str] = []
    for part in content.parts:
        part_text = getattr(part, "text", None)
        if not part_text:
            continue
        if getattr(part, "thought", False):
            thought_chunks.append(part_text)
        else:
            answer_chunks.append(part_text)
    return "".join(answer_chunks), "".join(thought_chunks)


class LLMClient:
    """Google Gemini API client with native function calling, thoughts, streaming, and JSON output."""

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
            else int(getattr(settings, "GEMINI_TIMEOUT_SECONDS", 90))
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

    def _build_config(
        self,
        *,
        system_instruction: str | None = None,
        tools: list[types.FunctionDeclaration] | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
        response_schema: Any = None,
        include_thoughts: bool = False,
        thinking_level: str | None = None,
    ) -> types.GenerateContentConfig:
        config_kwargs: dict[str, Any] = {
            "temperature": temperature,
        }
        if system_instruction:
            config_kwargs["system_instruction"] = system_instruction

        if include_thoughts or thinking_level:
            thinking_kwargs: dict[str, Any] = {}
            if include_thoughts:
                thinking_kwargs["include_thoughts"] = True
            if thinking_level:
                thinking_kwargs["thinking_level"] = thinking_level
            config_kwargs["thinking_config"] = types.ThinkingConfig(**thinking_kwargs)

        if tools:
            config_kwargs["tools"] = [types.Tool(function_declarations=tools)]
            config_kwargs["automatic_function_calling"] = (
                types.AutomaticFunctionCallingConfig(disable=True)
            )
        elif json_mode or response_schema is not None:
            config_kwargs["response_mime_type"] = "application/json"
            if response_schema is not None:
                config_kwargs["response_schema"] = response_schema

        return types.GenerateContentConfig(**config_kwargs)

    def generate(
        self,
        *,
        contents: list[types.Content],
        system_instruction: str | None = None,
        tools: list[types.FunctionDeclaration] | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
        response_schema: Any = None,
        include_thoughts: bool = False,
        thinking_level: str | None = None,
    ) -> LLMResponse:
        """Execute a single Gemini generate_content turn."""
        client = self._get_client()
        config = self._build_config(
            system_instruction=system_instruction,
            tools=tools,
            temperature=temperature,
            json_mode=json_mode,
            response_schema=response_schema,
            include_thoughts=include_thoughts,
            thinking_level=thinking_level,
        )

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
        parts_text, thoughts = _extract_parts_text_and_thoughts(raw_content)
        text = "" if tool_calls else (parts_text or response.text or "")
        return LLMResponse(
            text=text,
            thoughts=thoughts.strip(),
            tool_calls=tool_calls,
            raw_content=raw_content,
        )

    def generate_stream(
        self,
        *,
        contents: list[types.Content],
        system_instruction: str | None = None,
        tools: list[types.FunctionDeclaration] | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
        response_schema: Any = None,
        include_thoughts: bool = False,
        thinking_level: str | None = None,
    ) -> Iterator[tuple[str, Any]]:
        """Stream a single Gemini turn, yielding live `('thought', delta)` / `('text', delta)` / `('final', LLMResponse)`."""
        client = self._get_client()
        config = self._build_config(
            system_instruction=system_instruction,
            tools=tools,
            temperature=temperature,
            json_mode=json_mode,
            response_schema=response_schema,
            include_thoughts=include_thoughts,
            thinking_level=thinking_level,
        )

        collected_parts: list[types.Part] = []
        thought_chunks: list[str] = []
        text_chunks: list[str] = []
        tool_calls: list[ToolCall] = []

        try:
            stream = client.models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            )
            for chunk in stream:
                cand = chunk.candidates[0] if chunk.candidates else None
                content = cand.content if cand is not None else None
                if content is not None and getattr(content, "parts", None):
                    for part in content.parts:
                        collected_parts.append(part)
                        part_text = getattr(part, "text", None)
                        if part_text:
                            if getattr(part, "thought", False):
                                thought_chunks.append(part_text)
                                yield ("thought", part_text)
                            else:
                                text_chunks.append(part_text)
                                yield ("text", part_text)

                if chunk.function_calls:
                    for fc in chunk.function_calls:
                        tool_calls.append(
                            ToolCall(
                                id=fc.id,
                                name=fc.name or "",
                                args=dict(fc.args or {}),
                            )
                        )
        except errors.APIError as exc:
            raise LLMRequestError(
                f"Gemini API error ({exc.code}): {exc.message}",
                status_code=exc.code,
            ) from exc
        except Exception as exc:
            raise LLMRequestError(f"Gemini request failed: {exc}") from exc

        raw_content = types.Content(role="model", parts=collected_parts) if collected_parts else None
        final_text = "" if tool_calls else "".join(text_chunks)
        final_thoughts = "".join(thought_chunks).strip()
        yield (
            "final",
            LLMResponse(
                text=final_text,
                thoughts=final_thoughts,
                tool_calls=tool_calls,
                raw_content=raw_content,
            ),
        )


GeminiClient = LLMClient
