"""Moderation service operations used by both staff API endpoints and the Moderation Agent."""

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from notifications.services import notify_user

from .models import ContentFlag, ModerationAction


def ban_user(*, target_user, reason: str, actor=None, performed_by_agent: bool = False, banned_until=None):
    """Ban a user account and record a ModerationAction."""
    target_user.is_banned = True
    target_user.ban_reason = reason
    target_user.banned_until = banned_until
    target_user.save(update_fields=["is_banned", "ban_reason", "banned_until"])
    action = ModerationAction.objects.create(
        actor=actor,
        performed_by_agent=performed_by_agent,
        action_type=ModerationAction.ActionType.BAN_USER,
        target_user=target_user,
        reason=reason,
    )
    notify_user(
        recipient=target_user,
        notification_type="moderation",
        title="Account Banned",
        message=f"Your account has been banned. Reason: {reason}",
    )
    return action


def unban_user(*, target_user, reason: str = "", actor=None, performed_by_agent: bool = False):
    """Lift a ban from a user account and record a ModerationAction."""
    target_user.is_banned = False
    target_user.ban_reason = ""
    target_user.banned_until = None
    target_user.save(update_fields=["is_banned", "ban_reason", "banned_until"])
    action = ModerationAction.objects.create(
        actor=actor,
        performed_by_agent=performed_by_agent,
        action_type=ModerationAction.ActionType.UNBAN_USER,
        target_user=target_user,
        reason=reason,
    )
    notify_user(
        recipient=target_user,
        notification_type="moderation",
        title="Account Unbanned",
        message="Your account ban has been lifted.",
    )
    return action


def set_content_deleted(
    *,
    flag: ContentFlag,
    deleted: bool,
    reason: str = "",
    actor=None,
    performed_by_agent: bool = False,
):
    """Soft-delete or restore flagged content and resolve the ContentFlag."""
    obj = flag.content_object
    if obj is not None and hasattr(obj, "is_deleted"):
        obj.is_deleted = deleted
        obj.is_flagged = deleted
        obj.save(update_fields=["is_deleted", "is_flagged"])

    flag.status = ContentFlag.Status.REMOVED if deleted else ContentFlag.Status.RESTORED
    flag.reviewed_by = actor
    flag.resolved_at = timezone.now()
    flag.save(update_fields=["status", "reviewed_by", "resolved_at"])

    target_user = getattr(obj, "author", None)
    action = ModerationAction.objects.create(
        actor=actor,
        performed_by_agent=performed_by_agent,
        action_type=(
            ModerationAction.ActionType.DELETE_CONTENT
            if deleted
            else ModerationAction.ActionType.RESTORE_CONTENT
        ),
        target_user=target_user,
        content_type=ContentType.objects.get_for_model(obj) if obj is not None else flag.content_type,
        object_id=flag.object_id,
        reason=reason or flag.reason,
    )
    if target_user is not None:
        notify_user(
            recipient=target_user,
            notification_type="moderation",
            title="Content Removed" if deleted else "Content Restored",
            message=(
                f"Your content was removed by moderation. Reason: {action.reason}"
                if deleted
                else "Your flagged content has been reviewed and restored."
            ),
        )
    return action
