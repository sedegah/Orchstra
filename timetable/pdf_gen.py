"""Orchestra PDF generator using embedded Bricolage Grotesque TTF fonts."""
import io
from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONT_DIR = Path(__file__).resolve().parent / "data" / "fonts"
_FONTS_REGISTERED = False


def _ensure_fonts():
    global _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return
    reg_path = FONT_DIR / "BricolageGrotesque-Regular.ttf"
    bold_path = FONT_DIR / "BricolageGrotesque-Bold.ttf"
    if reg_path.is_file() and bold_path.is_file():
        pdfmetrics.registerFont(TTFont("Bricolage", str(reg_path)))
        pdfmetrics.registerFont(TTFont("Bricolage-Bold", str(bold_path)))
        pdfmetrics.registerFontFamily(
            "Bricolage",
            normal="Bricolage",
            bold="Bricolage-Bold",
            italic="Bricolage",
            boldItalic="Bricolage-Bold",
        )
        _FONTS_REGISTERED = True


def _parse_dt(entry: dict):
    date_s = str(entry.get("exam_date", "") or "").strip()
    time_s = str(entry.get("exam_time", "") or "12:00 AM").strip()
    for fmt in ("%a, %b %d, %Y %I:%M %p", "%a, %b %d, %Y", "%b %d, %Y %I:%M %p"):
        try:
            return datetime.strptime(f"{date_s} {time_s}" if "%I" in fmt else date_s, fmt)
        except Exception:
            continue
    return None


