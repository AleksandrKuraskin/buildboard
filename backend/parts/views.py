"""Views for the parts public database, comparisons, reviews, and reflink redirects."""

from django.db.models import Avg, Count, F, Min, Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsNotBanned

from .models import Part, PartReview, Reflink, Retailer
from .serializers import (
    PartDetailSerializer,
    PartListSerializer,
    PartReviewSerializer,
    RetailerSerializer,
)


class RetailerViewSet(viewsets.ReadOnlyModelViewSet):
    """List supported retailers."""

    queryset = Retailer.objects.filter(is_active=True)
    serializer_class = RetailerSerializer
    permission_classes = [permissions.AllowAny]


class PartViewSet(viewsets.ModelViewSet):
    """Public PC parts database with filtering, comparison, and user reviews."""

    lookup_field = "slug"

    def get_permissions(self):
        if self.action in ("list", "retrieve", "compare"):
            return [permissions.AllowAny()]
        if self.action == "reviews" and self.request.method == "GET":
            return [permissions.AllowAny()]
        if self.action == "reviews":
            return [permissions.IsAuthenticated(), IsNotBanned()]
        return [permissions.IsAdminUser()]

    def get_serializer_class(self):
        if self.action == "list":
            return PartListSerializer
        return PartDetailSerializer

    def get_queryset(self):
        qs = (
            Part.objects.annotate(
                lowest_price_pln=Min("offers__price_pln", filter=Q(offers__in_stock=True)),
                avg_rating=Avg("reviews__rating"),
                reviews_count=Count("reviews", distinct=True),
            )
            .prefetch_related("offers__retailer", "offers__reflink", "reviews__author")
        )
        category = self.request.query_params.get("category")
        manufacturer = self.request.query_params.get("manufacturer")
        search = self.request.query_params.get("search")
        if category:
            qs = qs.filter(category=category)
        if manufacturer:
            qs = qs.filter(manufacturer__icontains=manufacturer)
        if search:
            qs = qs.filter(
                Q(name__icontains=search)
                | Q(manufacturer__icontains=search)
                | Q(model_number__icontains=search)
            )
        return qs

    @action(detail=False, methods=["get"])
    def compare(self, request):
        """Compare multiple parts side-by-side by `?ids=1,2,3` or `?slugs=a,b`."""
        ids_param = request.query_params.get("ids")
        slugs_param = request.query_params.get("slugs")
        qs = self.get_queryset()
        if ids_param:
            try:
                ids = [int(i.strip()) for i in ids_param.split(",") if i.strip()]
            except ValueError:
                return Response(
                    {"detail": "Query parameter 'ids' must be comma-separated integers."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            qs = qs.filter(id__in=ids)
        elif slugs_param:
            slugs = [s.strip() for s in slugs_param.split(",") if s.strip()]
            qs = qs.filter(slug__in=slugs)
        else:
            return Response(
                {"detail": "Provide 'ids' or 'slugs' query parameter to compare parts."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = PartDetailSerializer(qs, many=True)
        return Response({"count": qs.count(), "parts": serializer.data})

    @action(detail=True, methods=["get", "post"])
    def reviews(self, request, slug=None):
        """List or submit a review for a part."""
        part = self.get_object()
        if request.method == "GET":
            reviews = part.reviews.select_related("author")
            return Response(PartReviewSerializer(reviews, many=True).data)

        serializer = PartReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review, created = PartReview.objects.update_or_create(
            part=part,
            author=request.user,
            defaults=serializer.validated_data,
        )
        if created:
            request.user.award_xp(15, f"Reviewed part: {part.name}")
        return Response(
            PartReviewSerializer(review).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ReflinkClickView(APIView):
    """Record a referral link click and return the destination URL."""

    permission_classes = [permissions.AllowAny]

    def post(self, request, pk):
        reflink = get_object_or_404(Reflink, pk=pk, is_valid=True)
        Reflink.objects.filter(pk=reflink.pk).update(click_count=F("click_count") + 1)
        reflink.refresh_from_db(fields=["click_count"])
        return Response(
            {
                "referral_url": reflink.referral_url,
                "click_count": reflink.click_count,
            }
        )
