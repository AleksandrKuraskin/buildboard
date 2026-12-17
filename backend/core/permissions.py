"""Shared DRF permissions across BuildBoard apps."""

from rest_framework import permissions

from accounts.models import BanType


class IsNotBanned(permissions.BasePermission):
    """Deny write operations to users with an active ban matching the required scope."""

    ban_type_code: str = BanType.FULL
    message = "Your account is currently restricted from performing this action."

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        user = request.user
        if not user or not user.is_authenticated:
            return True
        return not user.has_active_ban(self.ban_type_code)


class CanCreatePosts(IsNotBanned):
    """Deny creating/editing builds or forum threads if user has a posts or full ban."""

    ban_type_code = BanType.POSTS
    message = "Your account is currently restricted from creating or editing posts."


class CanCreateComments(IsNotBanned):
    """Deny creating comments, replies, or reviews if user has a comments or full ban."""

    ban_type_code = BanType.COMMENTS
    message = "Your account is currently restricted from adding comments."


class IsAuthorOrReadOnly(permissions.BasePermission):
    """Allow edits only to the object's author or staff members."""

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        if request.user and request.user.is_staff:
            return True
        author = getattr(obj, "author", None) or getattr(obj, "user", None)
        return author == request.user
