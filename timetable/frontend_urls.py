from django.urls import path
from timetable.pwa_views import (
    home_view,
    manifest_view,
    service_worker_view,
    pwa_icon_view,
    sitemap_view,
    robots_view,
)

urlpatterns = [
    path("manifest.webmanifest", manifest_view, name="pwa_manifest"),
    path("sw.js", service_worker_view, name="pwa_sw"),
    path("pwa/<str:filename>", pwa_icon_view, name="pwa_icon"),
    path("sitemap.xml", sitemap_view, name="sitemap"),
    path("robots.txt", robots_view, name="robots"),
    path("", home_view, name="home"),
]
