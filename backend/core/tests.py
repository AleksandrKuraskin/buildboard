"""End-to-end tests covering all BuildBoard apps and autonomous agents."""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from agents.services import (
    CalculatorAgent,
    FiltrationAgent,
    ModerationAgent,
    PartsFetchAgent,
    ReflinkAgent,
)
from forum.models import ForumCategory, Thread
from moderation.models import ContentFlag
from moderation.services import ban_user, unban_user
from notifications.models import Notification
from parts.models import Part, PartOffer, Reflink, Retailer

User = get_user_model()


class BuildBoardIntegrationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.alice = User.objects.create_user(username="alice", password="password123")
        self.bob = User.objects.create_user(username="bob", password="password123")
        self.retailer = Retailer.objects.create(
            name="x-kom", slug="x-kom", base_url="https://www.x-kom.pl"
        )
        self.cpu = Part.objects.create(
            name="Ryzen 5 7600",
            slug="ryzen-5-7600",
            category=Part.Category.CPU,
            manufacturer="AMD",
            benchmark_score=27500,
        )
        self.gpu = Part.objects.create(
            name="RTX 4070 Super",
            slug="rtx-4070-super",
            category=Part.Category.GPU,
            manufacturer="NVIDIA",
            benchmark_score=30200,
        )
        self.cpu_offer = PartOffer.objects.create(
            part=self.cpu,
            retailer=self.retailer,
            price_pln=Decimal("899.00"),
            product_url="https://www.x-kom.pl/p/ryzen-5-7600",
        )
        self.gpu_offer = PartOffer.objects.create(
            part=self.gpu,
            retailer=self.retailer,
            price_pln=Decimal("2699.00"),
            product_url="https://www.x-kom.pl/p/rtx-4070-super",
        )

    def test_health_and_parts_compare(self):
        resp = self.client.get("/api/health/")
        self.assertEqual(resp.status_code, 200)

        compare = self.client.get(f"/api/parts/compare/?ids={self.cpu.id},{self.gpu.id}")
        self.assertEqual(compare.status_code, 200)
        self.assertEqual(compare.data["count"], 2)

    def test_build_publish_rate_comment_and_notifications(self):
        self.client.force_authenticate(user=self.alice)
        resp = self.client.post(
            "/api/builds/",
            {
                "title": "Midrange Gaming Rig",
                "slug": "midrange-gaming-rig",
                "description": "Balanced 1440p build",
                "use_case": "gaming",
                "build_parts": [
                    {"part": self.cpu.id, "preferred_offer": self.cpu_offer.id, "quantity": 1},
                    {"part": self.gpu.id, "preferred_offer": self.gpu_offer.id, "quantity": 1},
                ],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(Decimal(resp.data["total_price_pln"]), Decimal("3598.00"))
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.xp, 50)

        self.client.force_authenticate(user=self.bob)
        rate_resp = self.client.post("/api/builds/midrange-gaming-rig/rate/", {"score": 5})
        self.assertEqual(rate_resp.status_code, 201)

        comment_resp = self.client.post(
            "/api/builds/midrange-gaming-rig/comments/",
            {"content": "Great GPU/CPU pairing!"},
        )
        self.assertEqual(comment_resp.status_code, 201)
        self.assertEqual(Notification.objects.filter(recipient=self.alice).count(), 2)

    def test_forum_and_filtration_moderation_agents(self):
        category = ForumCategory.objects.create(name="Build Advice", slug="build-advice")
        thread = Thread.objects.create(
            category=category,
            author=self.bob,
            title="Check this free crypto link",
            slug="free-crypto-thread",
            content="Get free crypto now!",
        )
        run = FiltrationAgent().run()
        self.assertEqual(run.details["flagged"], 1)
        thread.refresh_from_db()
        self.assertTrue(thread.is_flagged)

        flag = ContentFlag.objects.get(object_id=thread.pk)
        flag.confidence_score = 0.95
        flag.save(update_fields=["confidence_score"])

        mod_run = ModerationAgent().run()
        self.assertEqual(mod_run.details["removed"], 1)
        thread.refresh_from_db()
        self.assertTrue(thread.is_deleted)

        ban_user(target_user=self.bob, reason="Repeated spam", performed_by_agent=True)
        self.bob.refresh_from_db()
        self.assertTrue(self.bob.is_banned)
        unban_user(target_user=self.bob, reason="Appeal accepted")
        self.bob.refresh_from_db()
        self.assertFalse(self.bob.is_banned)

    def test_parts_fetch_reflink_and_calculator_agents(self):
        fetch_run = PartsFetchAgent().run()
        self.assertEqual(fetch_run.status, "succeeded")
        self.assertGreaterEqual(Retailer.objects.count(), 5)

        ref_run = ReflinkAgent().run()
        self.assertEqual(ref_run.details["created"], 2)
        self.assertEqual(Reflink.objects.filter(is_valid=True).count(), 2)

        calc_resp = self.client.post(
            "/api/calculator/propose/",
            {"budget_pln": "6000.00", "use_case": "gaming"},
            format="json",
        )
        self.assertEqual(calc_resp.status_code, 201)
        self.assertEqual(len(calc_resp.data["proposed_parts"]), 2)

        calc_agent_run = CalculatorAgent().run(budget_pln="6000.00", use_case="gaming")
        self.assertEqual(calc_agent_run.status, "succeeded")

    def test_leaderboard(self):
        self.alice.award_xp(250, "Active contributor")
        resp = self.client.get("/api/accounts/leaderboard/")
        self.assertEqual(resp.status_code, 200)
        results = resp.data["results"]
        self.assertEqual(results[0]["username"], "alice")
        self.assertEqual(results[0]["level"], 3)
