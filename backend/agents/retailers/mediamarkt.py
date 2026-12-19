"""MediaMarkt.pl DOM-first catalog & product detail crawler."""

from __future__ import annotations

import html
import re

from parts.models import Part

from .base import RetailerFetcher
from .dom import DOMNode
from .extractors import (
    extract_price_from_dom_card,
    extract_rating_from_dom,
    extract_specs_from_dom_card,
)
from .models import RawPartListing
from .utils import (
    clean_product_url,
    extract_best_image_from_img_node,
    is_valid_product_title,
)


class MediaMarktFetcher(RetailerFetcher):
    """DOM-first crawler for mediamarkt.pl PC component categories and product pages.

    Category cards: `article[data-test="mms-cofr-product-card"]`
    Detail specs:   `<table><tr><td>...</td><td>...</td></tr></table>` + DOM JSON-LD `BuyAction.object`
    """

    name = "MediaMarkt"
    slug = "mediamarkt"
    base_url = "https://mediamarkt.pl"
    page_param = "page"
    product_url_pattern = re.compile(r"/pl/product/[^\"'#]+\.html$")
    category_urls = {
        Part.Category.CPU: "https://mediamarkt.pl/pl/category/procesory-26953.html",
        Part.Category.GPU: "https://mediamarkt.pl/pl/category/karty-graficzne-26505.html",
        Part.Category.MOTHERBOARD: "https://mediamarkt.pl/pl/category/plyty-glowne-26479.html",
        Part.Category.RAM: "https://mediamarkt.pl/pl/category/pamieci-ram-26675.html",
        Part.Category.STORAGE: "https://mediamarkt.pl/pl/category/dyski-ssd-26499.html",
        Part.Category.PSU: "https://mediamarkt.pl/pl/category/zasilacze-komputerowe-26731.html",
        Part.Category.CASE: "https://mediamarkt.pl/pl/category/obudowy-komputerowe-31738.html",
        Part.Category.COOLING: "https://mediamarkt.pl/pl/category/chlodzenia-komputerowe-26855.html",
    }

    def find_product_cards(self, dom: DOMNode) -> list[DOMNode]:
        """Select MediaMarkt's exclusive product card elements (`article[data-test="mms-cofr-product-card"]`)."""
        cards = dom.find_all("article", attrs={"data-test": "mms-cofr-product-card"})
        if cards:
            return cards
        cards = dom.find_all("article", attr_contains={"data-test": "product-card"})
        return cards if cards else super().find_product_cards(dom)

    def _parse_dom_card(self, card: DOMNode, category: str) -> RawPartListing | None:
        """Extract detail URL, title, current price, stock, rating, and image from a MediaMarkt card."""
        product_url = ""
        title = ""

        heading = card.find_first("h3") or card.find_first("h2")
        if heading is not None:
            cand = heading.attrs.get("title") or heading.get_text()
            if is_valid_product_title(cand):
                title = cand

        for anchor in card.find_all("a", attrs={"data-test": "mms-router-link"}) or card.find_all("a"):
            href = anchor.attrs.get("href", "").strip()
            if not href or "#" in href or not self.product_url_pattern.search(href):
                continue
            product_url = clean_product_url(href, self.base_url)
            if not title:
                cand = anchor.attrs.get("title") or anchor.get_text()
                if is_valid_product_title(cand):
                    title = cand
            if product_url and title:
                break

        if not (title and product_url and is_valid_product_title(title)):
            return None

        price = extract_price_from_dom_card(card)
        if price is None:
            return None

        # Delivery availability badge
        in_stock = True
        unavail = card.find_first(attr_contains={"data-test": "NOT_AVAILABLE"}) or card.find_first(
            attr_contains={"data-test": "UNAVAILABLE"}
        )
        if unavail is not None:
            in_stock = False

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
            in_stock=in_stock,
            image_url=image_url,
            gallery_images=[image_url] if image_url else [],
            rating=rating,
            rating_count=rating_count,
            raw_specs=raw_specs,
        )
