"""Views for forum categories, threads, and replies."""

import logging

from django.db.models import Count, F, Q
from django.utils.text import slugify
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from agents.llm import AIConfigurationError, LLMRequestError
from agents.services import FiltrationAgent
from core.permissions import CanCreateComments, CanCreatePosts, IsAuthorOrReadOnly
from notifications.services import notify_user

logger = logging.getLogger(__name__)


def _run_filtration_on_the_fly(obj, text: str) -> None:
    try:
        FiltrationAgent().check_content(obj, text)
    except (AIConfigurationError, LLMRequestError) as exc:
        logger.warning("On-the-fly AI filtration skipped: %s", exc)

from .models import ForumCategory, Thread
from .serializers import (
    ForumCategorySerializer,
    PostSerializer,
    ThreadDetailSerializer,
    ThreadListSerializer,
)
from .services import validate_and_moderate_category


class ForumCategoryViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """List and create (moderated) forum categories."""

    serializer_class = ForumCategorySerializer
    lookup_field = "slug"

    def get_permissions(self):
        if self.action == "create":
            return [permissions.IsAuthenticated(), CanCreatePosts()]
        return [permissions.AllowAny()]

    def get_queryset(self):
        return ForumCategory.objects.annotate(
            threads_count=Count("threads", filter=Q(threads__is_deleted=False))
        )

    def create(self, request, *args, **kwargs):
        name = str(request.data.get("name", "")).strip()
        description = str(request.data.get("description", "")).strip()

        verdict = validate_and_moderate_category(name, description)
        if not verdict.get("approved"):
            if verdict.get("code") == "similar" and verdict.get("similar_category"):
                similar = verdict["similar_category"]
                return Response(
                    {
                        "detail": verdict["detail"],
                        "similar_category": ForumCategorySerializer(similar).data,
                    },
                    status=status.HTTP_409_CONFLICT,
                )
            return Response(
                {"detail": verdict["detail"]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        base_slug = slugify(name) or "category"
        slug = base_slug
        counter = 2
        while ForumCategory.objects.filter(slug=slug).exists():
            slug = f"{base_slug}-{counter}"
            counter += 1

        category = ForumCategory.objects.create(
            name=name,
            slug=slug,
            description=description,
        )
        return Response(
            ForumCategorySerializer(category).data,
            status=status.HTTP_201_CREATED,
        )


class ThreadViewSet(viewsets.ModelViewSet):
    """Create, browse, update, and reply to forum threads."""

    lookup_field = "slug"
    permission_classes = [
        permissions.IsAuthenticatedOrReadOnly,
        CanCreatePosts,
        IsAuthorOrReadOnly,
    ]

    def get_serializer_class(self):
        if self.action == "list":
            return ThreadListSerializer
        return ThreadDetailSerializer

    def get_queryset(self):
        qs = (
            Thread.objects.filter(is_deleted=False)
            .select_related("author", "category")
            .annotate(
                posts_count=Count("posts", filter=Q(posts__is_deleted=False), distinct=True)
            )
        )
        category = self.request.query_params.get("category")
        author = self.request.query_params.get("author")
        search = self.request.query_params.get("search")
        if category:
            qs = qs.filter(category__slug=category)
        if author:
            qs = qs.filter(author__username=author)
        if search:
            qs = qs.filter(Q(title__icontains=search) | Q(content__icontains=search))
        return qs

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        Thread.objects.filter(pk=instance.pk).update(views_count=F("views_count") + 1)
        instance.refresh_from_db(fields=["views_count"])
        return Response(self.get_serializer(instance).data)

    def perform_create(self, serializer):
        thread = serializer.save(author=self.request.user)
        _run_filtration_on_the_fly(thread, f"{thread.title}\n{thread.content}")
        self.request.user.award_xp(20, f"Created thread: {thread.title}")

    @action(
        detail=True,
        methods=["get", "post"],
        permission_classes=[permissions.IsAuthenticatedOrReadOnly, CanCreateComments],
    )
    def posts(self, request, slug=None):
        """List or add replies to a thread."""
        thread = self.get_object()
        if request.method == "GET":
            replies = thread.posts.filter(is_deleted=False).select_related("author")
            return Response(PostSerializer(replies, many=True).data)

        if thread.is_locked and not request.user.is_staff:
            return Response(
                {"detail": "This thread is locked."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = PostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        post = serializer.save(thread=thread, author=request.user)
        _run_filtration_on_the_fly(post, post.content)
        request.user.award_xp(10, f"Replied in thread: {thread.title}")
        if thread.author != request.user:
            notify_user(
                recipient=thread.author,
                notification_type="new_comment",
                title=f"New reply in {thread.title}",
                message=f"{request.user.username} replied to your thread.",
                link=f"/forum/{thread.slug}",
            )
        return Response(PostSerializer(post).data, status=status.HTTP_201_CREATED)
