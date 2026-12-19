"""Serializers for build calculator requests and proposals."""

from decimal import Decimal

from rest_framework import serializers

from .models import CalculatorRequest


class CalculatorInputSerializer(serializers.Serializer):
    budget_pln = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal("500.00")
    )
    use_case = serializers.ChoiceField(
        choices=CalculatorRequest.UseCase.choices,
        default=CalculatorRequest.UseCase.GAMING,
    )
    priority_preferences = serializers.JSONField(required=False, default=dict)


class CalculatorRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = CalculatorRequest
        fields = [
            "id",
            "budget_pln",
            "use_case",
            "priority_preferences",
            "proposed_parts",
            "total_price_pln",
            "estimated_benchmark_score",
            "rationale",
            "thinking_process",
            "thinking_steps",
            "created_at",
        ]
