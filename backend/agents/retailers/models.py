"""Shared data models returned by Polish PC hardware retailer crawlers."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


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
