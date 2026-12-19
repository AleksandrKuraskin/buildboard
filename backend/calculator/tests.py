"""Tests for the PC build calculator endpoints."""

from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from agents.llm import AIConfigurationError, LLMRequestError


class ProposeBuildViewTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = "/api/calculator/propose/"
        self.payload = {
            "budget_pln": 5000,
            "use_case": "gaming",
            "priority_preferences": {},
        }

    @patch("calculator.views.propose_optimal_build")
    def test_rate_limit_error_hides_raw_gemini_details(self, mock_propose):
        mock_propose.side_effect = LLMRequestError(
            "Gemini API error (429): You exceeded your current quota for model: gemini-4-neon",
            status_code=429,
        )

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.data["detail"],
            "The AI build calculator is temporarily busy. Please try again in a few minutes.",
        )
        self.assertNotIn("Gemini", response.data["detail"])
        self.assertNotIn("quota", response.data["detail"])

    @patch("calculator.views.propose_optimal_build")
    def test_config_error_hides_internal_details(self, mock_propose):
        mock_propose.side_effect = AIConfigurationError("No Gemini API key configured.")

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.data["detail"],
            "The AI build calculator is currently unavailable. Please try again later.",
        )
        self.assertNotIn("API key", response.data["detail"])

    @patch("calculator.views.propose_optimal_build")
    def test_timeout_504_returns_friendly_message(self, mock_propose):
        mock_propose.side_effect = LLMRequestError(
            "Gemini API error (504): Deadline expired before operation could complete.",
            status_code=504,
        )

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.data["detail"],
            "The AI build calculator took too long to respond. Please try again.",
        )
        self.assertNotIn("Deadline", response.data["detail"])

    @patch("calculator.views.propose_optimal_build")
    def test_propose_returns_and_persists_thinking_process_and_steps(self, mock_propose):
        from decimal import Decimal

        mock_propose.return_value = {
            "proposed_parts": [{"category": "cpu", "part_name": "Ryzen 5 7600", "price_pln": "849.00"}],
            "total_price_pln": Decimal("849.00"),
            "estimated_benchmark_score": 27500.0,
            "rationale": "Balanced AM5 gaming CPU.",
            "thinking_process": "Checking AM5 CPUs under 1000 PLN and pairing with DDR5.",
            "thinking_steps": [
                {"type": "thought", "step": 1, "content": "Checking AM5 CPUs under 1000 PLN."},
                {"type": "tool_result", "step": 1, "tool": "get_available_catalog", "args": {"category": "cpu"}, "result_count": 12},
            ],
            "steps": 1,
        }

        response = self.client.post(self.url, self.payload, format="json")

        self.assertEqual(response.status_code, 201)
        self.assertIn("Checking AM5 CPUs", response.data["thinking_process"])
        self.assertEqual(len(response.data["thinking_steps"]), 2)
        self.assertEqual(response.data["thinking_steps"][0]["type"], "thought")

    @patch("calculator.views.stream_optimal_build")
    def test_propose_stream_emits_live_sse_thoughts_and_final_proposal(self, mock_stream):
        from decimal import Decimal

        mock_stream.return_value = iter(
            [
                {"type": "thought_delta", "step": 1, "delta": "Analyzing budget..."},
                {"type": "thought", "step": 1, "content": "Analyzing budget..."},
                {"type": "tool_call", "step": 1, "tool": "get_available_catalog", "args": {}},
                {"type": "tool_result", "step": 1, "tool": "get_available_catalog", "args": {}, "result_count": 20},
                {
                    "type": "proposal",
                    "proposal": {
                        "proposed_parts": [],
                        "total_price_pln": Decimal("4999.00"),
                        "estimated_benchmark_score": 42000.0,
                        "rationale": "Optimal 1440p build.",
                        "thinking_process": "Analyzing budget...",
                        "thinking_steps": [{"type": "thought", "step": 1, "content": "Analyzing budget..."}],
                    },
                },
            ]
        )

        response = self.client.post("/api/calculator/propose/stream/", self.payload, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/event-stream")
        body = b"".join(response.streaming_content).decode("utf-8")
        self.assertIn("event: thought_delta", body)
        self.assertIn("Analyzing budget...", body)
        self.assertIn("event: tool_call", body)
        self.assertIn("event: proposal", body)
        self.assertIn("Optimal 1440p build.", body)
