"""Morele.net DOM-first catalog & product detail crawler."""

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
    parse_polish_price,
)


class MoreleFetcher(RetailerFetcher):
    """DOM-first crawler for morele.net PC component categories and product pages.

    Category cards: `div[data-testid="product-card"]` (or legacy `div.cat-product`)
    Detail specs:   `div.specification__row` / `<table>` + DOM JSON-LD metadata
    """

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

    def find_product_cards(self, dom: DOMNode) -> list[DOMNode]:
        """Select Morele's exclusive product card elements (`data-testid="product-card"` or `.cat-product`)."""
        cards = dom.find_all("div", attrs={"data-testid": "product-card"})
        if cards:
            return cards
        cards = dom.find_all("div", class_contains="cat-product")
        return cards if cards else super().find_product_cards(dom)

    def _parse_dom_card(self, card: DOMNode, category: str) -> RawPartListing | None:
        """Extract detail link, brand, price, rating, specs, and image from a Morele card element."""
        name = (card.attrs.get("data-product-name") or "").strip()
        raw_price = card.attrs.get("data-product-price")
        brand = (card.attrs.get("data-product-brand") or "").strip()

        if not brand:
            brand_node = card.find_first(class_contains="product-card__name-brand")
            if brand_node is not None:
                brand = brand_node.get_text().strip()

        price = parse_polish_price(raw_price) if raw_price else extract_price_from_dom_card(card)

        product_url = ""
        name_link = card.find_first("a", attrs={"data-testid": "product-link"}) or card.find_first(
            "a", class_contains="product-card__name-link"
        )
        if name_link is not None and name_link.attrs.get("href"):
            product_url = clean_product_url(name_link.attrs["href"], self.base_url)
            if not name:
                cand = name_link.attrs.get("title") or name_link.get_text()
                if is_valid_product_title(cand):
                    name = cand

        if not product_url or not name:
            for anchor in card.find_all("a"):
                href = anchor.attrs.get("href", "").strip()
                if href and "#" not in href and self.product_url_pattern.search(href):
                    if not product_url:
                        product_url = clean_product_url(href, self.base_url)
                    if not name:
                        cand = anchor.attrs.get("title") or anchor.get_text()
                        if is_valid_product_title(cand):
                            name = cand
                    if product_url and name:
                        break

        if not (is_valid_product_title(name) and price and product_url):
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
