"""Admin configuration for the parts app."""

from django.contrib import admin

from .models import (
    MissingPartRequest,
    Part,
    PartOffer,
    PartReview,
    PriceHistory,
    Reflink,
    ReflinkClick,
    Retailer,
)

admin.site.register(Retailer)
admin.site.register(Part)
admin.site.register(PartOffer)
admin.site.register(PriceHistory)
admin.site.register(Reflink)
admin.site.register(ReflinkClick)
admin.site.register(PartReview)
admin.site.register(MissingPartRequest)
