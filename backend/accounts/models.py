"""Models for user accounts, XP/levels, flairs, and referral commissions."""

from django.contrib.auth.models import AbstractUser
from django.db import models

from core.models import TimeStampedModel


class Flair(models.Model):
    """Profile flair unlocked as users gain XP and level up."""

    name = models.CharField(max_length=64, unique=True)
    slug = models.SlugField(max_length=64, unique=True)
    description = models.TextField(blank=True)
    min_level = models.PositiveIntegerField(default=1)
    badge_color = models.CharField(max_length=16, default="#3B82F6")
    icon = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["min_level", "name"]

    def __str__(self) -> str:
        return f"{self.name} (Lvl {self.min_level}+)"


class User(AbstractUser):
    """Custom BuildBoard user with gamification, profile customization, and moderation state."""

    THEME_CHOICES = [
        ("default", "Default"),
        ("dark", "Dark"),
        ("neon", "Neon"),
        ("minimal", "Minimal"),
    ]

    bio = models.TextField(blank=True)
    avatar_url = models.URLField(blank=True)
    banner_url = models.URLField(blank=True)
    profile_theme = models.CharField(max_length=32, choices=THEME_CHOICES, default="default")

    xp = models.PositiveIntegerField(default=0, db_index=True)
    level = models.PositiveIntegerField(default=1, db_index=True)
    active_flair = models.ForeignKey(
        Flair,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )

    is_banned = models.BooleanField(default=False, db_index=True)
    ban_reason = models.TextField(blank=True)
    banned_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-xp", "username"]

    @staticmethod
    def calculate_level(xp: int) -> int:
        """Compute user level from total XP (100 XP per level)."""
        return 1 + (max(xp, 0) // 100)

    def award_xp(self, amount: int, reason: str) -> tuple[bool, int]:
        """Grant XP to the user, log the transaction, and update their level."""
        if amount <= 0:
            return False, self.level
        old_level = self.level
        self.xp += amount
        self.level = self.calculate_level(self.xp)
        self.save(update_fields=["xp", "level"])
        XPTransaction.objects.create(user=self, amount=amount, reason=reason)
        return self.level > old_level, self.level


class XPTransaction(TimeStampedModel):
    """Audit log of XP awarded to a user for community activity."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="xp_transactions")
    amount = models.IntegerField()
    reason = models.CharField(max_length=255)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username}: {self.amount:+d} XP ({self.reason})"


class CommissionRecord(TimeStampedModel):
    """Tracks affiliate commissions earned from build specification referral links."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        PAID = "paid", "Paid"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="commissions")
    build = models.ForeignKey(
        "builds.Build",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="commissions",
    )
    reflink = models.ForeignKey(
        "parts.Reflink",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="commissions",
    )
    amount_pln = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.user.username} - {self.amount_pln} PLN ({self.status})"
