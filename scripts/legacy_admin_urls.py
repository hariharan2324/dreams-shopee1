"""Test-only routes for the historical catalogue admin regression scripts."""

from django.contrib import admin
from django.urls import path

from dreamshopee.urls import handler404, urlpatterns as project_patterns


urlpatterns = [
    path("admin/", admin.site.urls),
    *(pattern for pattern in project_patterns if str(pattern.pattern) != "admin/"),
]
