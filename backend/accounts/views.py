"""Views for user registration, session auth, profile CRUD, flairs, and leaderboards."""

from django.contrib.auth import authenticate, get_user_model, login, logout
from django.db.models import Q
from django.middleware.csrf import get_token
from django.utils import timezone
from rest_framework import generics, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import BanType, CommissionRecord, Flair, UserBan, XPTransaction
from .serializers import (
    CommissionRecordSerializer,
    FlairSerializer,
    UserProfileSerializer,
    UserPublicSerializer,
    UserRegistrationSerializer,
    XPTransactionSerializer,
)

User = get_user_model()


class CsrfTokenView(APIView):
    """Issue a CSRF cookie and token for SPA clients."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class LoginView(APIView):
    """Authenticate a user with username/password and establish a Django session."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        username = (request.data.get("username") or "").strip()
        password = request.data.get("password") or ""
        if not username or not password:
            return Response(
                {"detail": "Username and password are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response(
                {"detail": "Invalid username or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if not user.is_active:
            return Response(
                {"detail": "This account is inactive."},
                status=status.HTTP_403_FORBIDDEN,
            )

        login(request, user)
        return Response(UserProfileSerializer(user).data, status=status.HTTP_200_OK)


class LogoutView(APIView):
    """End the authenticated user's Django session."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        logout(request)
        return Response({"detail": "Logged out successfully."}, status=status.HTTP_200_OK)


class RegisterView(generics.CreateAPIView):
    """Register a new BuildBoard user account."""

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
        return User.objects.select_related("active_flair")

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
    """Community leaderboards ranked by XP or persisted published builds count."""

    serializer_class = UserPublicSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        sort_by = self.request.query_params.get("by", "xp")
        now = timezone.now()
        fully_banned_user_ids = UserBan.objects.filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now),
            is_active=True,
            ban_type__code=BanType.FULL,
        ).values_list("user_id", flat=True)
        qs = User.objects.exclude(id__in=fully_banned_user_ids).select_related("active_flair")
        if sort_by == "builds":
            return qs.order_by("-published_builds_count", "-xp")
        return qs.order_by("-xp", "-published_builds_count")
