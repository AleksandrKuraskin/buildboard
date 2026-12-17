"""Serializers for user accounts, profiles, flairs, bans, XP, and commissions."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import BanType, CommissionRecord, Flair, UserBan, XPTransaction

User = get_user_model()


class FlairSerializer(serializers.ModelSerializer):
    class Meta:
        model = Flair
        fields = ["id", "name", "slug", "description", "min_level", "badge_color", "icon"]


class BanTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = BanType
        fields = ["id", "code", "name", "description"]


class UserBanSerializer(serializers.ModelSerializer):
    ban_type = BanTypeSerializer(read_only=True)

    class Meta:
        model = UserBan
        fields = [
            "id",
            "ban_type",
            "reason",
            "performed_by_agent",
            "expires_at",
            "is_active",
            "created_at",
        ]


class UserPublicSerializer(serializers.ModelSerializer):
    active_flair = FlairSerializer(read_only=True)
    builds_count = serializers.IntegerField(source="published_builds_count", read_only=True)
    is_banned = serializers.BooleanField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "bio",
            "avatar_url",
            "banner_url",
            "xp",
            "level",
            "active_flair",
            "is_banned",
            "builds_count",
            "date_joined",
        ]


class UserProfileSerializer(serializers.ModelSerializer):
    active_flair_detail = FlairSerializer(source="active_flair", read_only=True)
    builds_count = serializers.IntegerField(source="published_builds_count", read_only=True)
    is_banned = serializers.BooleanField(read_only=True)
    active_bans = serializers.SerializerMethodField()
    next_level_xp = serializers.SerializerMethodField()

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
            "xp",
            "level",
            "next_level_xp",
            "builds_count",
            "tokens_balance",
            "active_flair",
            "active_flair_detail",
            "is_banned",
            "active_bans",
            "date_joined",
        ]
        read_only_fields = [
            "id",
            "xp",
            "level",
            "next_level_xp",
            "builds_count",
            "tokens_balance",
            "is_banned",
            "active_bans",
            "date_joined",
        ]

    def get_active_bans(self, obj) -> list[dict]:
        return UserBanSerializer(obj.active_bans_qs(), many=True).data

    def get_next_level_xp(self, obj) -> int:
        return User.xp_for_level(obj.level + 1)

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
        fields = [
            "id",
            "build",
            "reflink",
            "click",
            "gross_amount_pln",
            "creator_share_rate",
            "amount_pln",
            "platform_amount_pln",
            "tokens_awarded",
            "status",
            "created_at",
        ]
