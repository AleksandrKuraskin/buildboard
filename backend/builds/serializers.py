"""Serializers for PC builds, build parts, images, ratings, and comments."""

from rest_framework import serializers

from parts.serializers import PartListSerializer, PartOfferSerializer

from .models import Build, BuildComment, BuildImage, BuildPart, BuildRating

REQUIRED_BUILD_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("cpu", "CPU"),
    ("motherboard", "Motherboard"),
    ("ram", "RAM"),
    ("storage", "Storage"),
    ("psu", "Power Supply (PSU)"),
    ("case", "PC Case"),
)


class BuildImageSerializer(serializers.ModelSerializer):
    image_url = serializers.CharField(required=False, allow_blank=True)
    is_thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = BuildImage
        fields = ["id", "image_url", "caption", "order", "is_thumbnail"]

    def get_is_thumbnail(self, obj) -> bool:
        return obj.order == 0

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["image_url"] = instance.resolved_url
        return data


class BuildPartSerializer(serializers.ModelSerializer):
    part_detail = PartListSerializer(source="part", read_only=True)
    offer_detail = PartOfferSerializer(source="preferred_offer", read_only=True)
    is_custom = serializers.SerializerMethodField()

    class Meta:
        model = BuildPart
        fields = [
            "id",
            "category",
            "part",
            "custom_part_name",
            "is_custom",
            "part_detail",
            "preferred_offer",
            "offer_detail",
            "quantity",
            "custom_price_pln",
        ]

    def get_is_custom(self, obj) -> bool:
        return obj.part_id is None

    def validate(self, attrs):
        part = attrs.get("part")
        custom_name = (attrs.get("custom_part_name") or "").strip()
        if part is None and not custom_name:
            raise serializers.ValidationError(
                "Each build component must either select a database part or specify a custom part name."
            )
        if part is not None:
            attrs["category"] = part.category
            attrs["custom_part_name"] = ""
        else:
            attrs["custom_part_name"] = custom_name
        return attrs


class BuildRatingSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = BuildRating
        fields = ["id", "build", "user", "username", "score", "created_at"]
        read_only_fields = ["id", "build", "user", "username", "created_at"]


class BuildCommentSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)

    class Meta:
        model = BuildComment
        fields = [
            "id",
            "build",
            "author",
            "author_username",
            "content",
            "is_flagged",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "build",
            "author",
            "author_username",
            "is_flagged",
            "created_at",
            "updated_at",
        ]


class BuildListSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)
    avg_rating = serializers.FloatField(read_only=True, allow_null=True)
    ratings_count = serializers.IntegerField(read_only=True, default=0)
    comments_count = serializers.IntegerField(read_only=True, default=0)
    cover_image = serializers.SerializerMethodField()

    class Meta:
        model = Build
        fields = [
            "id",
            "title",
            "slug",
            "author",
            "author_username",
            "use_case",
            "total_price_pln",
            "is_published",
            "views_count",
            "avg_rating",
            "ratings_count",
            "comments_count",
            "cover_image",
            "created_at",
        ]

    def get_cover_image(self, obj) -> str | None:
        first_image = obj.images.first()
        return first_image.resolved_url if first_image else None


class BuildDetailSerializer(BuildListSerializer):
    build_parts = BuildPartSerializer(many=True, required=False)
    images = BuildImageSerializer(many=True, required=False)

    class Meta(BuildListSerializer.Meta):
        fields = BuildListSerializer.Meta.fields + [
            "description",
            "is_flagged",
            "build_parts",
            "images",
            "updated_at",
        ]
        read_only_fields = ["id", "author", "author_username", "views_count", "is_flagged"]

    def validate(self, attrs):
        attrs = super().validate(attrs)
        parts_data = attrs.get("build_parts")
        if self.instance is None:
            parts_list = parts_data or []
            present = {
                (item["part"].category if item.get("part") else item.get("category", "")).lower()
                for item in parts_list
            }
            missing = [
                label for code, label in REQUIRED_BUILD_CATEGORIES if code not in present
            ]
            if missing:
                raise serializers.ValidationError(
                    {
                        "detail": (
                            "A complete PC build must include all essential components. "
                            f"Missing: {', '.join(missing)}."
                        ),
                        "missing_categories": [
                            code for code, _ in REQUIRED_BUILD_CATEGORIES if code not in present
                        ],
                    }
                )
        return attrs

    def create(self, validated_data):
        parts_data = validated_data.pop("build_parts", [])
        images_data = validated_data.pop("images", [])
        build = Build.objects.create(**validated_data)
        for part_item in parts_data:
            BuildPart.objects.create(build=build, **part_item)
        for idx, image_item in enumerate(images_data):
            image_item.setdefault("order", idx)
            BuildImage.objects.create(build=build, **image_item)
        build.recalculate_total_price()
        return build

    def update(self, instance, validated_data):
        parts_data = validated_data.pop("build_parts", None)
        images_data = validated_data.pop("images", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        if parts_data is not None:
            instance.build_parts.all().delete()
            for part_item in parts_data:
                BuildPart.objects.create(build=instance, **part_item)
            instance.recalculate_total_price()
        if images_data is not None:
            instance.images.all().delete()
            for idx, image_item in enumerate(images_data):
                image_item.setdefault("order", idx)
                BuildImage.objects.create(build=instance, **image_item)
        return instance
