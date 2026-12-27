<p align="center">
  <img src="cloudflare/public/pwa/icon-512.png" alt="Orchestra" width="140">
</p>

# Orchestra - UG Personal Examination Timetable Assistant

**Orchestra** turns the University of Ghana examination timetable into one clean,
personal schedule. Enter your student index number and registered course codes to
match your papers to the venue ranges published by the STS timetable app, or upload
the official timetable PDF and pull out your courses without an index number.

Built for the University of Ghana with its navy, gold and ivory palette.

## Features

- **STS timetable matching** — reads the current UG `/timetable/generate` schedule
  and matches your index number against the published venue ranges.
- **PDF timetable extraction** — upload the official PDF and choose the course codes
  you want to keep.
- **Chronological personal timetable** — dates and times are parsed, sorted and
  formatted consistently; papers with a TBA date stay at the end.
- **Next examination card** — automatically highlights the next upcoming paper
  when the timetable has a future date.
- **Print & PDF** — a clean one-page print stylesheet and a generated PDF download.
- **Local-first** — SQLite database, no external account or cloud service required.

## Quick start (Windows)

Double-click **`start.bat`**. It creates a virtual environment on first run, installs
the requirements, applies migrations and opens <http://127.0.0.1:8000/>.

### Manual setup

```powershell
git clone https://github.com/sedegah/Orchstra.git
cd Orchstra
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Then open **<http://127.0.0.1:8000/>**.

### Tests

```powershell
.\.venv\Scripts\python.exe manage.py test
```

## Configuration

Copy `.env.example` to `.env` if you need to override the defaults:

| Variable | Default | Purpose |
|---|---|---|
| `DEBUG` | `True` | Django debug mode. Set `False` outside local development. |
| `SECRET_KEY` | development fallback | Use a long random value in production. |
| `ALLOWED_HOSTS` | `*` | Comma-separated hostnames for a deployment. |
| `BASE_TIMETABLE_URL` | `https://sts.ug.edu.gh/timetable/all` | The STS timetable page; Orchestra derives `/timetable/generate` from it. |

## How the STS lookup works

1. The app requests the selected course codes from
   `https://sts.ug.edu.gh/timetable/generate?course_code[]=…`.
2. It reads the generated table (course, date, time, venue list) and extracts each
   venue's student-index range.
3. It selects the venue whose range contains your index number. If no range
   matches, the UI shows *“See venue list”* instead of guessing a venue.

Cross-listed codes (for example `BCMB316/BCMB306`) are handled by retrying the
missing code with the matching option from the generator page.

The STS site is protected by Cloudflare. If it challenges a request, the API returns
a clear message; the PDF upload mode remains available as a fallback.

## API

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health/` | Service health check |
| `POST` | `/api/timetable/generate/` | JSON: `index_number`, `course_codes` |
| `POST` | `/api/timetable/upload-pdf/` | Multipart: `pdf_file`, `course_codes` |
| `POST` | `/api/timetable/pdf/` | JSON: `index_number`, `entries` or `course_codes` |

## Project layout

```
manage.py
orchestra_project/     Django settings and URLs
timetable/             models, scraper, PDF parser/generator, views and tests
templates/index.html   single-page interface
requirements.txt
.env.example
start.bat
```

## A note on the data

Orchestra is a helper for students and is not an official University of Ghana
service. Always confirm examination dates, times and venues on the official STS
timetable or notice board.

