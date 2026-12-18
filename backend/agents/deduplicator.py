"""Low-cost LLM deduplicator for merging identical PC parts named differently across retailers.

How it stays inexpensive:
  1. Crawling and normalization are 100% deterministic (0 LLM calls).
  2. Candidate blocking groups parts by (category, shared model-number token such as
     '7800x3d', '4070', 'b650m', 'rm850e'), so unrelated parts are never sent to an LLM.
  3. Only ambiguous clusters of 2+ parts are sent in compact batches to the cheapest fast
     model (`gemini-3.5-flash-lite`) with strict structured JSON output.
"""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from django.db import transaction
from google.genai import types
from pydantic import BaseModel, Field

from builds.models import BuildPart
from parts.models import Part, PartOffer, PartReview, PriceHistory

from .llm import AIConfigurationError, LLMClient, LLMRequestError, get_model_for_agent
from .normalizer import recompute_part_retailer_rating, should_replace_part_image

logger = logging.getLogger(__name__)

# Generic spec/unit tokens that should NOT be used as blocking keys for deduplication
GENERIC_TOKENS = {
    "ddr3", "ddr4", "ddr5", "gddr6", "gddr6x", "gddr7",
    "pcie", "pcie4", "pcie5", "gen3", "gen4", "gen5",
    "nvme", "sata", "sata3", "atx", "matx", "itx", "sfx",
    "am4", "am5", "lga1700", "lga1851", "lga1200",
    "2x8gb", "2x16gb", "2x32gb", "2x24gb", "4x16gb",
    "8gb", "12gb", "16gb", "24gb", "32gb", "48gb", "64gb", "128gb", "256gb", "512gb",
    "500gb", "1tb", "2tb", "4tb", "8tb",
    "500w", "550w", "600w", "650w", "700w", "750w", "800w", "850w", "1000w", "1200w",
    "120mm", "140mm", "240mm", "280mm", "360mm", "420mm",
    "3200mhz", "3600mhz", "5200mhz", "5600mhz", "6000mhz", "6400mhz", "7200mhz",
    "cl16", "cl18", "cl30", "cl32", "cl36", "cl38", "cl40",
    "usb3", "usb4", "wifi6", "wifi6e", "wifi7", "rgb", "argb", "v2", "rev2",
}

MODEL_TOKEN_RE = re.compile(r"\b[a-z0-9]{3,20}\b", re.IGNORECASE)


class DuplicateGroup(BaseModel):
    """A confirmed set of Part IDs that represent the exact same physical hardware SKU."""

    canonical_id: int = Field(description="The Part ID to keep as the canonical record.")
    duplicate_ids: list[int] = Field(
        description="Other Part IDs in the same cluster that are exact duplicates of canonical_id."
    )


class DuplicateMergePlan(BaseModel):
    """Structured output returned by Gemini for a batch of candidate clusters."""

    merges: list[DuplicateGroup] = Field(default_factory=list)


@dataclass
class DeduplicationStats:
    """Counters summarizing a deduplication pass."""

    clusters_evaluated: int = 0
    llm_batches: int = 0
    groups_merged: int = 0
    parts_deleted: int = 0
    offers_migrated: int = 0
    skipped_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "clusters_evaluated": self.clusters_evaluated,
            "llm_batches": self.llm_batches,
            "groups_merged": self.groups_merged,
            "parts_deleted": self.parts_deleted,
            "offers_migrated": self.offers_migrated,
        }
        if self.skipped_reason:
            data["skipped_reason"] = self.skipped_reason
        return data


def extract_model_tokens(part: Part) -> set[str]:
    """Extract distinctive alphanumeric model tokens (must contain a digit) for blocking."""
    text = f"{part.name} {part.model_number}".lower()
    tokens: set[str] = set()
    for match in MODEL_TOKEN_RE.findall(text):
        if match in GENERIC_TOKENS:
            continue
        # Distinctive hardware model identifiers contain at least one digit (e.g. 7800x3d, 4070, b650, rm850e)
        if not any(ch.isdigit() for ch in match):
            continue
        # Ignore pure numbers < 4 digits (e.g. '12', '400', '3') unless 4+ digits like '4070' or '7600'
        if match.isdigit() and len(match) < 4:
            continue
        tokens.add(match)
    return tokens