def _pick_next_exam(entries: list[dict]):
    now = datetime.now()
    for e in entries:
        dt = _parse_dt(e)
        if dt and dt >= now:
            diff_mins = int((dt - now).total_seconds() // 60)
            days, rem = divmod(diff_mins, 1440)
            hrs, mins = divmod(rem, 60)
            if days > 0:
                cd = f"In {days}d · {hrs}h"
            elif hrs > 0:
                cd = f"In {hrs}h · {mins}m"
            else:
                cd = f"In {max(1, mins)}m"
            return e, cd
    return (entries[0], "") if entries else (None, "")


def _wrap_width(text: str, font_name: str, font_size: float, max_width: float) -> list[str]:
    words = str(text or "-").split()
    if not words:
        return ["-"]
    lines = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + " " + w
        if pdfmetrics.stringWidth(cand, font_name, font_size) <= max_width:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines[:3]


def _format_gap(prev_dt, curr_dt) -> tuple[str, str] | None:
    if not prev_dt or not curr_dt:
        return None
    diff_mins = int(round((curr_dt - prev_dt).total_seconds() / 60.0))
    if diff_mins < 0:
        return None
    if diff_mins < 120:
        return (f"Overlap · {diff_mins}m apart" if diff_mins > 0 else "Same time overlap", "clash")
    days, rem = divmod(diff_mins, 1440)
    hrs, mins = divmod(rem, 60)
    if prev_dt.date() == curr_dt.date():
        lbl = f"{hrs}h {mins}m" if (hrs and mins) else (f"{hrs}h" if hrs else f"{mins}m")
        return (f"Same day · {lbl} later", "tight" if diff_mins < 210 else "")
    if days == 0:
        return (f"{hrs} hrs later", "")
    if days == 1 and hrs == 0:
        return ("1 day later", "")
    if hrs == 0:
        return (f"{days} days later", "")
    return (f"{days}d {hrs}h between papers", "")


def build_pdf(index_number: str, entries: list[dict]) -> bytes:
    """Build a crisp light-paper PDF matching the Orchestra results card screenshot using Bricolage Grotesque."""
    _ensure_fonts()
    F_REG = "Bricolage" if _FONTS_REGISTERED else "Helvetica"
    F_BOLD = "Bricolage-Bold" if _FONTS_REGISTERED else "Helvetica-Bold"

    PW, PH = A4  # 595.27 x 841.89 pt
    M = 32
    CW = PW - 2 * M
    now_str = datetime.now().strftime("%a, %b %d, %Y")

    BG = colors.HexColor("#F1F2F4")
    GRID = colors.HexColor("#E5E7EB")
    WHITE = colors.white
    DARK = colors.HexColor("#15171B")
    DARK_BOX = colors.HexColor("#1B1E24")
    DARK_LINE = colors.HexColor("#313640")
    INK = colors.HexColor("#14161A")
    INK2 = colors.HexColor("#2B3038")
    MUTED = colors.HexColor("#5E6572")
    ON_DARK_MUTED = colors.HexColor("#9DA5B2")
    CYAN = colors.HexColor("#2B7A8E")
    CYAN_BRIGHT = colors.HexColor("#3B93A9")
    CYAN_LIGHT = colors.HexColor("#8CD0E2")
    RULE = colors.HexColor("#E4E7EC")

    cols = [
        ("DATE",         M + 14,  90),
        ("TIME",         M + 104, 58),
        ("COURSE",       M + 162, 62),
        ("COURSE TITLE", M + 224, 168),
        ("VENUE / MODE", M + 392, CW - 404),
    ]

    def draw_bg_and_brand(c: canvas.Canvas, page_num: int, total_pages: int):
        # Light architectural paper + faint grid
        c.setFillColor(BG)
        c.rect(0, 0, PW, PH, fill=1, stroke=0)
        c.setStrokeColor(GRID)
        c.setLineWidth(0.4)
        gx = 0
        while gx <= PW:
            c.line(gx, 0, gx, PH)
            gx += 32
        gy = 0
        while gy <= PH:
            c.line(0, gy, PW, gy)
            gy += 32

        # Baton-through-O circular logo mark + title (matches site palette)
        lx, ly, lsz = M, PH - 52, 26
        lk = lsz / 512.0
        lcx, lcy = lx + lsz / 2.0, ly + lsz / 2.0
        c.setFillColor(DARK)
        c.circle(lcx, lcy, 256.0 * lk, fill=1, stroke=0)
        c.setStrokeColor(CYAN_LIGHT)
        c.setLineWidth(56.0 * lk)
        c.circle(lcx, lcy, 128.0 * lk, fill=0, stroke=1)
        # Cutout mask behind baton (flip Y from SVG 512 viewBox to PDF bottom-left origin)
        bx1, by1 = lx + 122.0 * lk, ly + (512.0 - 408.0) * lk
        bx2, by2 = lx + 404.0 * lk, ly + (512.0 - 92.0) * lk
        c.setLineCap(1)
        c.setStrokeColor(DARK)
        c.setLineWidth(72.0 * lk)
        c.line(bx1, by1, bx2, by2)
        # Off-white baton + knob
        c.setStrokeColor(colors.HexColor("#F0F2F5"))
        c.setLineWidth(30.0 * lk)
        c.line(bx1, by1, bx2, by2)
        c.setFillColor(colors.HexColor("#F0F2F5"))
        c.circle(bx1, by1, 30.0 * lk, fill=1, stroke=0)
        c.setLineCap(0)

        c.setFillColor(INK)
        c.setFont(F_BOLD, 14)
        c.drawString(M + 34, PH - 36, "Orchestra")
        c.setFillColor(MUTED)
        c.setFont(F_BOLD, 6.2)
        c.drawString(M + 34, PH - 47.5, "PERSONAL EXAM TIMETABLE")

        meta = f"{str(index_number)[:36]}  |  {now_str}"
        if total_pages > 1:
            meta += f"  |  {page_num}/{total_pages}"
        c.setFont(F_REG, 7.2)
        c.setFillColor(MUTED)
        c.drawRightString(PW - M, PH - 41, meta)

        # Quiet footer
        c.setFont(F_REG, 6.8)
        c.setFillColor(MUTED)
        c.drawString(M, 16, "Orchestra  |  Always confirm final dates, times, and venues on official notice boards.")

    def draw_next_card(c: canvas.Canvas, top_y: float, nxt: dict, countdown: str) -> float:
        card_h = 92
        cy = top_y - card_h
        # Solid polar-cyan offset shadow
        c.setFillColor(CYAN)
        c.roundRect(M + 4.5, cy - 4.5, CW, card_h, 11, fill=1, stroke=0)
        # Main dark rounded card
        c.setFillColor(DARK)
        c.setStrokeColor(INK)
        c.setLineWidth(1.0)
        c.roundRect(M, cy, CW, card_h, 11, fill=1, stroke=1)

        c.setFillColor(CYAN_LIGHT)
        c.setFont(F_BOLD, 6.6)
        c.drawString(M + 20, cy + card_h - 21, "NEXT EXAMINATION")

        c.setFillColor(WHITE)
        c.setFont(F_BOLD, 27)
        c.drawString(M + 20, cy + card_h - 54, str(nxt.get("course_code", "")))

        tl = str(nxt.get("course_title", "") or "")
        if pdfmetrics.stringWidth(tl, F_REG, 8.8) > 225:
            while len(tl) > 4 and pdfmetrics.stringWidth(tl + "...", F_REG, 8.8) > 225:
                tl = tl[:-1]
            tl = tl.rstrip() + "..."
        c.setFillColor(ON_DARK_MUTED)
        c.setFont(F_REG, 8.8)
        c.drawString(M + 20, cy + 16, tl)

        if countdown:
            bw = max(64, pdfmetrics.stringWidth(countdown, F_BOLD, 7.0) + 18)
            bx = M + CW - 20 - bw
            by = cy + card_h - 27
            c.setFillColor(CYAN_BRIGHT)
            c.roundRect(bx, by, bw, 17, 4, fill=1, stroke=0)
            c.setFillColor(INK)
            c.setFont(F_BOLD, 7.0)
            c.drawCentredString(bx + bw / 2.0, by + 5.6, countdown)

        box_y, box_h, gap = cy + 16, 37, 7
        w_date, w_time, w_venue = 88, 60, 122
        rx = M + CW - 20
        vx = rx - w_venue
        tx = vx - gap - w_time
        dx = tx - gap - w_date
        for bx, bw, lbl, val in [
            (dx, w_date, "DATE", str(nxt.get("exam_date", "-") or "-")[:18]),
            (tx, w_time, "TIME", str(nxt.get("exam_time", "-") or "-")[:10]),
            (vx, w_venue, "VENUE / MODE", str(nxt.get("venue", "TBD") or "TBD")),
        ]:
            c.setFillColor(DARK_BOX)
            c.setStrokeColor(DARK_LINE)
            c.setLineWidth(0.8)
            c.roundRect(bx, box_y, bw, box_h, 6, fill=1, stroke=1)
            c.setFillColor(CYAN_LIGHT)
            c.setFont(F_BOLD, 5.5)
            c.drawString(bx + 8, box_y + box_h - 12, lbl)
            disp = val
            while len(disp) > 4 and pdfmetrics.stringWidth(disp, F_BOLD, 7.5) > bw - 14:
                disp = disp[:-1]
            c.setFillColor(WHITE)
            c.setFont(F_BOLD, 7.5)
            c.drawString(bx + 8, box_y + 10, disp)

        return cy - 18

    # Measure rows (including subtle gap band between consecutive papers)
    row_records = []
    prev_dt = None
    for idx_e, e in enumerate(entries):
        curr_dt = _parse_dt(e)
        gap_info = _format_gap(prev_dt, curr_dt) if (idx_e > 0 and prev_dt and curr_dt) else None
        prev_dt = curr_dt
        t_lines = _wrap_width(e.get("course_title", "-"), F_REG, 7.8, cols[3][2] - 10)
        v_lines = _wrap_width(e.get("venue", "TBD"), F_BOLD, 7.4, cols[4][2] - 10)
        gap_h = 13 if gap_info else 0
        rh = max(30, max(len(t_lines), len(v_lines)) * 10.5 + 14) + gap_h
        row_records.append((e, t_lines, v_lines, rh, gap_info, gap_h))

    next_exam, countdown = _pick_next_exam(entries)
    header_h = 28
    bottom_limit = 42

    pages: list[list[tuple]] = []
    if not row_records:
        pages.append([])
    else:
        idx = 0
        first = True
        while idx < len(row_records):
            cur_y = ((PH - 68) - (110 if (first and next_exam) else 0)) - header_h
            bucket = []
            while idx < len(row_records):
                rh = row_records[idx][3]
                if bucket and cur_y - rh < bottom_limit:
                    break
                bucket.append(row_records[idx])
                cur_y -= rh
                idx += 1
            pages.append(bucket)
            first = False

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Orchestra Examination Timetable")

    total_pages = len(pages)
    for p_num, bucket in enumerate(pages, start=1):
        draw_bg_and_brand(c, p_num, total_pages)
        top_y = PH - 68
        if p_num == 1 and next_exam:
            top_y = draw_next_card(c, top_y, next_exam, countdown)

        body_h = sum(r[3] for r in bucket) if bucket else 44
        table_h = header_h + body_h
        table_bot = top_y - table_h

        # Solid dark offset shadow behind white table card
        c.setFillColor(INK)
        c.roundRect(M + 4.5, table_bot - 4.5, CW, table_h, 11, fill=1, stroke=0)

        # Clip content cleanly inside the rounded white card
        c.saveState()
        clip = c.beginPath()
        clip.roundRect(M, table_bot, CW, table_h, 11)
        c.clipPath(clip, stroke=0, fill=0)

        c.setFillColor(WHITE)
        c.rect(M, table_bot, CW, table_h, fill=1, stroke=0)
        c.setFillColor(DARK)
        c.rect(M, top_y - header_h, CW, header_h, fill=1, stroke=0)
        c.setFillColor(CYAN)
        c.rect(M, top_y - header_h - 1.5, CW, 2, fill=1, stroke=0)

        c.setFillColor(CYAN_LIGHT)
        c.setFont(F_BOLD, 6.4)
        for label, cx, _cw in cols:
            c.drawString(cx, top_y - 17.5, label)

        ry_top = top_y - header_h - 1.5
        if not bucket:
            c.setFillColor(MUTED)
            c.setFont(F_REG, 8.6)
            c.drawString(M + 14, ry_top - 25, "No matching examinations were found.")
        else:
            for r_i, (e, t_lines, v_lines, rh, gap_info, gap_h) in enumerate(bucket):
                entry_top = ry_top
                entry_h = rh
                if r_i > 0 and gap_info:
                    c.setStrokeColor(RULE)
                    c.setLineWidth(0.5)
                    c.setDash(2, 2)
                    c.line(M + 10, ry_top - 0.5, M + CW - 10, ry_top - 0.5)
                    c.setDash()
                    g_text, g_cls = gap_info
                    g_color = colors.HexColor("#B43838") if g_cls == "clash" else (
                        colors.HexColor("#9E6A1C") if g_cls == "tight" else MUTED
                    )
                    c.setFillColor(g_color)
                    c.setFont(F_BOLD, 5.7)
                    c.drawString(M + 14, ry_top - 9.2, f"v  {g_text}")
                    entry_top = ry_top - gap_h
                    entry_h = rh - gap_h
                elif r_i > 0:
                    c.setFillColor(RULE)
                    c.rect(M, ry_top, CW, 0.7, fill=1, stroke=0)

                mid_y = entry_top - entry_h / 2.0 - 2.6
                c.setFillColor(INK)
                c.setFont(F_BOLD, 7.9)
                c.drawString(cols[0][1], mid_y, str(e.get("exam_date", "-") or "-")[:18])
                c.setFillColor(CYAN)
                c.setFont(F_BOLD, 7.8)
                c.drawString(cols[1][1], mid_y, str(e.get("exam_time", "-") or "-")[:10])
                c.setFillColor(INK)
                c.setFont(F_BOLD, 8.0)
                c.drawString(cols[2][1], mid_y, str(e.get("course_code", "") or "")[:12])

                ty0 = entry_top - (entry_h - (len(t_lines) - 1) * 10.5) / 2.0 - 2.6
                c.setFillColor(INK2)
                c.setFont(F_REG, 7.8)
                for li, line in enumerate(t_lines):
                    c.drawString(cols[3][1], ty0 - li * 10.5, line)

                vy0 = entry_top - (entry_h - (len(v_lines) - 1) * 10.5) / 2.0 - 2.6
                c.setFillColor(INK)
                c.setFont(F_BOLD, 7.4)
                for li, line in enumerate(v_lines):
                    c.drawString(cols[4][1], vy0 - li * 10.5, line)

                ry_top -= rh
        c.restoreState()

        # Crisp outer border matching screenshot
        c.setStrokeColor(INK)
        c.setLineWidth(1.1)
        c.roundRect(M, table_bot, CW, table_h, 11, fill=0, stroke=1)

        c.showPage()

    c.save()
    return buf.getvalue()
