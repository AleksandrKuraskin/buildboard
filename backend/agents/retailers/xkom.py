"""x-kom.pl DOM-first catalog & product detail crawler."""

from __future__ import annotations

import re

from parts.models import Part

from .base import RetailerFetcher
from .dom import DOMNode
from .models import ProductDetails


class XKomFetcher(RetailerFetcher):
    """DOM-first crawler for x-kom.pl PC component categories and product pages.

    Category cards: `#listing-container` -> `[data-name="productCard"]`
    Detail specs:   `div[class*="RowFeaturesTable"]` / `[data-name="specificationRow"]`
    Detail desc:    `#new_content_desc`
    """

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

    def find_product_cards(self, dom: DOMNode) -> list[DOMNode]:
        """Select item card DOM nodes inside `#listing-container` (excluding recommendation sliders)."""
        listing_root = dom.find_first(attrs={"id": "listing-container"})
        if listing_root is not None:
            cards = listing_root.find_all(attrs={"data-name": "productCard"})
            if cards:
                return cards

        cards = dom.find_all(attrs={"data-name": "productCard"})
        return cards if cards else super().find_product_cards(dom)

    def _enrich_product_details_dom(
        self,
        dom: DOMNode,
        product_url: str,
        details: ProductDetails,
        gallery: list[str],
        seen_imgs: set[str],
    ) -> None:
        """Extract rich product description from x-kom's `#new_content_desc` DOM block."""
        if not details.description:
            desc_node = dom.find_first(attrs={"id": "new_content_desc"})
            if desc_node is not None:
                text = desc_node.get_text()
                if len(text) >= 20:
                    details.description = text[:2000]
