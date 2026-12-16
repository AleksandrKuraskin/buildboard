"""Serializers for parts, offers, reflinks, reviews, and comparisons."""

from rest_framework import serializers

from .models import Part, PartOffer, PartReview, Reflink, Retailer


class RetailerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Retailer
        fields = ["id", "name", "slug", "base_url", "is_active"]


class ReflinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Reflink
        fields = [
            "id",
            "referral_url",
            "provider",
            "is_valid",
            "last_verified_at",
            "expires_at",
            "click_count",
        ]


class PartOfferSerializer(serializers.ModelSerializer):
    retailer = RetailerSerializer(read_only=True)
    reflink = ReflinkSerializer(read_only=True)

    class Meta:
        model = PartOffer
        fields = [
            "id",
            "retailer",
            "price_pln",
            "currency",
            "in_stock",
            "product_url",
            "last_fetched_at",
            "reflink",
        ]


class PartReviewSerializer(serializers.ModelSerializer):
    author_username = serializers.CharField(source="author.username", read_only=True)

    class Meta:
        model = PartReview
        fields = [
            "id",
            "part",
            "author",
            "author_username",
            "rating",
            "pros",
            "cons",
            "comment",
            "created_at",
        ]
        read_only_fields = ["id", "part", "author", "author_username", "created_at"]


class PartListSerializer(serializers.ModelSerializer):
    lowest_price_pln = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True, allow_null=True
    )
    avg_rating = serializers.FloatField(read_only=True, allow_null=True)
    reviews_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Part
        fields = [
            "id",
            "name",
            "slug",
            "category",
            "manufacturer",
            "model_number",
            "tdp_watts",
            "benchmark_score",
            "image_url",
            "release_year",
            "lowest_price_pln",
            "avg_rating",
            "reviews_count",
        ]


class PartDetailSerializer(PartListSerializer):
    offers = PartOfferSerializer(many=True, read_only=True)
    reviews = PartReviewSerializer(many=True, read_only=True)

    class Meta(PartListSerializer.Meta):
        fields = PartListSerializer.Meta.fields + [
            "specs",
            "ai_summary",
            "offers",
            "reviews",
            "created_at",
            "updated_at",
        ]