def find_candidate_clusters(
    *,
    category: str | None = None,
    max_cluster_size: int = 12,
) -> list[list[Part]]:
    """Group potentially duplicate Parts in the same category using model-token blocking.

    Uses union-find on shared distinctive model tokens so only genuinely similar parts
    (e.g. multiple listings of '7800x3d' or '4070') are clustered for LLM verification.
    """
    qs = Part.objects.prefetch_related("offers__retailer")
    if category:
        qs = qs.filter(category=category)

    by_category: dict[str, list[Part]] = defaultdict(list)
    for part in qs:
        by_category[part.category].append(part)

    clusters: list[list[Part]] = []
    for _, parts_list in by_category.items():
        if len(parts_list) < 2:
            continue

        token_to_indices: dict[str, list[int]] = defaultdict(list)
        for idx, part in enumerate(parts_list):
            for token in extract_model_tokens(part):
                token_to_indices[token].append(idx)

        parent = list(range(len(parts_list)))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        for indices in token_to_indices.values():
            # Skip overly broad tokens that would cluster unrelated products
            if len(indices) < 2 or len(indices) > max_cluster_size:
                continue
            first = indices[0]
            for other in indices[1:]:
                union(first, other)

        grouped: dict[int, list[Part]] = defaultdict(list)
        for idx, part in enumerate(parts_list):
            grouped[find(idx)].append(part)

        for group in grouped.values():
            if 2 <= len(group) <= max_cluster_size:
                clusters.append(group)

    return clusters


def merge_parts(canonical_id: int, duplicate_ids: list[int]) -> tuple[int, int]:
    """Transactionally merge duplicate Part rows into canonical_id.

    Returns (parts_deleted, offers_migrated).
    """
    dup_ids = [did for did in duplicate_ids if did != canonical_id]
    if not dup_ids:
        return 0, 0

    parts_deleted = 0
    offers_migrated = 0

    with transaction.atomic():
        canonical = Part.objects.select_for_update().filter(pk=canonical_id).first()
        if canonical is None:
            return 0, 0

        duplicates = list(Part.objects.select_for_update().filter(pk__in=dup_ids))
        if not duplicates:
            return 0, 0

        updated_fields: set[str] = set()
        for dup in duplicates:
            # 1. Merge missing metadata onto canonical (respecting x-kom image priority)
            if not canonical.model_number and dup.model_number:
                canonical.model_number = dup.model_number
                updated_fields.add("model_number")
            if not canonical.ean and dup.ean:
                canonical.ean = dup.ean
                updated_fields.add("ean")
            if should_replace_part_image(
                canonical.image_url,
                canonical.image_source,
                dup.image_url,
                dup.image_source,
            ):
                canonical.image_url = dup.image_url
                canonical.image_source = dup.image_source
                updated_fields.update({"image_url", "image_source"})
            if canonical.tdp_watts is None and dup.tdp_watts is not None:
                canonical.tdp_watts = dup.tdp_watts
                updated_fields.add("tdp_watts")
            if not canonical.description and dup.description:
                canonical.description = dup.description
                updated_fields.add("description")
            if canonical.release_year is None and dup.release_year is not None:
                canonical.release_year = dup.release_year
                updated_fields.add("release_year")
            if not canonical.ai_summary and dup.ai_summary:
                canonical.ai_summary = dup.ai_summary
                updated_fields.add("ai_summary")
            if canonical.benchmark_score == 0.0 and dup.benchmark_score > 0.0:
                canonical.benchmark_score = dup.benchmark_score
                updated_fields.add("benchmark_score")
            if dup.benchmarks:
                merged_bench = {**dup.benchmarks, **(canonical.benchmarks or {})}
                if merged_bench != (canonical.benchmarks or {}):
                    canonical.benchmarks = merged_bench
                    updated_fields.add("benchmarks")
            if dup.specs:
                merged_specs = {**dup.specs, **(canonical.specs or {})}
                if merged_specs != (canonical.specs or {}):
                    canonical.specs = merged_specs
                    updated_fields.add("specs")

            # 2. Migrate PartOffers (respecting unique_together=('part', 'retailer'))
            for dup_offer in list(dup.offers.all()):
                existing_offer = PartOffer.objects.filter(
                    part=canonical,
                    retailer_id=dup_offer.retailer_id,
                ).first()
                if existing_offer is None:
                    dup_offer.part = canonical
                    dup_offer.save(update_fields=["part", "updated_at"])
                    offers_migrated += 1
                else:
                    # Migrate price history snapshots to the kept offer
                    PriceHistory.objects.filter(offer=dup_offer).update(offer=existing_offer)
                    offer_fields = []
                    if dup_offer.last_fetched_at > existing_offer.last_fetched_at:
                        existing_offer.price_pln = dup_offer.price_pln
                        existing_offer.in_stock = dup_offer.in_stock
                        existing_offer.product_url = dup_offer.product_url
                        existing_offer.last_fetched_at = dup_offer.last_fetched_at
                        offer_fields.extend(["price_pln", "in_stock", "product_url", "last_fetched_at"])
                    if not existing_offer.image_url and dup_offer.image_url:
                        existing_offer.image_url = dup_offer.image_url
                        offer_fields.append("image_url")
                    if existing_offer.rating is None and dup_offer.rating is not None:
                        existing_offer.rating = dup_offer.rating
                        existing_offer.rating_count = dup_offer.rating_count
                        offer_fields.extend(["rating", "rating_count"])
                    if offer_fields:
                        existing_offer.save(update_fields=[*dict.fromkeys(offer_fields), "updated_at"])
                    dup_offer.delete()
                    offers_migrated += 1

            # 3. Re-point BuildPart references (PROTECT FK)
            BuildPart.objects.filter(part=dup).update(part=canonical)

            # 4. Re-point PartReview references (respecting unique_together=('part', 'author'))
            existing_reviewers = set(
                PartReview.objects.filter(part=canonical).values_list("author_id", flat=True)
            )
            for review in list(dup.reviews.all()):
                if review.author_id not in existing_reviewers:
                    review.part = canonical
                    review.save(update_fields=["part", "updated_at"])
                    existing_reviewers.add(review.author_id)
                else:
                    review.delete()

            dup.delete()
            parts_deleted += 1

        if updated_fields:
            canonical.save(update_fields=[*updated_fields, "updated_at"])
        recompute_part_retailer_rating(canonical)

    return parts_deleted, offers_migrated


