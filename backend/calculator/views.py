"""Views for the AI-powered PC build calculator (REST JSON + live SSE thinking stream)."""

import json
import logging

from django.http import StreamingHttpResponse
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from agents.llm import AIConfigurationError, LLMRequestError

from .models import CalculatorRequest
from .serializers import CalculatorInputSerializer, CalculatorRequestSerializer
from .services import propose_optimal_build, stream_optimal_build

logger = logging.getLogger(__name__)


def _friendly_llm_error_detail(exc: LLMRequestError) -> str:
    if exc.status_code == 429:
        return "The AI build calculator is temporarily busy. Please try again in a few minutes."
    if exc.status_code == 504:
        return "The AI build calculator took too long to respond. Please try again."
    return "The AI build calculator is currently unavailable. Please try again later."


def _format_sse(event_name: str, payload: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"


class ProposeBuildView(APIView):
    """Propose an optimal PC build using the AI CalculatorAgent (returns proposal + thinking_process)."""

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
        except AIConfigurationError as exc:
            logger.error("Calculator AI configuration error: %s", exc)
            return Response(
                {
                    "detail": (
                        "The AI build calculator is currently unavailable. "
                        "Please try again later."
                    )
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except LLMRequestError as exc:
            logger.warning("Calculator AI request failed: %s", exc)
            return Response(
                {"detail": _friendly_llm_error_detail(exc)},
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
            thinking_process=proposal.get("thinking_process", ""),
            thinking_steps=proposal.get("thinking_steps", []),
        )
        return Response(CalculatorRequestSerializer(record).data, status=status.HTTP_201_CREATED)


class ProposeBuildStreamView(APIView):
    """Stream Gemini's live thinking process and tool calls as Server-Sent Events (SSE).

    Events emitted:
      - `thought_delta`: `{"step": int, "delta": str}` (incremental live reasoning chunk)
      - `thought`: `{"step": int, "content": str}` (completed thought summary for a turn)
      - `tool_call`: `{"step": int, "tool": str, "args": dict}`
      - `tool_result`: `{"step": int, "tool": str, "args": dict, "result_count": int}`
      - `proposal`: full `CalculatorRequestSerializer` JSON payload once saved
      - `error`: `{"detail": str}` (sanitized user-facing error)
    """

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = CalculatorInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = request.user if request.user.is_authenticated else None

        def event_stream():
            try:
                for event in stream_optimal_build(
                    budget_pln=data["budget_pln"],
                    use_case=data["use_case"],
                    priorities=data.get("priority_preferences"),
                ):
                    evt_type = event.get("type", "message")
                    if evt_type == "proposal":
                        proposal = event["proposal"]
                        record = CalculatorRequest.objects.create(
                            user=user,
                            budget_pln=data["budget_pln"],
                            use_case=data["use_case"],
                            priority_preferences=data.get("priority_preferences", {}),
                            proposed_parts=proposal["proposed_parts"],
                            total_price_pln=proposal["total_price_pln"],
                            estimated_benchmark_score=proposal["estimated_benchmark_score"],
                            rationale=proposal["rationale"],
                            thinking_process=proposal.get("thinking_process", ""),
                            thinking_steps=proposal.get("thinking_steps", []),
                        )
                        yield _format_sse("proposal", CalculatorRequestSerializer(record).data)
                    else:
                        payload = {k: v for k, v in event.items() if k != "type"}
                        yield _format_sse(evt_type, payload)
            except AIConfigurationError as exc:
                logger.error("Calculator AI configuration error: %s", exc)
                yield _format_sse(
                    "error",
                    {
                        "detail": (
                            "The AI build calculator is currently unavailable. "
                            "Please try again later."
                        )
                    },
                )
            except LLMRequestError as exc:
                logger.warning("Calculator AI request failed: %s", exc)
                yield _format_sse("error", {"detail": _friendly_llm_error_detail(exc)})
            except Exception as exc:
                logger.exception("Unexpected Calculator AI streaming failure: %s", exc)
                yield _format_sse(
                    "error",
                    {
                        "detail": (
                            "The AI build calculator is currently unavailable. "
                            "Please try again later."
                        )
                    },
                )

        response = StreamingHttpResponse(event_stream(), content_type="text/event-stream")
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response


class CalculatorHistoryView(generics.ListAPIView):
    """List past build calculator proposals for the authenticated user."""

    serializer_class = CalculatorRequestSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return CalculatorRequest.objects.filter(user=self.request.user)
