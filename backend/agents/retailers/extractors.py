"""DOM-based structured metadata and product element extractors.

All page extraction traverses the parsed DOMNode tree directly (selecting item
cards, spec rows, meta tags, and `<script type="application/ld+json">` /
`<script id="__NEXT_DATA__">` elements via DOM queries rather than scanning raw
HTML with regexes).
"""

from __future__ import annotations

import html
import json
import re
from decimal import Decimal
from typing import Any

from .dom import DOMNode, parse_dom
from .models import RawPartListing
from .utils import (
    PRICE_RE,
    RATING_VALUE_COUNT_RE,
    SPEC_NOISE_KEYS,
    clean_product_url,
    clean_spec_key,
    extract_brand,
    extract_ean,
    extract_gallery_images,
    extract_image_url,
    extract_release_year,
    is_in_stock,
    is_valid_product_title,
    normalize_rating,
    parse_polish_price,
    parse_rating_count,
)


def _ensure_dom(dom_or_html: DOMNode | str) -> DOMNode:
    return dom_or_html if isinstance(dom_or_html, DOMNode) else parse_dom(dom_or_html)


def _has_strike_or_omnibus_ancestor(node: DOMNode, stop_at: DOMNode) -> bool:
    """Return True if node or any ancestor inside the card is a strikethrough / Omnibus price box."""
    curr: DOMNode | None = node
    while curr is not None and curr is not stop_at:
        data_test = curr.attrs.get("data-test", "").lower()
        cls = curr.attrs.get("class", "").lower()
        if any(marker in data_test or marker in cls for marker in ("strike", "omnibus", "old-price", "previous-price")):
            return True
        curr = curr.parent
    return False


def _text_without_strike_children(node: DOMNode) -> str:
    """Collect text inside a price container while ignoring strikethrough / Omnibus sub-nodes."""
    parts: list[str] = []

    def collect(curr: DOMNode) -> None:
        if curr.tag in ("script", "style", "noscript", "svg", "del", "s"):
            return
        data_test = curr.attrs.get("data-test", "").lower()
        cls = curr.attrs.get("class", "").lower()
        if any(marker in data_test or marker in cls for marker in ("strike", "omnibus", "old-price")):
            return
        for text in curr.text_parts:
            cleaned = text.strip()
            if cleaned:
                parts.append(cleaned)
        for child in curr.children:
            collect(child)

    collect(node)
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def extract_price_from_dom_card(card: DOMNode) -> Decimal | None:
    """Extract the current product price strictly from explicit price DOM elements inside the card.

    Never scans arbitrary spans/badges in the card (so promo badges like '-30 zł z PayPo'
    or Omnibus labels outside the price element can never be mistaken for a product price).
    """
    price_candidates: list[DOMNode] = []
    for node in card.iter_descendants():
        if _has_strike_or_omnibus_ancestor(node, card):
            continue
        data_name = node.attrs.get("data-name", "").lower()
        data_testid = node.attrs.get("data-testid", "").lower()
        data_test = node.attrs.get("data-test", "").lower()
        cls = node.attrs.get("class", "").lower()
        if (
            data_name == "productprice"
            or "product-price-new" in data_testid
            or "product-price" in data_testid
            or "mms-price" in data_test
            or "price-new" in cls
            or "price-current" in cls
            or "main-price" in cls
            or "product-price" in cls
        ):
            price_candidates.append(node)

    for node in price_candidates:
        text = _text_without_strike_children(node)
        match = PRICE_RE.search(text)
        if match:
            price = parse_polish_price(match.group(0))
            if price is not None and price >= Decimal("10.00"):
                return price

    return None


def extract_rating_from_json(
    node: dict[str, Any],
    *,
    default_scale: float = 5.0,
) -> tuple[float | None, int]:
    """Extract normalized (rating_0_to_5, rating_count) from Schema.org JSON-LD or __NEXT_DATA__."""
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
        return extract_rating_from_json({"aggregateRating": raw_val}, default_scale=default_scale)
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


