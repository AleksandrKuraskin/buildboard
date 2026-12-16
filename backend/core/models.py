"""Shared abstract base models for BuildBoard apps."""

from django.db import models


class TimeStampedModel(models.Model):
    """Abstract model providing self-updating created_at and updated_at fields."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ModeratableModel(TimeStampedModel):
    """Abstract model for user-generated content subject to filtration and moderation."""

    is_flagged = models.BooleanField(default=False, db_index=True)
    is_deleted = models.BooleanField(default=False, db_index=True)

    class Meta:
        abstract = True
