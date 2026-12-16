"""Views for user registration, profile CRUD, flairs, and leaderboards."""

from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from rest_framework import generics, permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import CommissionRecord, Flair, XPTransaction
from .serializers import (
    CommissionRecordSerializer,
    FlairSerializer,
    UserProfileSerializer,
    UserPublicSerializer,
    UserRegistrationSerializer,
    XPTransactionSerializer,
)

User = get_user_model()


class RegisterView(generics.CreateAPIView):
    """Register a new BuildBoard user account."""

    queryset = User.objects.all()
    serializer_class = UserRegistrationSerializer
    permission_classes = [permissions.AllowAny]


class MeView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update, or delete the authenticated user's own account."""

    serializer_class = UserProfileSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user


class UserViewSet(viewsets.ReadOnlyModelViewSet):
    """Public user profiles with XP history and commission endpoints."""

    serializer_class = UserPublicSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = "username"

    def get_queryset(self):
        return User.objects.select_related("active_flair").annotate(
            builds_count=Count("builds", filter=Q(builds__is_published=True, builds__is_deleted=False))
        )

    @action(detail=True, methods=["get"])
    def xp_history(self, request, username=None):
        user = self.get_object()
        txs = XPTransaction.objects.filter(user=user)[:50]
        return Response(XPTransactionSerializer(txs, many=True).data)

    @action(detail=False, methods=["get"], permission_classes=[permissions.IsAuthenticated])
    def my_commissions(self, request):
        records = CommissionRecord.objects.filter(user=request.user)
        return Response(CommissionRecordSerializer(records, many=True).data)


class FlairViewSet(viewsets.ReadOnlyModelViewSet):
    """List available unlockable profile flairs."""

    queryset = Flair.objects.all()
    serializer_class = FlairSerializer
    permission_classes = [permissions.AllowAny]


class LeaderboardView(generics.ListAPIView):
    """Community leaderboards ranked by XP or published builds."""

    serializer_class = UserPublicSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        sort_by = self.request.query_params.get("by", "xp")
        qs = User.objects.filter(is_banned=False).select_related("active_flair").annotate(
            builds_count=Count("builds", filter=Q(builds__is_published=True, builds__is_deleted=False))
        )
        if sort_by == "builds":
            return qs.order_by("-builds_count", "-xp")
        return qs.order_by("-xp", "-builds_count")
