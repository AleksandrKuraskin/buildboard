"""Admin configuration for the calculator app."""

from django.contrib import admin

from .models import CalculatorRequest

admin.site.register(CalculatorRequest)
