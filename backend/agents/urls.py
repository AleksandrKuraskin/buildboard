"""URL routes for the agents app."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AgentRunViewSet, TriggerAgentView

router = DefaultRouter()
router.register("runs", AgentRunViewSet, basename="agent-run")

urlpatterns = [
    path("trigger/<str:agent_name>/", TriggerAgentView.as_view(), name="agent-trigger"),
    path("", include(router.urls)),
]