def extract_rating_from_dom(
    root: DOMNode,
    *,
    default_scale: float = 5.0,
) -> tuple[float | None, int]:
    """Extract normalized (rating_0_to_5, rating_count) from a DOM card or product page."""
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

    for node in root.iter_descendants():
        data_name = node.attrs.get("data-name", "").lower()
        data_testid = node.attrs.get("data-testid", "").lower()
        data_test = node.attrs.get("data-test", "").lower()
        cls = node.attrs.get("class", "").lower()
        aria = node.attrs.get("aria-label", "")
        href = node.attrs.get("href", "").lower()
        if (
            "rating" in data_name
            or "rating" in data_testid
            or "rating-container" in data_test
            or "rating" in cls
            or "opinion" in cls
            or "#opinie" in href
            or "ocena" in aria.lower()
            or "rating" in aria.lower()
        ):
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
            match = RATING_VALUE_COUNT_RE.search(text_source)
            if match:
                scale = match.group(2) or default_scale
                rating = normalize_rating(match.group(1), max_scale=scale)
                count = parse_rating_count(match.group(3)) if match.group(3) else 0
                if rating is not None:
                    return rating, count

    return None, 0


def extract_additional_properties(node: dict[str, Any]) -> dict[str, Any]:
    """Extract technical specifications from JSON-LD additionalProperty or __NEXT_DATA__ spec lists."""
    specs: dict[str, Any] = {}

    def _store(k_raw: str, v_raw: str) -> None:
        key = clean_spec_key(k_raw)
        val = re.sub(r"\s+", " ", html.unescape(v_raw)).strip()
        if key and val and key.lower() not in SPEC_NOISE_KEYS:
            specs.setdefault(key, val)

    for key in ("additionalProperty", "featureSummary", "specifications", "specification", "attributes", "parameters"):
        raw = node.get(key)
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(v, list):
                    v_str = ", ".join(html.unescape(str(x)).strip() for x in v if x)
                elif isinstance(v, dict):
                    v_str = html.unescape(str(v.get("value") or v.get("name") or "")).strip()
                else:
                    v_str = html.unescape(str(v)).strip() if v is not None else ""
                _store(str(k), v_str)
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    k_str = str(item.get("name") or item.get("label") or item.get("key") or "")
                    val = item.get("value") or item.get("values") or item.get("text")
                    if isinstance(val, list):
                        v_str = ", ".join(
                            str(x.get("name") or x.get("value") or "") if isinstance(x, dict) else str(x)
                            for x in val
                            if x
                        )
                    else:
                        v_str = str(val) if val is not None else ""
                    _store(k_str, v_str)
                elif isinstance(item, str) and ":" in item:
                    k_str, v_str = item.split(":", 1)
                    _store(k_str, v_str)
    return specs


def extract_specs_from_dom_card(card: DOMNode) -> dict[str, Any]:
    """Extract 'Key: Value' spec bullets shown inside retailer category product cards."""
    specs: dict[str, Any] = {}

    def _add_colon_line(text: str) -> None:
        if ":" not in text or not (4 <= len(text) <= 180):
            return
        raw_k, raw_v = text.split(":", 1)
        key = clean_spec_key(raw_k)
        val = raw_v.strip()
        if key and val and len(key) <= 60 and key.lower() not in SPEC_NOISE_KEYS:
            specs.setdefault(key, val)

    for li in card.find_all("li"):
        _add_colon_line(li.get_text())

    for div in card.find_all("div", class_contains="cat-product-feature"):
        _add_colon_line(div.get_text())

    return specs


