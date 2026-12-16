"""Admin configuration for the forum app."""

from django.contrib import admin

from .models import ForumCategory, Post, Thread

admin.site.register(ForumCategory)
admin.site.register(Thread)
admin.site.register(Post)
