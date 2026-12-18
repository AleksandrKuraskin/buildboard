"""Tests for session authentication endpoints used by the Angular frontend."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()


class SessionAuthApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username="builder1",
            email="builder1@example.com",
            password="StrongPassword123!",
        )

    def test_csrf_login_me_logout_flow(self):
        csrf_resp = self.client.get("/api/accounts/csrf/")
        self.assertEqual(csrf_resp.status_code, 200)
        self.assertIn("csrfToken", csrf_resp.json())

        bad_resp = self.client.post(
            "/api/accounts/login/",
            {"username": "builder1", "password": "wrong"},
            format="json",
        )
        self.assertEqual(bad_resp.status_code, 401)

        login_resp = self.client.post(
            "/api/accounts/login/",
            {"username": "builder1", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(login_resp.status_code, 200)
        self.assertEqual(login_resp.json()["username"], "builder1")

        me_resp = self.client.get("/api/accounts/me/")
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.json()["username"], "builder1")

        logout_resp = self.client.post("/api/accounts/logout/", format="json")
        self.assertEqual(logout_resp.status_code, 200)

        me_after = self.client.get("/api/accounts/me/")
        self.assertIn(me_after.status_code, (401, 403))
