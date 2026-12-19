"""Async (asyncio + aiohttp) DOM-first catalog crawler base class for Polish PC retailers."""

from __future__ import annotations

import asyncio
import html
import logging
import re
from typing import Any

import aiohttp
from django.conf import settings

from .dom import DOMNode, parse_dom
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
    iter_json_ld_products,
)
from .models import ProductDetails, RawPartListing
from .utils import (
    clean_product_url,
    extract_best_image_from_img_node,
    extract_brand,
    extract_ean,
    extract_gallery_images,
    extract_release_year,
    is_in_stock,
    is_low_res_image_url,
    is_valid_product_title,
    parse_polish_price,
)

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
}


class RetailerFetcher:
    """Async aiohttp + DOM-first catalog crawler for a single Polish PC hardware retailer."""

    name: str
    slug: str
    base_url: str
    category_urls: dict[str, str]
    page_param: str = "page"
    product_url_pattern: re.Pattern[str] = re.compile(r"/p/")

    def __init__(
        self,
        *,
        session: aiohttp.ClientSession | Any | None = None,
        timeout: int | None = None,
        request_delay: float | None = None,
        max_pages: int | None = None,
        max_concurrency: int | None = None,
    ):
        self.session = session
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
        self.max_concurrency = (
            max_concurrency
            if max_concurrency is not None
            else int(getattr(settings, "PARTS_FETCH_MAX_CONCURRENCY", 4))
        )
        self._blocked_status: int | None = None

    def create_async_session(self) -> aiohttp.ClientSession:
        """Create a configured `aiohttp.ClientSession` with browser headers and timeout."""
        return aiohttp.ClientSession(
            headers=DEFAULT_HEADERS,
            timeout=aiohttp.ClientTimeout(total=self.timeout),
        )

    def build_page_url(self, category_url: str, page: int) -> str:
        """Build paginated URL for page >= 1."""
        if page <= 1:
            return category_url
        separator = "&" if "?" in category_url else "?"
        return f"{category_url}{separator}{self.page_param}={page}"

    # ------------------------------------------------------------------
    # DOM-first category card extraction
    # ------------------------------------------------------------------

    def find_product_cards(self, dom: DOMNode) -> list[DOMNode]:
        """Select item card DOM elements exclusive to this retailer (override per retailer)."""
        cards = dom.find_all("article")
        if cards:
            return cards
        return [
            n
            for n in dom.iter_descendants()
            if n.tag in ("div", "li")
            and (
                "product" in n.attrs.get("data-name", "").lower()
                or "product-card" in n.attrs.get("class", "").lower()
                or "cat-product" in n.attrs.get("class", "").lower()
            )
        ]

    def extract_dom_listings(self, dom: DOMNode, category: str) -> list[RawPartListing]:
        """Extract product listings by iterating over retailer product card DOM elements."""
        listings: list[RawPartListing] = []
        seen_urls: set[str] = set()

        for card in self.find_product_cards(dom):
            item = self._parse_dom_card(card, category)
            if item and item.product_url not in seen_urls:
                seen_urls.add(item.product_url)
                listings.append(item)

        return listings

    def _parse_dom_card(self, card: DOMNode, category: str) -> RawPartListing | None:
        """Extract detail URL, title, price, image, rating, and specs from a DOM product card."""
        title = ""
        product_url = ""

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

        price = extract_price_from_dom_card(card)
        if price is None:
            return None

        img = card.find_first("img")
        image_url = (
            extract_best_image_from_img_node(img, self.base_url, retailer_slug=self.slug)
            if img is not None
            else ""
        )
        rating, rating_count = extract_rating_from_dom(card)
        raw_specs = extract_specs_from_dom_card(card)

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

    def _enrich_dom_listings_from_json_ld(
        self,
        dom: DOMNode,
        category: str,
        listings: list[RawPartListing],
    ) -> None:
        """Backfill gallery images, EAN, brand, or rating from DOM `<script type="application/ld+json">`."""
        jld_items = extract_json_ld_listings(
            dom,
            retailer_slug=self.slug,
            category_hint=category,
            base_url=self.base_url,
        )
        if not jld_items:
            return
        jld_by_url = {item.product_url: item for item in jld_items}
        for item in listings:
            jld = jld_by_url.get(item.product_url)
            if jld is None:
                continue
            if not item.manufacturer and jld.manufacturer:
                item.manufacturer = jld.manufacturer
            if not item.model_number and jld.model_number:
                item.model_number = jld.model_number
            if not item.ean and jld.ean:
                item.ean = jld.ean
            if len(jld.gallery_images) > len(item.gallery_images):
                item.gallery_images = jld.gallery_images
                if not item.image_url or is_low_res_image_url(item.image_url):
                    item.image_url = jld.gallery_images[0]
            if item.rating is None and jld.rating is not None:
                item.rating = jld.rating
                item.rating_count = jld.rating_count
            elif item.rating_count == 0 and jld.rating_count > 0:
                item.rating_count = jld.rating_count

    def parse_page(self, html_text: str, category: str) -> list[RawPartListing]:
        """DOM-first category page parser: extract from product cards, then enrich/fallback via DOM metadata."""
        dom = parse_dom(html_text)

        # 1. Primary path: select explicit item card DOM elements & extract detail links + card data
        listings = self.extract_dom_listings(dom, category)
        if listings:
            self._enrich_dom_listings_from_json_ld(dom, category, listings)
            return listings

        # 2. Fallback when cards are not server-rendered: read DOM <script type="application/ld+json">
        listings = extract_json_ld_listings(
            dom,
            retailer_slug=self.slug,
            category_hint=category,
            base_url=self.base_url,
        )
        if listings:
            return listings

        # 3. Fallback for Next.js SPA shells: read DOM <script id="__NEXT_DATA__">
        return extract_next_data_listings(
            dom,
            retailer_slug=self.slug,
            category_hint=category,
            base_url=self.base_url,
        )

    # ------------------------------------------------------------------
    # DOM-first product detail page extraction
    # ------------------------------------------------------------------

    def _enrich_product_details_dom(
        self,
        dom: DOMNode,
        product_url: str,
        details: ProductDetails,
        gallery: list[str],
        seen_imgs: set[str],
    ) -> None:
        """Hook for subclasses to extract retailer-specific DOM containers on detail pages."""

    def parse_product_page(self, html_text: str, product_url: str) -> ProductDetails:
        """Extract full technical specs, presentation images, ratings, EAN, and description via DOM."""
        dom = parse_dom(html_text)
        details = ProductDetails(product_url=product_url, retailer_slug=self.slug)
        gallery: list[str] = []
        seen_imgs: set[str] = set()

        def _add_img(url: str) -> None:
            if url and url not in seen_imgs:
                seen_imgs.add(url)
                gallery.append(url)

        # 1. Retailer-specific DOM containers (e.g. description block, custom spec wrappers)
        self._enrich_product_details_dom(dom, product_url, details, gallery, seen_imgs)

        # 2. DOM specification tables / rows (<table>, <dl>, RowFeaturesTable, specification__row)
        for k, v in extract_specs_from_product_dom(dom).items():
            details.raw_specs.setdefault(k, v)

        # 3. DOM `<script type="application/ld+json">` Product / BuyAction.object structured metadata
        for node in iter_json_ld_products(dom):
            for img_u in extract_gallery_images(
                node.get("image"), self.base_url, retailer_slug=self.slug
            ):
                _add_img(img_u)
            if not details.manufacturer:
                details.manufacturer = extract_brand(node.get("brand"))
            if not details.model_number:
                details.model_number = str(
                    node.get("mpn") or node.get("sku") or node.get("model") or ""
                ).strip()[:100]
            if not details.ean:
                details.ean = extract_ean(node)
            if not details.description and node.get("description"):
                details.description = html.unescape(str(node["description"])).strip()[:2000]
            if details.release_year is None:
                details.release_year = extract_release_year(node.get("releaseDate"))
            if details.rating is None:
                r_val, r_cnt = extract_rating_from_json(node)
                if r_val is not None:
                    details.rating = r_val
                    details.rating_count = r_cnt
            offers = node.get("offers")
            offer = (
                offers[0]
                if isinstance(offers, list) and offers
                else (offers if isinstance(offers, dict) else {})
            )
            if offer:
                if details.in_stock is None and offer.get("availability") is not None:
                    details.in_stock = is_in_stock(offer.get("availability"))
                if details.price_pln is None:
                    details.price_pln = parse_polish_price(
                        offer.get("price") or offer.get("lowPrice")
                    )
            for k, v in extract_additional_properties(node).items():
                details.raw_specs.setdefault(k, v)

        # 4. DOM `<script id="__NEXT_DATA__">` if present
        next_payload = extract_next_data_payload(dom)
        if next_payload:
            stack_n: list[Any] = [next_payload]
            while stack_n:
                obj = stack_n.pop()
                if isinstance(obj, list):
                    stack_n.extend(obj)
                    continue
                if not isinstance(obj, dict):
                    continue
                if any(
                    k in obj
                    for k in (
                        "featureSummary",
                        "specifications",
                        "specification",
                        "producerCode",
                        "ratingSummary",
                        "photos",
                    )
                ):
                    for img_u in extract_gallery_images(
                        obj.get("photos")
                        or obj.get("gallery")
                        or obj.get("mainPhoto")
                        or obj.get("photo"),
                        self.base_url,
                        retailer_slug=self.slug,
                    ):
                        _add_img(img_u)
                    if not details.model_number and (obj.get("producerCode") or obj.get("mpn")):
                        details.model_number = str(
                            obj.get("producerCode") or obj.get("mpn")
                        ).strip()[:100]
                    if not details.ean:
                        details.ean = extract_ean(obj)
                    if details.rating is None:
                        r_val, r_cnt = extract_rating_from_json(obj)
                        if r_val is not None:
                            details.rating = r_val
                            details.rating_count = r_cnt
                    for k, v in extract_additional_properties(obj).items():
                        details.raw_specs.setdefault(k, v)
                for value in obj.values():
                    if isinstance(value, (dict, list)):
                        stack_n.append(value)

        # 5. DOM OpenGraph meta image, <img> gallery fallback, DOM ratings & meta description
        meta_img = extract_meta_image(dom, self.base_url, retailer_slug=self.slug)
        if meta_img:
            if not gallery or is_low_res_image_url(gallery[0]):
                if meta_img not in seen_imgs:
                    seen_imgs.add(meta_img)
                    gallery.insert(0, meta_img)
            else:
                _add_img(meta_img)

        if not gallery:
            for img_node in dom.find_all("img"):
                cand = extract_best_image_from_img_node(
                    img_node, self.base_url, retailer_slug=self.slug
                )
                if cand and not is_low_res_image_url(cand):
                    _add_img(cand)
                    if len(gallery) >= 5:
                        break

        if details.rating is None:
            r_val, r_cnt = extract_rating_from_dom(dom)
            if r_val is not None:
                details.rating = r_val
                details.rating_count = r_cnt

        if not details.description:
            details.description = extract_meta_description(dom)

        # Backfill producer code / EAN / release year from extracted DOM spec table
        for k, v in details.raw_specs.items():
            kl = k.lower()
            if not details.model_number and any(
                m in kl for m in ("kod producenta", "part number", "mpn")
            ):
                details.model_number = str(v).strip()[:100]
            elif not details.ean and ("ean" in kl or "gtin" in kl):
                digits = re.sub(r"\D", "", str(v))
                if 8 <= len(digits) <= 14:
                    details.ean = digits
            elif details.release_year is None and any(
                m in kl for m in ("rok premiery", "rok wydania", "release")
            ):
                details.release_year = extract_release_year(v)

        if gallery:
            details.image_url = gallery[0]
            details.gallery_images = gallery

        return details

    # ------------------------------------------------------------------
    # Async HTTP fetching (asyncio + aiohttp)
    # ------------------------------------------------------------------

    async def _fetch_html_async(
        self,
        session: aiohttp.ClientSession | Any,
        url: str,
        *,
        context_label: str,
    ) -> tuple[str | None, str | None]:
        """Fetch raw HTML using `aiohttp` and return `(html_text, error_message)`."""
        try:
            async with session.get(url) as response:
                status = response.status
                if status in (403, 429):
                    if status == 403:
                        self._blocked_status = status
                    msg = f"{context_label}: HTTP {status} (rate-limited or blocked)"
                    logger.warning(msg)
                    return None, msg
                if status >= 400:
                    msg = f"{context_label}: HTTP {status}"
                    logger.warning(msg)
                    return None, msg
                return await response.text(), None
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            msg = f"{context_label}: {exc}"
            logger.warning(msg)
            return None, msg

    async def fetch_product_details_async(
        self,
        product_url: str,
        *,
        session: aiohttp.ClientSession | Any | None = None,
    ) -> tuple[ProductDetails | None, str | None]:
        """Asynchronously fetch and DOM-parse a single product detail page."""
        if not product_url:
            return None, None

        active_session = session or self.session
        owns_session = active_session is None
        if owns_session:
            active_session = self.create_async_session()

        try:
            html_text, err = await self._fetch_html_async(
                active_session,
                product_url,
                context_label=f"{self.slug} detail {product_url}",
            )
            if err or html_text is None:
                return None, err
            return self.parse_product_page(html_text, product_url), None
        finally:
            if owns_session:
                await active_session.close()

    async def fetch_many_product_details_async(
        self,
        product_urls: list[str],
        *,
        session: aiohttp.ClientSession | Any | None = None,
        max_concurrency: int | None = None,
    ) -> list[tuple[str, ProductDetails | None, str | None]]:
        """Concurrently fetch and parse multiple product detail pages with bounded concurrency."""
        if not product_urls:
            return []

        active_session = session or self.session
        owns_session = active_session is None
        if owns_session:
            active_session = self.create_async_session()

        sem = asyncio.Semaphore(max(1, max_concurrency or self.max_concurrency))

        async def _worker(url: str) -> tuple[str, ProductDetails | None, str | None]:
            async with sem:
                details, err = await self.fetch_product_details_async(url, session=active_session)
                if self.request_delay > 0:
                    await asyncio.sleep(self.request_delay)
                return url, details, err

        try:
            return list(await asyncio.gather(*(_worker(u) for u in product_urls)))
        finally:
            if owns_session:
                await active_session.close()

    async def fetch_category_async(
        self,
        category: str,
        *,
        max_pages: int | None = None,
        session: aiohttp.ClientSession | Any | None = None,
    ) -> tuple[list[RawPartListing], list[str]]:
        """Asynchronously fetch and DOM-parse listings for one Part.Category."""
        category_url = self.category_urls.get(category)
        if not category_url:
            return [], []

        pages_limit = max_pages if max_pages is not None else self.max_pages
        collected: list[RawPartListing] = []
        seen_urls: set[str] = set()
        errors: list[str] = []

        active_session = session or self.session
        owns_session = active_session is None
        if owns_session:
            active_session = self.create_async_session()

        try:
            for page in range(1, max(1, pages_limit) + 1):
                url = self.build_page_url(category_url, page)
                html_text, err = await self._fetch_html_async(
                    active_session,
                    url,
                    context_label=f"{self.slug} [{category}] page {page}",
                )
                if err or html_text is None:
                    if err:
                        errors.append(err)
                    break

                page_items = self.parse_page(html_text, category)
                new_items = [item for item in page_items if item.product_url not in seen_urls]
                if not new_items:
                    break

                for item in new_items:
                    seen_urls.add(item.product_url)
                    collected.append(item)

                if page < pages_limit and self.request_delay > 0:
                    await asyncio.sleep(self.request_delay)
        finally:
            if owns_session:
                await active_session.close()

        return collected, errors

    async def fetch_all_async(
        self,
        *,
        categories: list[str] | None = None,
        max_pages: int | None = None,
        session: aiohttp.ClientSession | Any | None = None,
    ) -> tuple[list[RawPartListing], list[str]]:
        """Concurrently fetch all configured PC component categories via `asyncio.gather`."""
        target_categories = categories or list(self.category_urls.keys())
        if not target_categories:
            return [], []

        active_session = session or self.session
        owns_session = active_session is None
        if owns_session:
            active_session = self.create_async_session()

        sem = asyncio.Semaphore(max(1, self.max_concurrency))

        async def _fetch_one(category: str) -> tuple[list[RawPartListing], list[str]]:
            async with sem:
                if self._blocked_status == 403:
                    return [], []
                return await self.fetch_category_async(
                    category,
                    max_pages=max_pages,
                    session=active_session,
                )

        try:
            # Probe the first category before fanning out so a 403-blocked host is not hit 8x
            first_items, first_errors = await _fetch_one(target_categories[0])
            rest_results: list[tuple[list[RawPartListing], list[str]]] = []
            if self._blocked_status != 403 and len(target_categories) > 1:
                rest_results = list(
                    await asyncio.gather(*(_fetch_one(cat) for cat in target_categories[1:]))
                )
            results = [(first_items, first_errors), *rest_results]
        finally:
            if owns_session:
                await active_session.close()

        all_listings: list[RawPartListing] = []
        all_errors: list[str] = []
        for items, errors in results:
            all_listings.extend(items)
            all_errors.extend(errors)
        return all_listings, all_errors

    # ------------------------------------------------------------------
    # Synchronous convenience wrappers (backed by asyncio.run)
    # ------------------------------------------------------------------

    def fetch_product_details(self, product_url: str) -> tuple[ProductDetails | None, str | None]:
        """Synchronous wrapper around `fetch_product_details_async`."""
        return asyncio.run(self.fetch_product_details_async(product_url))

    def fetch_category(
        self,
        category: str,
        *,
        max_pages: int | None = None,
    ) -> tuple[list[RawPartListing], list[str]]:
        """Synchronous wrapper around `fetch_category_async`."""
        return asyncio.run(self.fetch_category_async(category, max_pages=max_pages))

    def fetch_all(
        self,
        *,
        categories: list[str] | None = None,
        max_pages: int | None = None,
    ) -> tuple[list[RawPartListing], list[str]]:
        """Synchronous wrapper around `fetch_all_async`."""
        return asyncio.run(self.fetch_all_async(categories=categories, max_pages=max_pages))
