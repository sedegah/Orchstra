from datetime import date
from pathlib import Path
from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import render

PWA_DIR = Path(__file__).resolve().parent / "pwa_assets"

_ALLOWED_ICONS = {
    "icon-192.png",
    "icon-512.png",
    "icon-maskable-512.png",
    "apple-touch-icon.png",
}


def _site_origin(request) -> str:
    configured = getattr(settings, "SITE_URL", "")
    if configured:
        return configured.rstrip("/")
    return f"{request.scheme}://{request.get_host()}"


def home_view(request):
    return render(
        request,
        "index.html",
        {"ga_measurement_id": getattr(settings, "GA_MEASUREMENT_ID", "")},
    )


def sitemap_view(request):
    origin = _site_origin(request)
    lastmod = date.today().isoformat()
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        "  <url>\n"
        f"    <loc>{origin}/</loc>\n"
        f"    <lastmod>{lastmod}</lastmod>\n"
        "    <changefreq>weekly</changefreq>\n"
        "    <priority>1.0</priority>\n"
        "  </url>\n"
        "</urlset>\n"
    )
    resp = HttpResponse(xml, content_type="application/xml; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


def robots_view(request):
    origin = _site_origin(request)
    body = (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin/\n"
        "Disallow: /api/\n"
        f"\nSitemap: {origin}/sitemap.xml\n"
    )
    resp = HttpResponse(body, content_type="text/plain; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


def manifest_view(request):
    path = PWA_DIR / "manifest.webmanifest"
    if not path.is_file():
        raise Http404
    resp = HttpResponse(path.read_bytes(), content_type="application/manifest+json")
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


def service_worker_view(request):
    path = PWA_DIR / "sw.js"
    if not path.is_file():
        raise Http404
    resp = HttpResponse(path.read_bytes(), content_type="application/javascript; charset=utf-8")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp


def pwa_icon_view(request, filename: str):
    if filename not in _ALLOWED_ICONS:
        raise Http404
    path = PWA_DIR / filename
    if not path.is_file():
        raise Http404
    resp = FileResponse(path.open("rb"), content_type="image/png")
    resp["Cache-Control"] = "public, max-age=604800"
    return resp
