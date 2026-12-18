"""URL routes for the parts app."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    MissingPartRequestView,
    PartViewSet,
    ReflinkClickView,
    ReflinkConversionView,
    RetailerViewSet,
)

router = DefaultRouter()
router.register("retailers", RetailerViewSet, basename="retailer")
router.register("", PartViewSet, basename="part")

urlpatterns = [
    path("missing-requests/", MissingPartRequestView.as_view(), name="missing-part-request"),
    path("reflinks/conversion/", ReflinkConversionView.as_view(), name="reflink-conversion"),
    path("reflinks/<int:pk>/click/", ReflinkClickView.as_view(), name="reflink-click"),
    path("", include(router.urls)),
]
