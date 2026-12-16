"""URL routes for the calculator app."""

from django.urls import path

from .views import CalculatorHistoryView, ProposeBuildView

urlpatterns = [
    path("propose/", ProposeBuildView.as_view(), name="calculator-propose"),
    path("history/", CalculatorHistoryView.as_view(), name="calculator-history"),
]