def extract_specs_from_product_dom(dom: DOMNode) -> dict[str, Any]:
    """Extract full technical specification key-value pairs directly from a product page's DOM."""
    specs: dict[str, Any] = {}

    def _add_pair(k: str, v: str) -> None:
        key = clean_spec_key(k)
        val = re.sub(r"\s+", " ", html.unescape(v)).strip()
        if (
            key
            and val
            and 2 <= len(key) <= 80
            and len(val) <= 300
            and key.lower() != val.lower()
            and key.lower() not in SPEC_NOISE_KEYS
        ):
            specs.setdefault(key, val)

    # 1. Standard HTML <table> rows (<th>/<td> or 2-column <td>/<td>, e.g. MediaMarkt / Morele)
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

    # 3. Retailer-specific DOM spec rows (x-kom RowFeaturesTable / specificationRow, Morele specification__row)
    for node in dom.iter_descendants():
        cls = node.attrs.get("class", "")
        cls_lower = cls.lower()
        data_name = node.attrs.get("data-name", "").lower()
        if (
            "rowfeaturestable" in cls_lower
            or "specification__row" in cls_lower
            or "spec-row" in cls_lower
            or "attribute-row" in cls_lower
            or data_name in ("specificationrow", "specification-row", "specrow")
        ):
            row_children = [c for c in node.children if c.tag in ("div", "span", "p", "dt", "dd")]
            if len(row_children) >= 2:
                _add_pair(row_children[0].get_text(), row_children[1].get_text())
        elif data_name == "specification" or "specification-table" in cls_lower:
            for row in node.children:
                cols = [c for c in row.children if c.tag in ("div", "span", "p")]
                if len(cols) == 2:
                    _add_pair(cols[0].get_text(), cols[1].get_text())

    return specs


def extract_meta_image(dom: DOMNode, base_url: str, retailer_slug: str = "") -> str:
    """Extract high-res presentation image from OpenGraph / Twitter <meta> DOM nodes."""
    for meta in dom.find_all("meta"):
        prop = (meta.attrs.get("property") or meta.attrs.get("name") or "").lower()
        if prop in ("og:image", "og:image:secure_url", "twitter:image", "twitter:image:src"):
            content = meta.attrs.get("content", "").strip()
            if content:
                resolved = extract_image_url(content, base_url, retailer_slug)
                if resolved:
                    return resolved
    return ""


def extract_meta_description(dom: DOMNode) -> str:
    for meta in dom.find_all("meta"):
        prop = (meta.attrs.get("property") or meta.attrs.get("name") or "").lower()
        if prop in ("og:description", "description"):
            content = html.unescape(meta.attrs.get("content", "")).strip()
            if len(content) >= 20:
                return content[:2000]
    return ""


def iter_json_ld_products(dom_or_html: DOMNode | str):
    """Yield every Schema.org Product dict from `<script type="application/ld+json">` DOM nodes."""
    dom = _ensure_dom(dom_or_html)
    for script in dom.find_all("script"):
        if script.attrs.get("type", "").strip().lower() != "application/ld+json":
            continue
        raw_json = script.get_raw_text().strip()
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
                stack.extend(reversed(node))
                continue
            if not isinstance(node, dict):
                continue

            node_type = node.get("@type")
            types_list = node_type if isinstance(node_type, list) else [node_type]
            types_lower = {str(t).lower() for t in types_list if t}

            if "product" in types_lower:
                yield node
                continue

            for key in ("@graph", "itemListElement", "mainEntity", "item", "hasPart", "object"):
                if key in node:
                    stack.append(node[key])


