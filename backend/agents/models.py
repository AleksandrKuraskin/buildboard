"""Models for tracking autonomous agent executions and diagnostics."""

from django.db import models
from django.utils import timezone


class AgentRun(models.Model):
    """Execution log for any BuildBoard background/autonomous agent."""

    class AgentName(models.TextChoices):
        PARTS_FETCH = "parts_fetch", "Parts Fetch Agent"
        REFLINK = "reflink", "Reflink Agent"
        FILTRATION = "filtration", "Filtration Agent"
        MODERATION = "moderation", "Moderation Agent"
        NOTIFICATION = "notification", "Notification Agent"
        CALCULATOR = "calculator", "Calculator Agent"

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    agent_name = models.CharField(max_length=32, choices=AgentName.choices, db_index=True)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.RUNNING, db_index=True
    )
    items_processed = models.PositiveIntegerField(default=0)
    summary = models.TextField(blank=True)
    details = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"{self.get_agent_name_display()} [{self.status}] @ {self.started_at:%Y-%m-%d %H:%M}"
