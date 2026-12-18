"""Models for the PC parts public database, retailer offers, reflinks, clicks, and reviews."""

import uuid
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from core.models import TimeStampedModel


class Retailer(TimeStampedModel):
    """Supported Polish PC hardware retailers (e.g., x-kom, Morele, MediaExpert)."""

    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)
    base_url = models.URLField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Part(TimeStampedModel):
    """A PC hardware component in the public parts database."""

    class Category(models.TextChoices):
        CPU = "cpu", "CPU"
        GPU = "gpu", "GPU"
        MOTHERBOARD = "motherboard", "Motherboard"
        RAM = "ram", "RAM"
        STORAGE = "storage", "Storage"
        PSU = "psu", "Power Supply (PSU)"
        CASE = "case", "PC Case"
        COOLING = "cooling", "Cooling"
        OTHER = "other", "Other"

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    category = models.CharField(max_length=32, choices=Category.choices, db_index=True)
    manufacturer = models.CharField(max_length=100, db_index=True)
    model_number = models.CharField(max_length=100, blank=True)
    ean = models.CharField(max_length=32, blank=True, db_index=True)
    specs = models.JSONField(default=dict, blank=True)
    tdp_watts = models.PositiveIntegerField(null=True, blank=True)
    benchmark_score = models.FloatField(default=0.0, db_index=True)
    benchmarks = models.JSONField(default=dict, blank=True)
    retailer_rating = models.FloatField(null=True, blank=True, db_index=True)
    retailer_rating_count = models.PositiveIntegerField(default=0)
    description = models.TextField(blank=True)
    ai_summary = models.TextField(blank=True)
    image_url = models.URLField(max_length=500, blank=True)
    image_source = models.CharField(max_length=64, blank=True)
    release_year = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["category", "-benchmark_score", "name"]

    def __str__(self) -> str:
        return f"{self.manufacturer} {self.name}"


class PartOffer(TimeStampedModel):
    """Current price and availability of a part at a specific retailer."""

    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="offers")
    retailer = models.ForeignKey(Retailer, on_delete=models.CASCADE, related_name="offers")
    price_pln = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=8, default="PLN")
    in_stock = models.BooleanField(default=True, db_index=True)
    product_url = models.URLField(max_length=500)
    image_url = models.URLField(max_length=500, blank=True)
    rating = models.FloatField(null=True, blank=True)
    rating_count = models.PositiveIntegerField(default=0)
    last_fetched_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("part", "retailer")
        ordering = ["price_pln"]

    def __str__(self) -> str:
        return f"{self.part.name} @ {self.retailer.name} ({self.price_pln} {self.currency})"


class PriceHistory(models.Model):
    """Historical price snapshots for a retailer offer."""

    offer = models.ForeignKey(PartOffer, on_delete=models.CASCADE, related_name="price_history")
    price_pln = models.DecimalField(max_digits=10, decimal_places=2)
    recorded_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-recorded_at"]

    def __str__(self) -> str:
        return f"{self.offer} -> {self.price_pln} PLN @ {self.recorded_at:%Y-%m-%d}"


class Reflink(TimeStampedModel):
    """Affiliate referral link managed by the Reflink Agent."""

    offer = models.OneToOneField(PartOffer, on_delete=models.CASCADE, related_name="reflink")
    referral_url = models.URLField(max_length=600)
    provider = models.CharField(max_length=64, default="salesmasters")
    is_valid = models.BooleanField(default=True, db_index=True)
    last_verified_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    click_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"Reflink({self.offer}) [{'valid' if self.is_valid else 'invalid'}]"


class ReflinkClick(TimeStampedModel):
    """Per-click attribution record linking an outbound affiliate click to a specific Build.

    Each click gets a unique `tracking_token` passed to the affiliate network as a `subid`
    parameter so that purchases of the same part from Build A vs Build B are attributed
    to the right build author while the platform owner receives the primary payout.
    """

    tracking_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, db_index=True)
    reflink = models.ForeignKey(Reflink, on_delete=models.CASCADE, related_name="clicks")
    build = models.ForeignKey(
        "builds.Build",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reflink_clicks",
    )
    build_author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="attributed_reflink_clicks",
    )
    clicked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reflink_clicks_made",
    )

    class Meta:
        ordering = ["-created_at"]

    def build_tracked_url(self, param_name: str = "subid") -> str:
        """Return the base referral URL with this click's unique sub-ID appended."""
        parsed = urlparse(self.reflink.referral_url)
        query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
        query_params[param_name] = str(self.tracking_token)
        return urlunparse(parsed._replace(query=urlencode(query_params)))

    def __str__(self) -> str:
        build_label = self.build.slug if self.build_id else "direct"
        return f"Click {self.tracking_token} ({build_label})"


class PartReview(TimeStampedModel):
    """User review and rating for a specific PC part."""

    part = models.ForeignKey(Part, on_delete=models.CASCADE, related_name="reviews")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="part_reviews",
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    pros = models.TextField(blank=True)
    cons = models.TextField(blank=True)
    comment = models.TextField()

    class Meta:
        unique_together = ("part", "author")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.author} rated {self.part.name} ({self.rating}/5)"


class MissingPartRequest(TimeStampedModel):
    """User report informing admins that a PC component is missing from the database."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ADDED = "added", "Added"
        DISMISSED = "dismissed", "Dismissed"

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="missing_part_requests",
    )
    part_name = models.CharField(max_length=255)
    category = models.CharField(
        max_length=32,
        choices=Part.Category.choices,
        default=Part.Category.OTHER,
    )
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.category}] {self.part_name} ({self.status})"
