import json
from datetime import datetime
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from timetable.models import Student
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
