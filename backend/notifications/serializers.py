"""Serializers for notifications and notification preferences."""

from rest_framework import serializers

from .models import Notification, NotificationPreference


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = [
            "id",
            "notification_type",
            "title",
            "message",
            "link",
            "is_read",
            "created_at",
        ]
        read_only_fields = ["id", "notification_type", "title", "message", "link", "created_at"]


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = [
            "on_new_post",
            "on_new_comment",
            "on_new_rating",
            "on_moderation_action",
            "on_level_up",
            "email_enabled",
        ]
