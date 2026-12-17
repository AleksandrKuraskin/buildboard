"""Signals to keep cached User.published_builds_count synchronized with Build rows."""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Build


@receiver(post_save, sender=Build)
def sync_author_builds_count_on_save(sender, instance: Build, **kwargs):
    if instance.author_id:
        instance.author.sync_published_builds_count()


@receiver(post_delete, sender=Build)
def sync_author_builds_count_on_delete(sender, instance: Build, **kwargs):
    if instance.author_id:
        instance.author.sync_published_builds_count()
