"""Admin configuration for the moderation app."""

from django.contrib import admin

from .models import ContentFlag, ModerationAction

admin.site.register(ContentFlag)
admin.site.register(ModerationAction)
