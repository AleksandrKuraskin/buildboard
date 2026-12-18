"""Tests for moderated forum category creation."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from .models import ForumCategory

User = get_user_model()


class ForumCategoryCreationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="builder1", password="Password123!")
        self.client.force_authenticate(user=self.user)

    @patch("forum.services._ai_moderate_category", return_value={"approved": True})
    def test_create_valid_category(self, _mock_ai):
        resp = self.client.post(
            "/api/forum/categories/",
            {"name": "Cooling & Airflow", "description": "Case fans and AIOs"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["name"], "Cooling & Airflow")
        self.assertTrue(ForumCategory.objects.filter(name="Cooling & Airflow").exists())

    @patch("forum.services._ai_moderate_category", return_value={"approved": True})
    def test_local_similar_category_returns_409_with_suggestion(self, _mock_ai):
        existing = ForumCategory.objects.create(
            name="Build Advice", slug="build-advice", description="Help with builds"
        )
        resp = self.client.post(
            "/api/forum/categories/",
            {"name": "Build Advices"},
            format="json",
        )
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.data["similar_category"]["id"], existing.id)
        self.assertIn("Similar category found: Build Advice", resp.data["detail"])

    def test_ai_rejected_illogical_category_returns_400(self):
        with patch(
            "forum.services._ai_moderate_category",
            return_value={
                "approved": False,
                "similar_category_id": None,
                "reason": "Cooking recipes are not relevant to PC building.",
            },
        ):
            resp = self.client.post(
                "/api/forum/categories/",
                {"name": "Pasta Recipes"},
                format="json",
            )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Cooking recipes", resp.data["detail"])
