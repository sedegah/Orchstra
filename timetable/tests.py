import json
from datetime import datetime
from io import BytesIO
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from timetable.models import Student
from timetable.pdf_gen import build_pdf
from timetable.scraper import TimetableScraperError, parse_generated_schedule
from timetable.sorter import format_clean_time, make_exam_datetime, sort_entries


class SorterTests(SimpleTestCase):
    def test_parses_weekday_dates_and_ordinals(self):
        self.assertEqual(
            make_exam_datetime("Monday, August 31, 2026", "7:30 am"),
            datetime(2026, 8, 31, 7, 30),
        )
        self.assertEqual(
            make_exam_datetime("31st August, 2026", "7:30AM"),
            datetime(2026, 8, 31, 7, 30),
        )
        self.assertEqual(
            make_exam_datetime("Mon, Aug 31, 2026", "7:30 AM"),
            datetime(2026, 8, 31, 7, 30),
        )

    def test_formats_time(self):
        self.assertEqual(format_clean_time("7:30 am"), "7:30 AM")

    def test_sort_entries_orders_and_formats(self):
        entries = [
            {"exam_date": "September 2, 2026", "exam_time": "9:00 am"},
            {"exam_date": "Date TBA", "exam_time": ""},
            {"exam_date": "August 31, 2026", "exam_time": "7:30 am"},
        ]

        sorted_entries = sort_entries(entries)

        self.assertEqual(sorted_entries[0]["exam_date"], "Mon, Aug 31, 2026")
        self.assertEqual(sorted_entries[0]["exam_time"], "7:30 AM")
        self.assertEqual(sorted_entries[1]["exam_date"], "Wed, Sep 02, 2026")
        self.assertEqual(sorted_entries[-1]["exam_date"], "Date TBA")


class ScraperParserTests(SimpleTestCase):
    HTML = """
    <table>
      <thead><tr><th>Course(s)</th><th>Date</th><th>Time</th><th>Venue(s)</th></tr></thead>
      <tbody style="font-size: 12px">
        <tr>
          <td>DCIT204 - DATA STRUCTURES &amp; ALGORITHM I</td>
          <td>August 31, 2026</td>
          <td>7:30 am</td>
          <td><ul>
            <li>UGCS Lab 3 - Main | <span style="font-weight: bold">22396343-22410205</span></li>
            <li>UGCS Lab 4A | <span style="font-weight: bold">22383156-22388774</span></li>
          </ul></td>
        </tr>
        <tr>
          <td>BCMB316/BCMB306 - INTEGRATION AND CONTROL OF METABOLISM</td>
          <td>August 31, 2026</td>
          <td>11:30 am</td>
          <td><ul>
            <li>CENTRAL CAFETERIA | <span style="font-weight: bold">2026-08-30 00:00:00</span></li>
          </ul></td>
        </tr>
      </tbody>
    </table>
    """

    def test_matches_index_to_venue_range_and_cross_listed_code(self):
        entries = parse_generated_schedule(self.HTML, ["DCIT204", "BCMB316"], 22405000)

        self.assertEqual(len(entries), 2)
        dcit = next(entry for entry in entries if entry["course_code"] == "DCIT204")
        self.assertEqual(dcit["venue"], "UGCS Lab 3 - Main")
        self.assertEqual(dcit["confidence"], "HIGH")
        self.assertEqual(dcit["allocations"][0]["range_start"], "22396343")

        biochem = next(entry for entry in entries if entry["course_code"] == "BCMB316")
        self.assertEqual(biochem["venue"], "CENTRAL CAFETERIA")
        self.assertEqual(biochem["confidence"], "MEDIUM")

    def test_unknown_index_does_not_guess_a_venue(self):
        entries = parse_generated_schedule(self.HTML, ["DCIT204"], 22490000)
        self.assertEqual(entries[0]["venue"], "See venue list")
        self.assertEqual(entries[0]["confidence"], "LOW")

    def test_cloudflare_page_raises_a_clear_error(self):
        with self.assertRaises(TimetableScraperError):
            parse_generated_schedule(
                "<html><body>Just a moment... Enable JavaScript and cookies</body></html>",
                ["DCIT204"],
                None,
            )


