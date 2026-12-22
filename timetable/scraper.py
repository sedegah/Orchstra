"""Read the University of Ghana STS exam schedule generator and match venues.

The STS site no longer exposes per-exam ``div.card`` pages. Its schedule
generator (``/timetable/generate``) returns one HTML table containing every
selected course, its date/time and all venue/index-number ranges. This module
uses that table directly, which also means the index-number match uses the
ranges the university actually publishes.
"""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterable, Optional

from bs4 import BeautifulSoup

from timetable.sorter import sort_entries

# Fast in-memory cache (TTL: 15 minutes). The STS HTML is large and mostly
# static between timetable updates.
_MEM_CACHE: dict[str, tuple[str, float]] = {}
_CACHE_TTL = 900

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

_RANGE_RE = re.compile(r"^\(?\s*(\d{5,})\s*-\s*(\d{5,})\s*\)?$")
_TRAILING_RANGE_RE = re.compile(r"\(?\s*(\d{5,})\s*-\s*(\d{5,})\s*\)?\s*$")

_BLOCKED_MESSAGE = (
    "The University of Ghana timetable site blocked the automated request "
    "(Cloudflare challenge). Upload the official timetable PDF instead, or "
    "try again later."
)


class TimetableScraperError(RuntimeError):
    """The STS timetable could not be fetched or understood."""


def normalize_code(code: str) -> str:
    return re.sub(r"\s+", "", str(code)).upper()


def get_cached(key: str) -> Optional[str]:
    entry = _MEM_CACHE.get(key)
    if entry and time.time() - entry[1] < _CACHE_TTL:
        return entry[0]
    return None


def set_cached(key: str, value: str) -> None:
    _MEM_CACHE[key] = (value, time.time())


def clear_cache() -> None:
    """Useful in tests or after a timetable publishes a new revision."""
    _MEM_CACHE.clear()


def _generate_url(base_url: str) -> str:
    """Accept either the legacy ``/all`` URL or the generator URL itself."""
    base = (base_url or "").strip().rstrip("/")
    if base.endswith("/generate"):
        return base
    if base.endswith("/all"):
        return base[: -len("/all")] + "/generate"
    return base + "/generate"


def fetch_url(url: str, timeout: int = 25) -> str:
    cached = get_cached(url)
    if cached is not None:
        return cached

    request = urllib.request.Request(url.replace(" ", "%20"), headers=HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            html = response.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        if exc.code == 403 and (
            exc.headers.get("cf-mitigated")
            or "just a moment" in body.lower()
            or "cloudflare" in body.lower()
        ):
            raise TimetableScraperError(_BLOCKED_MESSAGE) from exc
        raise TimetableScraperError(
            f"The University of Ghana timetable site returned HTTP {exc.code}."
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TimetableScraperError(
            "Could not reach the University of Ghana timetable site. "
            "Check your internet connection, or upload the timetable PDF instead."
        ) from exc

    set_cached(url, html)
    return html


def _fetch_generated_page(generate_url: str, codes: Iterable[str]) -> str:
    params = [("course_code[]", code) for code in codes]
    query = urllib.parse.urlencode(params)
    return fetch_url(f"{generate_url}?{query}")


def _parse_options(html: str) -> list[str]:
    """Read the option values the STS generator accepts for variants/cross-listings."""
    soup = BeautifulSoup(html, "html.parser")
    select = soup.find("select", attrs={"name": "course_code[]"})
    if not select:
        return []
    values = []
    for option in select.find_all("option"):
        value = (option.get("value") or option.get_text(strip=True) or "").strip()
        if value:
            values.append(value)
    return values


def _is_blocked_page(soup: BeautifulSoup) -> bool:
    text = soup.get_text(" ", strip=True).lower()
    return "just a moment" in text or "enable javascript and cookies" in text


def _find_schedule_table(soup: BeautifulSoup):
    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True).lower() for th in table.find_all("th")]
        if (
            any("course" in header for header in headers)
            and any("date" in header for header in headers)
            and any("venue" in header for header in headers)
        ):
            return table
    return None


def _parse_allocations(cell) -> list[dict]:
    """Turn the generator's Venue(s) cell into venue / index-range objects."""
    allocations = []
    items = cell.find_all("li") or [cell]

    for item in items:
        full_text = item.get_text(" ", strip=True)
        if not full_text:
            continue

        span = item.find("span") if hasattr(item, "find") else None
        span_text = span.get_text(" ", strip=True) if span else ""

        range_start = ""
        range_end = ""
        range_match = _RANGE_RE.fullmatch(span_text) if span_text else None

        if range_match:
            range_start, range_end = range_match.groups()
            venue = full_text.replace(span_text, " ", 1)
        else:
            trailing = _TRAILING_RANGE_RE.search(full_text)
            if trailing:
                range_start, range_end = trailing.groups()
                venue = full_text[: trailing.start()]
            elif span_text:
                # Some rows put a date (not an index range) in this span. Do
                # not treat that date as an index range or show it as a venue.
                venue = full_text.replace(span_text, " ", 1)
            else:
                venue = full_text

        venue = re.sub(r"\s+", " ", venue).strip(" |-\t,;")
        allocations.append(
            {
                "venue": venue,
                "range_start": range_start,
                "range_end": range_end,
                "allocation_text": full_text,
            }
        )

    return allocations


