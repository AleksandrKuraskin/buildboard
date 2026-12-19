"""Shared parsing, validation, rating, price, and image helpers for retailer crawlers."""

from __future__ import annotations

import html
import re
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urldefrag, urljoin, urlparse

from .dom import DOMNode, parse_dom

PRICE_RE = re.compile(
    r"(\d{1,3}(?:[\s\u00a0\u202f.]\d{3})+|\d+)(?:[.,](\d{2}))?\s*(?:zł|PLN)",
    re.IGNORECASE,
)
RATING_TEXT_RE = re.compile(r"^[\d\s,./()★☆⭐•\-–]+$")
RATING_VALUE_COUNT_RE = re.compile(
    r"(\d(?:[.,]\d{1,2})?)\s*(?:/\s*(\d(?:\.\d)?))?\s*(?:\(\s*([\d\s\u00a0]+)\s*(?:opini[aięe]|ocen[ya]?|recenzj[aięe])?\s*\))?",
    re.IGNORECASE,
)
RELEASE_YEAR_RE = re.compile(r"\b(20(?:1\d|2\d|30))\b")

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

MORELE_THUMB_VARIANT_RE = re.compile(
    r"(https?://images\.morele\.net/)i(?:128|256|360|500)(/[^\"'\s]+?)_i(?:128|256|360|500)(\.[a-z]+)$",
    re.IGNORECASE,
)

# Non-hardware GPSR / SEO clutter keys that some Polish stores include in spec tables
SPEC_NOISE_KEYS = {
    "fraza",
    "adres",
    "adres e-mail",
    "adres email",
    "nazwa podmiotu",
    "dane kontaktowe",
}


def is_valid_product_title(name: str) -> bool:
    """Reject ratings ('5,0 (899)'), review counts ('(34)'), and non-hardware junk."""
    cleaned = re.sub(r"\s+", " ", (name or "")).strip()
    if len(cleaned) < 5 or len(cleaned) > 250:
        return False
    if RATING_TEXT_RE.match(cleaned):
        return False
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


def validate_product_url(product_url: str, base_url: str) -> bool:
    """Ensure a scraped product URL is a valid HTTP(S) URL belonging to the retailer."""
    parsed = urlparse(product_url)
    base_host = urlparse(base_url).netloc.lower().removeprefix("www.")
    url_host = parsed.netloc.lower().removeprefix("www.")
    return parsed.scheme in ("http", "https") and bool(url_host) and (
        url_host == base_host or url_host.endswith(f".{base_host}")
    )


def strip_html_to_text(raw_html: str, max_length: int = 2000) -> str:
    """Convert rich product description HTML into clean plain text."""
    if not raw_html:
        return ""
    if "<" not in raw_html:
        return re.sub(r"\s+", " ", html.unescape(raw_html)).strip()[:max_length]
    text = parse_dom(raw_html).get_text(separator=" ")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()[:max_length]


def clean_spec_key(raw_key: str) -> str:
    """Normalize a spec label and collapse duplicated responsive labels ('Socket Socket' -> 'Socket')."""
    key = re.sub(r"\s+", " ", html.unescape(str(raw_key))).strip(" :•-–")
    if not key:
        return ""
    # Collapse exact repeated halves rendered for mobile + desktop spans (e.g. MediaMarkt <td><span>K</span><span>K</span></td>)
    if len(key) >= 4:
        mid = len(key) // 2
        if len(key) % 2 == 1 and key[mid] == " " and key[:mid].lower() == key[mid + 1 :].lower():
            key = key[:mid]
    return key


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


def is_in_stock(availability: Any) -> bool:
    """Interpret boolean or Polish/Schema.org availability markers."""
    if isinstance(availability, bool):
        return availability
    if availability is None:
        return True
    text = str(availability).lower()
    out_markers = (
        "outofstock",
        "out_of_stock",
        "unavailable",
        "discontinued",
        "soldout",
        "niedost",
        "wycofan",
        "brak",
    )
    return not any(marker in text for marker in out_markers)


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
    if "{seo}" in lower or "%7bseo%7d" in lower or "{size}" in lower or "%7bsize%7d" in lower:
        return True
    return any(
        marker in lower
        for marker in ("product-mini", "product-small", "product-thumb", "/i128/", "/i256/", "_i128.", "_i256.")
    )


