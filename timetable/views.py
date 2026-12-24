import json
import re
import secrets
import time
from pathlib import Path
from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator

from timetable.scraper import crawl_and_match, TimetableScraperError
from timetable.sorter import sort_entries, make_exam_datetime
from timetable.pdf_parser import parse_pdf_timetable, extract_pdf_course_codes, parse_all_pdf_entries
from timetable.models import (
    Student, Course, StudentCourse,
    TimetableEntry, VenueAllocation, PersonalTimetableEntry,
    PublishedTimetable,
)
from timetable.pdf_gen import build_pdf

_FALLBACK_TIMETABLE_PATH = Path(__file__).resolve().parent / "data" / "published_timetable.json"


def _load_published_payload() -> dict:
    """Return active published timetable from DB, falling back to bundled JSON snapshot."""
    try:
        obj = PublishedTimetable.objects.filter(slug="current").first()
        if obj and obj.entries:
            return {
                "title": obj.title,
                "updated_at": obj.updated_at.strftime("%Y-%m-%d"),
                "total_exams": len(obj.entries),
                "course_codes": obj.course_codes or [],
                "entries": obj.entries,
            }
    except Exception:
        pass
    if _FALLBACK_TIMETABLE_PATH.is_file():
        return json.loads(_FALLBACK_TIMETABLE_PATH.read_text(encoding="utf-8"))
    return {"title": "", "updated_at": "", "total_exams": 0, "course_codes": [], "entries": []}


def _build_export_filename(index_number: str, entries: list[dict] | None = None, ext: str = "pdf") -> str:
    raw = str(index_number or "").strip()
    is_numeric_id = bool(re.fullmatch(r"\d{5,20}", raw))
    if is_numeric_id:
        return f"Orchestra Timetable {raw}.{ext}"
    # Clean non-alphanumeric characters into natural spaces (no underscores or hyphens)
    if raw and not any(k in raw.lower() for k in ("pdf timetable", "timetable", "provisional", "official", "published", "offline")):
        cleaned = re.sub(r"[^A-Za-z0-9]+", " ", raw).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)[:36].strip()
        if cleaned:
            return f"Orchestra Timetable {cleaned}.{ext}"
    year = ""
    for e in (entries or []):
        m = re.search(r"\b(20\d{2})\b", str(e.get("exam_date", "")))
        if m:
            year = m.group(1)
            break
    if year:
        return f"Orchestra Exam Timetable {year}.{ext}"
    return f"Orchestra Exam Timetable.{ext}"


def _get_client_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _check_rate_limit(request, scope: str):
    limit = getattr(settings, "RATE_LIMIT_PER_MIN", 30)
    if not limit or limit <= 0:
        return None
    bucket = int(time.time() // 60)
    key = f"rl:{scope}:{_get_client_ip(request)}:{bucket}"
    if cache.add(key, 1, timeout=65):
        return None
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=65)
        return None
    if count > limit:
        return JsonResponse(
            {"error": "Too many requests. Please wait a minute and try again."},
            status=429,
        )
    return None


def _validate_pdf_upload(pdf_file):
    if not pdf_file:
        return False, "Please upload a timetable PDF file.", 400

    max_mb = getattr(settings, "MAX_PDF_UPLOAD_MB", 20)
    max_bytes = max_mb * 1024 * 1024
    if getattr(pdf_file, "size", 0) > max_bytes:
        return False, f"PDF file is too large (maximum {max_mb} MB).", 413

    name = (getattr(pdf_file, "name", "") or "").lower().strip()
    content_type = (getattr(pdf_file, "content_type", "") or "").lower().split(";", 1)[0].strip()
    if not name.endswith(".pdf"):
        return False, "This file does not appear to be a valid PDF document.", 400
    if content_type and content_type not in ("application/pdf", "application/octet-stream"):
        return False, "This file does not appear to be a valid PDF document.", 400

    try:
        pos = pdf_file.file.tell()
        header = pdf_file.file.read(5)
        pdf_file.file.seek(pos)
    except Exception:
        return False, "Could not read the uploaded file.", 400

    if not header.startswith(b"%PDF-"):
        return False, "This file does not appear to be a valid PDF document.", 400

    return True, "", 200


def _get_or_create_student(index_number):
    student, _ = Student.objects.get_or_create(index_number=index_number)
    return student


