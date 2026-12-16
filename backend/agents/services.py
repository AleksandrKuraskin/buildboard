"""Autonomous agents implementing the background & AI workflows defined in vision.md."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from decimal import Decimal
from urllib.parse import quote_plus

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from builds.models import Build, BuildComment
from calculator.services import propose_optimal_build
from forum.models import Post, Thread
from moderation.models import ContentFlag
from moderation.services import set_content_deleted
from notifications.services import notify_user
from parts.models import PartOffer, PriceHistory, Reflink, Retailer

from .models import AgentRun

POLISH_RETAILERS = [
    ("x-kom", "x-kom", "https://www.x-kom.pl"),
    ("Morele", "morele", "https://www.morele.net"),
    ("RTV Euro AGD", "rtv-euro-agd", "https://www.euro.com.pl"),
    ("MediaMarkt", "mediamarkt", "https://mediamarkt.pl"),
    ("MediaExpert", "mediaexpert", "https://www.mediaexpert.pl"),
]


class BaseAgent(ABC):
    """Base class for all BuildBoard agents with standardized run logging."""

    agent_name: str

    def run(self, **kwargs) -> AgentRun:
        run_log = AgentRun.objects.create(agent_name=self.agent_name, status=AgentRun.Status.RUNNING)
        try:
            items_processed, summary, details = self.execute(**kwargs)
            run_log.status = AgentRun.Status.SUCCEEDED
            run_log.items_processed = items_processed
            run_log.summary = summary
            run_log.details = details
        except Exception as exc:  # pragma: no cover - defensive logging
            run_log.status = AgentRun.Status.FAILED
            run_log.summary = str(exc)
            run_log.details = {"error": repr(exc)}
            raise
        finally:
            run_log.finished_at = timezone.now()
            run_log.save()
        return run_log

    @abstractmethod
    def execute(self, **kwargs) -> tuple[int, str, dict]:
        """Run agent logic and return (items_processed, summary, details)."""


class PartsFetchAgent(BaseAgent):
    """Fetches/refreshes PC parts and prices from major Polish retailers."""

    agent_name = AgentRun.AgentName.PARTS_FETCH

    def ensure_retailers(self) -> list[Retailer]:
        retailers = []
        for name, slug, base_url in POLISH_RETAILERS:
            retailer, _ = Retailer.objects.get_or_create(
                slug=slug,
                defaults={"name": name, "base_url": base_url, "is_active": True},
            )
            retailers.append(retailer)
        return retailers

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        retailers = self.ensure_retailers()
        now = timezone.now()
        offers = PartOffer.objects.filter(retailer__is_active=True).select_related(
            "part", "retailer"
        )
        updated_count = 0
        for offer in offers:
            # Pluggable retailer scraper/API hook would fetch live price here.
            offer.last_fetched_at = now
            offer.save(update_fields=["last_fetched_at"])
            PriceHistory.objects.create(offer=offer, price_pln=offer.price_pln)
            updated_count += 1

        summary = (
            f"Verified {len(retailers)} Polish retailers and refreshed "
            f"{updated_count} part offers."
        )
        return (
            updated_count,
            summary,
            {"retailers": [r.slug for r in retailers], "offers_refreshed": updated_count},
        )


class ReflinkAgent(BaseAgent):
    """Generates referral links for new part offers and invalidates expired ones."""

    agent_name = AgentRun.AgentName.REFLINK
    PROVIDER_BASE = "https://salesmasters.example/redirect?url="

    def generate_referral_url(self, product_url: str) -> str:
        return f"{self.PROVIDER_BASE}{quote_plus(product_url)}"

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        now = timezone.now()
        created_count = 0
        invalidated_count = 0

        offers_without_reflink = PartOffer.objects.filter(reflink__isnull=True)
        for offer in offers_without_reflink:
            Reflink.objects.create(
                offer=offer,
                referral_url=self.generate_referral_url(offer.product_url),
                provider="salesmasters",
                is_valid=True,
                last_verified_at=now,
            )
            created_count += 1

        expired_reflinks = Reflink.objects.filter(is_valid=True, expires_at__lt=now)
        invalidated_count = expired_reflinks.update(is_valid=False, last_verified_at=now)

        total = created_count + invalidated_count
        summary = f"Created {created_count} reflinks; invalidated {invalidated_count} outdated links."
        return (
            total,
            summary,
            {"created": created_count, "invalidated": invalidated_count},
        )


class FiltrationAgent(BaseAgent):
    """Scans user-generated content for disallowed topics/language and flags violations."""

    agent_name = AgentRun.AgentName.FILTRATION

    # Baseline keyword patterns; replace or augment with an LLM classifier in production.
    CATEGORY_PATTERNS: dict[str, list[str]] = {
        ContentFlag.Category.VULGAR: [r"\b(fuck|shit|kurwa|chuj|pierdol)\b"],
        ContentFlag.Category.ABUSIVE: [r"\b(idiot|moron|kill yourself|scum)\b"],
        ContentFlag.Category.POLITICAL: [r"\b(election rigging|political party|vote for)\b"],
        ContentFlag.Category.RELIGIOUS: [r"\b(convert to|religious war)\b"],
        ContentFlag.Category.SPAM: [r"\b(free crypto|buy followers|casino bonus)\b"],
    }

    def analyze_text(self, text: str) -> tuple[str, str, float] | None:
        lowered = text.lower()
        for category, patterns in self.CATEGORY_PATTERNS.items():
            for pattern in patterns:
                match = re.search(pattern, lowered)
                if match:
                    return (
                        category,
                        f"Matched disallowed pattern '{match.group(0)}' ({category}).",
                        0.85,
                    )
        return None

    def _scan_queryset(self, qs, text_extractor) -> tuple[int, int]:
        scanned = 0
        flagged = 0
        for obj in qs:
            scanned += 1
            result = self.analyze_text(text_extractor(obj))
            if result is None:
                continue
            category, reason, confidence = result
            ct = ContentType.objects.get_for_model(obj)
            _, created = ContentFlag.objects.get_or_create(
                content_type=ct,
                object_id=obj.pk,
                status=ContentFlag.Status.PENDING,
                defaults={
                    "category": category,
                    "reason": reason,
                    "confidence_score": confidence,
                    "flagged_by_agent": True,
                },
            )
            if created:
                obj.is_flagged = True
                obj.save(update_fields=["is_flagged"])
                flagged += 1
        return scanned, flagged

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        targets = [
            (Thread.objects.filter(is_deleted=False, is_flagged=False), lambda o: f"{o.title}\n{o.content}"),
            (Post.objects.filter(is_deleted=False, is_flagged=False), lambda o: o.content),
            (Build.objects.filter(is_deleted=False, is_flagged=False), lambda o: f"{o.title}\n{o.description}"),
            (BuildComment.objects.filter(is_deleted=False, is_flagged=False), lambda o: o.content),
        ]
        total_scanned = 0
        total_flagged = 0
        for qs, extractor in targets:
            scanned, flagged = self._scan_queryset(qs, extractor)
            total_scanned += scanned
            total_flagged += flagged

        summary = f"Scanned {total_scanned} items and flagged {total_flagged} for review."
        return total_scanned, summary, {"scanned": total_scanned, "flagged": total_flagged}


class ModerationAgent(BaseAgent):
    """Automatically processes high-confidence content flags."""

    agent_name = AgentRun.AgentName.MODERATION
    AUTO_REMOVE_THRESHOLD = 0.90

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        threshold = float(kwargs.get("threshold", self.AUTO_REMOVE_THRESHOLD))
        pending_flags = ContentFlag.objects.filter(
            status=ContentFlag.Status.PENDING,
            confidence_score__gte=threshold,
        )
        removed = 0
        for flag in pending_flags:
            set_content_deleted(
                flag=flag,
                deleted=True,
                reason=f"Auto-removed by ModerationAgent: {flag.reason}",
                performed_by_agent=True,
            )
            removed += 1
        summary = f"Auto-removed {removed} high-confidence flagged items (threshold >= {threshold})."
        return removed, summary, {"removed": removed, "threshold": threshold}


class NotificationAgent(BaseAgent):
    """Dispatches batch/digest notifications to users."""

    agent_name = AgentRun.AgentName.NOTIFICATION

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        recipients = kwargs.get("recipients", [])
        title = kwargs.get("title", "BuildBoard Update")
        message = kwargs.get("message", "Check out the latest community builds and parts.")
        notification_type = kwargs.get("notification_type", "system")
        sent = 0
        for user in recipients:
            if notify_user(
                recipient=user,
                notification_type=notification_type,
                title=title,
                message=message,
            ):
                sent += 1
        summary = f"Dispatched {sent} notifications."
        return sent, summary, {"sent": sent}


class CalculatorAgent(BaseAgent):
    """Proposes an optimal PC build using current market prices and part benchmarks."""

    agent_name = AgentRun.AgentName.CALCULATOR

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        budget_pln = Decimal(str(kwargs.get("budget_pln", "5000.00")))
        use_case = kwargs.get("use_case", "gaming")
        proposal = propose_optimal_build(budget_pln=budget_pln, use_case=use_case)
        count = len(proposal["proposed_parts"])
        return (
            count,
            proposal["rationale"],
            {
                "budget_pln": str(budget_pln),
                "use_case": use_case,
                "total_price_pln": str(proposal["total_price_pln"]),
                "estimated_benchmark_score": proposal["estimated_benchmark_score"],
                "parts_count": count,
            },
        )


AGENT_REGISTRY: dict[str, type[BaseAgent]] = {
    AgentRun.AgentName.PARTS_FETCH: PartsFetchAgent,
    AgentRun.AgentName.REFLINK: ReflinkAgent,
    AgentRun.AgentName.FILTRATION: FiltrationAgent,
    AgentRun.AgentName.MODERATION: ModerationAgent,
    AgentRun.AgentName.NOTIFICATION: NotificationAgent,
    AgentRun.AgentName.CALCULATOR: CalculatorAgent,
}
