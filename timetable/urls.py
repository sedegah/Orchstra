from django.urls import path
from timetable.views import (
    GenerateTimetableView,
    UploadPdfTimetableView,
    ScanPdfCoursesView,
    PublishedTimetableView,
    LookupPublishedView,
    PublishTimetableAdminView,
    DownloadPDFView,
    HealthView,
)

urlpatterns = [
    path("health/", HealthView.as_view(), name="health"),
    path("timetable/published/", PublishedTimetableView.as_view(), name="published"),
    path("timetable/lookup/", LookupPublishedView.as_view(), name="lookup"),
    path("timetable/publish/", PublishTimetableAdminView.as_view(), name="publish"),
    path("timetable/generate/", GenerateTimetableView.as_view(), name="generate"),
    path("timetable/upload-pdf/", UploadPdfTimetableView.as_view(), name="upload_pdf"),
    path("timetable/scan-pdf/", ScanPdfCoursesView.as_view(), name="scan_pdf"),
    path("timetable/pdf/", DownloadPDFView.as_view(), name="pdf"),
]
