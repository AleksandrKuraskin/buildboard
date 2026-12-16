"""Shared DRF permissions across BuildBoard apps."""

from rest_framework import permissions


class IsNotBanned(permissions.BasePermission):
    """Deny write operations to banned users."""

    message = "Your account is currently banned from performing this action."

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        user = request.user
        if not user or not user.is_authenticated:
            return True
        return not getattr(user, "is_banned", False)


class IsAuthorOrReadOnly(permissions.BasePermission):
    """Allow edits only to the object's author or staff members."""

    def has_object_permission(self, request, view, obj):
        if request.method in permissions.SAFE_METHODS:
            return True
        if request.user and request.user.is_staff:
            return True
        author = getattr(obj, "author", None) or getattr(obj, "user", None)
        return author == request.user
