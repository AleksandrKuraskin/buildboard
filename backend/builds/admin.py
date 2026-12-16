"""Admin configuration for the builds app."""

from django.contrib import admin

from .models import Build, BuildComment, BuildImage, BuildPart, BuildRating

admin.site.register(Build)
admin.site.register(BuildPart)
admin.site.register(BuildImage)
admin.site.register(BuildRating)
admin.site.register(BuildComment)
