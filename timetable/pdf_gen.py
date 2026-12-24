import io
from datetime import datetime


def _esc(s: str) -> str:
    return (
        str(s or "")
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def _hex_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0)


def _rounded_rect_path(x: float, y: float, w: float, h: float, r: float) -> str:
    k = 0.55228475 * r
    return (
        f"{x + r:.2f} {y:.2f} m "
        f"{x + w - r:.2f} {y:.2f} l "
        f"{x + w - r + k:.2f} {y:.2f} {x + w:.2f} {y + r - k:.2f} {x + w:.2f} {y + r:.2f} c "
        f"{x + w:.2f} {y + h - r:.2f} l "
        f"{x + w:.2f} {y + h - r + k:.2f} {x + w - r + k:.2f} {y + h:.2f} {x + w - r:.2f} {y + h:.2f} c "
        f"{x + r:.2f} {y + h:.2f} l "
        f"{x + r - k:.2f} {y + h:.2f} {x:.2f} {y + h - r + k:.2f} {x:.2f} {y + h - r:.2f} c "
        f"{x:.2f} {y + r:.2f} l "
        f"{x:.2f} {y + r - k:.2f} {x + r - k:.2f} {y:.2f} {x + r:.2f} {y:.2f} c h\n"
    )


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


def _wrap_text(text: str, max_chars: int) -> list[str]:
    words = str(text or "").split()
    if not words:
        return ["-"]
    lines = []
    cur = words[0]
    for w in words[1:]:
        if len(cur) + 1 + len(w) <= max_chars:
            cur += " " + w
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines[:3]