def _persist_results(student, results):
    for r in results:
        code = r["course_code"]
        course, _ = Course.objects.get_or_create(
            course_code=code,
            defaults={"course_title": r.get("course_title", "")}
        )
        StudentCourse.objects.get_or_create(student=student, course=course)
        exam_dt = make_exam_datetime(r.get("exam_date", ""), r.get("exam_time", ""))
        if exam_dt is not None and timezone.is_naive(exam_dt):
            exam_dt = timezone.make_aware(exam_dt, timezone.get_current_timezone())
        entry, _ = TimetableEntry.objects.update_or_create(
            course_code=code,
            defaults={
                "course_title": r.get("course_title", ""),
                "exam_date": r.get("exam_date", ""),
                "exam_time": r.get("exam_time", ""),
                "exam_datetime": exam_dt,
                "campus": r.get("campus", ""),
                "source_url": r.get("detail_url", ""),
            }
        )
        for alloc in r.get("allocations", []):
            VenueAllocation.objects.get_or_create(
                timetable_entry=entry,
                venue=alloc["venue"],
                range_start=alloc.get("range_start", ""),
                range_end=alloc.get("range_end", ""),
                defaults={"allocation_text": alloc.get("allocation_text", "")},
            )
        PersonalTimetableEntry.objects.update_or_create(
            student=student,
            timetable_entry=entry,
            defaults={
                "assigned_venue": r.get("venue", ""),
                "exam_datetime": exam_dt,
                "match_confidence": r.get("confidence", "UNKNOWN"),
            }
        )


@method_decorator(csrf_exempt, name="dispatch")
class GenerateTimetableView(View):
    def post(self, request):
        limited = _check_rate_limit(request, "generate")
        if limited:
            return limited

        try:
            body = json.loads(request.body)
        except Exception:
            return JsonResponse({"error": "Invalid JSON"}, status=400)

        index_number = str(body.get("index_number") or "").strip()
        course_codes = [str(c).strip() for c in body.get("course_codes", []) if str(c).strip()]

        if not index_number:
            return JsonResponse({"error": "Index number is required."}, status=400)
        if not course_codes:
            return JsonResponse({"error": "Please enter at least one course code."}, status=400)

        try:
            results = crawl_and_match(
                index_number=index_number,
                course_codes=course_codes,
                base_url=settings.UG_TIMETABLE_URL,
            )
        except TimetableScraperError as e:
            return JsonResponse({"error": str(e)}, status=502)
        except Exception as e:
            return JsonResponse({"error": str(e)}, status=500)

        sorted_results = sort_entries(results)
        student = _get_or_create_student(index_number)
        _persist_results(student, sorted_results)

        return JsonResponse({
            "index_number": index_number,
            "total": len(sorted_results),
            "entries": sorted_results,
        })


@method_decorator(csrf_exempt, name="dispatch")
class UploadPdfTimetableView(View):
    def post(self, request):
        limited = _check_rate_limit(request, "upload_pdf")
        if limited:
            return limited

        pdf_file = request.FILES.get("pdf_file")
        ok, error_msg, status_code = _validate_pdf_upload(pdf_file)
        if not ok:
            return JsonResponse({"error": error_msg}, status=status_code)

        raw_courses = request.POST.get("course_codes", "")
        try:
            course_codes = json.loads(raw_courses) if raw_courses.startswith("[") else [c.strip() for c in raw_courses.split(",") if c.strip()]
        except Exception:
            course_codes = [c.strip() for c in raw_courses.split(",") if c.strip()]

        if not course_codes:
            return JsonResponse({"error": "Please specify at least one course code."}, status=400)

        try:
            results = parse_pdf_timetable(pdf_file.file, course_codes)
        except Exception as e:
            return JsonResponse({"error": f"Failed to parse PDF: {str(e)}"}, status=500)

        sorted_results = sort_entries(results)

        return JsonResponse({
            "index_number": "PDF Timetable",
            "source": "Uploaded PDF Document",
            "total": len(sorted_results),
            "entries": sorted_results,
        })


@method_decorator(csrf_exempt, name="dispatch")
class ScanPdfCoursesView(View):
    def post(self, request):
        limited = _check_rate_limit(request, "scan_pdf")
        if limited:
            return limited

        pdf_file = request.FILES.get("pdf_file")
        ok, error_msg, status_code = _validate_pdf_upload(pdf_file)
        if not ok:
            return JsonResponse({"error": error_msg}, status=status_code)

        try:
            codes = extract_pdf_course_codes(pdf_file.file)
        except Exception as e:
            return JsonResponse({"error": f"Could not scan PDF: {str(e)}"}, status=500)

        return JsonResponse({"courses": codes, "total": len(codes)})


