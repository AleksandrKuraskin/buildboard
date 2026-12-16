"""Admin configuration for the agents app."""

from django.contrib import admin

from .models import AgentRun


@admin.register(AgentRun)
class AgentRunAdmin(admin.ModelAdmin):
    list_display = ("agent_name", "status", "items_processed", "started_at", "finished_at")
    list_filter = ("agent_name", "status")
