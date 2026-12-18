"""Tests for build required-component validation, custom parts, image uploads, and missing part reports."""

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from parts.models import MissingPartRequest

User = get_user_model()


class BuildCreationValidationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(username="rigbuilder", password="Password123!")
        self.client.force_authenticate(user=self.user)

    def _complete_parts(self):
        return [
            {"category": "cpu", "custom_part_name": "Ryzen 7 7800X3D", "quantity": 1},
            {"category": "motherboard", "custom_part_name": "MSI B650", "quantity": 1},
            {"category": "ram", "custom_part_name": "32GB DDR5", "quantity": 1},
            {"category": "storage", "custom_part_name": "1TB NVMe", "quantity": 1},
            {"category": "psu", "custom_part_name": "Seasonic 750W", "quantity": 1},
            {"category": "case", "custom_part_name": "Fractal North", "quantity": 1},
        ]

    def test_build_missing_psu_is_rejected(self):
        parts = [p for p in self._complete_parts() if p["category"] != "psu"]
        resp = self.client.post(
            "/api/builds/",
            {
                "title": "No PSU Build",
                "slug": "no-psu-build",
                "description": "Missing PSU",
                "use_case": "gaming",
                "build_parts": parts,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Power Supply (PSU)", str(resp.data["detail"]))

    def test_build_with_all_required_parts_and_image_upload(self):
        resp = self.client.post(
            "/api/builds/",
            {
                "title": "Complete Custom Rig",
                "slug": "complete-custom-rig",
                "description": "All required parts present",
                "use_case": "gaming",
                "build_parts": self._complete_parts(),
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)

        img1 = SimpleUploadedFile("thumb.png", b"\x89PNG\r\n\x1a\nfake", content_type="image/png")
        img2 = SimpleUploadedFile("side.jpg", b"\xff\xd8\xff\xe0fake", content_type="image/jpeg")
        upload_resp = self.client.post(
            "/api/builds/complete-custom-rig/upload_images/",
            {"images": [img1, img2]},
            format="multipart",
        )
        self.assertEqual(upload_resp.status_code, 201)
        self.assertEqual(len(upload_resp.data), 2)
        self.assertTrue(upload_resp.data[0]["is_thumbnail"])
        self.assertFalse(upload_resp.data[1]["is_thumbnail"])

    def test_report_missing_part_notifies_admins(self):
        resp = self.client.post(
            "/api/parts/missing-requests/",
            {"part_name": "RTX 5090 Founders", "category": "gpu", "notes": "Not in DB"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(MissingPartRequest.objects.filter(part_name="RTX 5090 Founders").exists())
