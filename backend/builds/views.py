"""Views for publishing, browsing, rating, and commenting on PC builds."""

import logging

from django.db.models import Avg, Count, F, Q
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from agents.llm import AIConfigurationError, LLMRequestError
from agents.services import FiltrationAgent
from core.permissions import CanCreateComments, CanCreatePosts, IsAuthorOrReadOnly, IsNotBanned
from notifications.services import notify_user

logger = logging.getLogger(__name__)


def _run_filtration_on_the_fly(obj, text: str) -> None:
    try:
        FiltrationAgent().check_content(obj, text)
    except (AIConfigurationError, LLMRequestError) as exc:
        logger.warning("On-the-fly AI filtration skipped: %s", exc)

from .models import Build, BuildComment, BuildRating
from .serializers import (
    BuildCommentSerializer,
    BuildDetailSerializer,
    BuildListSerializer,
    BuildRatingSerializer,
)


class BuildViewSet(viewsets.ModelViewSet):
    """CRUD and community interactions for PC builds."""

    lookup_field = "slug"
    permission_classes = [
        permissions.IsAuthenticatedOrReadOnly,
        CanCreatePosts,
        IsAuthorOrReadOnly,
    ]

    def get_serializer_class(self):
        if self.action == "list":
            return BuildListSerializer
        return BuildDetailSerializer

    def get_queryset(self):
        qs = (
            Build.objects.filter(is_deleted=False)
            .select_related("author")
            .prefetch_related(
                "images",
                "build_parts__part",
                "build_parts__preferred_offer__retailer",
                "build_parts__preferred_offer__reflink",
            )
            .annotate(
                avg_rating=Avg("ratings__score"),
                ratings_count=Count("ratings", distinct=True),
                comments_count=Count(
                    "comments", filter=Q(comments__is_deleted=False), distinct=True
                ),
            )
        )
        if not (self.request.user and self.request.user.is_staff):
            if self.request.user and self.request.user.is_authenticated:
                qs = qs.filter(Q(is_published=True) | Q(author=self.request.user))
            else:
                qs = qs.filter(is_published=True)

        use_case = self.request.query_params.get("use_case")
        author = self.request.query_params.get("author")
        search = self.request.query_params.get("search")
        if use_case:
            qs = qs.filter(use_case=use_case)
        if author:
            qs = qs.filter(author__username=author)
        if search:
            qs = qs.filter(Q(title__icontains=search) | Q(description__icontains=search))
        return qs

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        Build.objects.filter(pk=instance.pk).update(views_count=F("views_count") + 1)
        instance.refresh_from_db(fields=["views_count"])
        return Response(self.get_serializer(instance).data)

    def perform_create(self, serializer):
        build = serializer.save(author=self.request.user)
        _run_filtration_on_the_fly(build, f"{build.title}\n{build.description}")
        self.request.user.award_xp(50, f"Published build: {build.title}")

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[permissions.IsAuthenticated, IsNotBanned],
    )
    def rate(self, request, slug=None):
        """Submit or update a 1-5 rating for a build."""
        build = self.get_object()
        serializer = BuildRatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rating, created = BuildRating.objects.update_or_create(
            build=build,
            user=request.user,
            defaults={"score": serializer.validated_data["score"]},
        )
        if created and build.author != request.user:
            request.user.award_xp(5, f"Rated build: {build.title}")
            notify_user(
                recipient=build.author,
                notification_type="new_rating",
                title=f"New rating on {build.title}",
                message=f"{request.user.username} rated your build {rating.score}/5.",
                link=f"/builds/{build.slug}",
            )
        return Response(
            BuildRatingSerializer(rating).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["get", "post"],
        permission_classes=[permissions.IsAuthenticatedOrReadOnly, CanCreateComments],
    )
    def comments(self, request, slug=None):
        """List or post comments on a build."""
        build = self.get_object()
        if request.method == "GET":
            comments = build.comments.filter(is_deleted=False).select_related("author")
            return Response(BuildCommentSerializer(comments, many=True).data)

        serializer = BuildCommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(build=build, author=request.user)
        _run_filtration_on_the_fly(comment, comment.content)
        request.user.award_xp(10, f"Commented on build: {build.title}")
        if build.author != request.user:
            notify_user(
                recipient=build.author,
                notification_type="new_comment",
                title=f"New comment on {build.title}",
                message=f"{request.user.username} commented on your build.",
                link=f"/builds/{build.slug}",
            )
        return Response(BuildCommentSerializer(comment).data, status=status.HTTP_201_CREATED)
