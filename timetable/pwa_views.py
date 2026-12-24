from pathlib import Path
from django.http import FileResponse, Http404, HttpResponse

PWA_DIR = Path(__file__).resolve().parent / "pwa_assets"

_ALLOWED_ICONS = {
    "icon-192.png",
    "icon-512.png",
    "icon-maskable-512.png",
    "apple-touch-icon.png",
}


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
