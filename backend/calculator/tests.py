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