class ViewTests(SimpleTestCase):
    def test_health(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_pdf_download_with_entries(self):
        response = self.client.post(
            reverse("pdf"),
            data=json.dumps(
                {
                    "index_number": "22405000",
                    "entries": [
                        {
                            "course_code": "DCIT204",
                            "course_title": "DATA STRUCTURES & ALGORITHM I",
                            "exam_date": "Mon, Aug 31, 2026",
                            "exam_time": "7:30 AM",
                            "venue": "UGCS Lab 3 - Main",
                        }
                    ],
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(response.content.startswith(b"%PDF"))


class GenerateViewTests(TestCase):
    @patch("timetable.views.crawl_and_match")
    def test_generate_persists_and_returns_entries(self, crawl_and_match):
        crawl_and_match.return_value = [
            {
                "course_code": "DCIT204",
                "course_title": "DATA STRUCTURES & ALGORITHM I",
                "exam_date": "Mon, Aug 31, 2026",
                "exam_time": "7:30 AM",
                "campus": "University of Ghana",
                "venue": "UGCS Lab 3 - Main",
                "allocations": [
                    {
                        "venue": "UGCS Lab 3 - Main",
                        "range_start": "22396343",
                        "range_end": "22410205",
                        "allocation_text": "UGCS Lab 3 - Main | 22396343-22410205",
                    }
                ],
                "confidence": "HIGH",
            }
        ]

        response = self.client.post(
            reverse("generate"),
            data=json.dumps({"index_number": "22405000", "course_codes": ["DCIT204"]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total"], 1)
        self.assertTrue(Student.objects.filter(index_number="22405000").exists())

    @patch("timetable.views.crawl_and_match")
    def test_generate_returns_502_when_scraper_is_blocked(self, crawl_and_match):
        crawl_and_match.side_effect = TimetableScraperError("Cloudflare challenge")

        response = self.client.post(
            reverse("generate"),
            data=json.dumps({"index_number": "22405000", "course_codes": ["DCIT204"]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 502)
        self.assertIn("Cloudflare", response.json()["error"])


class HardeningAndScanTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_pdf_download_sanitizes_filename_header(self):
        response = self.client.post(
            reverse("pdf"),
            data=json.dumps(
                {
                    "index_number": "22405/000; bad name!",
                    "entries": [
                        {
                            "course_code": "DCIT204",
                            "course_title": "DATA STRUCTURES",
                            "exam_date": "Mon, Aug 31, 2026",
                            "exam_time": "7:30 AM",
                            "venue": "UGCS Lab 3",
                        }
                    ],
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        disposition = response["Content-Disposition"]
        self.assertNotIn(";", disposition.split("filename=")[1])
        self.assertNotIn("/", disposition)
        self.assertNotIn("_", disposition)
        self.assertIn("Orchestra Timetable 22405 000 bad name.pdf", disposition)

    def test_upload_pdf_rejects_non_pdf_magic_bytes(self):
        fake = SimpleUploadedFile("fake.pdf", b"not a real pdf", content_type="application/pdf")
        response = self.client.post(reverse("upload_pdf"), {"pdf_file": fake, "course_codes": '["DCIT204"]'})
        self.assertEqual(response.status_code, 400)
        self.assertIn("valid PDF", response.json()["error"])

    def test_upload_pdf_rejects_spoofed_extension_even_with_pdf_header(self):
        spoofed = SimpleUploadedFile("script.txt", b"%PDF-1.4\nfake", content_type="application/pdf")
        response = self.client.post(reverse("upload_pdf"), {"pdf_file": spoofed, "course_codes": '["DCIT204"]'})
        self.assertEqual(response.status_code, 400)
        wrong_mime = SimpleUploadedFile("notes.pdf", b"%PDF-1.4\nfake", content_type="image/png")
        response2 = self.client.post(reverse("upload_pdf"), {"pdf_file": wrong_mime, "course_codes": '["DCIT204"]'})
        self.assertEqual(response2.status_code, 400)

    @override_settings(MAX_PDF_UPLOAD_MB=0)
    def test_upload_pdf_rejects_oversized_file(self):
        sample = build_pdf("22405000", [{"course_code": "DCIT204", "course_title": "DS", "exam_date": "Mon, Aug 31, 2026", "exam_time": "7:30 AM", "venue": "Lab"}])
        upload = SimpleUploadedFile("big.pdf", sample, content_type="application/pdf")
        response = self.client.post(reverse("upload_pdf"), {"pdf_file": upload, "course_codes": '["DCIT204"]'})
        self.assertEqual(response.status_code, 413)

    def test_scan_pdf_returns_detected_courses(self):
        pdf_bytes = build_pdf(
            "22405000",
            [
                {"course_code": "DCIT204", "course_title": "Data Structures", "exam_date": "Mon, Aug 31, 2026", "exam_time": "7:30 AM", "venue": "Lab 3"},
                {"course_code": "STAT224", "course_title": "Probability", "exam_date": "Wed, Sep 02, 2026", "exam_time": "1:30 PM", "venue": "Caf"},
            ],
        )
        upload = SimpleUploadedFile("timetable.pdf", pdf_bytes, content_type="application/pdf")
        response = self.client.post(reverse("scan_pdf"), {"pdf_file": upload})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("DCIT204", data["courses"])
        self.assertIn("STAT224", data["courses"])

    @override_settings(RATE_LIMIT_PER_MIN=2)
    def test_rate_limit_blocks_excess_requests(self):
        payload = json.dumps({"index_number": "22405000", "entries": [{"course_code": "DCIT204"}]})
        r1 = self.client.post(reverse("pdf"), data=payload, content_type="application/json")
        r2 = self.client.post(reverse("pdf"), data=payload, content_type="application/json")
        r3 = self.client.post(reverse("pdf"), data=payload, content_type="application/json")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r3.status_code, 429)


class PwaTests(SimpleTestCase):
    def test_manifest_endpoint(self):
        response = self.client.get(reverse("pwa_manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/manifest+json")
        data = json.loads(response.content.decode("utf-8"))
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["start_url"], "/")
        self.assertGreaterEqual(len(data["icons"]), 3)

    def test_service_worker_endpoint(self):
        response = self.client.get(reverse("pwa_sw"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response["Content-Type"])
        self.assertEqual(response["Service-Worker-Allowed"], "/")

    def test_pwa_icons_serve_png(self):
        for name in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
            response = self.client.get(reverse("pwa_icon", args=[name]))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/png")
            data = b"".join(response.streaming_content)
            self.assertTrue(data.startswith(b"\x89PNG"))

    def test_unknown_pwa_icon_404(self):
        response = self.client.get(reverse("pwa_icon", args=["unknown.png"]))
        self.assertEqual(response.status_code, 404)
        traversal = self.client.get("/pwa/../settings.py")
        self.assertEqual(traversal.status_code, 404)


class PublishedTimetableTests(TestCase):
    def test_published_endpoint_serves_bundled_snapshot(self):
        response = self.client.get(reverse("published"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["available"])
        self.assertGreater(len(data["course_codes"]), 1000)
        self.assertIn("DCIT401", data["course_codes"])
        self.assertIn("DCIT423", data["course_titles"])
        self.assertIn("Network", data["course_titles"]["DCIT423"])

    def test_lookup_returns_matching_courses(self):
        response = self.client.post(
            reverse("lookup"),
            data=json.dumps({"course_codes": ["dcit 401", "DCIT423", "NOPE999"]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        entries = response.json()["entries"]
        codes = {e["course_code"] for e in entries}
        self.assertEqual(codes, {"DCIT401", "DCIT423"})

    @override_settings(ADMIN_UPLOAD_TOKEN="top-secret-test-token")
    def test_publish_requires_valid_admin_token(self):
        bad = self.client.post(reverse("publish"))
        self.assertEqual(bad.status_code, 403)
        wrong = self.client.post(reverse("publish"), HTTP_X_ADMIN_TOKEN="wrong")
        self.assertEqual(wrong.status_code, 403)


class SeoAndAnalyticsTests(SimpleTestCase):
    @override_settings(SITE_URL="https://orchstra.onrender.com")
    def test_sitemap_xml(self):
        response = self.client.get(reverse("sitemap"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/xml", response["Content-Type"])
        body = response.content.decode("utf-8")
        self.assertIn("<urlset", body)
        self.assertIn("https://orchstra.onrender.com/", body)

    @override_settings(SITE_URL="https://orchstra.onrender.com")
    def test_robots_txt(self):
        response = self.client.get(reverse("robots"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response["Content-Type"])
        body = response.content.decode("utf-8")
        self.assertIn("Sitemap: https://orchstra.onrender.com/sitemap.xml", body)

    @override_settings(GA_MEASUREMENT_ID="G-TEST123456")
    def test_home_injects_ga_measurement_id(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn('name="ga-measurement-id" content="G-TEST123456"', body)
        self.assertIn("https://github.com/sedegah", body)
        self.assertIn("Kimathi Sedegah", body)
