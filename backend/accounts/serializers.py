"""Serializers for user accounts, profiles, flairs, XP, and commissions."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import CommissionRecord, Flair, XPTransaction

User = get_user_model()


class FlairSerializer(serializers.ModelSerializer):
    class Meta:
        model = Flair
        fields = ["id", "name", "slug", "description", "min_level", "badge_color", "icon"]


class UserPublicSerializer(serializers.ModelSerializer):
    active_flair = FlairSerializer(read_only=True)
    builds_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "bio",
            "avatar_url",
            "banner_url",
            "profile_theme",
            "xp",
            "level",
            "active_flair",
            "is_banned",
            "builds_count",
            "date_joined",
        ]


class UserProfileSerializer(serializers.ModelSerializer):
    active_flair_detail = FlairSerializer(source="active_flair", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "bio",
            "avatar_url",
            "banner_url",
            "profile_theme",
            "xp",
            "level",
            "active_flair",
            "active_flair_detail",
            "is_banned",
            "ban_reason",
            "banned_until",
            "date_joined",
        ]
        read_only_fields = [
            "id",
            "xp",
            "level",
            "is_banned",
            "ban_reason",
            "banned_until",
            "date_joined",
        ]

    def validate_active_flair(self, flair):
        if flair and self.instance and flair.min_level > self.instance.level:
            raise serializers.ValidationError(
                f"Flair '{flair.name}' requires level {flair.min_level}."
            )
        return flair


class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ["id", "username", "email", "password"]

    def create(self, validated_data):
        return User.objects.create_user(
            username=validated_data["username"],
            email=validated_data.get("email", ""),
            password=validated_data["password"],
        )


class XPTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = XPTransaction
        fields = ["id", "amount", "reason", "created_at"]


class CommissionRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = CommissionRecord
        fields = ["id", "build", "reflink", "amount_pln", "status", "created_at"]