@method_decorator(csrf_exempt, name="dispatch")
class DownloadPDFView(View):
    def post(self, request):
        limited = _check_rate_limit(request, "pdf")
        if limited:
            return limited

        try:
            body = json.loads(request.body)
        except Exception:
            return JsonResponse({"error": "Invalid JSON"}, status=400)

        index_number = str(body.get("index_number") or "PDF Timetable").strip()
        entries = body.get("entries", [])

        if entries:
            pdf_bytes = build_pdf(index_number, entries)
            filename = _build_export_filename(index_number, entries, "pdf")
            resp = HttpResponse(pdf_bytes, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="{filename}"'
            return resp

        course_codes = [c.strip() for c in body.get("course_codes", []) if c.strip()]
        if not course_codes:
            return JsonResponse({"error": "Course codes required"}, status=400)

        try:
            results = crawl_and_match(
                index_number=index_number,
                course_codes=course_codes,
                base_url=settings.UG_TIMETABLE_URL,
            )
        except TimetableScraperError as e:
            return JsonResponse({"error": str(e)}, status=502)
        sorted_results = sort_entries(results)
        pdf_bytes = build_pdf(index_number, sorted_results)
        filename = _build_export_filename(index_number, sorted_results, "pdf")
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp


class PublishedTimetableView(View):
    def get(self, request):
        payload = _load_published_payload()
        if not payload["entries"]:
            return JsonResponse({"available": False, "title": "", "course_codes": [], "course_titles": {}, "total_exams": 0})
        course_titles = {}
        for e in payload.get("entries", []):
            code = e.get("course_code")
            if code and code not in course_titles and e.get("course_title"):
                course_titles[code] = e["course_title"]
        return JsonResponse({
            "available": True,
            "title": payload.get("title", "Examination Timetable"),
            "updated_at": payload.get("updated_at", ""),
            "total_exams": payload.get("total_exams", len(payload["entries"])),
            "course_codes": payload.get("course_codes", []),
            "course_titles": course_titles,
        })


@method_decorator(csrf_exempt, name="dispatch")
class LookupPublishedView(View):
    def post(self, request):
        limited = _check_rate_limit(request, "lookup")
        if limited:
            return limited
        try:
            body = json.loads(request.body)
        except Exception:
            return JsonResponse({"error": "Invalid JSON"}, status=400)

        course_codes = [
            re.sub(r"\s+", "", str(c)).upper()
            for c in body.get("course_codes", [])
            if str(c).strip()
        ]
        if not course_codes:
            return JsonResponse({"error": "Please add at least one course code."}, status=400)

        wanted = set(course_codes)
        payload = _load_published_payload()
        matched = [e for e in payload.get("entries", []) if e.get("course_code") in wanted]
        return JsonResponse({
            "index_number": payload.get("title", "Published Timetable"),
            "source": payload.get("title", "Published Timetable"),
            "total": len(matched),
            "entries": matched,
        })


@method_decorator(csrf_exempt, name="dispatch")
class PublishTimetableAdminView(View):
    """Admin-only endpoint to replace the single published timetable snapshot (never stores raw PDF)."""
    def post(self, request):
        expected = getattr(settings, "ADMIN_UPLOAD_TOKEN", "")
        provided = request.headers.get("X-Admin-Token", "")
        if not expected or not provided or not secrets.compare_digest(expected, provided):
            return JsonResponse({"error": "Forbidden"}, status=403)

        pdf_file = request.FILES.get("pdf_file")
        ok, error_msg, status_code = _validate_pdf_upload(pdf_file)
        if not ok:
            return JsonResponse({"error": error_msg}, status=status_code)

        title = (request.POST.get("title") or "Official Examination Timetable").strip()[:255]
        try:
            entries, codes = parse_all_pdf_entries(pdf_file.file)
        except Exception as e:
            return JsonResponse({"error": f"Failed to parse PDF: {str(e)}"}, status=500)

        obj, _ = PublishedTimetable.objects.update_or_create(
            slug="current",
            defaults={"title": title, "entries": entries, "course_codes": codes},
        )
        return JsonResponse({
            "status": "published",
            "title": obj.title,
            "total_exams": len(entries),
            "total_courses": len(codes),
        })


class HealthView(View):
    def get(self, request):
        return JsonResponse({"status": "ok", "service": "Orchestra"})
