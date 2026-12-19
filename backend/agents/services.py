"""Tool-calling AI agents implementing the autonomous workflows defined in vision.md."""

from __future__ import annotations

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from collections.abc import Iterator
from decimal import Decimal
from typing import Any, Callable
from urllib.parse import quote_plus

import aiohttp

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from google.genai import types
from pydantic import BaseModel, Field

from accounts.models import BanType
from builds.models import Build, BuildComment
from forum.models import Post, Thread
from moderation.models import ContentFlag
from moderation.services import ban_user, set_content_deleted
from notifications.services import notify_user
from parts.models import Part, PartOffer, PriceHistory, Reflink, Retailer

from .benchmarks import BenchmarkEnricher, BenchmarkStats
from .deduplicator import DeduplicationStats, PartDeduplicator
from .llm import (
    AIConfigurationError,
    LLMClient,
    LLMRequestError,
    build_tool_declaration,
    get_model_for_agent,
    get_timeout_for_agent,
)
from .models import AgentRun
from .normalizer import (
    RETAILER_IMAGE_PRIORITY,
    apply_product_details,
    ensure_polish_retailers,
    ingest_listings,
)
from .retailers import (
    DEFAULT_HEADERS,
    RETAILER_FETCHERS,
    is_low_res_image_url,
    resolve_retailer_slugs,
)

logger = logging.getLogger(__name__)

User = get_user_model()

POLISH_RETAILERS = [
    ("x-kom", "x-kom", "https://www.x-kom.pl"),
    ("Morele", "morele", "https://www.morele.net"),
    ("MediaMarkt", "mediamarkt", "https://mediamarkt.pl"),
]


def _tool_schema(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str] | None = None,
) -> types.FunctionDeclaration:
    """Build a native Gemini FunctionDeclaration."""
    return build_tool_declaration(
        name=name,
        description=description,
        properties=properties,
        required=required,
    )


def _to_json_safe_dict(result: Any) -> dict[str, Any]:
    """Normalize a tool return value into a JSON-serializable dict for Gemini FunctionResponse."""
    normalized = json.loads(json.dumps(result, default=str))
    return normalized if isinstance(normalized, dict) else {"result": normalized}


class FiltrationVerdict(BaseModel):
    """Structured output schema enforced by Gemini for FiltrationAgent."""

    flagged: bool = Field(description="Whether the content violates community guidelines.")
    category: str = Field(
        description="Violation category: off_topic, vulgar, abusive, political, religious, spam, or other."
    )
    reason: str = Field(description="Short explanation of the decision.")
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence score from 0.0 to 1.0.")


def _parse_json_content(content: str) -> dict[str, Any]:
    """Extract a JSON object from an LLM text response (handling optional markdown fences)."""
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        cleaned = "\n".join(lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]).strip()
    return json.loads(cleaned)


