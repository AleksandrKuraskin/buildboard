"""Models for PC build calculator requests and proposed builds."""

from decimal import Decimal

from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class CalculatorRequest(TimeStampedModel):
    """Stores a user's build calculation parameters and the agent's proposed build."""

    class UseCase(models.TextChoices):
        GAMING = "gaming", "Gaming"
        WORKSTATION = "workstation", "Workstation"
        OFFICE = "office", "Office"
        STREAMING = "streaming", "Streaming"
        BUDGET = "budget", "Budget"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="calculator_requests",
    )
    budget_pln = models.DecimalField(max_digits=12, decimal_places=2)
    use_case = models.CharField(max_length=32, choices=UseCase.choices, default=UseCase.GAMING)
    priority_preferences = models.JSONField(default=dict, blank=True)

    proposed_parts = models.JSONField(default=list, blank=True)
    total_price_pln = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    estimated_benchmark_score = models.FloatField(default=0.0)
    rationale = models.TextField(blank=True)
    thinking_process = models.TextField(blank=True)
    thinking_steps = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"CalculatorRequest({self.use_case}, {self.budget_pln} PLN)"
