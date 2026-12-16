"""Serializers for content flags and moderation actions."""

from rest_framework import serializers

from .models import ContentFlag, ModerationAction


class ContentFlagSerializer(serializers.ModelSerializer):
    content_type_label = serializers.CharField(source="content_type.model", read_only=True)

    class Meta:
        model = ContentFlag
        fields = [
            "id",
            "content_type",
            "content_type_label",
            "object_id",
            "category",
            "reason",
            "confidence_score",
            "status",
            "flagged_by_agent",
            "reviewed_by",
            "created_at",
            "resolved_at",
        ]
        read_only_fields = ["id", "created_at", "resolved_at"]


class ModerationActionSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True, default=None)
    target_username = serializers.CharField(
        source="target_user.username", read_only=True, default=None
    )

    class Meta:
        model = ModerationAction
        fields = [
            "id",
            "actor",
            "actor_username",
            "performed_by_agent",
            "action_type",
            "target_user",
            "target_username",
            "content_type",
            "object_id",
            "reason",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]
