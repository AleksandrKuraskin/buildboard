"""Staff views for inspecting agent run logs and triggering agents on demand."""

from rest_framework import permissions, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AgentRun
from .serializers import AgentRunSerializer
from .services import AGENT_REGISTRY


class AgentRunViewSet(viewsets.ReadOnlyModelViewSet):
    """List past agent executions."""

    queryset = AgentRun.objects.all()
    serializer_class = AgentRunSerializer
    permission_classes = [permissions.IsAdminUser]


class TriggerAgentView(APIView):
    """Trigger a registered agent by name (staff only)."""

    permission_classes = [permissions.IsAdminUser]

    def post(self, request, agent_name):
        agent_cls = AGENT_REGISTRY.get(agent_name)
        if agent_cls is None:
            return Response(
                {
                    "detail": f"Unknown agent '{agent_name}'.",
                    "available_agents": sorted(AGENT_REGISTRY.keys()),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        run_log = agent_cls().run(**request.data)
        return Response(AgentRunSerializer(run_log).data, status=status.HTTP_201_CREATED)
