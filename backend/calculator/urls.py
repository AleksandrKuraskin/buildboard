"""URL routes for the calculator app."""

from django.urls import path

from .views import CalculatorHistoryView, ProposeBuildStreamView, ProposeBuildView

urlpatterns = [
    path("propose/", ProposeBuildView.as_view(), name="calculator-propose"),
    path("propose/stream/", ProposeBuildStreamView.as_view(), name="calculator-propose-stream"),
    path("history/", CalculatorHistoryView.as_view(), name="calculator-history"),
]
