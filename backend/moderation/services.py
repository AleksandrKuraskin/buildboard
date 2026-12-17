"""Moderation service operations used by both staff API endpoints and the Moderation Agent."""

from django.contrib.contenttypes.models import ContentType
from django.utils import timezone

from accounts.models import BanType, UserBan
from notifications.services import notify_user

from .models import ContentFlag, ModerationAction


def ban_user(
    *,
    target_user,
    reason: str,
    ban_type_code: str = BanType.FULL,
    actor=None,
    performed_by_agent: bool = False,
    banned_until=None,
):
    """Apply a relational UserBan (full, posts, comments, etc.) and record a ModerationAction."""
    ban_type = BanType.get_or_create_by_code(ban_type_code)
    UserBan.objects.create(
        user=target_user,
        ban_type=ban_type,
        reason=reason,
        issued_by=actor,
        performed_by_agent=performed_by_agent,
        expires_at=banned_until,
        is_active=True,
    )
    action = ModerationAction.objects.create(
        actor=actor,
        performed_by_agent=performed_by_agent,
        action_type=ModerationAction.ActionType.BAN_USER,
        target_user=target_user,
        reason=f"[{ban_type.code}] {reason}" if reason else f"[{ban_type.code}]",
    )
    notify_user(
        recipient=target_user,
        notification_type="moderation",
        title=f"Account Restriction ({ban_type.name})",
        message=f"Your account received a '{ban_type.name}' restriction. Reason: {reason}",
    )
    return action


def unban_user(
    *,
    target_user,
    reason: str = "",
    ban_type_code: str | None = None,
    actor=None,
    performed_by_agent: bool = False,
):
    """Revoke active UserBan record(s) for a user and record a ModerationAction."""
    now = timezone.now()
    qs = UserBan.objects.filter(user=target_user, is_active=True)
    if ban_type_code:
        qs = qs.filter(ban_type__code=ban_type_code)
    qs.update(is_active=False, revoked_at=now, revoked_by=actor)

    scope_label = ban_type_code or "all"
    action = ModerationAction.objects.create(
        actor=actor,
        performed_by_agent=performed_by_agent,
        action_type=ModerationAction.ActionType.UNBAN_USER,
        target_user=target_user,
        reason=f"[{scope_label}] {reason}".strip(),
    )
    notify_user(
        recipient=target_user,
        notification_type="moderation",
        title="Account Restriction Lifted",
        message=(
            f"Your '{ban_type_code}' restriction has been lifted."
            if ban_type_code
            else "All restrictions on your account have been lifted."
        ),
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
