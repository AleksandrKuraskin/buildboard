"""Models for user accounts, XP/levels, flairs, scoped bans, and referral commissions."""

import math
from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone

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


class BanType(models.Model):
    """Catalog of restriction types that can be applied to user accounts."""

    FULL = "full"
    POSTS = "posts"
    COMMENTS = "comments"

    DEFAULT_TYPES = [
        (FULL, "Full Ban", "Blocks all write actions across the platform."),
        (POSTS, "Post Restriction", "Blocks creating or editing builds and forum threads."),
        (
            COMMENTS,
            "Comment Restriction",
            "Blocks adding build comments, forum replies, and part reviews.",
        ),
    ]

    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=64, unique=True)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"

    @classmethod
    def get_or_create_by_code(cls, code: str) -> "BanType":
        defaults_map = {c: (name, desc) for c, name, desc in cls.DEFAULT_TYPES}
        name, desc = defaults_map.get(code, (code.replace("_", " ").title(), ""))
        obj, _ = cls.objects.get_or_create(
            code=code,
            defaults={"name": name, "description": desc},
        )
        return obj


class User(AbstractUser):
    """Custom BuildBoard user with gamification, profile customization, and cached stats."""

    LEVEL_SCALE = 2.5
    LEVEL_BASE_XP = 100.0

    bio = models.TextField(blank=True)
    avatar_url = models.URLField(blank=True)
    banner_url = models.URLField(blank=True)

    xp = models.PositiveIntegerField(default=0, db_index=True)
    level = models.PositiveIntegerField(default=1, db_index=True)
    published_builds_count = models.PositiveIntegerField(default=0, db_index=True)
    tokens_balance = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    active_flair = models.ForeignKey(
        Flair,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )

    class Meta:
        ordering = ["-xp", "username"]

    @classmethod
    def calculate_level(cls, xp: int) -> int:
        """Compute user level from total XP using logarithmic progression.

        Level = 1 + floor(LEVEL_SCALE * ln(1 + xp / LEVEL_BASE_XP)).
        Early levels are quick to reach, while higher levels require exponentially more XP.
        """
        safe_xp = max(int(xp), 0)
        return 1 + int(math.floor(cls.LEVEL_SCALE * math.log1p(safe_xp / cls.LEVEL_BASE_XP)))

    @classmethod
    def xp_for_level(cls, level: int) -> int:
        """Minimum total XP required to reach a given level."""
        if level <= 1:
            return 0
        return int(math.ceil(cls.LEVEL_BASE_XP * math.expm1((level - 1) / cls.LEVEL_SCALE)))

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

    def active_bans_qs(self):
        """Return active, non-expired UserBan records for this user."""
        now = timezone.now()
        return self.bans.select_related("ban_type").filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now),
            is_active=True,
        )

    def has_active_ban(self, ban_type_code: str | None = None) -> bool:
        """Check whether the user has an active full ban or a specific restriction."""
        qs = self.active_bans_qs()
        if ban_type_code is None:
            return qs.exists()
        return qs.filter(ban_type__code__in=[BanType.FULL, ban_type_code]).exists()

    @property
    def is_banned(self) -> bool:
        """True if the user currently has an active full account ban."""
        return self.has_active_ban(BanType.FULL)

    def sync_published_builds_count(self) -> int:
        """Recalculate and persist the user's count of published, non-deleted builds."""
        count = self.builds.filter(is_published=True, is_deleted=False).count()
        if self.published_builds_count != count:
            self.published_builds_count = count
            User.objects.filter(pk=self.pk).update(published_builds_count=count)
        return count


class UserBan(TimeStampedModel):
    """Relational record linking a User to a BanType with reason, issuer, and expiry."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="bans")
    ban_type = models.ForeignKey(BanType, on_delete=models.PROTECT, related_name="user_bans")
    reason = models.TextField(blank=True)
    issued_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bans_issued",
        help_text="Null when issued automatically by the Moderation Agent.",
    )
    performed_by_agent = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="bans_revoked",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "is_active", "expires_at"])]

    def __str__(self) -> str:
        state = "active" if self.is_active else "revoked"
        return f"{self.user.username} [{self.ban_type.code}] ({state})"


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
    """Tracks affiliate commissions earned by the platform and shared with build creators."""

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
    click = models.ForeignKey(
        "parts.ReflinkClick",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="commissions",
    )
    gross_amount_pln = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Total affiliate commission received by the platform owner.",
    )
    creator_share_rate = models.DecimalField(
        max_digits=5,
        decimal_places=4,
        default=Decimal("0.2000"),
        help_text="Fraction of gross commission shared with the build author (e.g., 0.20 = 20%).",
    )
    amount_pln = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text="Creator's commission share in PLN.",
    )
    platform_amount_pln = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Platform owner's retained commission in PLN.",
    )
    tokens_awarded = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Optional on-site tokens credited to the build creator.",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return (
            f"{self.user.username} - {self.amount_pln} PLN "
            f"(gross {self.gross_amount_pln} PLN, {self.status})"
        )