def extract_json_ld_listings(
    dom_or_html: DOMNode | str,
    *,
    retailer_slug: str,
    category_hint: str,
    base_url: str,
) -> list[RawPartListing]:
    """Extract product listings from `<script type="application/ld+json">` DOM nodes."""
    listings: list[RawPartListing] = []
    seen_urls: set[str] = set()

    for node in iter_json_ld_products(dom_or_html):
        name = html.unescape(str(node.get("name") or "")).strip()
        offers = node.get("offers")
        if isinstance(offers, list):
            offer = offers[0] if offers else {}
        elif isinstance(offers, dict):
            offer = offers
        else:
            offer = {}

        price = parse_polish_price(
            offer.get("price") or offer.get("lowPrice") or node.get("price")
        )
        product_url = clean_product_url(str(offer.get("url") or node.get("url") or ""), base_url)
        if not (
            is_valid_product_title(name)
            and price
            and product_url
            and product_url not in seen_urls
        ):
            continue

        seen_urls.add(product_url)
        model_number = str(node.get("mpn") or node.get("sku") or node.get("model") or "").strip()
        gallery = extract_gallery_images(node.get("image"), base_url, retailer_slug=retailer_slug)
        image_url = gallery[0] if gallery else extract_image_url(
            node.get("image"), base_url, retailer_slug=retailer_slug
        )
        rating, rating_count = extract_rating_from_json(node)
        raw_desc = html.unescape(str(node.get("description") or "")).strip()[:2000]
        listings.append(
            RawPartListing(
                retailer_slug=retailer_slug,
                raw_name=name,
                category_hint=category_hint,
                price_pln=price,
                product_url=product_url,
                in_stock=is_in_stock(offer.get("availability")),
                manufacturer=extract_brand(node.get("brand")),
                model_number=model_number[:100],
                ean=extract_ean(node),
                image_url=image_url,
                gallery_images=gallery,
                rating=rating,
                rating_count=rating_count,
                description=raw_desc,
                raw_specs=extract_additional_properties(node),
                release_year=extract_release_year(node.get("releaseDate")),
                currency=str(offer.get("priceCurrency") or "PLN").upper()[:8],
            )
        )

    return listings


def extract_next_data_payload(dom_or_html: DOMNode | str) -> dict[str, Any] | None:
    """Read `<script id="__NEXT_DATA__">` from the DOM tree if present."""
    dom = _ensure_dom(dom_or_html)
    script = dom.find_first("script", attrs={"id": "__NEXT_DATA__"})
    if script is None:
        return None
    raw = script.get_raw_text().strip()
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def extract_next_data_listings(
    dom_or_html: DOMNode | str,
    *,
    retailer_slug: str,
    category_hint: str,
    base_url: str,
) -> list[RawPartListing]:
    """Extract product listings from `<script id="__NEXT_DATA__">` DOM element if present."""
    payload = extract_next_data_payload(dom_or_html)
    if not payload:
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
                gallery = extract_gallery_images(raw_imgs, base_url, retailer_slug=retailer_slug)
                image_url = gallery[0] if gallery else extract_image_url(
                    obj.get("mainPhoto") or obj.get("photoUrl") or obj.get("image"),
                    base_url,
                    retailer_slug=retailer_slug,
                )
                rating, rating_count = extract_rating_from_json(obj)
                listings.append(
                    RawPartListing(
                        retailer_slug=retailer_slug,
                        raw_name=clean_name,
                        category_hint=category_hint,
                        price_pln=price,
                        product_url=product_url,
                        in_stock=is_in_stock(
                            obj.get("inStock", obj.get("available", obj.get("availability")))
                        ),
                        manufacturer=extract_brand(
                            obj.get("brand") or obj.get("producer") or obj.get("manufacturer")
                        ),
                        model_number=str(
                            obj.get("mpn") or obj.get("sku") or obj.get("producerCode") or ""
                        ).strip()[:100],
                        ean=extract_ean(obj),
                        image_url=image_url,
                        gallery_images=gallery,
                        rating=rating,
                        rating_count=rating_count,
                        description=html.unescape(str(obj.get("description") or "")).strip()[:2000],
                        raw_specs=extract_additional_properties(obj),
                        release_year=extract_release_year(obj.get("releaseDate") or obj.get("releaseYear")),
                    )
                )
                return

        for value in obj.values():
            if isinstance(value, (dict, list)):
                walk(value)

    walk(payload)
    return listings