def _row_matches(row_code: str, requested_code: str) -> bool:
    row_norm = normalize_code(row_code)
    if row_norm == requested_code:
        return True
    if any(normalize_code(part) == requested_code for part in row_code.split("/")):
        return True
    # A base code (e.g. MSPC112) can be returned as a hyphenated variant
    # (e.g. MSPC112-CHS) by the generator.
    return bool(
        row_norm.startswith(requested_code)
        and len(row_norm) > len(requested_code)
        and row_norm[len(requested_code)] in "-"
    )


def _assigned_venue(
    index_num: Optional[int], allocations: list[dict]
) -> tuple[str, str]:
    ranged = [a for a in allocations if a.get("range_start") and a.get("range_end")]

    if index_num is not None:
        for allocation in ranged:
            try:
                if int(allocation["range_start"]) <= index_num <= int(allocation["range_end"]):
                    return allocation["venue"], "HIGH"
            except ValueError:
                continue

    if allocations and not ranged and len(allocations) == 1:
        return allocations[0]["venue"], "MEDIUM"
    if allocations:
        return "See venue list", "LOW"
    return "TBD", "UNKNOWN"


def parse_generated_schedule(
    html: str, requested_codes: Iterable[str], index_number: Optional[int]
) -> list[dict]:
    """Parse one /timetable/generate response into API entry dictionaries."""
    requested = [normalize_code(code) for code in requested_codes if str(code).strip()]
    if not requested:
        return []

    soup = BeautifulSoup(html, "html.parser")
    if _is_blocked_page(soup):
        raise TimetableScraperError(_BLOCKED_MESSAGE)

    table = _find_schedule_table(soup)
    if table is None:
        text = soup.get_text(" ", strip=True).lower()
        if "no schedules available" in text:
            return []
        raise TimetableScraperError(
            "Could not find the generated exam schedule table on the UG timetable site."
        )

    tbody = table.find("tbody")
    rows = tbody.find_all("tr", recursive=False) if tbody else table.find_all("tr")[1:]

    entries = []
    for row in rows:
        cells = row.find_all("td", recursive=False)
        if len(cells) < 4:
            continue

        course_text = cells[0].get_text(" ", strip=True)
        parts = re.split(r"\s+-\s+", course_text, maxsplit=1)
        row_code = parts[0].strip()
        course_title = parts[1].strip() if len(parts) > 1 else ""

        matching_codes = [code for code in requested if _row_matches(row_code, code)]
        if not matching_codes:
            continue

        exam_date = cells[1].get_text(" ", strip=True)
        exam_time = cells[2].get_text(" ", strip=True)
        allocations = _parse_allocations(cells[3])
        assigned_venue, confidence = _assigned_venue(index_number, allocations)

        for code in matching_codes:
            entries.append(
                {
                    "course_code": code,
                    "course_title": course_title,
                    "exam_date": exam_date,
                    "exam_time": exam_time,
                    "campus": "University of Ghana",
                    "venue": assigned_venue,
                    "allocations": allocations,
                    "detail_url": "",
                    "confidence": confidence,
                }
            )

    return entries


def _dedupe(entries: list[dict]) -> list[dict]:
    seen = set()
    unique = []
    for entry in entries:
        key = (entry["course_code"], entry["exam_date"], entry["exam_time"])
        if key not in seen:
            seen.add(key)
            unique.append(entry)
    return unique


def crawl_and_match(
    index_number: str, course_codes: list[str], base_url: str
) -> list[dict]:
    """Fetch the generated schedule and filter it to the requested courses."""
    requested = []
    seen_codes = set()
    for course in course_codes:
        code = normalize_code(course)
        if code and code not in seen_codes:
            seen_codes.add(code)
            requested.append(code)

    if not requested:
        return []

    try:
        index_num = int(str(index_number).strip())
    except (TypeError, ValueError):
        index_num = None

    generate_url = _generate_url(base_url)
    html = _fetch_generated_page(generate_url, requested)
    entries = parse_generated_schedule(html, requested, index_num)
    entries = _dedupe(entries)

    present = {entry["course_code"] for entry in entries}
    missing = [code for code in requested if code not in present]

    # Cross-listed courses are exposed as one option such as BCMB316/BCMB306.
    # Querying only BCMB316 returns nothing, so retry missing codes with every
    # slash-separated option that contains them.
    if missing:
        options = _parse_options(html)
        extra_codes = []
        for code in missing:
            for value in options:
                normalized_value = normalize_code(value)
                if normalized_value == code:
                    continue
                if code in [normalize_code(part) for part in value.split("/")]:
                    extra_codes.append(value)
        extra_codes = list(dict.fromkeys(extra_codes))

        if extra_codes:
            extra_html = _fetch_generated_page(generate_url, extra_codes)
            entries.extend(parse_generated_schedule(extra_html, missing, index_num))
            entries = _dedupe(entries)

    return sort_entries(entries)
