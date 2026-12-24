from django.urls import path
from django.views.generic import TemplateView
from timetable.pwa_views import manifest_view, service_worker_view, pwa_icon_view

urlpatterns = [
    path("manifest.webmanifest", manifest_view, name="pwa_manifest"),
    path("sw.js", service_worker_view, name="pwa_sw"),
    path("pwa/<str:filename>", pwa_icon_view, name="pwa_icon"),
    path("", TemplateView.as_view(template_name="index.html"), name="home"),
]
