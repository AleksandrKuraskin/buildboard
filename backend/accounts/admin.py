"""Admin configuration for the accounts app."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import CommissionRecord, Flair, User, XPTransaction


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "xp", "level", "is_banned", "is_staff")
    list_filter = ("is_banned", "is_staff", "level")
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "BuildBoard Profile",
            {
                "fields": (
                    "bio",
                    "avatar_url",
                    "banner_url",
                    "profile_theme",
                    "xp",
                    "level",
                    "active_flair",
                    "is_banned",
                    "ban_reason",
                    "banned_until",
                )
            },
        ),
    )


admin.site.register(Flair)
admin.site.register(XPTransaction)
admin.site.register(CommissionRecord)
