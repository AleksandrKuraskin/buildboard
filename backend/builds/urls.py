"""URL routes for the builds app."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import BuildViewSet

router = DefaultRouter()
router.register("", BuildViewSet, basename="build")

urlpatterns = [
    path("", include(router.urls)),
]
