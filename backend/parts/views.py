"""Views for the parts public database, comparisons, reviews, and reflink attribution."""

from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.db.models import Avg, Count, F, Min, Q
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.serializers import CommissionRecordSerializer
from accounts.services import DEFAULT_CREATOR_SHARE_RATE, record_commission_from_click
from builds.models import Build
from core.permissions import CanCreateComments
from notifications.services import notify_user

from .models import MissingPartRequest, Part, PartReview, Reflink, ReflinkClick, Retailer
from .serializers import (
    MissingPartRequestSerializer,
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
            return [permissions.IsAuthenticated(), CanCreateComments()]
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
    """Record a build-attributed referral link click and return a tracked destination URL."""

    permission_classes = [permissions.AllowAny]

    def post(self, request, pk):
        reflink = get_object_or_404(Reflink, pk=pk, is_valid=True)

        build = None
        build_id = request.data.get("build_id") or request.query_params.get("build_id")
        build_slug = request.data.get("build_slug") or request.query_params.get("build_slug")
        if build_id:
            build = Build.objects.select_related("author").filter(pk=build_id, is_deleted=False).first()
        elif build_slug:
            build = Build.objects.select_related("author").filter(slug=build_slug, is_deleted=False).first()

        click = ReflinkClick.objects.create(
            reflink=reflink,
            build=build,
            build_author=build.author if build else None,
            clicked_by=request.user if request.user.is_authenticated else None,
        )
        Reflink.objects.filter(pk=reflink.pk).update(click_count=F("click_count") + 1)
        reflink.refresh_from_db(fields=["click_count"])
        return Response(
            {
                "referral_url": click.build_tracked_url(),
                "tracking_token": str(click.tracking_token),
                "build_id": build.id if build else None,
                "click_count": reflink.click_count,
            }
        )


class ReflinkConversionView(APIView):
    """Record an affiliate conversion postback (staff/webhook) and split commission."""

    permission_classes = [permissions.IsAdminUser]

    def post(self, request):
        tracking_token = request.data.get("subid") or request.data.get("tracking_token")
        gross_raw = request.data.get("gross_amount_pln")
        if not tracking_token or gross_raw is None:
            return Response(
                {"detail": "Fields 'tracking_token' (or 'subid') and 'gross_amount_pln' are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            gross = Decimal(str(gross_raw))
            share_rate = Decimal(str(request.data.get("creator_share_rate", DEFAULT_CREATOR_SHARE_RATE)))
        except (InvalidOperation, ValueError):
            return Response(
                {"detail": "Invalid decimal value for 'gross_amount_pln' or 'creator_share_rate'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        award_as_tokens = bool(request.data.get("award_as_tokens", False))
        record = record_commission_from_click(
            tracking_token=str(tracking_token),
            gross_amount_pln=gross,
            creator_share_rate=share_rate,
            award_as_tokens=award_as_tokens,
        )
        if record is None:
            return Response(
                {"detail": "No build-attributed click found for the provided tracking token."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(CommissionRecordSerializer(record).data, status=status.HTTP_201_CREATED)


class MissingPartRequestView(APIView):
    """Allow authenticated users to inform admins that a part is missing from the database."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = MissingPartRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        part_name = serializer.validated_data["part_name"].strip()
        if len(part_name) < 2:
            return Response(
                {"detail": "Please enter the name of the missing part."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        req_obj = serializer.save(requested_by=request.user, part_name=part_name)

        User = get_user_model()
        for admin_user in User.objects.filter(is_staff=True, is_active=True):
            notify_user(
                recipient=admin_user,
                notification_type="system",
                title=f"Missing part reported: {req_obj.part_name}",
                message=(
                    f"{request.user.username} reported a missing {req_obj.get_category_display()} "
                    f"component: {req_obj.part_name}."
                ),
                link="/parts",
            )
        return Response(
            MissingPartRequestSerializer(req_obj).data,
            status=status.HTTP_201_CREATED,
        )
