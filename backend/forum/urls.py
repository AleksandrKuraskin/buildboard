"""URL routes for the forum app."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import ForumCategoryViewSet, ThreadViewSet

router = DefaultRouter()
router.register("categories", ForumCategoryViewSet, basename="forum-category")
router.register("threads", ThreadViewSet, basename="forum-thread")

urlpatterns = [
    path("", include(router.urls)),
]
