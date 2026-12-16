"""Serializers for forum categories, threads, and replies."""

from rest_framework import serializers

from .models import ForumCategory, Post, Thread


class ForumCategorySerializer(serializers.ModelSerializer):
    threads_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = ForumCategory
        fields = ["id", "name", "slug", "description", "order", "threads_count"]


class PostSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)

    class Meta:
        model = Post
        fields = [
            "id",
            "thread",
            "author",
            "author_username",
            "parent",
            "content",
            "is_flagged",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "thread",
            "author",
            "author_username",
            "is_flagged",
            "created_at",
            "updated_at",
        ]


class ThreadListSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    posts_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Thread
        fields = [
            "id",
            "category",
            "category_name",
            "author",
            "author_username",
            "title",
            "slug",
            "is_pinned",
            "is_locked",
            "views_count",
            "posts_count",
            "created_at",
        ]


class ThreadDetailSerializer(ThreadListSerializer):
    posts = serializers.SerializerMethodField()

    class Meta(ThreadListSerializer.Meta):
        fields = ThreadListSerializer.Meta.fields + [
            "content",
            "is_flagged",
            "posts",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "author",
            "author_username",
            "is_pinned",
            "is_locked",
            "views_count",
            "is_flagged",
        ]

    def get_posts(self, obj):
        visible_posts = obj.posts.filter(is_deleted=False).select_related("author")
        return PostSerializer(visible_posts, many=True).data