def upgrade_presentation_image_url(url: str, retailer_slug: str = "") -> str:
    """Upgrade known retailer thumbnail URLs to high-resolution presentation images."""
    if not url:
        return ""
    cleaned = url.strip()
    lower = cleaned.lower()
    if any(marker in lower for marker in IMAGE_PLACEHOLDER_MARKERS):
        return ""

    # x-kom CDN: normalize thumbnail/large variants to product-new-big and clean template placeholders
    if "cdn.x-kom.pl" in lower or retailer_slug == "x-kom":
        cleaned = re.sub(
            r"product-(?:mini|small|medium|list|thumb|large|big)",
            "product-new-big",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = cleaned.replace("{SIZE}", "product-new-big").replace("%7BSIZE%7D", "product-new-big")
        cleaned = cleaned.replace(",{SEO},", ",,").replace(",%7BSEO%7D,", ",,").replace(",%7bseo%7d,", ",,")
        cleaned = cleaned.replace("{SEO}", "produkt").replace("%7BSEO%7D", "produkt")

    # Morele CDN: upgrade i128/i256/i500 thumbnails to i1067 presentation images
    if "images.morele.net" in lower or retailer_slug == "morele":
        match = MORELE_THUMB_VARIANT_RE.match(cleaned)
        if match:
            cleaned = f"{match.group(1)}i1067{match.group(2)}_i1067{match.group(3)}"

    # MediaMarkt CDN: strip resize query params and /fee_WxH_ext suffix for full-res deduplication
    if "assets.mmsrg.com" in lower or retailer_slug == "mediamarkt":
        cleaned = cleaned.split("?", 1)[0]
        cleaned = re.sub(r"/fee_\d+_\d+_[a-z]+$", "", cleaned, flags=re.IGNORECASE)

    return cleaned


def extract_image_url(raw_image: Any, base_url: str, retailer_slug: str = "") -> str:
    if isinstance(raw_image, list) and raw_image:
        for entry in raw_image:
            candidate = extract_image_url(entry, base_url, retailer_slug)
            if candidate:
                return candidate
        return ""
    if isinstance(raw_image, dict):
        raw_image = (
            raw_image.get("url")
            or raw_image.get("link")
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


def extract_gallery_images(
    raw_images: Any,
    base_url: str,
    retailer_slug: str = "",
    limit: int = 8,
) -> list[str]:
    """Extract a deduplicated list of presentation image URLs."""
    candidates: list[Any] = raw_images if isinstance(raw_images, list) else [raw_images]
    results: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        url = extract_image_url(item, base_url, retailer_slug)
        if url and url not in seen:
            seen.add(url)
            results.append(url)
            if len(results) >= limit:
                break
    return results


def extract_best_image_from_img_node(img: DOMNode, base_url: str, retailer_slug: str = "") -> str:
    """Pick the highest-resolution presentation image URL from an <img> tag (handling srcset/lazy-load)."""
    for srcset_attr in ("srcset", "data-srcset"):
        srcset = img.attrs.get(srcset_attr, "").strip()
        if srcset:
            best_url = ""
            best_weight = -1.0
            # Note: x-kom CDN URLs contain commas (e.g. product-large,,2025/10/...),
            # so only split srcset entries on ", " or ",http" boundaries.
            for part in re.split(r",\s+(?=\S)|,(?=https?://|/)", srcset):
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
                resolved = extract_image_url(cand_url, base_url, retailer_slug)
                if resolved and weight > best_weight:
                    best_weight = weight
                    best_url = resolved
            if best_url:
                return best_url

    for attr in ("data-original", "data-zoom-image", "data-large", "data-src", "src"):
        raw = img.attrs.get(attr, "").strip()
        if raw:
            resolved = extract_image_url(raw, base_url, retailer_slug)
            if resolved:
                return resolved
    return ""


def extract_brand(raw_brand: Any) -> str:
    if isinstance(raw_brand, dict):
        return str(raw_brand.get("name") or "").strip()
    if isinstance(raw_brand, str):
        return raw_brand.strip()
    return ""


def extract_ean(node: dict[str, Any]) -> str:
    for key in ("gtin13", "gtin14", "gtin12", "gtin8", "gtin", "ean", "eanCode"):
        val = node.get(key)
        if val is not None:
            digits = re.sub(r"\D", "", str(val))
            if 8 <= len(digits) <= 14:
                return digits
    return ""


def extract_release_year(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, int) and 2010 <= value <= 2030:
        return value
    match = RELEASE_YEAR_RE.search(str(value))
    return int(match.group(1)) if match else None
