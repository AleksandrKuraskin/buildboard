"""Serializers for agent run logs."""

from rest_framework import serializers

from .models import AgentRun


class AgentRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgentRun
        fields = [
            "id",
            "agent_name",
            "status",
            "items_processed",
            "summary",
            "details",
            "started_at",
            "finished_at",
        ]
