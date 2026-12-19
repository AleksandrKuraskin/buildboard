"""End-to-end tests covering BuildBoard apps, scoped bans, attribution, and tool-calling AI agents."""

import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import BanType, CommissionRecord
from accounts.services import record_commission_from_click
from agents.llm import AIConfigurationError, LLMClient, LLMResponse, ToolCall
from agents.services import (
    CalculatorAgent,
    FiltrationAgent,
    ModerationAgent,
    NotificationAgent,
    PartsFetchAgent,
    ReflinkAgent,
)
from builds.models import Build, BuildPart
from forum.models import ForumCategory, Thread
from moderation.models import ContentFlag
from moderation.services import ban_user, unban_user
from notifications.models import Notification
from parts.models import Part, PartOffer, Reflink, Retailer

User = get_user_model()


def _tool_call_msg(call_id: str, name: str, arguments: dict) -> LLMResponse:
    return LLMResponse(tool_calls=[ToolCall(id=call_id, name=name, args=arguments)])


def _final_msg(content: str) -> LLMResponse:
    return LLMResponse(text=content)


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

    def test_health_register_and_parts_compare(self):
        resp = self.client.get("/api/health/")
        self.assertEqual(resp.status_code, 200)

        reg = self.client.post(
            "/api/accounts/register/",
            {"username": "charlie", "email": "c@example.com", "password": "strongpassword123"},
            format="json",
        )
        self.assertEqual(reg.status_code, 201)
        self.assertNotIn("profile_theme", reg.data)

        compare = self.client.get(f"/api/parts/compare/?ids={self.cpu.id},{self.gpu.id}")
        self.assertEqual(compare.status_code, 200)
        self.assertEqual(compare.data["count"], 2)

    def test_build_publish_rate_comment_and_persisted_builds_count(self):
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
                    {"category": "motherboard", "custom_part_name": "MSI B650 Tomahawk", "quantity": 1},
                    {"category": "ram", "custom_part_name": "32GB DDR5-6000", "quantity": 1},
                    {"category": "storage", "custom_part_name": "1TB NVMe SSD", "quantity": 1},
                    {"category": "psu", "custom_part_name": "750W Gold PSU", "quantity": 1},
                    {"category": "case", "custom_part_name": "Mesh Mid-Tower", "quantity": 1},
                ],
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(Decimal(resp.data["total_price_pln"]), Decimal("3598.00"))
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.xp, 50)
        self.assertEqual(self.alice.published_builds_count, 1)

        # Unpublishing decrements stored published_builds_count via signal
        build = Build.objects.get(slug="midrange-gaming-rig")
        build.is_published = False
        build.save(update_fields=["is_published"])
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.published_builds_count, 0)

        build.is_published = True
        build.save(update_fields=["is_published"])
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.published_builds_count, 1)

        self.client.force_authenticate(user=self.bob)
        rate_resp = self.client.post("/api/builds/midrange-gaming-rig/rate/", {"score": 5})
        self.assertEqual(rate_resp.status_code, 201)

        comment_resp = self.client.post(
            "/api/builds/midrange-gaming-rig/comments/",
            {"content": "Great GPU/CPU pairing!"},
        )
        self.assertEqual(comment_resp.status_code, 201)
        self.assertEqual(Notification.objects.filter(recipient=self.alice).count(), 2)

    def test_scoped_relational_bans(self):
        category = ForumCategory.objects.create(name="Build Advice", slug="build-advice")
        thread = Thread.objects.create(
            category=category,
            author=self.alice,
            title="Need PSU advice",
            slug="need-psu-advice",
            content="Is 750W enough for RTX 4070 Super?",
        )

        # Restrict Bob from commenting only -> cannot reply, CAN still create a thread
        ban_user(target_user=self.bob, reason="Rude comments", ban_type_code=BanType.COMMENTS)
        self.assertFalse(self.bob.is_banned)
        self.assertTrue(self.bob.has_active_ban(BanType.COMMENTS))
        self.assertFalse(self.bob.has_active_ban(BanType.POSTS))

        self.client.force_authenticate(user=self.bob)
        blocked_reply = self.client.post(
            f"/api/forum/threads/{thread.slug}/posts/",
            {"content": "Trying to comment"},
            format="json",
        )
        self.assertEqual(blocked_reply.status_code, 403)

        allowed_thread = self.client.post(
            "/api/forum/threads/",
            {
                "category": category.id,
                "title": "RAM choice question",
                "slug": "ram-choice-question",
                "content": "DDR5 6000 CL30 vs 6400 CL32?",
            },
            format="json",
        )
        self.assertEqual(allowed_thread.status_code, 201)

        # Add a posts ban too -> now creating a thread is also blocked
        ban_user(target_user=self.bob, reason="Spamming threads", ban_type_code=BanType.POSTS)
        blocked_thread = self.client.post(
            "/api/forum/threads/",
            {
                "category": category.id,
                "title": "Another thread",
                "slug": "another-thread",
                "content": "Blocked now",
            },
            format="json",
        )
        self.assertEqual(blocked_thread.status_code, 403)

        # Lift all bans -> Bob can reply again
        unban_user(target_user=self.bob, reason="Appeal accepted")
        self.assertFalse(self.bob.has_active_ban())
        allowed_reply = self.client.post(
            f"/api/forum/threads/{thread.slug}/posts/",
            {"content": "750W Gold is plenty!"},
            format="json",
        )
        self.assertEqual(allowed_reply.status_code, 201)

    @patch.object(LLMClient, "generate")
    def test_on_the_fly_ai_filtration_and_ai_moderation_agent(self, mock_generate):
        category = ForumCategory.objects.create(name="General", slug="general")

        # 1) On-the-fly FiltrationAgent LLM response flags the spam thread immediately
        mock_generate.return_value = _final_msg(
            json.dumps(
                {
                    "flagged": True,
                    "category": "spam",
                    "reason": "Promotes a cryptocurrency scam unrelated to PC building.",
                    "confidence": 0.97,
                }
            )
        )
        self.client.force_authenticate(user=self.bob)
        resp = self.client.post(
            "/api/forum/threads/",
            {
                "category": category.id,
                "title": "Check this free crypto link",
                "slug": "free-crypto-thread",
                "content": "Get free crypto now!",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)

        thread = Thread.objects.get(slug="free-crypto-thread")
        self.assertTrue(thread.is_flagged)
        flag = ContentFlag.objects.get(object_id=thread.pk)
        self.assertEqual(flag.category, ContentFlag.Category.SPAM)

        # 2) ModerationAgent LLM uses tools: list_pending_flags -> remove_content -> ban_user(posts)
        mock_generate.side_effect = [
            _tool_call_msg("c1", "list_pending_flags", {}),
            _tool_call_msg("c2", "remove_content", {"flag_id": flag.id, "reason": "Crypto spam"}),
            _tool_call_msg(
                "c3",
                "ban_user",
                {"user_id": self.bob.id, "ban_type": BanType.POSTS, "reason": "Spam thread"},
            ),
            _final_msg("Removed spam thread and restricted user from creating posts."),
        ]
        mod_run = ModerationAgent().run()
        self.assertEqual(mod_run.status, "succeeded")
        self.assertEqual(mod_run.details["model"], "gemini-3.8-flash")
        self.assertEqual(mod_run.details["removed"], 1)
        self.assertEqual(mod_run.details["banned"], 1)
        thread.refresh_from_db()
        self.assertTrue(thread.is_deleted)
        self.assertTrue(self.bob.has_active_ban(BanType.POSTS))

    def test_reflink_click_build_attribution_and_commission_split(self):
        cpu_reflink = Reflink.objects.create(
            offer=self.cpu_offer,
            referral_url="https://salesmasters.example/redirect?url=https%3A%2F%2Fx-kom.pl%2Fp%2Fcpu",
            is_valid=True,
        )

        # Build A (Alice) and Build B (Bob) both use the exact same CPU + Reflink
        build_a = Build.objects.create(
            author=self.alice, title="Alice Build", slug="alice-build", use_case="gaming"
        )
        BuildPart.objects.create(build=build_a, part=self.cpu, preferred_offer=self.cpu_offer)

        build_b = Build.objects.create(
            author=self.bob, title="Bob Build", slug="bob-build", use_case="gaming"
        )
        BuildPart.objects.create(build=build_b, part=self.cpu, preferred_offer=self.cpu_offer)

        click_a = self.client.post(
            f"/api/parts/reflinks/{cpu_reflink.id}/click/",
            {"build_id": build_a.id},
            format="json",
        )
        click_b = self.client.post(
            f"/api/parts/reflinks/{cpu_reflink.id}/click/",
            {"build_slug": build_b.slug},
            format="json",
        )
        self.assertEqual(click_a.status_code, 200)
        self.assertEqual(click_b.status_code, 200)
        self.assertNotEqual(click_a.data["tracking_token"], click_b.data["tracking_token"])
        self.assertIn(f"subid={click_a.data['tracking_token']}", click_a.data["referral_url"])
        self.assertIn(f"subid={click_b.data['tracking_token']}", click_b.data["referral_url"])

        rec_a = record_commission_from_click(
            tracking_token=click_a.data["tracking_token"],
            gross_amount_pln=Decimal("50.00"),
            creator_share_rate=Decimal("0.20"),
            award_as_tokens=True,
        )
        rec_b = record_commission_from_click(
            tracking_token=click_b.data["tracking_token"],
            gross_amount_pln=Decimal("50.00"),
            creator_share_rate=Decimal("0.20"),
            award_as_tokens=False,
        )
        self.assertEqual(rec_a.user, self.alice)
        self.assertEqual(rec_a.build, build_a)
        self.assertEqual(rec_a.amount_pln, Decimal("10.00"))
        self.assertEqual(rec_a.platform_amount_pln, Decimal("40.00"))
        self.assertEqual(rec_a.tokens_awarded, Decimal("100.00"))
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.tokens_balance, Decimal("100.00"))

        self.assertEqual(rec_b.user, self.bob)
        self.assertEqual(rec_b.build, build_b)
        self.assertEqual(CommissionRecord.objects.count(), 2)

    @patch.object(PartsFetchAgent, "fetch_from_retailers", return_value=([], {}, []))
    @patch.object(LLMClient, "generate")
    def test_ai_parts_fetch_reflink_notification_and_calculator_agents(self, mock_generate, _mock_fetch):
        # 1) PartsFetchAgent tool loop
        mock_generate.side_effect = [
            _tool_call_msg("p1", "ensure_retailers", {}),
            _tool_call_msg("p2", "refresh_offers", {}),
            _tool_call_msg(
                "p3",
                "save_part_summary",
                {"part_id": self.cpu.id, "summary": "Great 6-core AM5 gaming CPU."},
            ),
            _final_msg("Refreshed Polish retailers, offers, and CPU AI summary."),
        ]
        fetch_run = PartsFetchAgent().run(generate_summaries=True, run_dedup=False)
        self.assertEqual(fetch_run.status, "succeeded")
        self.assertGreaterEqual(Retailer.objects.count(), 3)
        self.cpu.refresh_from_db()
        self.assertIn("AM5", self.cpu.ai_summary)

        # 2) ReflinkAgent tool loop
        mock_generate.side_effect = [
            _tool_call_msg("r1", "list_offers_without_reflinks", {}),
            _tool_call_msg("r2", "create_reflink", {"offer_id": self.cpu_offer.id, "is_valid": True}),
            _tool_call_msg("r3", "create_reflink", {"offer_id": self.gpu_offer.id, "is_valid": True}),
            _tool_call_msg("r4", "invalidate_expired_reflinks", {}),
            _final_msg("Created 2 valid reflinks."),
        ]
        ref_run = ReflinkAgent().run()
        self.assertEqual(ref_run.details["created"], 2)
        self.assertEqual(Reflink.objects.filter(is_valid=True).count(), 2)

        # 3) NotificationAgent tool loop
        mock_generate.side_effect = [
            _tool_call_msg(
                "n1",
                "send_notification",
                {"user_id": self.alice.id, "title": "Weekly Digest", "message": "New GPU deals!"},
            ),
            _final_msg("Dispatched digest notification."),
        ]
        notif_run = NotificationAgent().run(recipients=[self.alice], title="Digest", message="Deals")
        self.assertEqual(notif_run.details["sent"], 1)

        # 4) CalculatorAgent tool loop via API endpoint
        mock_generate.side_effect = [
            _tool_call_msg("calc1", "get_available_catalog", {}),
            _final_msg(
                json.dumps(
                    {
                        "selected_offer_ids": [self.cpu_offer.id, self.gpu_offer.id],
                        "rationale": "AI chose Ryzen 5 7600 + RTX 4070 Super for balanced 1440p gaming.",
                    }
                )
            ),
        ]
        calc_resp = self.client.post(
            "/api/calculator/propose/",
            {"budget_pln": "6000.00", "use_case": "gaming"},
            format="json",
        )
        self.assertEqual(calc_resp.status_code, 201)
        self.assertEqual(len(calc_resp.data["proposed_parts"]), 2)
        self.assertIn("Ryzen 5 7600", calc_resp.data["rationale"])

    def test_agent_gemini_model_selection_by_use_case(self):
        self.assertEqual(FiltrationAgent().llm.model, "gemini-3.5-flash-lite")
        self.assertEqual(NotificationAgent().llm.model, "gemini-3.5-flash-lite")
        self.assertEqual(ReflinkAgent().llm.model, "gemini-3.5-flash-lite")
        self.assertEqual(PartsFetchAgent().llm.model, "gemini-3.8-flash")
        self.assertEqual(ModerationAgent().llm.model, "gemini-3.8-flash")
        self.assertEqual(CalculatorAgent().llm.model, "gemini-4-carbon")

    @override_settings(GEMINI_API_KEY="")
    def test_calculator_returns_503_when_no_llm_key_configured(self):
        with self.assertRaises(AIConfigurationError):
            CalculatorAgent(llm_client=LLMClient(api_key="")).propose(
                budget_pln=Decimal("5000.00"), use_case="gaming"
            )
        calc_resp = self.client.post(
            "/api/calculator/propose/",
            {"budget_pln": "5000.00", "use_case": "gaming"},
            format="json",
        )
        self.assertEqual(calc_resp.status_code, 503)

    def test_logarithmic_leveling_and_leaderboard(self):
        delta_1_to_2 = User.xp_for_level(2) - User.xp_for_level(1)
        delta_4_to_5 = User.xp_for_level(5) - User.xp_for_level(4)
        delta_9_to_10 = User.xp_for_level(10) - User.xp_for_level(9)
        self.assertGreater(delta_4_to_5, delta_1_to_2)
        self.assertGreater(delta_9_to_10, delta_4_to_5)

        self.alice.award_xp(250, "Active contributor")
        self.assertEqual(self.alice.level, User.calculate_level(250))

        resp = self.client.get("/api/accounts/leaderboard/")
        self.assertEqual(resp.status_code, 200)
        results = resp.data["results"]
        self.assertEqual(results[0]["username"], "alice")
        self.assertEqual(results[0]["level"], self.alice.level)
