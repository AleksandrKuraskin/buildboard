"""URL routes for the moderation app."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ContentFlagViewSet, ModerationActionViewSet, UserModerationView

router = DefaultRouter()
router.register("flags", ContentFlagViewSet, basename="content-flag")
router.register("actions", ModerationActionViewSet, basename="moderation-action")

urlpatterns = [
    path("users/<int:user_id>/", UserModerationView.as_view(), name="user-moderation"),
    path("", include(router.urls)),
]
