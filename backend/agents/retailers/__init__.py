"""Modular async (asyncio + aiohttp) DOM-first catalog crawlers for Polish PC stores.

Supported retailers:
  - x-kom (https://www.x-kom.pl) -> `agents.retailers.xkom`
  - Morele (https://www.morele.net) -> `agents.retailers.morele`
  - MediaMarkt (https://mediamarkt.pl) -> `agents.retailers.mediamarkt`

Crawlers fetch pages asynchronously via `asyncio` + `aiohttp`, select retailer-specific
product card DOM elements to extract detail links and card data, and parse product detail
pages via DOM spec tables/rows and DOM `<script type="application/ld+json">` nodes.
"""

from __future__ import annotations

from .base import DEFAULT_HEADERS, DEFAULT_USER_AGENT, RetailerFetcher
from .dom import VOID_TAGS, DOMNode, DOMTreeBuilder, parse_dom
from .extractors import (
    extract_additional_properties,
    extract_json_ld_listings,
    extract_meta_description,
    extract_meta_image,
    extract_next_data_listings,
    extract_next_data_payload,
    extract_price_from_dom_card,
    extract_rating_from_dom,
    extract_rating_from_json,
    extract_specs_from_dom_card,
    extract_specs_from_product_dom,
)
from .mediamarkt import MediaMarktFetcher
from .models import ProductDetails, RawPartListing
from .morele import MoreleFetcher
from .utils import (
    clean_product_url,
    clean_spec_key,
    is_in_stock,
    is_low_res_image_url,
    is_valid_product_title,
    normalize_rating,
    parse_polish_price,
    parse_rating_count,
    strip_html_to_text,
    upgrade_presentation_image_url,
    validate_product_url,
)
from .xkom import XKomFetcher

RETAILER_FETCHERS: dict[str, type[RetailerFetcher]] = {
    XKomFetcher.slug: XKomFetcher,
    MoreleFetcher.slug: MoreleFetcher,
    MediaMarktFetcher.slug: MediaMarktFetcher,
}

# Friendly aliases so CLI users can pass "xkom" as well as canonical slugs.
RETAILER_ALIASES: dict[str, str] = {
    "xkom": XKomFetcher.slug,
    "x-kom": XKomFetcher.slug,
    "morele": MoreleFetcher.slug,
    "mediamarkt": MediaMarktFetcher.slug,
}


def resolve_retailer_slugs(requested: list[str] | None = None) -> list[str]:
    """Normalize retailer names/aliases into canonical slugs."""
    if not requested:
        return list(RETAILER_FETCHERS.keys())
    resolved: list[str] = []
    for raw in requested:
        key = raw.strip().lower()
        slug = RETAILER_ALIASES.get(key)
        if slug and slug not in resolved:
            resolved.append(slug)
    return resolved


__all__ = [
    "DEFAULT_HEADERS",
    "DEFAULT_USER_AGENT",
    "DOMNode",
    "DOMTreeBuilder",
    "VOID_TAGS",
    "MediaMarktFetcher",
    "MoreleFetcher",
    "ProductDetails",
    "RETAILER_ALIASES",
    "RETAILER_FETCHERS",
    "RawPartListing",
    "RetailerFetcher",
    "XKomFetcher",
    "clean_product_url",
    "clean_spec_key",
    "extract_additional_properties",
    "extract_json_ld_listings",
    "extract_meta_description",
    "extract_meta_image",
    "extract_next_data_listings",
    "extract_next_data_payload",
    "extract_price_from_dom_card",
    "extract_rating_from_dom",
    "extract_rating_from_json",
    "extract_specs_from_dom_card",
    "extract_specs_from_product_dom",
    "is_in_stock",
    "is_low_res_image_url",
    "is_valid_product_title",
    "normalize_rating",
    "parse_dom",
    "parse_polish_price",
    "parse_rating_count",
    "resolve_retailer_slugs",
    "strip_html_to_text",
    "upgrade_presentation_image_url",
    "validate_product_url",
]
