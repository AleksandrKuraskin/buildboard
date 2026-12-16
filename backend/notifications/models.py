"""Models for user notifications and delivery preferences."""

from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class NotificationPreference(TimeStampedModel):
    """Per-user settings controlling which notifications they receive."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preference",
    )
    on_new_post = models.BooleanField(default=True)
    on_new_comment = models.BooleanField(default=True)
    on_new_rating = models.BooleanField(default=True)
    on_moderation_action = models.BooleanField(default=True)
    on_level_up = models.BooleanField(default=True)
    email_enabled = models.BooleanField(default=False)

    def __str__(self) -> str:
        return f"NotificationPreference({self.user})"


class Notification(TimeStampedModel):
    """A notification delivered to a user by the Notification Agent or system events."""

    class Type(models.TextChoices):
        NEW_POST = "new_post", "New Post"
        NEW_COMMENT = "new_comment", "New Comment"
        NEW_RATING = "new_rating", "New Rating"
        MODERATION = "moderation", "Moderation Action"
        LEVEL_UP = "level_up", "Level Up"
        SYSTEM = "system", "System"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notification_type = models.CharField(
        max_length=32, choices=Type.choices, default=Type.SYSTEM, db_index=True
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    link = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.notification_type}] {self.recipient}: {self.title}"
