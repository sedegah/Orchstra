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
    # Cubic bezier approximation constant for quarter circle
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


def build_pdf(index_number: str, entries: list[dict]) -> bytes:
    """Dark Slate & Electric Indigo PDF matching the Orchestra UI."""
    now = datetime.now().strftime("%a, %b %d, %Y")
    PW, PH = 595, 842
    MARGIN = 36
    CONTENT_W = PW - 2 * MARGIN
    ROW_H = 26

    # Orchestra Graphite & Polar Cyan palette
    BG = _hex_rgb("#121316")         # matte tungsten graphite
    HEADER_BG = _hex_rgb("#15171B")  # deep header slate
    CARD = _hex_rgb("#191B20")       # brushed gunmetal card
    ROW_ALT = _hex_rgb("#1E2128")    # subtle alternating row
    BORDER = _hex_rgb("#292D36")     # hairline rule
    INDIGO = _hex_rgb("#7CC4D8")     # polar cyan accent
    PERI = _hex_rgb("#98D4E4")       # ice highlight
    INK = _hex_rgb("#F0F2F5")        # primary silver-white text
    INK2 = _hex_rgb("#CFD5DE")       # secondary text
    MUTED = _hex_rgb("#848C99")      # muted label text
    LOGO_BG = _hex_rgb("#1E2128")

    def set_rg(rgb):
        return f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} rg\n"

    def set_RG(rgb):
        return f"{rgb[0]:.3f} {rgb[1]:.3f} {rgb[2]:.3f} RG\n"

    def rect_fill(x, y, w, h, rgb):
        return set_rg(rgb) + f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re f\n"

    def rect_stroke(x, y, w, h, rgb, lw=0.75):
        return f"{lw:.2f} w " + set_RG(rgb) + f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re S\n"

    def txt(x, y, size, text, rgb=INK, bold=False):
        font = "F2" if bold else "F1"
        return set_rg(rgb) + f"BT /{font} {size} Tf {x:.2f} {y:.2f} Td ({_esc(text)}) Tj ET\n"

    def draw_logo(x, y, sz=32):
        s = set_rg(LOGO_BG) + _rounded_rect_path(x, y, sz, sz, sz * 0.25) + "f\n"
        s += "0.8 w " + set_RG(BORDER) + _rounded_rect_path(x, y, sz, sz, sz * 0.25) + "S\n"
        inset = sz * 0.27
        ring_sz = sz - 2 * inset
        s += f"{sz * 0.115:.2f} w " + set_RG(PERI) + _rounded_rect_path(x + inset, y + inset, ring_sz, ring_sz, ring_sz * 0.41) + "S\n"
        return s

    def draw_page_chrome(page_num: int, total_pages: int) -> tuple[str, float]:
        c = ""
        # Background canvas
        c += rect_fill(0, 0, PW, PH, BG)

        # Header band + indigo hairline
        c += rect_fill(0, PH - 80, PW, 80, HEADER_BG)
        c += rect_fill(0, PH - 83, PW, 3, INDIGO)

        # Geometric "O" monogram + brand title
        c += draw_logo(MARGIN, PH - 56, 32)
        c += txt(MARGIN + 42, PH - 38, 19, "ORCHESTRA", INK, bold=True)
        c += txt(MARGIN + 42, PH - 54, 8.5, "Personal Examination Timetable", PERI)

        # Right-side date / page tag
        c += txt(PW - MARGIN - 130, PH - 36, 8, f"Generated: {now}", MUTED)
        if total_pages > 1:
            c += txt(PW - MARGIN - 130, PH - 51, 8, f"Page {page_num} of {total_pages}", PERI, bold=True)

        y = PH - 102
        if page_num == 1:
            # Summary meta card
            c += set_rg(CARD) + _rounded_rect_path(MARGIN, y - 34, CONTENT_W, 38, 8) + "f\n"
            c += "0.8 w " + set_RG(BORDER) + _rounded_rect_path(MARGIN, y - 34, CONTENT_W, 38, 8) + "S\n"
            c += txt(MARGIN + 14, y - 14, 6.5, "STUDENT / SOURCE", PERI, bold=True)
            c += txt(MARGIN + 14, y - 27, 9.5, str(index_number)[:42], INK, bold=True)
            c += txt(MARGIN + 360, y - 14, 6.5, "TOTAL EXAMS", PERI, bold=True)
            c += txt(MARGIN + 360, y - 27, 9.5, str(len(entries)), INK, bold=True)
            y -= 54

        # Table header bar
        c += rect_fill(MARGIN, y - 20, CONTENT_W, 22, HEADER_BG)
        c += rect_fill(MARGIN, y - 21, CONTENT_W, 1.5, INDIGO)
        cols = [
            (MARGIN + 8,   "DATE"),
            (MARGIN + 102, "TIME"),
            (MARGIN + 168, "COURSE"),
            (MARGIN + 236, "COURSE TITLE"),
            (MARGIN + 392, "VENUE / MODE"),
        ]
        for cx, label in cols:
            c += txt(cx, y - 13, 6.8, label, PERI, bold=True)

        # Footer band
        c += rect_fill(0, 0, PW, 30, HEADER_BG)
        c += rect_fill(0, 30, PW, 1, BORDER)
        c += txt(MARGIN, 12, 7.2, "Orchestra  |  Always confirm final dates, times, and venues on official notice boards.", MUTED)

        return c, y - 22

    # Paginate cleanly
    first_page_cap = max(1, int((PH - 178 - 44) // ROW_H))
    next_page_cap = max(1, int((PH - 124 - 44) // ROW_H))
    pages: list[list[dict]] = []
    if not entries:
        pages.append([])
    else:
        pages.append(entries[:first_page_cap])
        rem = entries[first_page_cap:]
        while rem:
            pages.append(rem[:next_page_cap])
            rem = rem[next_page_cap:]

    total_pages = len(pages)
    page_streams: list[bytes] = []
    for p_idx, chunk in enumerate(pages, start=1):
        stream, y = draw_page_chrome(p_idx, total_pages)
        if not chunk:
            stream += rect_fill(MARGIN, y - 36, CONTENT_W, 36, CARD)
            stream += txt(MARGIN + 16, y - 22, 9, "No matching examinations were found.", MUTED)
        for i, e in enumerate(chunk):
            fill = CARD if i % 2 == 0 else ROW_ALT
            stream += rect_fill(MARGIN, y - ROW_H, CONTENT_W, ROW_H, fill)
            stream += rect_fill(MARGIN, y - ROW_H, CONTENT_W, 0.5, BORDER)
            ry = y - 16
            title = str(e.get("course_title", "") or "-")
            if len(title) > 29:
                title = title[:27] + "..."
            venue = str(e.get("venue", "") or "TBD")
            if len(venue) > 27:
                venue = venue[:25] + "..."
            stream += txt(MARGIN + 8,   ry, 7.6, str(e.get("exam_date", "-") or "-")[:18], INK)
            stream += txt(MARGIN + 102, ry, 7.6, str(e.get("exam_time", "-") or "-")[:10], PERI, bold=True)
            stream += txt(MARGIN + 168, ry, 7.8, str(e.get("course_code", "") or "")[:11], INK, bold=True)
            stream += txt(MARGIN + 236, ry, 7.3, title, INK2)
            stream += txt(MARGIN + 392, ry, 7.2, venue, MUTED)
            y -= ROW_H
        page_streams.append(stream.encode("latin-1", errors="replace"))

    # Assemble multi-page PDF 1.4
    out = io.BytesIO()
    offsets: dict[int, int] = {}

    def write(raw: str):
        out.write(raw.encode("latin-1", errors="replace"))

    write("%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")

    # Fixed objects: 1=Catalog, 2=Pages, 3=Font F1, 4=Font F2
    # Per page: page_obj, content_obj
    page_obj_ids = [5 + i * 2 for i in range(total_pages)]
    total_objs = 4 + total_pages * 2

    offsets[1] = out.tell()
    write("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")

    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    offsets[2] = out.tell()
    write(f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {total_pages} >>\nendobj\n")

    offsets[3] = out.tell()
    write("3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    offsets[4] = out.tell()
    write("4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n")

    for i, cb in enumerate(page_streams):
        p_id = 5 + i * 2
        c_id = p_id + 1
        offsets[p_id] = out.tell()
        write(
            f"{p_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PW} {PH}] "
            f"/Contents {c_id} 0 R /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>\n"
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
