"""Views for the AI-powered PC build calculator."""

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from agents.llm import AIConfigurationError, LLMRequestError

from .models import CalculatorRequest
from .serializers import CalculatorInputSerializer, CalculatorRequestSerializer
from .services import propose_optimal_build


class ProposeBuildView(APIView):
    """Propose an optimal PC build using the AI CalculatorAgent."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = CalculatorInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        try:
            proposal = propose_optimal_build(
                budget_pln=data["budget_pln"],
                use_case=data["use_case"],
                priorities=data.get("priority_preferences"),
            )
        except (AIConfigurationError, LLMRequestError) as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        record = CalculatorRequest.objects.create(
            user=request.user if request.user.is_authenticated else None,
            budget_pln=data["budget_pln"],
            use_case=data["use_case"],
            priority_preferences=data.get("priority_preferences", {}),
            proposed_parts=proposal["proposed_parts"],
            total_price_pln=proposal["total_price_pln"],
            estimated_benchmark_score=proposal["estimated_benchmark_score"],
            rationale=proposal["rationale"],
        )
        return Response(CalculatorRequestSerializer(record).data, status=status.HTTP_201_CREATED)


class CalculatorHistoryView(generics.ListAPIView):
    """List past build calculator proposals for the authenticated user."""

    serializer_class = CalculatorRequestSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return CalculatorRequest.objects.filter(user=self.request.user)
