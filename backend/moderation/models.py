"""Models for content filtration flags and moderation audit logs."""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

from core.models import TimeStampedModel


class ContentFlag(TimeStampedModel):
    """A flag raised by the Filtration Agent (or staff) on potentially harmful content."""

    class Category(models.TextChoices):
        OFF_TOPIC = "off_topic", "Unrelated / Off-topic"
        VULGAR = "vulgar", "Aggressive or Vulgar Language"
        ABUSIVE = "abusive", "Abusive Speech"
        POLITICAL = "political", "Political Content"
        RELIGIOUS = "religious", "Religious Content"
        SPAM = "spam", "Spam"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending Review"
        DISMISSED = "dismissed", "Dismissed"
        REMOVED = "removed", "Content Removed"
        RESTORED = "restored", "Content Restored"

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveBigIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    category = models.CharField(max_length=32, choices=Category.choices, default=Category.OTHER)
    reason = models.TextField()
    confidence_score = models.FloatField(default=0.0)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    flagged_by_agent = models.BooleanField(default=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_flags",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self) -> str:
        return f"Flag #{self.pk} [{self.category}] ({self.status})"


class ModerationAction(TimeStampedModel):
    """Audit record of moderation actions performed on users or content."""

    class ActionType(models.TextChoices):
        BAN_USER = "ban_user", "Ban User"
        UNBAN_USER = "unban_user", "Unban User"
        DELETE_CONTENT = "delete_content", "Delete Content"
        RESTORE_CONTENT = "restore_content", "Restore Content"
        WARN_USER = "warn_user", "Warn User"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderation_actions_taken",
        help_text="Null when executed automatically by the Moderation Agent.",
    )
    performed_by_agent = models.BooleanField(default=False)
    action_type = models.CharField(max_length=32, choices=ActionType.choices, db_index=True)
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderation_actions_received",
    )
    content_type = models.ForeignKey(
        ContentType, on_delete=models.SET_NULL, null=True, blank=True
    )
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    content_object = GenericForeignKey("content_type", "object_id")
    reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.action_type} ({self.created_at:%Y-%m-%d %H:%M})"