class BaseAgent(ABC):
    """Base AI agent with integrated Gemini tool-calling loop and AgentRun audit logging."""

    agent_name: str
    system_prompt: str = "You are an autonomous BuildBoard AI agent."
    max_steps: int = 8
    temperature: float = 0.2

    def __init__(self, llm_client: LLMClient | None = None):
        self.llm = llm_client or LLMClient(
            model=get_model_for_agent(self.agent_name),
            timeout=get_timeout_for_agent(self.agent_name),
        )
        self.last_thoughts: str = ""
        self.last_thinking_steps: list[dict[str, Any]] = []

    def get_tools(self) -> dict[str, tuple[types.FunctionDeclaration, Callable[..., Any]]]:
        """Return mapping of tool_name -> (FunctionDeclaration, callable_handler)."""
        return {}

    def iter_agent_loop(
        self,
        user_prompt: str,
        *,
        json_mode: bool = False,
        response_schema: Any = None,
        include_thoughts: bool = False,
        thinking_level: str | None = None,
        stream: bool = False,
    ) -> Iterator[dict[str, Any]]:
        """Run Gemini with tools, yielding thought & tool events and ending with a `final` event."""
        tools_map = self.get_tools()
        tool_declarations = [decl for decl, _ in tools_map.values()] or None
        contents: list[types.Content] = [
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_prompt)],
            )
        ]
        trace: list[dict[str, Any]] = []
        thought_blocks: list[str] = []
        thinking_steps: list[dict[str, Any]] = []

        for step_idx in range(1, self.max_steps + 1):
            gen_kwargs: dict[str, Any] = {
                "contents": contents,
                "system_instruction": self.system_prompt,
                "tools": tool_declarations,
                "temperature": self.temperature,
                "json_mode": json_mode and not tool_declarations,
                "response_schema": response_schema if not tool_declarations else None,
            }
            if include_thoughts:
                gen_kwargs["include_thoughts"] = True
            if thinking_level:
                gen_kwargs["thinking_level"] = thinking_level

            if stream:
                response = None
                for evt_type, payload in self.llm.generate_stream(**gen_kwargs):
                    if evt_type == "thought":
                        yield {"type": "thought_delta", "step": step_idx, "delta": payload}
                    elif evt_type == "final":
                        response = payload
                if response is None:
                    raise LLMRequestError("Gemini stream ended without a final response.")
            else:
                response = self.llm.generate(**gen_kwargs)

            if getattr(response, "thoughts", ""):
                thought_text = response.thoughts.strip()
                thought_blocks.append(thought_text)
                step_entry = {"type": "thought", "step": step_idx, "content": thought_text}
                thinking_steps.append(step_entry)
                yield step_entry

            if not response.tool_calls:
                self.last_thoughts = "\n\n".join(thought_blocks)
                self.last_thinking_steps = thinking_steps
                yield {
                    "type": "final",
                    "text": response.text,
                    "trace": trace,
                    "thinking_process": self.last_thoughts,
                    "thinking_steps": thinking_steps,
                }
                return

            if response.raw_content is not None:
                contents.append(response.raw_content)
            else:
                contents.append(
                    types.Content(
                        role="model",
                        parts=[
                            types.Part.from_function_call(name=tc.name, args=tc.args)
                            for tc in response.tool_calls
                        ],
                    )
                )

            response_parts: list[types.Part] = []
            for tc in response.tool_calls:
                fn_name = tc.name
                args = tc.args or {}
                yield {"type": "tool_call", "step": step_idx, "tool": fn_name, "args": args}
                if fn_name not in tools_map:
                    result: Any = {"error": f"Unknown tool '{fn_name}'."}
                else:
                    _, handler = tools_map[fn_name]
                    try:
                        result = handler(**args)
                    except Exception as exc:
                        logger.warning("Agent %s tool '%s' failed: %s", self.agent_name, fn_name, exc)
                        result = {"error": str(exc)}
                trace.append({"tool": fn_name, "args": args, "result": result})
                result_summary: dict[str, Any] = {
                    "type": "tool_result",
                    "step": step_idx,
                    "tool": fn_name,
                    "args": args,
                }
                if isinstance(result, list):
                    result_summary["result_count"] = len(result)
                elif isinstance(result, dict) and "error" in result:
                    result_summary["error"] = result["error"]
                thinking_steps.append(result_summary)
                yield result_summary
                response_parts.append(
                    types.Part.from_function_response(
                        name=fn_name,
                        id=tc.id,
                        response=_to_json_safe_dict(result),
                    )
                )
            contents.append(types.Content(role="user", parts=response_parts))

        self.last_thoughts = "\n\n".join(thought_blocks)
        self.last_thinking_steps = thinking_steps
        yield {
            "type": "final",
            "text": "Max agent steps reached.",
            "trace": trace,
            "thinking_process": self.last_thoughts,
            "thinking_steps": thinking_steps,
        }

    def run_agent_loop(
        self,
        user_prompt: str,
        *,
        json_mode: bool = False,
        response_schema: Any = None,
        include_thoughts: bool = False,
        thinking_level: str | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Run Gemini with this agent's tools until it produces a final response."""
        final_text = "Max agent steps reached."
        trace: list[dict[str, Any]] = []
        for event in self.iter_agent_loop(
            user_prompt,
            json_mode=json_mode,
            response_schema=response_schema,
            include_thoughts=include_thoughts,
            thinking_level=thinking_level,
            stream=False,
        ):
            if event["type"] == "final":
                final_text = event["text"]
                trace = event["trace"]
        return final_text, trace

    def run(self, **kwargs) -> AgentRun:
        run_log = AgentRun.objects.create(agent_name=self.agent_name, status=AgentRun.Status.RUNNING)
        try:
            items_processed, summary, details = self.execute(**kwargs)
            run_log.status = AgentRun.Status.SUCCEEDED
            run_log.items_processed = items_processed
            run_log.summary = summary
            run_log.details = {"model": self.llm.model, **details}
        except Exception as exc:
            run_log.status = AgentRun.Status.FAILED
            run_log.summary = str(exc)
            run_log.details = {"model": self.llm.model, "error": repr(exc)}
            raise
        finally:
            run_log.finished_at = timezone.now()
            run_log.save()
        return run_log

    @abstractmethod
    def execute(self, **kwargs) -> tuple[int, str, dict]:
        """Run agent logic and return (items_processed, summary, details)."""


class PartsFetchAgent(BaseAgent):
    """Agent that fetches PC parts from Polish retailers, normalizes them into the DB, and enriches summaries."""

    agent_name = AgentRun.AgentName.PARTS_FETCH
    system_prompt = (
        "You are BuildBoard's Parts Fetch AI Agent. Use your tools to write concise "
        "2-sentence buyer summaries for PC parts missing an ai_summary. When finished, reply with "
        "a brief summary of what you updated."
    )

    def _tool_ensure_retailers(self) -> list[dict[str, Any]]:
        retailers = ensure_polish_retailers()
        return [
            {"id": retailer.id, "name": retailer.name, "slug": retailer.slug}
            for retailer in retailers.values()
        ]

    def _tool_refresh_offers(self) -> dict[str, Any]:
        now = timezone.now()
        offers = PartOffer.objects.filter(retailer__is_active=True).select_related("part", "retailer")
        count = 0
        for offer in offers:
            offer.last_fetched_at = now
            offer.save(update_fields=["last_fetched_at"])
            PriceHistory.objects.create(offer=offer, price_pln=offer.price_pln)
            count += 1
        return {"offers_refreshed": count}

    def _tool_list_parts_without_summary(self, limit: int = 20) -> list[dict[str, Any]]:
        parts = Part.objects.filter(ai_summary="")[: int(limit)]
        return [
            {
                "part_id": p.id,
                "name": p.name,
                "manufacturer": p.manufacturer,
                "category": p.category,
                "benchmark_score": p.benchmark_score,
                "tdp_watts": p.tdp_watts,
                "specs": p.specs,
            }
            for p in parts
        ]

    def _tool_save_part_summary(self, part_id: int, summary: str) -> dict[str, Any]:
        updated = Part.objects.filter(pk=int(part_id)).update(ai_summary=summary.strip())
        return {"part_id": int(part_id), "updated": bool(updated)}

    def get_tools(self) -> dict[str, tuple[types.FunctionDeclaration, Callable[..., Any]]]:
        return {
            "ensure_retailers": (
                _tool_schema("ensure_retailers", "Ensure all supported Polish retailers exist in DB.", {}),
                self._tool_ensure_retailers,
            ),
            "refresh_offers": (
                _tool_schema("refresh_offers", "Refresh active retailer offers and snapshot price history.", {}),
                self._tool_refresh_offers,
            ),
            "list_parts_without_summary": (
                _tool_schema(
                    "list_parts_without_summary",
                    "List PC parts that do not yet have an AI summary.",
                    {"limit": {"type": "integer"}},
                ),
                self._tool_list_parts_without_summary,
            ),
            "save_part_summary": (
                _tool_schema(
                    "save_part_summary",
                    "Persist an AI-generated summary for a specific part.",
                    {"part_id": {"type": "integer"}, "summary": {"type": "string"}},
                    required=["part_id", "summary"],
                ),
                self._tool_save_part_summary,
            ),
        }

    async def fetch_from_retailers_async(
        self,
        *,
        retailers: list[str] | None = None,
        categories: list[str] | None = None,
        max_pages: int | None = None,
    ) -> tuple[list[Any], dict[str, int], list[str]]:
        """Concurrently fetch raw PC part listings from all requested Polish retailers via aiohttp."""
        target_slugs = resolve_retailer_slugs(retailers)
        timeout_seconds = int(getattr(settings, "PARTS_FETCH_REQUEST_TIMEOUT", 20))

        async def _fetch_retailer(
            slug: str,
            session: aiohttp.ClientSession,
        ) -> tuple[str, list[Any], list[str]]:
            fetcher_cls = RETAILER_FETCHERS.get(slug)
            if fetcher_cls is None:
                return slug, [], []
            fetcher = fetcher_cls(max_pages=max_pages)
            items, errors = await fetcher.fetch_all_async(
                categories=categories,
                max_pages=max_pages,
                session=session,
            )
            return slug, items, errors

        async with aiohttp.ClientSession(
            headers=DEFAULT_HEADERS,
            timeout=aiohttp.ClientTimeout(total=timeout_seconds),
        ) as session:
            results = await asyncio.gather(
                *(_fetch_retailer(slug, session) for slug in target_slugs)
            )

        all_listings: list[Any] = []
        per_retailer_counts: dict[str, int] = {}
        retailer_errors: list[str] = []
        for slug, items, errors in results:
            if slug in RETAILER_FETCHERS:
                per_retailer_counts[slug] = len(items)
            all_listings.extend(items)
            retailer_errors.extend(errors)

        return all_listings, per_retailer_counts, retailer_errors

    def fetch_from_retailers(
        self,
        *,
        retailers: list[str] | None = None,
        categories: list[str] | None = None,
        max_pages: int | None = None,
    ) -> tuple[list[Any], dict[str, int], list[str]]:
        """Fetch raw PC part listings concurrently across Polish retailers (asyncio + aiohttp)."""
        return asyncio.run(
            self.fetch_from_retailers_async(
                retailers=retailers,
                categories=categories,
                max_pages=max_pages,
            )
        )

    def enrich_parts_from_product_pages(
        self,
        *,
        retailers: list[str] | None = None,
        categories: list[str] | None = None,
        detail_limit: int | None = None,
    ) -> tuple[int, int, list[str]]:
        """Concurrently visit individual product detail pages via aiohttp to extract specs, images, and ratings.

        Prioritizes x-kom offers first (biggest catalog + cleanest presentation images), then falls
        back to other retailers for parts missing rich specs, high-res images, or ratings.

        Returns (pages_fetched, parts_enriched, errors).
        """
        limit = (
            detail_limit
            if detail_limit is not None
            else int(getattr(settings, "PARTS_FETCH_DETAIL_LIMIT", 40))
        )
        if limit <= 0:
            return 0, 0, []

        target_slugs = resolve_retailer_slugs(retailers)
        qs = (
            PartOffer.objects.filter(retailer__slug__in=target_slugs)
            .exclude(product_url="")
            .select_related("part", "retailer")
        )
        if categories:
            qs = qs.filter(part__category__in=categories)

        candidates: list[tuple[tuple[int, int, int, int], PartOffer]] = []
        for offer in qs:
            part = offer.part
            slug = offer.retailer.slug
            needs_image = (
                not part.image_url
                or is_low_res_image_url(part.image_url)
                or (slug == "x-kom" and part.image_source != "x-kom")
            )
            needs_rating = offer.rating is None
            needs_specs = len(part.specs or {}) < 4
            if not (needs_image or needs_rating or needs_specs):
                continue
            retailer_prio = RETAILER_IMAGE_PRIORITY.get(slug, 0)
            priority_key = (
                -retailer_prio,
                0 if needs_image else 1,
                0 if needs_specs else 1,
                0 if needs_rating else 1,
            )
            candidates.append((priority_key, offer))

        candidates.sort(key=lambda pair: pair[0])

        selected_offers: list[PartOffer] = []
        seen_part_retailer: set[tuple[int, str]] = set()
        for _, offer in candidates[:limit]:
            slug = offer.retailer.slug
            key = (offer.part_id, slug)
            if key in seen_part_retailer or slug not in RETAILER_FETCHERS:
                continue
            seen_part_retailer.add(key)
            selected_offers.append(offer)

        if not selected_offers:
            return 0, 0, []

        timeout_seconds = int(getattr(settings, "PARTS_FETCH_REQUEST_TIMEOUT", 20))
        max_concurrency = int(getattr(settings, "PARTS_FETCH_MAX_CONCURRENCY", 4))

        async def _fetch_all_details() -> list[tuple[PartOffer, Any, str | None]]:
            fetchers_cache: dict[str, Any] = {}
            semaphores: dict[str, asyncio.Semaphore] = {}

            async with aiohttp.ClientSession(
                headers=DEFAULT_HEADERS,
                timeout=aiohttp.ClientTimeout(total=timeout_seconds),
            ) as session:

                async def _fetch_one(offer: PartOffer) -> tuple[PartOffer, Any, str | None]:
                    slug = offer.retailer.slug
                    fetcher = fetchers_cache.get(slug)
                    if fetcher is None:
                        fetcher = RETAILER_FETCHERS[slug]()
                        fetchers_cache[slug] = fetcher
                    sem = semaphores.setdefault(slug, asyncio.Semaphore(max(1, max_concurrency)))
                    async with sem:
                        details, err = await fetcher.fetch_product_details_async(
                            offer.product_url, session=session
                        )
                        if fetcher.request_delay > 0:
                            await asyncio.sleep(fetcher.request_delay)
                        return offer, details, err

                return list(await asyncio.gather(*(_fetch_one(offer) for offer in selected_offers)))

        fetched_results = asyncio.run(_fetch_all_details())

        pages_fetched = 0
        parts_enriched = 0
        errors: list[str] = []
        for offer, details, err in fetched_results:
            pages_fetched += 1
            if err:
                errors.append(err)
            elif details is not None and apply_product_details(offer.part, offer, details):
                parts_enriched += 1

        return pages_fetched, parts_enriched, errors

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        retailers = kwargs.get("retailers")
        categories = kwargs.get("categories")
        max_pages = kwargs.get("max_pages")
        fetch_details = kwargs.get(
            "fetch_details",
            getattr(settings, "PARTS_FETCH_DETAILS", True),
        )
        detail_limit = kwargs.get("detail_limit")
        run_dedup = kwargs.get(
            "run_dedup",
            getattr(settings, "PARTS_FETCH_LLM_DEDUP", True),
        )
        run_benchmarks = kwargs.get(
            "run_benchmarks",
            getattr(settings, "PARTS_FETCH_BENCHMARKS", True),
        )
        generate_summaries = kwargs.get(
            "generate_summaries",
            getattr(settings, "PARTS_FETCH_GENERATE_SUMMARIES", False),
        )

        # 1. Ensure all 5 Polish retailers exist in DB
        ensure_polish_retailers()

        # 2. Crawl live listings from DOM/JSON-LD across all 5 Polish retailers (0 LLM cost)
        raw_listings, per_retailer_counts, retailer_errors = self.fetch_from_retailers(
            retailers=retailers,
            categories=categories,
            max_pages=max_pages,
        )

        # 3. Deterministic normalization and DB upsert (0 LLM cost)
        ingestion_stats = ingest_listings(raw_listings)

        # 4. Product detail page enrichment (presentation images prioritizing x-kom, ratings, full specs)
        detail_pages_fetched = 0
        detail_parts_enriched = 0
        detail_errors: list[str] = []
        if fetch_details:
            detail_pages_fetched, detail_parts_enriched, detail_errors = (
                self.enrich_parts_from_product_pages(
                    retailers=retailers,
                    categories=categories,
                    detail_limit=detail_limit,
                )
            )
            retailer_errors.extend(detail_errors)

        # 5. Low-cost LLM deduplication ONLY for ambiguous cross-retailer part clusters
        dedup_stats = DeduplicationStats(skipped_reason="Disabled.")
        if run_dedup:
            dedup_stats = PartDeduplicator().deduplicate()

        # 6. Open-source benchmark enrichment (Geekbench 6 + Blender Open Data + Spec Index; 0 LLM cost)
        benchmark_stats = BenchmarkStats()
        if run_benchmarks:
            benchmark_stats = BenchmarkEnricher().enrich_parts(categories=categories)

        # 7. Optional AI summary enrichment (disabled by default to keep LLM costs low)
        summaries_saved = 0
        llm_steps = 0
        llm_note = ""
        if generate_summaries and self.llm.is_configured and Part.objects.filter(ai_summary="").exists():
            try:
                _, trace = self.run_agent_loop(
                    "List up to 20 parts missing an ai_summary and save concise 2-sentence buyer summaries for them."
                )
                llm_steps = len(trace)
                summaries_saved = sum(
                    1
                    for step in trace
                    if step["tool"] == "save_part_summary"
                    and isinstance(step["result"], dict)
                    and step["result"].get("updated")
                )
            except (AIConfigurationError, LLMRequestError) as exc:
                llm_note = f"AI summary enrichment skipped: {exc}"
                logger.warning(llm_note)

        items_processed = (
            ingestion_stats.offers_created
            + ingestion_stats.offers_updated
            + detail_parts_enriched
            + dedup_stats.parts_deleted
            + benchmark_stats.parts_enriched
            + summaries_saved
        )
        summary = (
            f"Crawled {len(raw_listings)} listings across {len(per_retailer_counts)} retailers; "
            f"parts +{ingestion_stats.parts_created}/~{ingestion_stats.parts_updated}, "
            f"offers +{ingestion_stats.offers_created}/~{ingestion_stats.offers_updated}, "
            f"details enriched {detail_parts_enriched}/{detail_pages_fetched}, "
            f"merged {dedup_stats.parts_deleted} duplicates, "
            f"benchmarks enriched {benchmark_stats.parts_enriched}, "
            f"price snapshots +{ingestion_stats.price_snapshots_created}."
        )
        if summaries_saved:
            summary += f" AI summaries +{summaries_saved}."
        if retailer_errors:
            summary += f" ({len(retailer_errors)} retailer fetch warnings)"

        details: dict[str, Any] = {
            "per_retailer_fetched": per_retailer_counts,
            "ingestion": ingestion_stats.to_dict(),
            "product_details": {
                "pages_fetched": detail_pages_fetched,
                "parts_enriched": detail_parts_enriched,
                "errors": detail_errors[:20],
            },
            "deduplication": dedup_stats.to_dict(),
            "benchmarks": benchmark_stats.to_dict(),
            "ai_summaries_generated": summaries_saved,
            "llm_steps": llm_steps,
            "retailer_errors": retailer_errors[:25],
        }
        if llm_note:
            details["llm_note"] = llm_note

        return items_processed, summary, details


class ReflinkAgent(BaseAgent):
    """AI agent that creates, audits, and invalidates affiliate referral links."""

    agent_name = AgentRun.AgentName.REFLINK
    PROVIDER_BASE = "https://salesmasters.example/redirect?url="
    system_prompt = (
        "You are BuildBoard's Reflink AI Agent. Use your tools to inspect part offers missing "
        "referral links, verify that each product_url legitimately belongs to the stated retailer "
        "(setting is_valid=false if suspicious or malformed), create the reflinks, and invalidate "
        "any expired reflinks."
    )

    def generate_referral_url(self, product_url: str) -> str:
        return f"{self.PROVIDER_BASE}{quote_plus(product_url)}"

    def _tool_list_offers_without_reflinks(self, limit: int = 50) -> list[dict[str, Any]]:
        offers = PartOffer.objects.filter(reflink__isnull=True).select_related("part", "retailer")[: int(limit)]
        return [
            {
                "offer_id": o.id,
                "part_name": o.part.name,
                "retailer": o.retailer.name,
                "retailer_base_url": o.retailer.base_url,
                "product_url": o.product_url,
            }
            for o in offers
        ]

    def _tool_create_reflink(self, offer_id: int, is_valid: bool = True) -> dict[str, Any]:
        offer = PartOffer.objects.get(pk=int(offer_id))
        reflink, created = Reflink.objects.get_or_create(
            offer=offer,
            defaults={
                "referral_url": self.generate_referral_url(offer.product_url),
                "provider": "salesmasters",
                "is_valid": bool(is_valid),
                "last_verified_at": timezone.now(),
            },
        )
        return {"reflink_id": reflink.id, "created": created, "is_valid": reflink.is_valid}

    def _tool_invalidate_expired_reflinks(self) -> dict[str, Any]:
        now = timezone.now()
        count = Reflink.objects.filter(is_valid=True, expires_at__lt=now).update(
            is_valid=False, last_verified_at=now
        )
        return {"invalidated": count}

    def get_tools(self) -> dict[str, tuple[types.FunctionDeclaration, Callable[..., Any]]]:
        return {
            "list_offers_without_reflinks": (
                _tool_schema(
                    "list_offers_without_reflinks",
                    "List retailer part offers that do not yet have a Reflink.",
                    {"limit": {"type": "integer"}},
                ),
                self._tool_list_offers_without_reflinks,
            ),
            "create_reflink": (
                _tool_schema(
                    "create_reflink",
                    "Generate and store a referral link for an offer after auditing its URL.",
                    {"offer_id": {"type": "integer"}, "is_valid": {"type": "boolean"}},
                    required=["offer_id"],
                ),
                self._tool_create_reflink,
            ),
            "invalidate_expired_reflinks": (
                _tool_schema(
                    "invalidate_expired_reflinks",
                    "Mark all expired referral links as invalid.",
                    {},
                ),
                self._tool_invalidate_expired_reflinks,
            ),
        }

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        summary, trace = self.run_agent_loop(
            "Audit all offers missing reflinks, create their referral links, and invalidate any expired links."
        )
        created = sum(
            1
            for step in trace
            if step["tool"] == "create_reflink" and isinstance(step["result"], dict) and step["result"].get("created")
        )
        invalidated = sum(
            step["result"].get("invalidated", 0)
            for step in trace
            if step["tool"] == "invalidate_expired_reflinks" and isinstance(step["result"], dict)
        )
        return (
            created + invalidated,
            summary,
            {"created": created, "invalidated": invalidated, "steps": len(trace)},
        )


class FiltrationAgent(BaseAgent):
    """LLM-powered content filtration agent that checks new posts on the fly and in batch."""

    agent_name = AgentRun.AgentName.FILTRATION
    temperature = 0.0
    VALID_CATEGORIES = {choice[0] for choice in ContentFlag.Category.choices}
    system_prompt = (
        "You are BuildBoard's AI Filtration Agent for a PC building community. "
        "Evaluate user-generated content for violations: off_topic (completely unrelated to PCs/tech/community), "
        "vulgar (aggressive or vulgar language), abusive (harassment/hate/threats), political, religious, "
        "spam (scams/crypto/ads), or other. Be fair to normal PC hardware discussions and banter."
    )

    def analyze_text(self, text: str) -> tuple[str, str, float] | None:
        """Ask the LLM to classify a single piece of content on the fly."""
        if not text or not text.strip():
            return None

        prompt = (
            "Analyze the following BuildBoard user content and return strictly JSON: "
            '{"flagged": true/false, "category": "off_topic|vulgar|abusive|political|religious|spam|other", '
            '"reason": "short explanation", "confidence": 0.0-1.0}.\n\n'
            f"Content:\n{text[:4000]}"
        )
        raw, _ = self.run_agent_loop(
            prompt,
            json_mode=True,
            response_schema=FiltrationVerdict,
        )
        ai_result = _parse_json_content(raw)
        if not ai_result.get("flagged"):
            return None

        category = str(ai_result.get("category", ContentFlag.Category.OTHER))
        if category not in self.VALID_CATEGORIES:
            category = ContentFlag.Category.OTHER
        reason = str(ai_result.get("reason") or f"Flagged by AI FiltrationAgent ({category}).")
        confidence = max(0.0, min(1.0, float(ai_result.get("confidence", 0.85))))
        return category, reason, confidence

    def check_content(self, obj, text: str) -> ContentFlag | None:
        """On-the-fly check invoked immediately when a user creates a post, build, or comment."""
        result = self.analyze_text(text)
        if result is None:
            return None
        category, reason, confidence = result
        ct = ContentType.objects.get_for_model(obj)
        flag, created = ContentFlag.objects.get_or_create(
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
        if created and hasattr(obj, "is_flagged"):
            obj.is_flagged = True
            obj.save(update_fields=["is_flagged"])
        return flag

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
            for obj in qs:
                total_scanned += 1
                if self.check_content(obj, extractor(obj)) is not None:
                    total_flagged += 1

        summary = f"AI FiltrationAgent scanned {total_scanned} items and flagged {total_flagged}."
        return total_scanned, summary, {"scanned": total_scanned, "flagged": total_flagged}


class ModerationAgent(BaseAgent):
    """AI moderation agent that reviews pending flags and executes removals or scoped bans."""

    agent_name = AgentRun.AgentName.MODERATION
    temperature = 0.0
    system_prompt = (
        "You are BuildBoard's AI Moderation Agent. Use your tools to inspect pending ContentFlags "
        "and each author's prior moderation/ban history, then decide whether to dismiss a flag, "
        "remove the offending content, or issue a scoped ban ('comments', 'posts', or 'full') "
        "for repeat/severe offenders."
    )

    def _tool_list_pending_flags(self, limit: int = 25) -> list[dict[str, Any]]:
        flags = ContentFlag.objects.filter(status=ContentFlag.Status.PENDING).select_related(
            "content_type"
        )[: int(limit)]
        items = []
        for f in flags:
            obj = f.content_object
            author = getattr(obj, "author", None)
            items.append(
                {
                    "flag_id": f.id,
                    "content_type": f.content_type.model,
                    "object_id": f.object_id,
                    "category": f.category,
                    "reason": f.reason,
                    "confidence_score": f.confidence_score,
                    "author_id": author.id if author else None,
                    "author_username": author.username if author else None,
                    "author_prior_bans": author.bans.count() if author else 0,
                }
            )
        return items

    def _tool_remove_content(self, flag_id: int, reason: str) -> dict[str, Any]:
        flag = ContentFlag.objects.get(pk=int(flag_id))
        set_content_deleted(flag=flag, deleted=True, reason=reason, performed_by_agent=True)
        return {"flag_id": flag.id, "status": "removed"}

    def _tool_dismiss_flag(self, flag_id: int) -> dict[str, Any]:
        flag = ContentFlag.objects.get(pk=int(flag_id))
        flag.status = ContentFlag.Status.DISMISSED
        flag.resolved_at = timezone.now()
        flag.save(update_fields=["status", "resolved_at"])
        return {"flag_id": flag.id, "status": "dismissed"}

    def _tool_ban_user(self, user_id: int, ban_type: str, reason: str) -> dict[str, Any]:
        target = User.objects.get(pk=int(user_id))
        ban_user(
            target_user=target,
            reason=reason,
            ban_type_code=ban_type,
            performed_by_agent=True,
        )
        return {"user_id": target.id, "ban_type": ban_type, "banned": True}

    def get_tools(self) -> dict[str, tuple[types.FunctionDeclaration, Callable[..., Any]]]:
        return {
            "list_pending_flags": (
                _tool_schema(
                    "list_pending_flags",
                    "List pending ContentFlags awaiting moderation review.",
                    {"limit": {"type": "integer"}},
                ),
                self._tool_list_pending_flags,
            ),
            "remove_content": (
                _tool_schema(
                    "remove_content",
                    "Soft-delete flagged content and mark the flag as removed.",
                    {"flag_id": {"type": "integer"}, "reason": {"type": "string"}},
                    required=["flag_id", "reason"],
                ),
                self._tool_remove_content,
            ),
            "dismiss_flag": (
                _tool_schema(
                    "dismiss_flag",
                    "Dismiss a false-positive ContentFlag.",
                    {"flag_id": {"type": "integer"}},
                    required=["flag_id"],
                ),
                self._tool_dismiss_flag,
            ),
            "ban_user": (
                _tool_schema(
                    "ban_user",
                    "Issue a scoped ban ('comments', 'posts', or 'full') to a user.",
                    {
                        "user_id": {"type": "integer"},
                        "ban_type": {"type": "string", "enum": [BanType.COMMENTS, BanType.POSTS, BanType.FULL]},
                        "reason": {"type": "string"},
                    },
                    required=["user_id", "ban_type", "reason"],
                ),
                self._tool_ban_user,
            ),
        }

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        summary, trace = self.run_agent_loop(
            "Review all pending content flags and take appropriate moderation actions."
        )
        removed = sum(1 for s in trace if s["tool"] == "remove_content")
        dismissed = sum(1 for s in trace if s["tool"] == "dismiss_flag")
        banned = sum(1 for s in trace if s["tool"] == "ban_user")
        return (
            removed + dismissed,
            summary,
            {"removed": removed, "dismissed": dismissed, "banned": banned, "steps": len(trace)},
        )


class NotificationAgent(BaseAgent):
    """AI agent that composes and dispatches notifications to BuildBoard users."""

    agent_name = AgentRun.AgentName.NOTIFICATION
    temperature = 0.3
    system_prompt = (
        "You are BuildBoard's AI Notification Agent. Craft clear, friendly notifications for "
        "PC building enthusiasts and dispatch them using the send_notification tool."
    )

    def _tool_send_notification(
        self, user_id: int, title: str, message: str, notification_type: str = "system"
    ) -> dict[str, Any]:
        recipient = User.objects.get(pk=int(user_id))
        created = notify_user(
            recipient=recipient,
            notification_type=notification_type,
            title=title,
            message=message,
        )
        return {"user_id": recipient.id, "sent": bool(created)}

    def get_tools(self) -> dict[str, tuple[types.FunctionDeclaration, Callable[..., Any]]]:
        return {
            "send_notification": (
                _tool_schema(
                    "send_notification",
                    "Send a notification to a specific user.",
                    {
                        "user_id": {"type": "integer"},
                        "title": {"type": "string"},
                        "message": {"type": "string"},
                        "notification_type": {"type": "string"},
                    },
                    required=["user_id", "title", "message"],
                ),
                self._tool_send_notification,
            ),
        }

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        recipients = kwargs.get("recipients", [])
        recipient_info = [{"user_id": u.id, "username": u.username} for u in recipients]
        title = kwargs.get("title", "BuildBoard Update")
        message = kwargs.get("message", "Check out the latest community builds and parts.")
        notification_type = kwargs.get("notification_type", "system")

        summary, trace = self.run_agent_loop(
            json.dumps(
                {
                    "task": "Polish and dispatch this notification to every recipient listed.",
                    "recipients": recipient_info,
                    "draft_title": title,
                    "draft_message": message,
                    "notification_type": notification_type,
                }
            )
        )
        sent = sum(
            1
            for s in trace
            if s["tool"] == "send_notification" and isinstance(s["result"], dict) and s["result"].get("sent")
        )
        return sent, summary, {"sent": sent, "steps": len(trace)}


class CalculatorProposalSchema(BaseModel):
    """Validated JSON response returned by CalculatorAgent."""

    selected_offer_ids: list[int] = Field(default_factory=list)
    rationale: str = Field(default="")


class CalculatorAgent(BaseAgent):
    """AI agent that queries live DB parts/offers and designs an optimal compatible PC build."""

    agent_name = AgentRun.AgentName.CALCULATOR
    max_steps = 6
    temperature = 0.2
    system_prompt = (
        "You are BuildBoard's AI PC Build Calculator Agent. "
        "Fetch candidate in-stock parts from `get_available_catalog` in a single parallel batch "
        "(one call per category with realistic `max_price_pln` bounds for the user's budget), "
        "then immediately output your final build — do NOT loop repeatedly. "
        "Rules:\n"
        "1. STRICT BUDGET: Sum every selected part's exact `price_pln` carefully step-by-step "
        "and keep the total strictly <= `budget_pln` (aim for 92-100% of budget, NEVER exceed it).\n"
        "2. BALANCE: Allocate ~50-60% of budget to CPU+GPU on GPU builds (scaling with budget) "
        "and never spend more on the motherboard than on RAM.\n"
        "3. COMPATIBILITY: Verify matching CPU/motherboard socket, DDR4 vs DDR5 memory type, "
        "case form factor, and adequate PSU wattage.\n"
        "4. RATIONALE: Explain the part choices, balance, and compatibility concisely. "
        "Do NOT write a summed total price in `rationale` (the UI displays the exact live database total separately).\n"
        "Return strictly valid JSON (no markdown fences): "
        '{"selected_offer_ids": [int, ...], "rationale": "concise explanation"}.'
    )

    COMPACT_SPEC_KEYS = {
        "socket",
        "cores",
        "threads",
        "clock_ghz",
        "boost_clock_ghz",
        "cache_mb",
        "vram_gb",
        "memory_type",
        "memory_bus_bit",
        "capacity_gb",
        "modules",
        "speed_mhz",
        "cas_latency",
        "read_speed_mb_s",
        "write_speed_mb_s",
        "interface",
        "chipset",
        "form_factor",
        "wattage",
        "efficiency",
        "modular",
        "cooling_type",
        "radiator_mm",
        "length_mm",
        "max_gpu_length_mm",
    }

    @classmethod
    def _compact_offer(cls, o: PartOffer) -> dict[str, Any]:
        compact_specs = {
            k: v
            for k, v in (o.part.specs or {}).items()
            if k in cls.COMPACT_SPEC_KEYS and v is not None and v != ""
        }
        entry: dict[str, Any] = {
            "offer_id": o.id,
            "category": o.part.category,
            "name": f"{o.part.manufacturer} {o.part.name}".strip(),
            "price_pln": float(o.price_pln),
            "retailer": o.retailer.name,
        }
        if o.part.benchmark_score:
            entry["benchmark_score"] = o.part.benchmark_score
        if o.part.tdp_watts is not None:
            entry["tdp_watts"] = o.part.tdp_watts
        if o.part.retailer_rating is not None:
            entry["rating"] = o.part.retailer_rating
        if compact_specs:
            entry["specs"] = compact_specs
        return entry

    @staticmethod
    def _sample_across_price_tiers(offers: list[PartOffer], limit: int) -> list[PartOffer]:
        """Deduplicate to cheapest offer per part and sample evenly across price tiers."""
        cheapest_by_part: dict[int, PartOffer] = {}
        for o in offers:
            prev = cheapest_by_part.get(o.part_id)
            if prev is None or o.price_pln < prev.price_pln:
                cheapest_by_part[o.part_id] = o
        ordered = sorted(cheapest_by_part.values(), key=lambda o: (o.price_pln, -o.part.benchmark_score))
        if len(ordered) <= limit:
            return ordered
        step = (len(ordered) - 1) / (limit - 1)
        return [ordered[round(i * step)] for i in range(limit)]

    def _tool_get_available_catalog(
        self,
        category: str | None = None,
        min_price_pln: float | None = None,
        max_price_pln: float | None = None,
    ) -> list[dict[str, Any]]:
        qs = PartOffer.objects.filter(in_stock=True).select_related("part", "retailer")
        if min_price_pln is not None:
            qs = qs.filter(price_pln__gte=Decimal(str(min_price_pln)))
        if max_price_pln is not None:
            qs = qs.filter(price_pln__lte=Decimal(str(max_price_pln)))

        if category:
            raw_offers = list(qs.filter(part__category=category).order_by("price_pln")[:200])
            offers = self._sample_across_price_tiers(raw_offers, limit=25)
        else:
            offers = []
            for cat_value, _ in Part.Category.choices:
                if cat_value == Part.Category.OTHER:
                    continue
                cat_raw = list(qs.filter(part__category=cat_value).order_by("price_pln")[:150])
                offers.extend(self._sample_across_price_tiers(cat_raw, limit=10))

        return [self._compact_offer(o) for o in offers]

    def get_tools(self) -> dict[str, tuple[types.FunctionDeclaration, Callable[..., Any]]]:
        return {
            "get_available_catalog": (
                _tool_schema(
                    "get_available_catalog",
                    "Query compact in-stock PC part offers from the BuildBoard database, optionally filtered by category and min/max price in PLN.",
                    {
                        "category": {
                            "type": "string",
                            "enum": [c[0] for c in Part.Category.choices],
                        },
                        "min_price_pln": {"type": "number"},
                        "max_price_pln": {"type": "number"},
                    },
                ),
                self._tool_get_available_catalog,
            ),
        }

    def _build_proposal_prompt(
        self,
        *,
        budget_pln: Decimal,
        use_case: str,
        priorities: dict | None,
    ) -> str:
        return json.dumps(
            {
                "budget_pln": float(budget_pln),
                "use_case": use_case,
                "priorities": priorities or {},
                "instruction": (
                    "Inspect available in-stock offers using get_available_catalog, keep the sum "
                    "of all selected part prices strictly <= budget_pln, and return strictly JSON: "
                    '{"selected_offer_ids": [int, ...], "rationale": "..."} without claiming a '
                    "summed total price in the rationale."
                ),
            }
        )

    def _resolve_proposal(
        self,
        raw: str,
        *,
        trace: list[dict[str, Any]],
        thinking_process: str,
        thinking_steps: list[dict[str, Any]],
    ) -> dict[str, Any]:
        try:
            parsed = CalculatorProposalSchema.model_validate(_parse_json_content(raw))
        except Exception as exc:
            raise LLMRequestError(f"Calculator AI returned invalid proposal JSON: {exc}") from exc

        # Preserve order while deduplicating offer IDs
        offer_ids = list(dict.fromkeys(parsed.selected_offer_ids))
        offers_by_id = {
            o.id: o
            for o in PartOffer.objects.filter(id__in=offer_ids, in_stock=True).select_related(
                "part", "retailer", "reflink"
            )
        }

        selected: list[dict[str, Any]] = []
        total_price = Decimal("0.00")
        total_benchmark = 0.0
        for oid in offer_ids:
            offer = offers_by_id.get(oid)
            if offer is None:
                continue
            reflink_url = None
            if hasattr(offer, "reflink") and offer.reflink.is_valid:
                reflink_url = offer.reflink.referral_url
            selected.append(
                {
                    "category": offer.part.category,
                    "part_id": offer.part_id,
                    "part_name": offer.part.name,
                    "manufacturer": offer.part.manufacturer,
                    "benchmark_score": offer.part.benchmark_score,
                    "retailer": offer.retailer.name,
                    "offer_id": offer.id,
                    "price_pln": str(offer.price_pln),
                    "buy_url": reflink_url or offer.product_url,
                }
            )
            total_price += offer.price_pln
            total_benchmark += offer.part.benchmark_score

        return {
            "proposed_parts": selected,
            "total_price_pln": total_price,
            "estimated_benchmark_score": round(total_benchmark, 2),
            "rationale": parsed.rationale.strip(),
            "thinking_process": thinking_process,
            "thinking_steps": thinking_steps,
            "steps": len(trace),
        }

    def propose(
        self,
        *,
        budget_pln: Decimal,
        use_case: str = "gaming",
        priorities: dict | None = None,
    ) -> dict[str, Any]:
        """Run the AI Calculator Agent and resolve its chosen offer_ids against the DB."""
        include_thoughts = bool(getattr(settings, "GEMINI_CALCULATOR_INCLUDE_THOUGHTS", True))
        thinking_level = getattr(settings, "GEMINI_CALCULATOR_THINKING_LEVEL", "") or None
        raw, trace = self.run_agent_loop(
            self._build_proposal_prompt(
                budget_pln=budget_pln,
                use_case=use_case,
                priorities=priorities,
            ),
            include_thoughts=include_thoughts,
            thinking_level=thinking_level,
        )
        return self._resolve_proposal(
            raw,
            trace=trace,
            thinking_process=self.last_thoughts,
            thinking_steps=self.last_thinking_steps,
        )

    def propose_stream(
        self,
        *,
        budget_pln: Decimal,
        use_case: str = "gaming",
        priorities: dict | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Stream live Gemini thoughts & tool steps, then emit the resolved `proposal` event."""
        include_thoughts = bool(getattr(settings, "GEMINI_CALCULATOR_INCLUDE_THOUGHTS", True))
        thinking_level = getattr(settings, "GEMINI_CALCULATOR_THINKING_LEVEL", "") or None
        prompt = self._build_proposal_prompt(
            budget_pln=budget_pln,
            use_case=use_case,
            priorities=priorities,
        )
        for event in self.iter_agent_loop(
            prompt,
            include_thoughts=include_thoughts,
            thinking_level=thinking_level,
            stream=True,
        ):
            if event["type"] == "final":
                proposal = self._resolve_proposal(
                    event["text"],
                    trace=event["trace"],
                    thinking_process=event["thinking_process"],
                    thinking_steps=event["thinking_steps"],
                )
                yield {"type": "proposal", "proposal": proposal}
            else:
                yield event

    def execute(self, **kwargs) -> tuple[int, str, dict]:
        budget_pln = Decimal(str(kwargs.get("budget_pln", "5000.00")))
        use_case = kwargs.get("use_case", "gaming")
        priorities = kwargs.get("priorities")
        proposal = self.propose(budget_pln=budget_pln, use_case=use_case, priorities=priorities)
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
                "steps": proposal["steps"],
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
