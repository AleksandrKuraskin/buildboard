"""Helper services for dispatching user notifications."""

from .models import Notification, NotificationPreference

PREFERENCE_FIELD_BY_TYPE = {
    Notification.Type.NEW_POST: "on_new_post",
    Notification.Type.NEW_COMMENT: "on_new_comment",
    Notification.Type.NEW_RATING: "on_new_rating",
    Notification.Type.MODERATION: "on_moderation_action",
    Notification.Type.LEVEL_UP: "on_level_up",
}


def notify_user(
    *,
    recipient,
    notification_type: str,
    title: str,
    message: str,
    link: str = "",
) -> Notification | None:
    """Create a Notification if the recipient's preferences allow it."""
    prefs, _ = NotificationPreference.objects.get_or_create(user=recipient)
    pref_field = PREFERENCE_FIELD_BY_TYPE.get(notification_type)
    if pref_field and not getattr(prefs, pref_field, True):
        return None
    return Notification.objects.create(
        recipient=recipient,
        notification_type=notification_type,
        title=title,
        message=message,
        link=link,
    )
