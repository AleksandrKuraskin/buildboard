"""URL routes for the accounts app."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CsrfTokenView,
    FlairViewSet,
    LeaderboardView,
    LoginView,
    LogoutView,
    MeView,
    RegisterView,
    UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("flairs", FlairViewSet, basename="flair")

urlpatterns = [
    path("csrf/", CsrfTokenView.as_view(), name="account-csrf"),
    path("login/", LoginView.as_view(), name="account-login"),
    path("logout/", LogoutView.as_view(), name="account-logout"),
    path("register/", RegisterView.as_view(), name="account-register"),
    path("me/", MeView.as_view(), name="account-me"),
    path("leaderboard/", LeaderboardView.as_view(), name="account-leaderboard"),
    path("", include(router.urls)),
]
