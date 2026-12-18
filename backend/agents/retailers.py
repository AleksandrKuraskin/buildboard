"""Manual DOM-based catalog crawlers for major Polish PC hardware stores.

Supported retailers:
  - x-kom (https://www.x-kom.pl)
  - Morele (https://www.morele.net)
  - RTV Euro AGD (https://www.euro.com.pl)
  - MediaMarkt (https://mediamarkt.pl)
  - MediaExpert (https://www.mediaexpert.pl)

Extracts product data purely from structured page metadata (JSON-LD / __NEXT_DATA__)
and DOM product cards (using Python's stdlib HTMLParser DOM tree) — zero LLM calls
are used for crawling or parsing.
"""

from __future__ import annotations

import html
import json
import logging
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urldefrag, urlparse

import requests
from django.conf import settings

from parts.models import Part

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
NEXT_DATA_RE = re.compile(
    r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
PRICE_RE = re.compile(
    r"(\d{1,3}(?:[\s\u00a0\u202f.]\d{3})+|\d+)(?:[.,](\d{2}))?\s*(?:zł|PLN)",
    re.IGNORECASE,
)
# Matches Omnibus/installment/review noise so we never mistake "30 dni" or "5,0 (899)" for a price/title
OMNIBUS_OR_NOISE_RE = re.compile(
    r"(?:najniższa\s+cena|30\s+dni|raty|rata|miesięcznie|od\s+\d+\s*zł\s*/\s*mies|darmowa\s+dostawa)",
    re.IGNORECASE,
)
RATING_TEXT_RE = re.compile(r"^[\d\s,./()★☆⭐•\-–]+$")

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


@dataclass
class DOMNode:
    """Lightweight DOM node parsed from HTML."""

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[DOMNode] = field(default_factory=list)
    text_parts: list[str] = field(default_factory=list)
    parent: DOMNode | None = field(default=None, repr=False)

    @property
    def classes(self) -> set[str]:
        return set(self.attrs.get("class", "").split())

    def get_text(self, separator: str = " ") -> str:
        parts: list[str] = []

        def collect(node: DOMNode) -> None:
            if node.tag in ("script", "style", "noscript", "svg"):
                return
            for t in node.text_parts:
                cleaned = t.strip()
                if cleaned:
                    parts.append(cleaned)
            for child in node.children:
                collect(child)

        collect(self)
        return re.sub(r"\s+", " ", separator.join(parts)).strip()

    def iter_descendants(self):
        for child in self.children:
            yield child
            yield from child.iter_descendants()

    def find_all(
        self,
        tag: str | None = None,
        *,
        attrs: dict[str, str] | None = None,
        class_contains: str | None = None,
    ) -> list[DOMNode]:
        results: list[DOMNode] = []
        for node in self.iter_descendants():
            if tag and node.tag != tag:
                continue
            if attrs:
                if not all(node.attrs.get(k) == v for k, v in attrs.items()):
                    continue
            if class_contains:
                if class_contains not in node.attrs.get("class", ""):
                    continue
            results.append(node)
        return results

    def find_first(
        self,
        tag: str | None = None,
        *,
        attrs: dict[str, str] | None = None,
        class_contains: str | None = None,
    ) -> DOMNode | None:
        matches = self.find_all(tag, attrs=attrs, class_contains=class_contains)
        return matches[0] if matches else None


class DOMTreeBuilder(HTMLParser):
    """Stdlib HTMLParser that constructs a queryable DOMNode tree."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = DOMNode(tag="document")
        self._stack: list[DOMNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        node = DOMNode(tag=tag_lower, attrs=attr_map, parent=self._stack[-1])
        self._stack[-1].children.append(node)
        if tag_lower not in VOID_TAGS:
            self._stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx].tag == tag_lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if data and self._stack:
            self._stack[-1].text_parts.append(data)


def parse_dom(html_text: str) -> DOMNode:
    """Parse an HTML document into a DOMNode tree."""
    builder = DOMTreeBuilder()
    builder.feed(html_text)
    builder.close()
    return builder.root


@dataclass
class RawPartListing:
    """Unnormalized product listing crawled from a retailer category page."""

    retailer_slug: str
    raw_name: str
    category_hint: str
    price_pln: Decimal
    product_url: str
    in_stock: bool = True
    manufacturer: str = ""
    model_number: str = ""
    ean: str = ""
    image_url: str = ""
    gallery_images: list[str] = field(default_factory=list)
    rating: float | None = None
    rating_count: int = 0
    description: str = ""
    raw_specs: dict[str, Any] = field(default_factory=dict)
    release_year: int | None = None
    currency: str = "PLN"


@dataclass
class ProductDetails:
    """Rich metadata extracted from a retailer's individual product detail page."""

    product_url: str
    retailer_slug: str
    image_url: str = ""
    gallery_images: list[str] = field(default_factory=list)
    rating: float | None = None
    rating_count: int = 0
    manufacturer: str = ""
    model_number: str = ""
    ean: str = ""
    description: str = ""
    raw_specs: dict[str, Any] = field(default_factory=dict)
    release_year: int | None = None
    in_stock: bool | None = None
    price_pln: Decimal | None = None


def is_valid_product_title(name: str) -> bool:
    """Reject ratings ('5,0 (899)'), review counts ('(34)'), and non-hardware junk."""
    cleaned = re.sub(r"\s+", " ", (name or "")).strip()
    if len(cleaned) < 5 or len(cleaned) > 250:
        return False
    # Reject pure numbers / ratings / parenthesized counts
    if RATING_TEXT_RE.match(cleaned):
        return False
    # Must contain at least 3 letters (e.g. 'AMD', 'MSI', 'RTX', 'SSD')
    letters = re.findall(r"[A-Za-zÀ-ž]", cleaned)
    if len(letters) < 3:
        return False
    lower = cleaned.lower()
    if any(
        bad in lower
        for bad in ("opinie", "dodaj do koszyka", "porównaj", "zobacz więcej", "sprawdź")
    ) and len(cleaned) < 25:
        return False
    return True


def clean_product_url(raw_url: str, base_url: str) -> str:
    """Resolve relative URL and strip '#fragment' (e.g. '#Opinie')."""
    if not raw_url:
        return ""
    resolved = urljoin(base_url, raw_url.strip())
    clean, _ = urldefrag(resolved)
    return clean


def parse_polish_price(value: Any) -> Decimal | None:
    """Parse a Polish price string or number (e.g. '1 299,00 zł', 1299.99) into Decimal."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            dec = Decimal(str(value)).quantize(Decimal("0.01"))
            return dec if dec > 0 else None
        except (InvalidOperation, ValueError):
            return None

    text = str(value).strip()
    if not text:
        return None

    # Ignore Omnibus "Najniższa cena z 30 dni" / installment strings if passed raw
    cleaned = re.sub(r"(?:zł|pln|zl)", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"[\s\u00a0\u202f]", "", cleaned)
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")

    match = re.search(r"\d+(?:\.\d{1,2})?", cleaned)
    if not match:
        return None
    try:
        dec = Decimal(match.group(0)).quantize(Decimal("0.01"))
        return dec if dec > 0 else None
    except (InvalidOperation, ValueError):
        return None


def _extract_price_from_dom_card(card: DOMNode) -> Decimal | None:
    """Extract the primary product price from a DOM product card, ignoring Omnibus/installment text."""
    # 1. Look for explicit price attributes/classes first
    price_candidates: list[DOMNode] = []
    for node in card.iter_descendants():
        data_name = node.attrs.get("data-name", "").lower()
        data_testid = node.attrs.get("data-testid", "").lower()
        cls = node.attrs.get("class", "").lower()
        if (
            data_name == "productprice"
            or "product-price" in data_testid
            or "price-new" in cls
            or "main-price" in cls
            or "product-price" in cls
        ):
            price_candidates.append(node)

    for node in price_candidates:
        text = node.get_text()
        if OMNIBUS_OR_NOISE_RE.search(text):
            continue
        match = PRICE_RE.search(text)
        if match:
            price = parse_polish_price(match.group(0))
            if price is not None and price >= Decimal("10.00"):
                return price

    # 2. Fallback: scan leaf-ish text spans inside the card that contain "zł" without Omnibus/installment text
    for node in card.iter_descendants():
        if node.tag not in ("span", "div", "p", "strong", "b"):
            continue
        if len(node.children) > 3:
            continue
        text = node.get_text()
        if not text or len(text) > 40:
            continue
        if OMNIBUS_OR_NOISE_RE.search(text):
            continue
        match = PRICE_RE.search(text)
        if match:
            price = parse_polish_price(match.group(0))
            if price is not None and price >= Decimal("10.00"):
                return price

    return None


def _is_in_stock(availability: Any) -> bool:
    if isinstance(availability, bool):
        return availability
    if availability is None:
        return True
    text = str(availability).lower()
    out_markers = ("outofstock", "out_of_stock", "discontinued", "soldout", "niedost", "brak")
    return not any(marker in text for marker in out_markers)


IMAGE_PLACEHOLDER_MARKERS = (
    "placeholder",
    "no-image",
    "no_image",
    "blank.gif",
    "spacer.gif",
    "pixel.gif",
    "1x1",
    "data:image",
    ".svg",
    "logo",
    "icon",
    "badge",
    "sprite",
)

XKOM_THUMB_VARIANT_RE = re.compile(
    r"(https?://cdn\.x-kom\.pl/i/(?:setup/images/prod/big/|produkt/))?"
    r"product-(?:mini|small|medium|list|thumb)",
    re.IGNORECASE,
)

MORELE_THUMB_VARIANT_RE = re.compile(
    r"(https?://images\.morele\.net/)i(?:128|256|360|500)(/[^\"'\s]+?)_i(?:128|256|360|500)(\.[a-z]+)$",
    re.IGNORECASE,
)

RATING_VALUE_COUNT_RE = re.compile(
    r"(\d(?:[.,]\d{1,2})?)\s*(?:/\s*(\d(?:\.\d)?))?\s*(?:\(\s*([\d\s\u00a0]+)\s*(?:opini[aięe]|ocen[ya]?|recenzj[aięe])?\s*\))?",
    re.IGNORECASE,
)
RELEASE_YEAR_RE = re.compile(r"\b(20(?:1\d|2\d|30))\b")


def normalize_rating(value: Any, max_scale: Any = 5.0) -> float | None:
    """Normalize a retailer rating value onto a consistent 0.0–5.0 scale."""
    if value is None or isinstance(value, bool):
        return None
    try:
        raw = float(str(value).strip().replace(",", "."))
    except (ValueError, TypeError):
        return None
    if raw <= 0:
        return None

    scale = 5.0
    if max_scale is not None and not isinstance(max_scale, bool):
        try:
            parsed_scale = float(str(max_scale).strip().replace(",", "."))
            if parsed_scale > 0:
                scale = parsed_scale
        except (ValueError, TypeError):
            pass

    # Auto-detect 6-star (x-kom legacy) or 10-point / 100-point scales when bestRating wasn't supplied
    if raw > scale:
        if raw <= 6.0:
            scale = 6.0
        elif raw <= 10.0:
            scale = 10.0
        elif raw <= 100.0:
            scale = 100.0
        else:
            return None

    normalized = (raw / scale) * 5.0
    if normalized < 0.0 or normalized > 5.0:
        return None
    return round(normalized, 2)


def parse_rating_count(value: Any) -> int:
    """Parse an integer rating/review count from a number or string like '(899)' or '1 234 opinii'."""
    if value is None or isinstance(value, bool):
        return 0
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, float):
        return max(0, int(value))
    text = re.sub(r"[\s\u00a0\u202f]", "", str(value))
    match = re.search(r"\d+", text)
    if not match:
        return 0
    try:
        return max(0, int(match.group(0)))
    except ValueError:
        return 0


def is_low_res_image_url(url: str) -> bool:
    """Return True if the image URL is a tiny thumbnail or contains an unexpanded template placeholder."""
    if not url:
        return True
    lower = url.lower()
    if "{seo}" in lower or "%7bseo%7d" in lower:
        return True
    if any(
        marker in lower
        for marker in ("product-mini", "product-small", "product-thumb", "/i128/", "/i256/", "_i128.", "_i256.")
    ):
        return True
    return False


def upgrade_presentation_image_url(url: str, retailer_slug: str = "") -> str:
    """Upgrade known retailer thumbnail URLs to high-resolution presentation images."""
    if not url:
        return ""
    cleaned = url.strip()
    lower = cleaned.lower()
    if any(marker in lower for marker in IMAGE_PLACEHOLDER_MARKERS):
        return ""

    # x-kom CDN: replace product-mini/small/medium with product-new-big and clean {SEO} placeholder
    if "cdn.x-kom.pl" in lower or retailer_slug == "x-kom":
        cleaned = re.sub(
            r"product-(?:mini|small|medium|list|thumb)",
            "product-new-big",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = cleaned.replace(",{SEO},", ",,").replace(",%7BSEO%7D,", ",,").replace(",%7bseo%7d,", ",,")
        cleaned = cleaned.replace("{SEO}", "produkt").replace("%7BSEO%7D", "produkt")

    # Morele CDN: upgrade i128/i256/i500 thumbnails to full/i1067 presentation images
    if "images.morele.net" in lower or retailer_slug == "morele":
        m = MORELE_THUMB_VARIANT_RE.match(cleaned)
        if m:
            cleaned = f"{m.group(1)}i1067{m.group(2)}_i1067{m.group(3)}"

    return cleaned


def _extract_image_url(raw_image: Any, base_url: str, retailer_slug: str = "") -> str:
    if isinstance(raw_image, list) and raw_image:
        for entry in raw_image:
            candidate = _extract_image_url(entry, base_url, retailer_slug)
            if candidate:
                return candidate
        return ""
    if isinstance(raw_image, dict):
        raw_image = (
            raw_image.get("url")
            or raw_image.get("contentUrl")
            or raw_image.get("largeUrl")
            or raw_image.get("bigUrl")
            or raw_image.get("thumbnailUrl")
            or ""
        )
    if not isinstance(raw_image, str):
        return ""
    raw_image = raw_image.strip()
    if not raw_image or raw_image.startswith("data:"):
        return ""
    resolved = urljoin(base_url, raw_image)
    return upgrade_presentation_image_url(resolved, retailer_slug=retailer_slug)


def _extract_gallery_images(raw_images: Any, base_url: str, retailer_slug: str = "", limit: int = 8) -> list[str]:
    """Extract a deduplicated list of presentation image URLs."""
    candidates: list[Any] = raw_images if isinstance(raw_images, list) else [raw_images]
    results: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        url = _extract_image_url(item, base_url, retailer_slug)
        if url and url not in seen:
            seen.add(url)
            results.append(url)
            if len(results) >= limit:
                break
    return results


def _extract_best_image_from_img_node(img: DOMNode, base_url: str, retailer_slug: str = "") -> str:
    """Pick the highest-resolution presentation image URL from an <img> tag (handling srcset/lazy-load)."""
    for srcset_attr in ("srcset", "data-srcset"):
        srcset = img.attrs.get(srcset_attr, "").strip()
        if srcset:
            best_url = ""
            best_weight = -1.0
            for part in srcset.split(","):
                tokens = part.strip().split()
                if not tokens:
                    continue
                cand_url = tokens[0]
                weight = 1.0
                if len(tokens) > 1:
                    desc = tokens[1].lower()
                    if desc.endswith("w") and desc[:-1].isdigit():
                        weight = float(desc[:-1])
                    elif desc.endswith("x"):
                        try:
                            weight = float(desc[:-1]) * 1000.0
                        except ValueError:
                            weight = 1.0
                resolved = _extract_image_url(cand_url, base_url, retailer_slug)
                if resolved and weight > best_weight:
                    best_weight = weight
                    best_url = resolved
            if best_url:
                return best_url

    for attr in ("data-original", "data-zoom-image", "data-large", "data-src", "src"):
        raw = img.attrs.get(attr, "").strip()
        if raw:
            resolved = _extract_image_url(raw, base_url, retailer_slug)
            if resolved:
                return resolved
    return ""


def _extract_brand(raw_brand: Any) -> str:
    if isinstance(raw_brand, dict):
        return str(raw_brand.get("name") or "").strip()
    if isinstance(raw_brand, str):
        return raw_brand.strip()
    return ""


def _extract_ean(node: dict[str, Any]) -> str:
    for key in ("gtin13", "gtin14", "gtin12", "gtin8", "gtin", "ean", "eanCode"):
        val = node.get(key)
        if val is not None:
            digits = re.sub(r"\D", "", str(val))
            if 8 <= len(digits) <= 14:
                return digits
    return ""


def _extract_release_year(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, int) and 2010 <= value <= 2030:
        return value
    match = RELEASE_YEAR_RE.search(str(value))
    return int(match.group(1)) if match else None


def _extract_rating_from_json(
    node: dict[str, Any],
    *,
    default_scale: float = 5.0,
) -> tuple[float | None, int]:
    """Extract normalized (rating_0_to_5, rating_count) from JSON-LD or __NEXT_DATA__."""
    agg = node.get("aggregateRating") or node.get("ratingSummary") or node.get("ratings")
    if isinstance(agg, dict):
        best_rating = agg.get("bestRating") or agg.get("maxRating") or agg.get("scale") or default_scale
        raw_val = (
            agg.get("ratingValue")
            or agg.get("average")
            or agg.get("averageRating")
            or agg.get("value")
            or agg.get("score")
        )
        raw_count = (
            agg.get("ratingCount")
            or agg.get("reviewCount")
            or agg.get("count")
            or agg.get("totalCount")
            or 0
        )
        rating = normalize_rating(raw_val, max_scale=best_rating)
        count = parse_rating_count(raw_count)
        if rating is not None:
            return rating, count

    raw_val = node.get("rating") or node.get("averageRating") or node.get("ratingValue")
    if isinstance(raw_val, dict):
        return _extract_rating_from_json({"aggregateRating": raw_val}, default_scale=default_scale)
    best_rating = node.get("bestRating") or node.get("ratingScale") or node.get("maxRating") or default_scale
    raw_count = (
        node.get("ratingCount")
        or node.get("commentsCount")
        or node.get("reviewsCount")
        or node.get("opinionsCount")
        or node.get("reviewCount")
        or 0
    )
    rating = normalize_rating(raw_val, max_scale=best_rating)
    count = parse_rating_count(raw_count)
    return rating, count


def _extract_rating_from_dom(
    root: DOMNode,
    *,
    default_scale: float = 5.0,
) -> tuple[float | None, int]:
    """Extract normalized (rating_0_to_5, rating_count) from a DOM card or product page."""
    # 1. Schema.org microdata itemprop="ratingValue" / "ratingCount"
    rv_node = root.find_first(attrs={"itemprop": "ratingValue"})
    if rv_node is not None:
        raw_val = rv_node.attrs.get("content") or rv_node.get_text()
        best_node = root.find_first(attrs={"itemprop": "bestRating"})
        best_val = (
            (best_node.attrs.get("content") or best_node.get_text())
            if best_node is not None
            else default_scale
        )
        rc_node = root.find_first(attrs={"itemprop": "ratingCount"}) or root.find_first(
            attrs={"itemprop": "reviewCount"}
        )
        raw_count = (rc_node.attrs.get("content") or rc_node.get_text()) if rc_node is not None else 0
        rating = normalize_rating(raw_val, max_scale=best_val)
        if rating is not None:
            return rating, parse_rating_count(raw_count)

    # 2. Rating containers (data-name="rating", class containing "rating" / "opinion" / "stars")
    for node in root.iter_descendants():
        data_name = node.attrs.get("data-name", "").lower()
        data_testid = node.attrs.get("data-testid", "").lower()
        cls = node.attrs.get("class", "").lower()
        aria = node.attrs.get("aria-label", "")
        if (
            "rating" in data_name
            or "rating" in data_testid
            or "rating" in cls
            or "opinion" in cls
            or "ocena" in aria.lower()
            or "rating" in aria.lower()
        ):
            # Check explicit data attributes first
            if node.attrs.get("data-rating") or node.attrs.get("data-rating-value"):
                rating = normalize_rating(
                    node.attrs.get("data-rating") or node.attrs.get("data-rating-value"),
                    max_scale=node.attrs.get("data-rating-max") or default_scale,
                )
                count = parse_rating_count(
                    node.attrs.get("data-rating-count") or node.attrs.get("data-reviews-count") or 0
                )
                if rating is not None:
                    return rating, count

            text_source = f"{aria} {node.get_text()}".strip()
            if not text_source or len(text_source) > 120:
                continue
            m = RATING_VALUE_COUNT_RE.search(text_source)
            if m:
                scale = m.group(2) or default_scale
                rating = normalize_rating(m.group(1), max_scale=scale)
                count = parse_rating_count(m.group(3)) if m.group(3) else 0
                if rating is not None:
                    return rating, count

    return None, 0


def _extract_additional_properties(node: dict[str, Any]) -> dict[str, Any]:
    """Extract technical specifications from JSON-LD additionalProperty or __NEXT_DATA__ spec lists."""
    specs: dict[str, Any] = {}
    for key in ("additionalProperty", "featureSummary", "specifications", "specification", "attributes", "parameters"):
        raw = node.get(key)
        if isinstance(raw, dict):
            for k, v in raw.items():
                k_str = html.unescape(str(k)).strip()
                if isinstance(v, list):
                    v_str = ", ".join(html.unescape(str(x)).strip() for x in v if x)
                elif isinstance(v, dict):
                    v_str = html.unescape(str(v.get("value") or v.get("name") or "")).strip()
                else:
                    v_str = html.unescape(str(v)).strip() if v is not None else ""
                if k_str and v_str:
                    specs[k_str] = v_str
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    k_str = html.unescape(
                        str(item.get("name") or item.get("label") or item.get("key") or "")
                    ).strip()
                    val = item.get("value") or item.get("values") or item.get("text")
                    if isinstance(val, list):
                        v_str = ", ".join(html.unescape(str(x)).strip() for x in val if x)
                    else:
                        v_str = html.unescape(str(val)).strip() if val is not None else ""
                    if k_str and v_str:
                        specs[k_str] = v_str
                elif isinstance(item, str) and ":" in item:
                    k_str, v_str = item.split(":", 1)
                    k_str, v_str = html.unescape(k_str).strip(), html.unescape(v_str).strip()
                    if k_str and v_str:
                        specs[k_str] = v_str
    return specs


def _extract_specs_from_dom_card(card: DOMNode) -> dict[str, Any]:
    """Extract 'Key: Value' spec bullets shown inside retailer category product cards."""
    specs: dict[str, Any] = {}
    for li in card.find_all("li"):
        text = li.get_text()
        if ":" in text and 4 <= len(text) <= 160:
            key, val = text.split(":", 1)
            key = key.strip(" •-–:")
            val = val.strip()
            if key and val and len(key) <= 60:
                specs[key] = val

    # Morele .cat-product-feature divs ("Key: <b>Value</b>")
    for div in card.find_all("div", class_contains="cat-product-feature"):
        text = div.get_text()
        if ":" in text and 4 <= len(text) <= 160:
            key, val = text.split(":", 1)
            key = key.strip(" •-–:")
            val = val.strip()
            if key and val and len(key) <= 60:
                specs[key] = val
    return specs


def _extract_specs_from_product_dom(dom: DOMNode) -> dict[str, Any]:
    """Extract full technical specification key-value pairs from a product detail page DOM."""
    specs: dict[str, Any] = {}

    def _add_pair(k: str, v: str) -> None:
        key = re.sub(r"\s+", " ", html.unescape(k)).strip(" :•-–")
        val = re.sub(r"\s+", " ", html.unescape(v)).strip()
        if key and val and 2 <= len(key) <= 80 and len(val) <= 300 and key.lower() != val.lower():
            specs.setdefault(key, val)

    # 1. Standard HTML <table> rows (<th>/<td> or 2-column <td>/<td>)
    for tr in dom.find_all("tr"):
        cells = [c for c in tr.children if c.tag in ("th", "td")]
        if len(cells) == 2:
            _add_pair(cells[0].get_text(), cells[1].get_text())

    # 2. Definition lists (<dl><dt>Key</dt><dd>Value</dd></dl>)
    for dl in dom.find_all("dl"):
        current_dt = ""
        for child in dl.children:
            if child.tag == "dt":
                current_dt = child.get_text()
            elif child.tag == "dd" and current_dt:
                _add_pair(current_dt, child.get_text())
                current_dt = ""

    # 3. Retailer-specific spec row containers (x-kom data-name="specification", Morele specification__row)
    for node in dom.iter_descendants():
        cls = node.attrs.get("class", "").lower()
        data_name = node.attrs.get("data-name", "").lower()
        if (
            "specification__row" in cls
            or "spec-row" in cls
            or "attribute-row" in cls
            or data_name in ("specificationrow", "specification-row", "specrow")
        ):
            row_children = [c for c in node.children if c.tag in ("div", "span", "p", "dt", "dd")]
            if len(row_children) >= 2:
                _add_pair(row_children[0].get_text(), row_children[1].get_text())
        elif data_name == "specification" or "specification-table" in cls:
            for row in node.children:
                cols = [c for c in row.children if c.tag in ("div", "span", "p")]
                if len(cols) == 2:
                    _add_pair(cols[0].get_text(), cols[1].get_text())

    return specs


def _extract_meta_image(dom: DOMNode, base_url: str, retailer_slug: str = "") -> str:
    """Extract high-res presentation image from OpenGraph / Twitter meta tags."""
    for meta in dom.find_all("meta"):
        prop = (meta.attrs.get("property") or meta.attrs.get("name") or "").lower()
        if prop in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"):
            content = meta.attrs.get("content", "").strip()
            if content:
                resolved = _extract_image_url(content, base_url, retailer_slug)
                if resolved:
                    return resolved
    return ""


def _extract_meta_description(dom: DOMNode) -> str:
    for meta in dom.find_all("meta"):
        prop = (meta.attrs.get("property") or meta.attrs.get("name") or "").lower()
        if prop in ("og:description", "description"):
            content = html.unescape(meta.attrs.get("content", "")).strip()
            if len(content) >= 20:
                return content[:2000]
    return ""


def extract_json_ld_listings(
    html_text: str,
    *,
    retailer_slug: str,
    category_hint: str,
    base_url: str,
) -> list[RawPartListing]:
    """Extract product listings from Schema.org JSON-LD blocks in HTML."""
    listings: list[RawPartListing] = []
    seen_urls: set[str] = set()

    def visit(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                visit(item)
            return
        if not isinstance(node, dict):
            return

        node_type = node.get("@type")
        types_list = node_type if isinstance(node_type, list) else [node_type]
        types_lower = {str(t).lower() for t in types_list if t}

        if "product" in types_lower:
            name = html.unescape(str(node.get("name") or "")).strip()
            offers = node.get("offers")
            if isinstance(offers, list):
                offer = offers[0] if offers else {}
            elif isinstance(offers, dict):
                offer = offers
            else:
                offer = {}

            price = parse_polish_price(
                offer.get("price")
                or offer.get("lowPrice")
                or node.get("price")
            )
            product_url = clean_product_url(str(offer.get("url") or node.get("url") or ""), base_url)
            if (
                is_valid_product_title(name)
                and price
                and product_url
                and product_url not in seen_urls
            ):
                seen_urls.add(product_url)
                model_number = str(
                    node.get("mpn") or node.get("sku") or node.get("model") or ""
                ).strip()
                gallery = _extract_gallery_images(
                    node.get("image"), base_url, retailer_slug=retailer_slug
                )
                image_url = gallery[0] if gallery else _extract_image_url(
                    node.get("image"), base_url, retailer_slug=retailer_slug
                )
                rating, rating_count = _extract_rating_from_json(node)
                raw_desc = html.unescape(str(node.get("description") or "")).strip()[:2000]
                listings.append(
                    RawPartListing(
                        retailer_slug=retailer_slug,
                        raw_name=name,
                        category_hint=category_hint,
                        price_pln=price,
                        product_url=product_url,
                        in_stock=_is_in_stock(offer.get("availability")),
                        manufacturer=_extract_brand(node.get("brand")),
                        model_number=model_number[:100],
                        ean=_extract_ean(node),
                        image_url=image_url,
                        gallery_images=gallery,
                        rating=rating,
                        rating_count=rating_count,
                        description=raw_desc,
                        raw_specs=_extract_additional_properties(node),
                        release_year=_extract_release_year(node.get("releaseDate")),
                        currency=str(offer.get("priceCurrency") or "PLN").upper()[:8],
                    )
                )
            return

        for key in ("@graph", "itemListElement", "mainEntity", "item", "hasPart"):
            if key in node:
                visit(node[key])

    for match in JSON_LD_RE.finditer(html_text):
        raw_json = match.group(1).strip()
        if not raw_json:
            continue
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        visit(payload)

    return listings


def extract_next_data_listings(
    html_text: str,
    *,
    retailer_slug: str,
    category_hint: str,
    base_url: str,
) -> list[RawPartListing]:
    """Extract product listings from Next.js __NEXT_DATA__ script payloads if present."""
    match = NEXT_DATA_RE.search(html_text)
    if not match:
        return []
    try:
        payload = json.loads(match.group(1))
    except json.JSONDecodeError:
        return []

    listings: list[RawPartListing] = []
    seen_urls: set[str] = set()

    def walk(obj: Any) -> None:
        if isinstance(obj, list):
            for item in obj:
                walk(item)
            return
        if not isinstance(obj, dict):
            return

        name = obj.get("name") or obj.get("title") or obj.get("productName")
        raw_price = obj.get("price") or obj.get("currentPrice") or obj.get("grossPrice")
        if isinstance(raw_price, dict):
            raw_price = raw_price.get("amount") or raw_price.get("value") or raw_price.get("gross")
        raw_url = obj.get("url") or obj.get("productUrl") or obj.get("href") or obj.get("link")

        if isinstance(name, str) and raw_price is not None and isinstance(raw_url, str):
            clean_name = html.unescape(name.strip())
            price = parse_polish_price(raw_price)
            product_url = clean_product_url(raw_url, base_url)
            if (
                is_valid_product_title(clean_name)
                and price is not None
                and product_url.startswith("http")
                and product_url not in seen_urls
            ):
                seen_urls.add(product_url)
                raw_imgs = (
                    obj.get("photos")
                    or obj.get("gallery")
                    or obj.get("images")
                    or obj.get("mainPhoto")
                    or obj.get("photo")
                    or obj.get("photoUrl")
                    or obj.get("image")
                )
                gallery = _extract_gallery_images(raw_imgs, base_url, retailer_slug=retailer_slug)
                image_url = gallery[0] if gallery else _extract_image_url(
                    obj.get("mainPhoto") or obj.get("photoUrl") or obj.get("image"),
                    base_url,
                    retailer_slug=retailer_slug,
                )
                rating, rating_count = _extract_rating_from_json(obj)
                listings.append(
                    RawPartListing(
                        retailer_slug=retailer_slug,
                        raw_name=clean_name,
                        category_hint=category_hint,
                        price_pln=price,
                        product_url=product_url,
                        in_stock=_is_in_stock(
                            obj.get("inStock", obj.get("available", obj.get("availability")))
                        ),
                        manufacturer=_extract_brand(
                            obj.get("brand") or obj.get("producer") or obj.get("manufacturer")
                        ),
                        model_number=str(
                            obj.get("mpn") or obj.get("sku") or obj.get("producerCode") or ""
                        ).strip()[:100],
                        ean=_extract_ean(obj),
                        image_url=image_url,
                        gallery_images=gallery,
                        rating=rating,
                        rating_count=rating_count,
                        description=html.unescape(str(obj.get("description") or "")).strip()[:2000],
                        raw_specs=_extract_additional_properties(obj),
                        release_year=_extract_release_year(obj.get("releaseDate") or obj.get("releaseYear")),
                    )
                )
                return

        for value in obj.values():
            if isinstance(value, (dict, list)):
                walk(value)

    walk(payload)
    return listings


class RetailerFetcher:
    """Base HTTP + DOM catalog crawler for a single Polish PC hardware retailer."""

    name: str
    slug: str
    base_url: str
    category_urls: dict[str, str]
    page_param: str = "page"
    product_url_pattern: re.Pattern[str] = re.compile(r"/p/")

    def __init__(
        self,
        *,
        session: requests.Session | None = None,
        timeout: int | None = None,
        request_delay: float | None = None,
        max_pages: int | None = None,
    ):
        self.session = session or self._build_session()
        self.timeout = (
            timeout
            if timeout is not None
            else int(getattr(settings, "PARTS_FETCH_REQUEST_TIMEOUT", 20))
        )
        self.request_delay = (
            request_delay
            if request_delay is not None
            else float(getattr(settings, "PARTS_FETCH_REQUEST_DELAY", 0.5))
        )
        self.max_pages = (
            max_pages
            if max_pages is not None
            else int(getattr(settings, "PARTS_FETCH_MAX_PAGES", 2))
        )

    @staticmethod
    def _build_session() -> requests.Session:
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
            }
        )
        return session

    def build_page_url(self, category_url: str, page: int) -> str:
        """Build paginated URL for page >= 1."""
        if page <= 1:
            return category_url
        separator = "&" if "?" in category_url else "?"
        return f"{category_url}{separator}{self.page_param}={page}"

    def extract_dom_listings(self, dom: DOMNode, category: str) -> list[RawPartListing]:
        """Extract listings from DOM product cards (overridden by retailer-specific crawlers)."""
        listings: list[RawPartListing] = []
        seen_urls: set[str] = set()

        # Generic DOM card discovery: look for <article> or product card containers
        cards = dom.find_all("article")
        if not cards:
            cards = [
                n
                for n in dom.iter_descendants()
                if n.tag in ("div", "li")
                and (
                    "product" in n.attrs.get("data-name", "").lower()
                    or "product-card" in n.attrs.get("class", "").lower()
                    or "cat-product" in n.attrs.get("class", "").lower()
                )
            ]

        for card in cards:
            item = self._parse_dom_card(card, category)
            if item and item.product_url not in seen_urls:
                seen_urls.add(item.product_url)
                listings.append(item)

        return listings

    def _parse_dom_card(self, card: DOMNode, category: str) -> RawPartListing | None:
        """Extract title, URL, price, and image from a single DOM product card."""
        title = ""
        product_url = ""

        # Prefer heading elements (h2, h3) or links with a title attribute, NEVER fragment links (#Opinie)
        for heading_tag in ("h2", "h3", "h4"):
            heading = card.find_first(heading_tag)
            if heading is not None:
                candidate_title = heading.attrs.get("title") or heading.get_text()
                if is_valid_product_title(candidate_title):
                    title = candidate_title
                    anchor = heading.find_first("a")
                    if anchor and anchor.attrs.get("href"):
                        href = anchor.attrs["href"]
                        if "#" not in href and self.product_url_pattern.search(href):
                            product_url = clean_product_url(href, self.base_url)
                    break

        # Find the canonical product link inside the card (excluding #Opinie / review anchors)
        for anchor in card.find_all("a"):
            href = anchor.attrs.get("href", "").strip()
            if not href or "#" in href:
                continue
            if not self.product_url_pattern.search(href):
                continue
            candidate_url = clean_product_url(href, self.base_url)
            if not product_url:
                product_url = candidate_url
            if not title:
                candidate_title = anchor.attrs.get("title") or anchor.get_text()
                if is_valid_product_title(candidate_title):
                    title = candidate_title
            if title and product_url:
                break

        if not title or not product_url or not is_valid_product_title(title):
            return None

        price = _extract_price_from_dom_card(card)
        if price is None:
            return None

        img = card.find_first("img")
        image_url = ""
        if img is not None:
            image_url = _extract_best_image_from_img_node(img, self.base_url, retailer_slug=self.slug)

        rating, rating_count = _extract_rating_from_dom(card)
        raw_specs = _extract_specs_from_dom_card(card)

        return RawPartListing(
            retailer_slug=self.slug,
            raw_name=html.unescape(title),
            category_hint=category,
            price_pln=price,
            product_url=product_url,
            in_stock=True,
            image_url=image_url,
            gallery_images=[image_url] if image_url else [],
            rating=rating,
            rating_count=rating_count,
            raw_specs=raw_specs,
        )

    def parse_product_page(self, html_text: str, product_url: str) -> ProductDetails:
        """Extract rich presentation image, ratings, full specs, EAN, and description from a product page."""
        details = ProductDetails(product_url=product_url, retailer_slug=self.slug)
        gallery: list[str] = []
        seen_imgs: set[str] = set()

        def _add_img(url: str) -> None:
            if url and url not in seen_imgs:
                seen_imgs.add(url)
                gallery.append(url)

        # 1. JSON-LD Product block (highest fidelity for image, aggregateRating, GTIN/EAN, MPN, additionalProperty)
        for match in JSON_LD_RE.finditer(html_text):
            raw_json = match.group(1).strip()
            if not raw_json:
                continue
            try:
                payload = json.loads(raw_json)
            except json.JSONDecodeError:
                continue

            stack: list[Any] = [payload]
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                    continue
                if not isinstance(node, dict):
                    continue

                node_type = node.get("@type")
                types_list = node_type if isinstance(node_type, list) else [node_type]
                types_lower = {str(t).lower() for t in types_list if t}
                if "product" in types_lower:
                    for img_u in _extract_gallery_images(
                        node.get("image"), self.base_url, retailer_slug=self.slug
                    ):
                        _add_img(img_u)
                    if not details.manufacturer:
                        details.manufacturer = _extract_brand(node.get("brand"))
                    if not details.model_number:
                        details.model_number = str(
                            node.get("mpn") or node.get("sku") or node.get("model") or ""
                        ).strip()[:100]
                    if not details.ean:
                        details.ean = _extract_ean(node)
                    if not details.description and node.get("description"):
                        details.description = html.unescape(str(node["description"])).strip()[:2000]
                    if details.release_year is None:
                        details.release_year = _extract_release_year(node.get("releaseDate"))
                    if details.rating is None:
                        r_val, r_cnt = _extract_rating_from_json(node)
                        if r_val is not None:
                            details.rating = r_val
                            details.rating_count = r_cnt
                    offers = node.get("offers")
                    offer = offers[0] if isinstance(offers, list) and offers else (offers if isinstance(offers, dict) else {})
                    if offer:
                        if details.in_stock is None and offer.get("availability") is not None:
                            details.in_stock = _is_in_stock(offer.get("availability"))
                        if details.price_pln is None:
                            details.price_pln = parse_polish_price(
                                offer.get("price") or offer.get("lowPrice")
                            )
                    for k, v in _extract_additional_properties(node).items():
                        details.raw_specs.setdefault(k, v)
                else:
                    for key in ("@graph", "mainEntity", "item"):
                        if key in node:
                            stack.append(node[key])

        # 2. Next.js __NEXT_DATA__ payload (x-kom / modern storefronts)
        next_match = NEXT_DATA_RE.search(html_text)
        if next_match:
            try:
                next_payload = json.loads(next_match.group(1))
            except json.JSONDecodeError:
                next_payload = None
            if isinstance(next_payload, dict):
                stack_n: list[Any] = [next_payload]
                while stack_n:
                    obj = stack_n.pop()
                    if isinstance(obj, list):
                        stack_n.extend(obj)
                        continue
                    if not isinstance(obj, dict):
                        continue
                    if any(k in obj for k in ("featureSummary", "specifications", "specification", "producerCode", "ratingSummary", "photos")):
                        for img_u in _extract_gallery_images(
                            obj.get("photos") or obj.get("gallery") or obj.get("mainPhoto") or obj.get("photo"),
                            self.base_url,
                            retailer_slug=self.slug,
                        ):
                            _add_img(img_u)
                        if not details.model_number and (obj.get("producerCode") or obj.get("mpn")):
                            details.model_number = str(obj.get("producerCode") or obj.get("mpn")).strip()[:100]
                        if not details.ean:
                            details.ean = _extract_ean(obj)
                        if details.rating is None:
                            r_val, r_cnt = _extract_rating_from_json(obj)
                            if r_val is not None:
                                details.rating = r_val
                                details.rating_count = r_cnt
                        for k, v in _extract_additional_properties(obj).items():
                            details.raw_specs.setdefault(k, v)
                    for v in obj.values():
                        if isinstance(v, (dict, list)):
                            stack_n.append(v)

        # 3. DOM extraction: OpenGraph presentation image, ratings, full spec tables & description
        dom = parse_dom(html_text)
        meta_img = _extract_meta_image(dom, self.base_url, retailer_slug=self.slug)
        if meta_img:
            # Prefer high-res og:image as presentation image if gallery is empty or low-res
            if not gallery or is_low_res_image_url(gallery[0]):
                if meta_img not in seen_imgs:
                    seen_imgs.add(meta_img)
                    gallery.insert(0, meta_img)
            else:
                _add_img(meta_img)

        if not gallery:
            for img_node in dom.find_all("img"):
                cand = _extract_best_image_from_img_node(img_node, self.base_url, retailer_slug=self.slug)
                if cand and not is_low_res_image_url(cand):
                    _add_img(cand)
                    if len(gallery) >= 5:
                        break

        if details.rating is None:
            r_val, r_cnt = _extract_rating_from_dom(dom)
            if r_val is not None:
                details.rating = r_val
                details.rating_count = r_cnt

        if not details.description:
            details.description = _extract_meta_description(dom)

        for k, v in _extract_specs_from_product_dom(dom).items():
            details.raw_specs.setdefault(k, v)

        # Extract EAN / producer code from spec table if still missing
        for k, v in details.raw_specs.items():
            kl = k.lower()
            if not details.model_number and any(m in kl for m in ("kod producenta", "part number", "mpn")):
                details.model_number = str(v).strip()[:100]
            elif not details.ean and ("ean" in kl or "gtin" in kl):
                digits = re.sub(r"\D", "", str(v))
                if 8 <= len(digits) <= 14:
                    details.ean = digits
            elif details.release_year is None and any(m in kl for m in ("rok premiery", "rok wydania", "release")):
                details.release_year = _extract_release_year(v)

        if gallery:
            details.image_url = gallery[0]
            details.gallery_images = gallery

        return details

    def fetch_product_details(self, product_url: str) -> tuple[ProductDetails | None, str | None]:
        """Fetch and parse a single retailer product detail page."""
        if not product_url:
            return None, None
        try:
            response = self.session.get(product_url, timeout=self.timeout)
            if response.status_code in (403, 429):
                msg = f"{self.slug} detail {product_url}: HTTP {response.status_code} (rate-limited or blocked)"
                logger.warning(msg)
                return None, msg
            response.raise_for_status()
        except requests.RequestException as exc:
            msg = f"{self.slug} detail {product_url}: {exc}"
            logger.warning(msg)
            return None, msg

        return self.parse_product_page(response.text, product_url), None

    def parse_page(self, html_text: str, category: str) -> list[RawPartListing]:
        """Parse product listings via JSON-LD, __NEXT_DATA__, or DOM card crawler."""
        listings = extract_json_ld_listings(
            html_text,
            retailer_slug=self.slug,
            category_hint=category,
            base_url=self.base_url,
        )
        if listings:
            return listings

        listings = extract_next_data_listings(
            html_text,
            retailer_slug=self.slug,
            category_hint=category,
            base_url=self.base_url,
        )
        if listings:
            return listings

        dom = parse_dom(html_text)
        return self.extract_dom_listings(dom, category)

    def fetch_category(
        self,
        category: str,
        *,
        max_pages: int | None = None,
    ) -> tuple[list[RawPartListing], list[str]]:
        """Fetch listings for a single Part.Category from this retailer."""
        category_url = self.category_urls.get(category)
        if not category_url:
            return [], []

        pages_limit = max_pages if max_pages is not None else self.max_pages
        collected: list[RawPartListing] = []
        seen_urls: set[str] = set()
        errors: list[str] = []

        for page in range(1, max(1, pages_limit) + 1):
            url = self.build_page_url(category_url, page)
            try:
                response = self.session.get(url, timeout=self.timeout)
                if response.status_code in (403, 429):
                    msg = f"{self.slug} [{category}] page {page}: HTTP {response.status_code} (rate-limited or blocked)"
                    logger.warning(msg)
                    errors.append(msg)
                    break
                response.raise_for_status()
            except requests.RequestException as exc:
                msg = f"{self.slug} [{category}] page {page}: {exc}"
                logger.warning(msg)
                errors.append(msg)
                break

            page_items = self.parse_page(response.text, category)
            new_items = [item for item in page_items if item.product_url not in seen_urls]
            if not new_items:
                break

            for item in new_items:
                seen_urls.add(item.product_url)
                collected.append(item)

            if page < pages_limit and self.request_delay > 0:
                time.sleep(self.request_delay)

        return collected, errors

    def fetch_all(
        self,
        *,
        categories: list[str] | None = None,
        max_pages: int | None = None,
    ) -> tuple[list[RawPartListing], list[str]]:
        """Fetch listings across all configured PC component categories."""
        target_categories = categories or list(self.category_urls.keys())
        all_listings: list[RawPartListing] = []
        all_errors: list[str] = []

        for idx, category in enumerate(target_categories):
            items, errors = self.fetch_category(category, max_pages=max_pages)
            all_listings.extend(items)
            all_errors.extend(errors)
            if idx < len(target_categories) - 1 and self.request_delay > 0:
                time.sleep(self.request_delay)

        return all_listings, all_errors


class XKomFetcher(RetailerFetcher):
    """DOM crawler for x-kom.pl PC component categories."""

    name = "x-kom"
    slug = "x-kom"
    base_url = "https://www.x-kom.pl"
    page_param = "page"
    # Match ONLY product detail links (no #Opinie fragment!)
    product_url_pattern = re.compile(r"/p/\d+-[^\"'#]+\.html$")
    category_urls = {
        Part.Category.CPU: "https://www.x-kom.pl/g-5/c/11-procesory.html",
        Part.Category.GPU: "https://www.x-kom.pl/g-5/c/345-karty-graficzne.html",
        Part.Category.MOTHERBOARD: "https://www.x-kom.pl/g-5/c/14-plyty-glowne.html",
        Part.Category.RAM: "https://www.x-kom.pl/g-5/c/28-pamieci-ram.html",
        Part.Category.STORAGE: "https://www.x-kom.pl/g-5/c/1779-dyski-ssd.html",
        Part.Category.PSU: "https://www.x-kom.pl/g-5/c/158-zasilacze-do-komputera.html",
        Part.Category.CASE: "https://www.x-kom.pl/g-5/c/389-obudowy-do-komputera.html",
        Part.Category.COOLING: "https://www.x-kom.pl/g-5/c/105-chlodzenia-komputerowe.html",
    }

    def extract_dom_listings(self, dom: DOMNode, category: str) -> list[RawPartListing]:
        """Parse x-kom product cards (`data-name="productCard"`)."""
        cards = dom.find_all(attrs={"data-name": "productCard"})
        if not cards:
            return super().extract_dom_listings(dom, category)

        listings: list[RawPartListing] = []
        seen_urls: set[str] = set()
        for card in cards:
            item = self._parse_dom_card(card, category)
            if item and item.product_url not in seen_urls:
                seen_urls.add(item.product_url)
                listings.append(item)
        return listings


class MoreleFetcher(RetailerFetcher):
    """DOM + JSON-LD crawler for morele.net PC component categories."""

    name = "Morele"
    slug = "morele"
    base_url = "https://www.morele.net"
    page_param = "page"
    product_url_pattern = re.compile(r"/[^/\"'#]+-\d+/?$")
    category_urls = {
        Part.Category.CPU: "https://www.morele.net/kategoria/procesory-45/",
        Part.Category.GPU: "https://www.morele.net/kategoria/karty-graficzne-12/",
        Part.Category.MOTHERBOARD: "https://www.morele.net/kategoria/plyty-glowne-42/",
        Part.Category.RAM: "https://www.morele.net/kategoria/pamieci-ram-38/",
        Part.Category.STORAGE: "https://www.morele.net/kategoria/dyski-ssd-518/",
        Part.Category.PSU: "https://www.morele.net/kategoria/zasilacze-61/",
        Part.Category.CASE: "https://www.morele.net/kategoria/obudowy-33/",
        Part.Category.COOLING: "https://www.morele.net/kategoria/chlodzenie-cpu-658/",
    }

    def build_page_url(self, category_url: str, page: int) -> str:
        if page <= 1:
            return category_url
        return f"{category_url.rstrip('/')}/,,,,,,,,0,,,,/{page}/"

    def extract_dom_listings(self, dom: DOMNode, category: str) -> list[RawPartListing]:
        """Parse Morele `.cat-product` DOM cards."""
        cards = dom.find_all("div", class_contains="cat-product")
        if not cards:
            return super().extract_dom_listings(dom, category)

        listings: list[RawPartListing] = []
        seen_urls: set[str] = set()
        for card in cards:
            # Morele stores structured metadata right on the card's data-* attributes
            name = (card.attrs.get("data-product-name") or "").strip()
            raw_price = card.attrs.get("data-product-price")
            brand = (card.attrs.get("data-product-brand") or "").strip()
            price = parse_polish_price(raw_price) if raw_price else _extract_price_from_dom_card(card)

            product_url = ""
            for anchor in card.find_all("a"):
                href = anchor.attrs.get("href", "").strip()
                if href and "#" not in href and self.product_url_pattern.search(href):
                    product_url = clean_product_url(href, self.base_url)
                    if not name:
                        cand = anchor.attrs.get("title") or anchor.get_text()
                        if is_valid_product_title(cand):
                            name = cand
                    break

            if is_valid_product_title(name) and price and product_url and product_url not in seen_urls:
                seen_urls.add(product_url)
                img = card.find_first("img")
                image_url = (
                    _extract_best_image_from_img_node(img, self.base_url, retailer_slug=self.slug)
                    if img is not None
                    else ""
                )
                rating, rating_count = _extract_rating_from_dom(card)
                raw_specs = _extract_specs_from_dom_card(card)
                listings.append(
                    RawPartListing(
                        retailer_slug=self.slug,
                        raw_name=html.unescape(name),
                        category_hint=category,
                        price_pln=price,
                        product_url=product_url,
                        in_stock=True,
                        manufacturer=brand,
                        image_url=image_url,
                        gallery_images=[image_url] if image_url else [],
                        rating=rating,
                        rating_count=rating_count,
                        raw_specs=raw_specs,
                    )
                )
        return listings


class RtvEuroAgdFetcher(RetailerFetcher):
    """DOM + JSON-LD crawler for RTV Euro AGD (euro.com.pl) PC component categories."""

    name = "RTV Euro AGD"
    slug = "rtv-euro-agd"
    base_url = "https://www.euro.com.pl"
    page_param = "strona"
    product_url_pattern = re.compile(r"/[^/\"'#]+/[^/\"'#]+\.bhtml$")
    category_urls = {
        Part.Category.CPU: "https://www.euro.com.pl/procesory.bhtml",
        Part.Category.GPU: "https://www.euro.com.pl/karty-graficzne.bhtml",
        Part.Category.MOTHERBOARD: "https://www.euro.com.pl/plyty-glowne.bhtml",
        Part.Category.RAM: "https://www.euro.com.pl/pamieci-ram.bhtml",
        Part.Category.STORAGE: "https://www.euro.com.pl/dyski-wewnetrzne-ssd.bhtml",
        Part.Category.PSU: "https://www.euro.com.pl/zasilacze-do-komputerow-pc.bhtml",
        Part.Category.CASE: "https://www.euro.com.pl/obudowy-pc.bhtml",
        Part.Category.COOLING: "https://www.euro.com.pl/chlodzenie-komputerowe.bhtml",
    }

    def build_page_url(self, category_url: str, page: int) -> str:
        if page <= 1:
            return category_url
        if category_url.endswith(".bhtml"):
            return f"{category_url[:-6]},strona-{page}.bhtml"
        return super().build_page_url(category_url, page)


class MediaMarktFetcher(RetailerFetcher):
    """DOM + JSON-LD crawler for mediamarkt.pl PC component categories."""

    name = "MediaMarkt"
    slug = "mediamarkt"
    base_url = "https://mediamarkt.pl"
    page_param = "page"
    product_url_pattern = re.compile(r"/pl/product/[^\"'#]+\.html$")
    category_urls = {
        Part.Category.CPU: "https://mediamarkt.pl/pl/category/procesory-699.html",
        Part.Category.GPU: "https://mediamarkt.pl/pl/category/karty-graficzne-697.html",
        Part.Category.MOTHERBOARD: "https://mediamarkt.pl/pl/category/plyty-glowne-700.html",
        Part.Category.RAM: "https://mediamarkt.pl/pl/category/pamieci-ram-696.html",
        Part.Category.STORAGE: "https://mediamarkt.pl/pl/category/dyski-twarde-hdd-i-ssd-695.html",
        Part.Category.PSU: "https://mediamarkt.pl/pl/category/zasilacze-komputerowe-701.html",
        Part.Category.CASE: "https://mediamarkt.pl/pl/category/obudowy-komputerowe-698.html",
        Part.Category.COOLING: "https://mediamarkt.pl/pl/category/chlodzenie-komputerowe-693.html",
    }


class MediaExpertFetcher(RetailerFetcher):
    """DOM + JSON-LD crawler for mediaexpert.pl PC component categories."""

    name = "MediaExpert"
    slug = "mediaexpert"
    base_url = "https://www.mediaexpert.pl"
    page_param = "page"
    product_url_pattern = re.compile(
        r"/komputery-i-tablety/podzespoly-komputerowe/[^\"'#]+/[^\"'#]+$"
    )
    category_urls = {
        Part.Category.CPU: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/procesory",
        Part.Category.GPU: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/karty-graficzne",
        Part.Category.MOTHERBOARD: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/plyty-glowne",
        Part.Category.RAM: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/pamieci-ram",
        Part.Category.STORAGE: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/dyski-ssd",
        Part.Category.PSU: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/zasilacze-komputerowe",
        Part.Category.CASE: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/obudowy-komputerowe",
        Part.Category.COOLING: "https://www.mediaexpert.pl/komputery-i-tablety/podzespoly-komputerowe/chlodzenie-komputerowe",
    }


RETAILER_FETCHERS: dict[str, type[RetailerFetcher]] = {
    XKomFetcher.slug: XKomFetcher,
    MoreleFetcher.slug: MoreleFetcher,
    RtvEuroAgdFetcher.slug: RtvEuroAgdFetcher,
    MediaMarktFetcher.slug: MediaMarktFetcher,
    MediaExpertFetcher.slug: MediaExpertFetcher,
}

# Friendly aliases so CLI users can pass "xkom" or "rtvagd" as well as canonical slugs.
RETAILER_ALIASES: dict[str, str] = {
    "xkom": XKomFetcher.slug,
    "x-kom": XKomFetcher.slug,
    "morele": MoreleFetcher.slug,
    "rtvagd": RtvEuroAgdFetcher.slug,
    "euro": RtvEuroAgdFetcher.slug,
    "rtv-euro-agd": RtvEuroAgdFetcher.slug,
    "mediamarkt": MediaMarktFetcher.slug,
    "mediaexpert": MediaExpertFetcher.slug,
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


def validate_product_url(product_url: str, base_url: str) -> bool:
    """Ensure a scraped product URL is a valid HTTP(S) URL belonging to the retailer."""
    parsed = urlparse(product_url)
    base_host = urlparse(base_url).netloc.lower().removeprefix("www.")
    url_host = parsed.netloc.lower().removeprefix("www.")
    return parsed.scheme in ("http", "https") and bool(url_host) and (
        url_host == base_host or url_host.endswith(f".{base_host}")
    )
