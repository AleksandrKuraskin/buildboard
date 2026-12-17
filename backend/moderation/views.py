"""Staff views for reviewing flagged content and executing moderation actions."""

from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import BanType

from .models import ContentFlag, ModerationAction
from .serializers import ContentFlagSerializer, ModerationActionSerializer
from .services import ban_user, set_content_deleted, unban_user

User = get_user_model()


class ContentFlagViewSet(viewsets.ReadOnlyModelViewSet):
    """List flagged content and delete or restore items."""

    serializer_class = ContentFlagSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        qs = ContentFlag.objects.select_related("content_type", "reviewed_by")
        flag_status = self.request.query_params.get("status")
        if flag_status:
            qs = qs.filter(status=flag_status)
        return qs

    @action(detail=True, methods=["post"])
    def remove_content(self, request, pk=None):
        flag = self.get_object()
        reason = request.data.get("reason", "")
        mod_action = set_content_deleted(
            flag=flag, deleted=True, reason=reason, actor=request.user
        )
        return Response(ModerationActionSerializer(mod_action).data)

    @action(detail=True, methods=["post"])
    def restore_content(self, request, pk=None):
        flag = self.get_object()
        reason = request.data.get("reason", "")
        mod_action = set_content_deleted(
            flag=flag, deleted=False, reason=reason, actor=request.user
        )
        return Response(ModerationActionSerializer(mod_action).data)


class ModerationActionViewSet(viewsets.ReadOnlyModelViewSet):
    """Audit log of moderation actions."""

    queryset = ModerationAction.objects.select_related("actor", "target_user")
    serializer_class = ModerationActionSerializer
    permission_classes = [permissions.IsAdminUser]


class UserModerationView(APIView):
    """Ban (full or scoped to posts/comments) or unban a user account."""

    permission_classes = [permissions.IsAdminUser]

    def post(self, request, user_id):
        target = get_object_or_404(User, pk=user_id)
        action_name = request.data.get("action")
        reason = request.data.get("reason", "")
        ban_type_code = request.data.get("ban_type")
        expires_at_raw = request.data.get("expires_at")
        expires_at = parse_datetime(expires_at_raw) if isinstance(expires_at_raw, str) else None

        if action_name == "ban":
            mod_action = ban_user(
                target_user=target,
                reason=reason,
                ban_type_code=ban_type_code or BanType.FULL,
                actor=request.user,
                banned_until=expires_at,
            )
        elif action_name == "unban":
            mod_action = unban_user(
                target_user=target,
                reason=reason,
                ban_type_code=ban_type_code,
                actor=request.user,
            )
        else:
            return Response(
                {"detail": "Field 'action' must be either 'ban' or 'unban'."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(ModerationActionSerializer(mod_action).data)
