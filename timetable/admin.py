from django.contrib import admin
from timetable.models import PublishedTimetable


@admin.register(PublishedTimetable)
class PublishedTimetableAdmin(admin.ModelAdmin):
    list_display = ("title", "slug", "exam_count", "course_count", "updated_at")
    readonly_fields = ("updated_at",)

    @admin.display(description="Exams")
    def exam_count(self, obj):
        return len(obj.entries or [])

    @admin.display(description="Courses")
    def course_count(self, obj):
        return len(obj.course_codes or [])
