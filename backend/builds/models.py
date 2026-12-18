"""Models for user-published PC builds, specs, images, ratings, and comments."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.models import ModeratableModel, TimeStampedModel


class Build(ModeratableModel):
    """A user-created PC build with parts list, images, ratings, and comments."""

    class UseCase(models.TextChoices):
        GAMING = "gaming", "Gaming"
        WORKSTATION = "workstation", "Workstation"
        OFFICE = "office", "Office"
        STREAMING = "streaming", "Streaming"
        BUDGET = "budget", "Budget"
        CUSTOM = "custom", "Custom"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="builds",
    )
    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True)
    description = models.TextField(blank=True)
    use_case = models.CharField(max_length=32, choices=UseCase.choices, default=UseCase.GAMING)
    total_price_pln = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    is_published = models.BooleanField(default=True, db_index=True)
    views_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} by {self.author}"

    def recalculate_total_price(self) -> Decimal:
        """Recalculate total build price from attached parts/offers."""
        total = Decimal("0.00")
        for bp in self.build_parts.select_related("preferred_offer"):
            unit_price = bp.custom_price_pln
            if unit_price is None and bp.preferred_offer:
                unit_price = bp.preferred_offer.price_pln
            if unit_price is not None:
                total += unit_price * bp.quantity
        self.total_price_pln = total
        self.save(update_fields=["total_price_pln"])
        return total


class BuildPart(models.Model):
    """Association between a PC build and a hardware part (DB part or custom part name)."""

    build = models.ForeignKey(Build, on_delete=models.CASCADE, related_name="build_parts")
    category = models.CharField(max_length=32, default="other", db_index=True)
    part = models.ForeignKey(
        "parts.Part",
        on_delete=models.PROTECT,
        related_name="in_builds",
        null=True,
        blank=True,
    )
    custom_part_name = models.CharField(max_length=255, blank=True)
    preferred_offer = models.ForeignKey(
        "parts.PartOffer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="build_parts",
    )
    quantity = models.PositiveSmallIntegerField(default=1)
    custom_price_pln = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["category", "id"]

    def __str__(self) -> str:
        label = self.part.name if self.part_id else (self.custom_part_name or "Custom Part")
        return f"{self.quantity}x {label} in {self.build.title}"


class BuildImage(TimeStampedModel):
    """Gallery image attached to a PC build (uploaded file or URL)."""

    build = models.ForeignKey(Build, on_delete=models.CASCADE, related_name="images")
    image = models.FileField(upload_to="builds/", null=True, blank=True)
    image_url = models.URLField(max_length=500, blank=True)
    caption = models.CharField(max_length=255, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    @property
    def resolved_url(self) -> str:
        if self.image:
            return self.image.url
        return self.image_url

    def __str__(self) -> str:
        return f"Image #{self.order} for {self.build.title}"


class BuildRating(TimeStampedModel):
    """User rating (1-5) on a published PC build."""

    build = models.ForeignKey(Build, on_delete=models.CASCADE, related_name="ratings")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="build_ratings",
    )
    score = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)]
    )

    class Meta:
        unique_together = ("build", "user")
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user} rated {self.build.title}: {self.score}/5"


class BuildComment(ModeratableModel):
    """User comment or review on a PC build."""

    build = models.ForeignKey(Build, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="build_comments",
    )
    content = models.TextField()

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Comment by {self.author} on {self.build.title}"