class PartDeduplicator:
    """Uses a fast, low-cost Gemini model to deduplicate ambiguous cross-retailer part names."""

    SYSTEM_PROMPT = (
        "You are a PC hardware catalog deduplication expert. "
        "You receive clusters of candidate PC parts from Polish retailers. "
        "Identify ONLY pairs/groups that represent the EXACT SAME physical hardware SKU "
        "(e.g., 'AMD Ryzen 7 7800X3D' and 'AMD Ryzen 7 7800X3D, 4.2 GHz, 96 MB, BOX'). "
        "BE STRICT AND CONSERVATIVE: NEVER merge different models, different capacities "
        "(1TB vs 2TB, 16GB vs 32GB), different variants (RTX 4070 vs RTX 4070 SUPER, "
        "i5-14600K vs i5-14600KF, BOX vs TRAY if uncertain? BOX and TRAY of the same CPU "
        "are the same processor unless clearly different SKU, but NEVER merge different "
        "GPU board partners like MSI vs Gigabyte or different motherboard chipsets/sizes). "
        "For each confirmed duplicate group, pick the cleanest canonical_id and list the duplicate_ids. "
        "If a cluster has no exact duplicates, omit it."
    )

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        *,
        clusters_per_batch: int = 12,
    ):
        self.llm = llm_client or LLMClient(model=get_model_for_agent("parts_dedup"))
        self.clusters_per_batch = max(1, clusters_per_batch)

    def _serialize_cluster(self, cluster: list[Part]) -> list[dict[str, Any]]:
        return [
            {
                "id": p.id,
                "category": p.category,
                "manufacturer": p.manufacturer,
                "name": p.name,
                "model_number": p.model_number,
                "retailers": sorted({o.retailer.slug for o in p.offers.all()}),
            }
            for p in cluster
        ]

    def deduplicate(self, *, category: str | None = None) -> DeduplicationStats:
        """Find candidate clusters, ask Gemini for exact duplicates, and merge confirmed groups."""
        stats = DeduplicationStats()
        clusters = find_candidate_clusters(category=category)
        stats.clusters_evaluated = len(clusters)

        if not clusters:
            stats.skipped_reason = "No ambiguous candidate clusters found."
            return stats

        if not self.llm.is_configured:
            stats.skipped_reason = "GEMINI_API_KEY not configured."
            return stats

        for start in range(0, len(clusters), self.clusters_per_batch):
            batch = clusters[start : start + self.clusters_per_batch]
            allowed_ids = {p.id for cluster in batch for p in cluster}
            payload = {
                "clusters": [self._serialize_cluster(c) for c in batch],
            }
            try:
                response = self.llm.generate(
                    contents=[
                        types.Content(
                            role="user",
                            parts=[types.Part.from_text(text=json.dumps(payload, ensure_ascii=False))],
                        )
                    ],
                    system_instruction=self.SYSTEM_PROMPT,
                    temperature=0.0,
                    json_mode=True,
                    response_schema=DuplicateMergePlan,
                )
                stats.llm_batches += 1
                plan = DuplicateMergePlan.model_validate_json(response.text)
            except (AIConfigurationError, LLMRequestError, ValueError) as exc:
                logger.warning("PartDeduplicator batch failed: %s", exc)
                stats.skipped_reason = str(exc)
                break

            for group in plan.merges:
                if group.canonical_id not in allowed_ids:
                    continue
                valid_dups = [
                    did
                    for did in group.duplicate_ids
                    if did in allowed_ids and did != group.canonical_id
                ]
                if not valid_dups:
                    continue
                deleted, migrated = merge_parts(group.canonical_id, valid_dups)
                if deleted > 0:
                    stats.groups_merged += 1
                    stats.parts_deleted += deleted
                    stats.offers_migrated += migrated

        return stats
