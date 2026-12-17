"""Admin configuration for the accounts app."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import BanType, CommissionRecord, Flair, User, UserBan, XPTransaction


class UserBanInline(admin.TabularInline):
    model = UserBan
    fk_name = "user"
    extra = 0
    fields = ("ban_type", "reason", "expires_at", "is_active", "issued_by", "performed_by_agent")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "xp", "level", "published_builds_count", "is_staff")
    list_filter = ("is_staff", "level")
    inlines = [UserBanInline]
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "BuildBoard Profile",
            {
                "fields": (
                    "bio",
                    "avatar_url",
                    "banner_url",
                    "xp",
                    "level",
                    "published_builds_count",
                    "tokens_balance",
                    "active_flair",
                )
            },
        ),
    )


admin.site.register(Flair)
admin.site.register(BanType)
admin.site.register(UserBan)
admin.site.register(XPTransaction)
admin.site.register(CommissionRecord)
