"""Views for publishing, browsing, rating, and commenting on PC builds."""

import logging
import os

from django.db.models import Avg, Count, F, Q
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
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

from .models import Build, BuildComment, BuildImage, BuildRating
from .serializers import (
    BuildCommentSerializer,
    BuildDetailSerializer,
    BuildImageSerializer,
    BuildListSerializer,
    BuildRatingSerializer,
)

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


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
        permission_classes=[permissions.IsAuthenticated, IsAuthorOrReadOnly],
        parser_classes=[MultiPartParser, FormParser],
    )
    def upload_images(self, request, slug=None):
        """Upload ordered image files for a build. The first image (order=0) is the thumbnail."""
        build = self.get_object()
        if build.author != request.user and not request.user.is_staff:
            return Response(
                {"detail": "You can only upload images to your own builds."},
                status=status.HTTP_403_FORBIDDEN,
            )

        files = request.FILES.getlist("images")
        if not files:
            return Response(
                {"detail": "Please attach at least one image file."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        for uploaded in files:
            ext = os.path.splitext(uploaded.name or "")[1].lower()
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                return Response(
                    {
                        "detail": (
                            f"Unsupported file type '{ext or 'unknown'}'. "
                            "Allowed formats: JPG, PNG, WebP, GIF."
                        )
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if uploaded.size > MAX_IMAGE_SIZE_BYTES:
                return Response(
                    {"detail": f"File '{uploaded.name}' exceeds the 10 MB size limit."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        captions = request.data.getlist("captions") if hasattr(request.data, "getlist") else []
        replace = str(request.data.get("replace", "true")).lower() != "false"
        if replace:
            build.images.all().delete()
            start_order = 0
        else:
            last = build.images.order_by("-order").first()
            start_order = (last.order + 1) if last else 0

        created_images = []
        for idx, uploaded in enumerate(files):
            caption = captions[idx] if idx < len(captions) else ""
            img = BuildImage.objects.create(
                build=build,
                image=uploaded,
                caption=caption,
                order=start_order + idx,
            )
            created_images.append(img)

        return Response(
            BuildImageSerializer(created_images, many=True).data,
            status=status.HTTP_201_CREATED,
        )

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
