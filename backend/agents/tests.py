"""Unit tests for the Google Gemini `LLMClient` and per-agent model selection."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from google.genai import types

from .llm import (
    AIConfigurationError,
    LLMClient,
    LLMRequestError,
    build_tool_declaration,
    get_model_for_agent,
)


class GeminiLLMClientTests(TestCase):
    def test_raises_configuration_error_without_api_key(self):
        client = LLMClient(api_key="", model="gemini-3.8-flash")
        with self.assertRaises(AIConfigurationError):
            client.generate(
                contents=[types.Content(role="user", parts=[types.Part.from_text(text="hi")])]
            )

    @patch("agents.llm.genai.Client")
    def test_generate_with_tools_builds_native_gemini_config(self, mock_genai_cls):
        mock_sdk = MagicMock()
        mock_genai_cls.return_value = mock_sdk

        raw_content = types.Content(
            role="model",
            parts=[types.Part.from_function_call(name="ping", args={"value": 42})],
        )
        mock_sdk.models.generate_content.return_value = SimpleNamespace(
            candidates=[SimpleNamespace(content=raw_content)],
            function_calls=[SimpleNamespace(id="call-1", name="ping", args={"value": 42})],
            text=None,
        )

        decl = build_tool_declaration(
            name="ping",
            description="Ping a value.",
            properties={"value": {"type": "integer"}},
            required=["value"],
        )
        client = LLMClient(api_key="test-key", model="gemini-3.8-flash", timeout=15)
        resp = client.generate(
            contents=[types.Content(role="user", parts=[types.Part.from_text(text="ping 42")])],
            system_instruction="Be helpful.",
            tools=[decl],
            temperature=0.1,
        )

        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0].name, "ping")
        self.assertEqual(resp.tool_calls[0].args, {"value": 42})
        self.assertEqual(resp.text, "")
        self.assertIs(resp.raw_content, raw_content)

        call_kwargs = mock_sdk.models.generate_content.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "gemini-3.8-flash")
        cfg = call_kwargs["config"]
        self.assertEqual(cfg.system_instruction, "Be helpful.")
        self.assertEqual(cfg.temperature, 0.1)
        self.assertTrue(cfg.automatic_function_calling.disable)
        self.assertEqual(len(cfg.tools), 1)

    @patch("agents.llm.genai.Client")
    def test_generate_with_json_mode_sets_response_mime_type(self, mock_genai_cls):
        mock_sdk = MagicMock()
        mock_genai_cls.return_value = mock_sdk
        mock_sdk.models.generate_content.return_value = SimpleNamespace(
            candidates=[],
            function_calls=None,
            text='{"ok": true}',
        )

        client = LLMClient(api_key="test-key", model="gemini-3.5-flash-lite")
        resp = client.generate(
            contents=[types.Content(role="user", parts=[types.Part.from_text(text="return json")])],
            json_mode=True,
        )
        self.assertEqual(resp.text, '{"ok": true}')
        cfg = mock_sdk.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(cfg.response_mime_type, "application/json")

    @patch("agents.llm.genai.Client")
    def test_wraps_sdk_exception_in_llm_request_error(self, mock_genai_cls):
        mock_sdk = MagicMock()
        mock_genai_cls.return_value = mock_sdk
        mock_sdk.models.generate_content.side_effect = RuntimeError("network timeout")

        client = LLMClient(api_key="test-key", model="gemini-4-carbon")
        with self.assertRaises(LLMRequestError):
            client.generate(
                contents=[types.Content(role="user", parts=[types.Part.from_text(text="hi")])]
            )

    @override_settings(
        GEMINI_DEFAULT_MODEL="gemini-3.8-flash",
        GEMINI_MODELS={"calculator": "gemini-4-carbon", "filtration": "gemini-3.5-flash-lite"},
    )
    def test_get_model_for_agent_falls_back_to_default(self):
        self.assertEqual(get_model_for_agent("calculator"), "gemini-4-carbon")
        self.assertEqual(get_model_for_agent("filtration"), "gemini-3.5-flash-lite")
        self.assertEqual(get_model_for_agent("unknown_agent"), "gemini-3.8-flash")
