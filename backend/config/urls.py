"""
URL configuration for the BuildBoard project.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("core.urls")),
    path("api/accounts/", include("accounts.urls")),
    path("api/parts/", include("parts.urls")),
    path("api/builds/", include("builds.urls")),
    path("api/forum/", include("forum.urls")),
    path("api/moderation/", include("moderation.urls")),
    path("api/notifications/", include("notifications.urls")),
    path("api/calculator/", include("calculator.urls")),
    path("api/agents/", include("agents.urls")),
    path("api-auth/", include("rest_framework.urls")),
]