def build_pdf(index_number: str, entries: list[dict]) -> bytes:
    """Build a crisp light-paper PDF matching the Orchestra results view screenshot."""
    now_str = datetime.now().strftime("%a, %b %d, %Y")
    PW, PH = 595, 842
    M = 32
    CW = PW - 2 * M  # 531 pt

    # Exact palette from the Orchestra light-mode screenshot
    BG = _hex_rgb("#F1F2F4")         # cool light architectural paper
    GRID = _hex_rgb("#E5E7EB")       # faint background grid lines
    WHITE = _hex_rgb("#FFFFFF")      # crisp white table surface
    DARK = _hex_rgb("#15171B")       # dark charcoal hero card & table header
    DARK_BOX = _hex_rgb("#1B1E24")   # subtle inner box inside hero card
    DARK_LINE = _hex_rgb("#313640")  # inner dark box border
    INK = _hex_rgb("#14161A")        # primary dark ink
    INK2 = _hex_rgb("#2B3038")       # secondary row title ink
    MUTED = _hex_rgb("#5E6572")      # muted label ink
    ON_DARK_MUTED = _hex_rgb("#9DA5B2")
    CYAN = _hex_rgb("#2B7A8E")       # polar slate-cyan shadow & accents
    CYAN_BRIGHT = _hex_rgb("#3B93A9")
    CYAN_LIGHT = _hex_rgb("#8CD0E2") # polar ice on dark card/header
    RULE = _hex_rgb("#E4E7EC")       # crisp subtle row divider

    def rg(rgb):
        return f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg\n"

    def RG(rgb):
        return f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG\n"

    def rect_f(x, y, w, h, rgb):
        return rg(rgb) + f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re f\n"

    def rrect_f(x, y, w, h, r, rgb):
        return rg(rgb) + _rounded_rect_path(x, y, w, h, r) + "f\n"

    def rrect_fs(x, y, w, h, r, fill_rgb, stroke_rgb, lw=1.0):
        return f"{lw:.2f} w " + rg(fill_rgb) + RG(stroke_rgb) + _rounded_rect_path(x, y, w, h, r) + "B\n"

    def rrect_s(x, y, w, h, r, stroke_rgb, lw=1.0):
        return f"{lw:.2f} w " + RG(stroke_rgb) + _rounded_rect_path(x, y, w, h, r) + "S\n"

    def txt(x, y, size, text, rgb=INK, font="F1"):
        return rg(rgb) + f"BT /{font} {size} Tf {x:.2f} {y:.2f} Td ({_esc(text)}) Tj ET\n"

    def draw_grid_bg():
        s = rect_f(0, 0, PW, PH, BG)
        s += f"0.4 w " + RG(GRID)
        gx = 0
        while gx <= PW:
            s += f"{gx} 0 m {gx} {PH} l S\n"
            gx += 32
        gy = 0
        while gy <= PH:
            s += f"0 {gy} m {PW} {gy} l S\n"
            gy += 32
        return s

    def draw_logo(x, y, sz=26):
        s = rrect_f(x, y, sz, sz, sz * 0.25, DARK)
        inset = sz * 0.27
        rs = sz - 2 * inset
        s += rrect_s(x + inset, y + inset, rs, rs, rs * 0.41, CYAN_LIGHT, sz * 0.115)
        return s

    def draw_top_brand(page_num: int, total_pages: int):
        s = draw_logo(M, PH - 52, 26)
        s += txt(M + 34, PH - 36, 13.5, "Orchestra", INK, font="F2")
        s += txt(M + 34, PH - 48, 6.2, "PERSONAL EXAM TIMETABLE", MUTED, font="F3")
        meta = f"{str(index_number)[:34]}  |  {now_str}"
        if total_pages > 1:
            meta += f"  |  {page_num}/{total_pages}"
        s += txt(PW - M - min(220, len(meta) * 3.85), PH - 41, 6.8, meta, MUTED, font="F3")
        return s

    def draw_next_exam_card(top_y: float, nxt: dict, countdown: str):
        card_h = 92
        cy = top_y - card_h
        # Solid polar-cyan offset shadow matching screenshot
        s = rrect_f(M + 4.5, cy - 4.5, CW, card_h, 11, CYAN)
        # Main dark rounded card
        s += rrect_fs(M, cy, CW, card_h, 11, DARK, INK, 1.0)
        # Left column: kicker, giant course code, title
        s += txt(M + 20, cy + card_h - 22, 6.5, "NEXT EXAMINATION", CYAN_LIGHT, font="F3")
        s += txt(M + 20, cy + card_h - 54, 26, str(nxt.get("course_code", "")), WHITE, font="F4")
        title_line = str(nxt.get("course_title", "") or "")
        if len(title_line) > 40:
            title_line = title_line[:38] + "..."
        s += txt(M + 20, cy + 16, 8.6, title_line, ON_DARK_MUTED, font="F1")

        # Countdown badge (top-right inside card)
        if countdown:
            bw = max(62, len(countdown) * 4.5 + 18)
            bx = M + CW - 20 - bw
            by = cy + card_h - 27
            s += rrect_f(bx, by, bw, 17, 4, CYAN_BRIGHT)
            s += txt(bx + 9, by + 5.8, 6.6, countdown.replace("·", "-"), INK, font="F4")

        # 3 right-side metadata inner dark boxes (DATE / TIME / VENUE)
        box_y = cy + 16
        box_h = 37
        w_date, w_time, w_venue = 88, 62, 112
        gap = 7
        rx = M + CW - 20
        vx = rx - w_venue
        tx = vx - gap - w_time
        dx = tx - gap - w_date

        for bx, bw, lbl, val in [
            (dx, w_date, "DATE", str(nxt.get("exam_date", "-") or "-")[:16]),
            (tx, w_time, "TIME", str(nxt.get("exam_time", "-") or "-")[:9]),
            (vx, w_venue, "VENUE / MODE", str(nxt.get("venue", "TBD") or "TBD")[:22]),
        ]:
            s += rrect_fs(bx, box_y, bw, box_h, 6, DARK_BOX, DARK_LINE, 0.8)
            s += txt(bx + 8, box_y + box_h - 12, 5.4, lbl, CYAN_LIGHT, font="F3")
            s += txt(bx + 8, box_y + 10, 7.3, val, WHITE, font="F2")
        return s, cy - 18

    # Measure rows for clean multi-page pagination
    row_records = []
    for e in entries:
        t_lines = _wrap_text(e.get("course_title", "-"), 36)
        v_lines = _wrap_text(e.get("venue", "TBD"), 26)
        rh = max(31, max(len(t_lines), len(v_lines)) * 10.5 + 16)
        row_records.append((e, t_lines, v_lines, rh))

    next_exam, countdown = _pick_next_exam(entries)
    p1_top_y = PH - 68
    p1_after_card_y = p1_top_y - (110 if next_exam else 0)
    header_h = 28
    bottom_limit = 42

    pages: list[list[tuple]] = []
    if not row_records:
        pages.append([])
    else:
        idx = 0
        first = True
        while idx < len(row_records):
            cur_y = (p1_after_card_y if first else (PH - 68)) - header_h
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

    total_pages = len(pages)
    cols = [
        (M + 14,  "DATE"),
        (M + 106, "TIME"),
        (M + 164, "COURSE"),
        (M + 224, "COURSE TITLE"),
        (M + 392, "VENUE / MODE"),
    ]

    page_streams: list[bytes] = []
    for p_num, bucket in enumerate(pages, start=1):
        s = draw_grid_bg()
        s += draw_top_brand(p_num, total_pages)
        top_y = PH - 68
        if p_num == 1 and next_exam:
            card_s, top_y = draw_next_exam_card(top_y, next_exam, countdown)
            s += card_s

        # Calculate exact table card height so rounded box + offset shadow wrap snugly!
        body_h = sum(r[3] for r in bucket) if bucket else 44
        table_h = header_h + body_h
        table_bot = top_y - table_h

        # Solid dark offset shadow behind white table card (matching screenshot!)
        s += rrect_f(M + 4.5, table_bot - 4.5, CW, table_h, 11, INK)
        # White rounded card base
        s += rrect_f(M, table_bot, CW, table_h, 11, WHITE)
        # Dark top header bar with rounded top corners
        s += rect_f(M, top_y - header_h, CW, header_h - 10, DARK)
        s += rrect_f(M, top_y - header_h + 10, CW, header_h - 10, 10, DARK)
        # Sharp polar cyan accent strip under header bar
        s += rect_f(M, top_y - header_h - 1.5, CW, 2, CYAN)

        # Header labels (monospace bold, polar cyan)
        for cx, label in cols:
            s += txt(cx, top_y - 17.5, 6.2, label, CYAN_LIGHT, font="F4")

        # Table rows
        ry_top = top_y - header_h - 1.5
        if not bucket:
            s += txt(M + 14, ry_top - 25, 8.5, "No matching examinations were found.", MUTED, font="F1")
        else:
            for r_i, (e, t_lines, v_lines, rh) in enumerate(bucket):
                if r_i > 0:
                    s += rect_f(M + 1, ry_top, CW - 2, 0.6, RULE)
                mid_y = ry_top - (rh / 2.0) - 2.5
                s += txt(cols[0][0], mid_y, 7.6, str(e.get("exam_date", "-") or "-")[:18], INK, font="F2")
                s += txt(cols[1][0], mid_y, 7.4, str(e.get("exam_time", "-") or "-")[:9], CYAN, font="F3")
                s += txt(cols[2][0], mid_y, 7.7, str(e.get("course_code", "") or "")[:11], INK, font="F4")

                ty0 = ry_top - (rh - (len(t_lines) - 1) * 10.5) / 2.0 - 2.5
                for li, line in enumerate(t_lines):
                    s += txt(cols[3][0], ty0 - li * 10.5, 7.5, line, INK2, font="F1")

                vy0 = ry_top - (rh - (len(v_lines) - 1) * 10.5) / 2.0 - 2.5
                for li, line in enumerate(v_lines):
                    s += txt(cols[4][0], vy0 - li * 10.5, 7.3, line, INK, font="F2")

                ry_top -= rh

        # Outer crisp dark border around whole table card
        s += rrect_s(M, table_bot, CW, table_h, 11, INK, 1.1)

        # Quiet minimal footer
        s += txt(M, 16, 6.8, "Orchestra  |  Always confirm final dates, times, and venues on official notice boards.", MUTED, font="F1")
        page_streams.append(s.encode("latin-1", errors="replace"))

    # Assemble PDF 1.4 with Helvetica (F1), Helvetica-Bold (F2), Courier (F3), Courier-Bold (F4)
    out = io.BytesIO()
    offsets: dict[int, int] = {}

    def write(raw: str):
        out.write(raw.encode("latin-1", errors="replace"))

    write("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    page_obj_ids = [7 + i * 2 for i in range(total_pages)]
    total_objs = 6 + total_pages * 2

    offsets[1] = out.tell()
    write("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    offsets[2] = out.tell()
    write(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {total_pages} >>\nendobj\n")
    offsets[3] = out.tell()
    write("3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    offsets[4] = out.tell()
    write("4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n")
    offsets[5] = out.tell()
    write("5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n")
    offsets[6] = out.tell()
    write("6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>\nendobj\n")

    for i, cb in enumerate(page_streams):
        p_id = 7 + i * 2
        c_id = p_id + 1
        offsets[p_id] = out.tell()
        write(
            f"{p_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PW} {PH}] "
            f"/Contents {c_id} 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R /F4 6 0 R >> >> >>\n"
            f"endobj\n"
        )
        offsets[c_id] = out.tell()
        write(f"{c_id} 0 obj\n<< /Length {len(cb)} >>\nstream\n")
        out.write(cb)
        write("\nendstream\nendobj\n")

    xref_pos = out.tell()
    write(f"xref\n0 {total_objs + 1}\n0000000000 65535 f \n")
    for obj_id in range(1, total_objs + 1):
        write(f"{offsets[obj_id]:010d} 00000 n \n")
    write(f"trailer\n<< /Size {total_objs + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n")
    return out.getvalue()
