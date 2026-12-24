"""Build cloudflare/public/index.html from templates/index.html (single source of truth).

Usage:
    python scripts/build_cloudflare.py
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "templates" / "index.html"
DST = ROOT / "cloudflare" / "public" / "index.html"

html = SRC.read_text(encoding="utf-8")
ga_id = os.environ.get("GA_MEASUREMENT_ID", "").strip()
html = html.replace("{{ ga_measurement_id|default:'' }}", ga_id)

CLIENT_JS = r"""
<script src="https://cdn.jsdelivr.net/npm/jspdf@2.5.2/dist/jspdf.umd.min.js" defer></script>
<script>
  var _cfPublishedData = null;
  var _cfPublishedPromise = null;
  function getCfPublishedTimetable() {
    if (_cfPublishedData) return Promise.resolve(_cfPublishedData);
    if (_cfPublishedPromise) return _cfPublishedPromise;
    _cfPublishedPromise = fetch("/timetable.json").then(function (r) {
      if (!r.ok) throw new Error("Timetable data unavailable (" + r.status + ").");
      return r.json();
    }).then(function (data) {
      _cfPublishedData = data;
      return data;
    });
    return _cfPublishedPromise;
  }

  var _bricolageFontsPromise = null;
  function _arrayBufferToBase64(buf) {
    var bytes = new Uint8Array(buf);
    var chunk = 0x8000;
    var parts = [];
    for (var i = 0; i < bytes.length; i += chunk) {
      parts.push(String.fromCharCode.apply(null, bytes.subarray(i, i + chunk)));
    }
    return btoa(parts.join(""));
  }
  function loadBricolageFonts() {
    if (_bricolageFontsPromise) return _bricolageFontsPromise;
    _bricolageFontsPromise = Promise.all([
      fetch("/fonts/BricolageGrotesque-Regular.ttf").then(function (r) { if (!r.ok) throw new Error("font"); return r.arrayBuffer(); }),
      fetch("/fonts/BricolageGrotesque-Bold.ttf").then(function (r) { if (!r.ok) throw new Error("font"); return r.arrayBuffer(); })
    ]).then(function (arr) {
      return { regular: _arrayBufferToBase64(arr[0]), bold: _arrayBufferToBase64(arr[1]) };
    });
    return _bricolageFontsPromise;
  }

  function _pdfGapLabel(prevDt, currDt) {
    if (!prevDt || !currDt) return null;
    var diffMins = Math.round((currDt - prevDt) / 60000);
    if (diffMins < 0) return null;
    if (diffMins < 120) return { text: diffMins === 0 ? "Same time overlap" : ("Overlap - " + diffMins + "m apart"), cls: "clash" };
    var days = Math.floor(diffMins / 1440);
    var hrs = Math.floor((diffMins % 1440) / 60);
    var mins = diffMins % 60;
    if (sameCalendarDay(prevDt, currDt)) {
      var lbl = hrs > 0 ? (hrs + "h" + (mins ? " " + mins + "m" : "")) : (mins + "m");
      return { text: "Same day - " + lbl + " later", cls: diffMins < 210 ? "tight" : "" };
    }
    if (days === 0) return { text: hrs + " hrs later", cls: "" };
    if (days === 1 && hrs === 0) return { text: "1 day later", cls: "" };
    if (hrs === 0) return { text: days + " days later", cls: "" };
    return { text: days + "d " + hrs + "h between papers", cls: "" };
  }

  async function buildClientPdf(title, entries) {
    if (!window.jspdf || !window.jspdf.jsPDF) {
      window.print();
      return null;
    }
    var doc = new window.jspdf.jsPDF({ unit: "pt", format: "a4" });
    var F = "helvetica";
    try {
      var fonts = await loadBricolageFonts();
      doc.addFileToVFS("BricolageGrotesque-Regular.ttf", fonts.regular);
      doc.addFont("BricolageGrotesque-Regular.ttf", "Bricolage", "normal");
      doc.addFileToVFS("BricolageGrotesque-Bold.ttf", fonts.bold);
      doc.addFont("BricolageGrotesque-Bold.ttf", "Bricolage", "bold");
      F = "Bricolage";
    } catch (err) {
      throw new Error("Could not load Bricolage Grotesque font for PDF.");
    }
    doc.setFont(F, "normal");

    var pw = doc.internal.pageSize.getWidth();
    var ph = doc.internal.pageSize.getHeight();
    var m = 32;
    var cw = pw - m * 2;
    var nowStr = new Date().toLocaleDateString(undefined, { weekday: "short", year: "numeric", month: "short", day: "numeric" });

    var cols = [
      { label: "DATE", x: m + 14, w: 90 },
      { label: "TIME", x: m + 104, w: 58 },
      { label: "COURSE", x: m + 162, w: 62 },
      { label: "COURSE TITLE", x: m + 224, w: 168 },
      { label: "VENUE / MODE", x: m + 392, w: cw - 404 }
    ];

    function drawBgAndBrand(pageNum, totalPages) {
      doc.setFillColor(241, 242, 244);
      doc.rect(0, 0, pw, ph, "F");
      doc.setDrawColor(229, 231, 235);
      doc.setLineWidth(0.4);
      for (var gx = 0; gx <= pw; gx += 32) doc.line(gx, 0, gx, ph);
      for (var gy = 0; gy <= ph; gy += 32) doc.line(0, gy, pw, gy);

      var lx = m, ly = 26, lsz = 26, lk = lsz / 512;
      doc.setFillColor(21, 23, 27);
      doc.circle(lx + lsz / 2, ly + lsz / 2, 256 * lk, "F");
      doc.setDrawColor(124, 196, 216);
      doc.setLineWidth(56 * lk);
      doc.circle(lx + lsz / 2, ly + lsz / 2, 128 * lk, "S");
      var bx1 = lx + 122 * lk, by1 = ly + 408 * lk, bx2 = lx + 404 * lk, by2 = ly + 92 * lk;
      doc.setLineCap("round");
      doc.setDrawColor(21, 23, 27);
      doc.setLineWidth(72 * lk);
      doc.line(bx1, by1, bx2, by2);
      doc.setDrawColor(240, 242, 245);
      doc.setLineWidth(30 * lk);
      doc.line(bx1, by1, bx2, by2);
      doc.setFillColor(240, 242, 245);
      doc.circle(bx1, by1, 30 * lk, "F");
      doc.setLineCap("butt");

      doc.setFont(F, "bold");
      doc.setFontSize(13.5);
      doc.setTextColor(20, 22, 26);
      doc.text("Orchestra", m + 34, 38);
      doc.setFontSize(6.2);
      doc.setTextColor(94, 101, 114);
      doc.text("PERSONAL EXAM TIMETABLE", m + 34, 48);

      var meta = String(title || "Timetable").slice(0, 32) + "  |  " + nowStr + (totalPages > 1 ? "  |  " + pageNum + "/" + totalPages : "");
      doc.setFont(F, "normal");
      doc.setFontSize(7.0);
      doc.text(meta, pw - m, 41, { align: "right" });

      doc.setFont(F, "normal");
      doc.setFontSize(6.8);
      doc.setTextColor(94, 101, 114);
      doc.text("Orchestra  |  Always confirm final dates, times, and venues on official notice boards.", m, ph - 16);
    }

    function pickNext() {
      var now = new Date();
      for (var i = 0; i < entries.length; i++) {
        var dt = parseExamDateObj(entries[i]);
        if (dt && dt >= now) {
          var diffMins = Math.floor((dt - now) / 60000);
          var d = Math.floor(diffMins / 1440);
          var h = Math.floor((diffMins % 1440) / 60);
          var mm = diffMins % 60;
          var cd = d > 0 ? ("In " + d + "d - " + h + "h") : (h > 0 ? ("In " + h + "h - " + mm + "m") : ("In " + Math.max(1, mm) + "m"));
          return { entry: entries[i], cd: cd };
        }
      }
      return entries.length ? { entry: entries[0], cd: "" } : null;
    }

    function drawNextCard(y, nextInfo) {
      var ch = 92;
      doc.setFillColor(43, 122, 142);
      doc.roundedRect(m + 4.5, y + 4.5, cw, ch, 11, 11, "F");
      doc.setFillColor(21, 23, 27);
      doc.setDrawColor(20, 22, 26);
      doc.setLineWidth(1);
      doc.roundedRect(m, y, cw, ch, 11, 11, "FD");

      var e = nextInfo.entry;
      doc.setFont(F, "bold");
      doc.setFontSize(6.6);
      doc.setTextColor(140, 208, 226);
      doc.text("NEXT EXAMINATION", m + 20, y + 22);

      doc.setFontSize(26);
      doc.setTextColor(255, 255, 255);
      doc.text(String(e.course_code || ""), m + 20, y + 54);

      doc.setFont(F, "normal");
      doc.setFontSize(8.8);
      doc.setTextColor(157, 165, 178);
      var tl = String(e.course_title || "");
      if (tl.length > 42) tl = tl.slice(0, 40) + "...";
      doc.text(tl, m + 20, y + 74);

      if (nextInfo.cd) {
        var bw = Math.max(62, nextInfo.cd.length * 4.5 + 18);
        doc.setFillColor(59, 147, 169);
        doc.roundedRect(m + cw - 20 - bw, y + 11, bw, 17, 4, 4, "F");
        doc.setFont(F, "bold");
        doc.setFontSize(6.8);
        doc.setTextColor(20, 22, 26);
        doc.text(nextInfo.cd, m + cw - 20 - bw / 2, y + 22, { align: "center" });
      }

      var boxY = y + 39, boxH = 37, gap = 7;
      var wD = 88, wT = 62, wV = 116;
      var vx = m + cw - 20 - wV;
      var tx = vx - gap - wT;
      var dx = tx - gap - wD;
      [
        [dx, wD, "DATE", String(e.exam_date || "-").slice(0, 16)],
        [tx, wT, "TIME", String(e.exam_time || "-").slice(0, 9)],
        [vx, wV, "VENUE / MODE", String(e.venue || "TBD").slice(0, 22)]
      ].forEach(function (b) {
        doc.setFillColor(27, 30, 36);
        doc.setDrawColor(49, 54, 64);
        doc.setLineWidth(0.8);
        doc.roundedRect(b[0], boxY, b[1], boxH, 6, 6, "FD");
        doc.setFont(F, "bold");
        doc.setFontSize(5.5);
        doc.setTextColor(140, 208, 226);
        doc.text(b[2], b[0] + 8, boxY + 12);
        doc.setFontSize(7.4);
        doc.setTextColor(255, 255, 255);
        doc.text(b[3], b[0] + 8, boxY + 27);
      });

      return y + ch + 18;
    }

    doc.setFont(F, "normal");
    doc.setFontSize(7.6);
    var prevDt = null;
    var measured = entries.map(function (e, idx) {
      var currDt = parseExamDateObj(e);
      var gap = (idx > 0 && prevDt && currDt) ? _pdfGapLabel(prevDt, currDt) : null;
      prevDt = currDt;
      var gapH = gap ? 13 : 0;
      var tl = doc.splitTextToSize(String(e.course_title || "-"), cols[3].w - 10).slice(0, 3);
      var vl = doc.splitTextToSize(String(e.venue || "TBD"), cols[4].w - 8).slice(0, 3);
      var rh = Math.max(30, Math.max(tl.length, vl.length) * 10.5 + 14) + gapH;
      return { e: e, tl: tl, vl: vl, rh: rh, gap: gap, gapH: gapH };
    });

    var nextInfo = pickNext();
    var headerH = 28;
    var bottomLimit = ph - 42;
    var pages = [];
    if (!measured.length) {
      pages.push([]);
    } else {
      var idx = 0, first = true;
      while (idx < measured.length) {
        var curY = (first ? (68 + (nextInfo ? 110 : 0)) : 68) + headerH;
        var bucket = [];
        while (idx < measured.length) {
          var rh = measured[idx].rh;
          if (bucket.length && curY + rh > bottomLimit) break;
          bucket.push(measured[idx]);
          curY += rh;
          idx++;
        }
        pages.push(bucket);
        first = false;
      }
    }

    pages.forEach(function (bucket, pIdx) {
      if (pIdx > 0) doc.addPage();
      drawBgAndBrand(pIdx + 1, pages.length);
      var y = 68;
      if (pIdx === 0 && nextInfo) y = drawNextCard(y, nextInfo);

      var bodyH = bucket.length ? bucket.reduce(function (acc, r) { return acc + r.rh; }, 0) : 44;
      var tableH = headerH + bodyH;

      doc.setFillColor(20, 22, 26);
      doc.roundedRect(m + 4.5, y + 4.5, cw, tableH, 11, 11, "F");
      doc.setFillColor(255, 255, 255);
      doc.roundedRect(m, y, cw, tableH, 11, 11, "F");

      doc.setFillColor(21, 23, 27);
      doc.roundedRect(m, y, cw, headerH, 10, 10, "F");
      doc.rect(m, y + headerH - 10, cw, 10, "F");
      doc.setFillColor(43, 122, 142);
      doc.rect(m, y + headerH, cw, 2, "F");

      doc.setFont(F, "bold");
      doc.setFontSize(6.4);
      doc.setTextColor(140, 208, 226);
      cols.forEach(function (c) { doc.text(c.label, c.x, y + 17); });

      var ry = y + headerH + 2;
      if (!bucket.length) {
        doc.setFont(F, "normal");
        doc.setFontSize(8.5);
        doc.setTextColor(94, 101, 114);
        doc.text("No matching examinations were found.", m + 14, ry + 24);
      } else {
        bucket.forEach(function (r, rIdx) {
          var entryY = ry;
          var entryH = r.rh;
          if (rIdx > 0 && r.gap) {
            doc.setDrawColor(220, 224, 230);
            doc.setLineWidth(0.5);
            doc.setLineDashPattern([2, 2], 0);
            doc.line(m + 10, ry, m + cw - 10, ry);
            doc.setLineDashPattern([], 0);
            if (r.gap.cls === "clash") doc.setTextColor(180, 56, 56);
            else if (r.gap.cls === "tight") doc.setTextColor(158, 106, 28);
            else doc.setTextColor(94, 101, 114);
            doc.setFont(F, "bold");
            doc.setFontSize(5.7);
            doc.text("v  " + r.gap.text, m + 14, ry + 9);
            entryY = ry + r.gapH;
            entryH = r.rh - r.gapH;
          } else if (rIdx > 0) {
            doc.setFillColor(228, 231, 236);
            doc.rect(m + 1, ry, cw - 2, 0.6, "F");
          }
          var midY = entryY + entryH / 2 + 2.5;
          doc.setFont(F, "bold");
          doc.setFontSize(7.8);
          doc.setTextColor(20, 22, 26);
          doc.text(String(r.e.exam_date || "-").slice(0, 18), cols[0].x, midY);
          doc.setFontSize(7.6);
          doc.setTextColor(43, 122, 142);
          doc.text(String(r.e.exam_time || "-").slice(0, 9), cols[1].x, midY);
          doc.setFontSize(7.9);
          doc.setTextColor(20, 22, 26);
          doc.text(String(r.e.course_code || "").slice(0, 11), cols[2].x, midY);

          var ty0 = entryY + (entryH - (r.tl.length - 1) * 10.5) / 2 + 2.5;
          doc.setFont(F, "normal");
          doc.setFontSize(7.6);
          doc.setTextColor(43, 48, 56);
          r.tl.forEach(function (line, li) { doc.text(line, cols[3].x, ty0 + li * 10.5); });

          var vy0 = entryY + (entryH - (r.vl.length - 1) * 10.5) / 2 + 2.5;
          doc.setFont(F, "bold");
          doc.setFontSize(7.4);
          doc.setTextColor(20, 22, 26);
          r.vl.forEach(function (line, li) { doc.text(line, cols[4].x, vy0 + li * 10.5); });
          ry += r.rh;
        });
      }

      doc.setDrawColor(20, 22, 26);
      doc.setLineWidth(1.1);
      doc.roundedRect(m, y, cw, tableH, 11, 11, "S");
    });

    return doc;
  }
</script>
"""

html = html.replace("\n<script>\n  var currentMode =", CLIENT_JS + "\n<script>\n  var currentMode =", 1)

old_meta = """      var res = await fetch("/api/timetable/published/");
      var payload = await readJson(res);
      if (!res.ok || !payload.available) {
        label.textContent = "No timetable published yet";
        return;
      }"""
new_meta = """      var payload = await getCfPublishedTimetable();"""
assert old_meta in html, "old_meta not found"
html = html.replace(old_meta, new_meta, 1)

old_lookup = """    try {
      var pubRes = await fetch("/api/timetable/lookup/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ course_codes: courses })
      });
      var pubData = await readJson(pubRes);
      if (!pubRes.ok) { showErr(pubData.error || "Lookup error (" + pubRes.status + ")."); return; }
      lastPay = { index_number: pubData.title || publishedTitle, entries: pubData.entries };
      lastEntries = pubData.entries || [];
      window.orchestraTrack("timetable_generated", { mode: "published", course_count: courses.length, exam_count: lastEntries.length });
      show(pubData.source || publishedTitle, pubData);
    } catch (err) {"""
new_lookup = """    try {
      var payload = await getCfPublishedTimetable();
      var wanted = new Set(courses.map(norm));
      var matched = (payload.entries || []).filter(function (e) { return wanted.has(norm(e.course_code)); });
      var pubData = { index_number: payload.title || publishedTitle, source: payload.title || publishedTitle, total: matched.length, entries: matched };
      lastPay = { index_number: pubData.title || publishedTitle, entries: matched };
      lastEntries = matched;
      window.orchestraTrack("timetable_generated", { mode: "published", course_count: courses.length, exam_count: matched.length });
      show(pubData.source || publishedTitle, pubData);
    } catch (err) {"""
assert old_lookup in html, "old_lookup not found"
html = html.replace(old_lookup, new_lookup, 1)

old_sts = """        var response = await fetch("/api/timetable/generate/", {"""
new_sts = """        var response = await fetch("https://orchstra.onrender.com/api/timetable/generate/", {"""
assert old_sts in html, "old_sts not found"
html = html.replace(old_sts, new_sts, 1)

old_dl = """    try {
      var response = await fetch("/api/timetable/pdf/", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          index_number: (lastPay && lastPay.index_number) ? lastPay.index_number : "PDF Timetable",
          entries: lastEntries,
          course_codes: courses
        })
      });
      if (!response.ok) {
        var errorData = await readJson(response);
        throw new Error(errorData.error || "Could not generate the PDF.");
      }
      var blob = await response.blob();
      var url = URL.createObjectURL(blob);
      var anchor = document.createElement("a");
      anchor.href = url;
      var rawId = (lastPay && lastPay.index_number) ? String(lastPay.index_number).trim() : "";
      var dlName = "Orchestra Exam Timetable.pdf";
      if (/^\\d{5,20}$/.test(rawId)) {
        dlName = "Orchestra Timetable " + rawId + ".pdf";
      } else if (rawId && !/(timetable|provisional|official|published|offline)/i.test(rawId)) {
        var cl = rawId.replace(/[^A-Za-z0-9]+/g, " ").replace(/\\s+/g, " ").trim().slice(0, 36).trim();
        if (cl) dlName = "Orchestra Timetable " + cl + ".pdf";
      } else {
        for (var yi = 0; yi < lastEntries.length; yi++) {
          var ym = String((lastEntries[yi] && lastEntries[yi].exam_date) || "").match(/\\b(20\\d{2})\\b/);
          if (ym) { dlName = "Orchestra Exam Timetable " + ym[1] + ".pdf"; break; }
        }
      }
      anchor.download = dlName;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      window.orchestraTrack("pdf_downloaded", { mode: currentMode, exam_count: lastEntries.length });
    } catch (err) {"""
new_dl = """    try {
      var title = (lastPay && lastPay.index_number) ? lastPay.index_number : publishedTitle;
      var doc = await buildClientPdf(title, lastEntries);
      if (doc) {
        var rawId = (lastPay && lastPay.index_number) ? String(lastPay.index_number).trim() : "";
        var pdfName = "Orchestra Exam Timetable.pdf";
        if (/^\\d{5,20}$/.test(rawId)) {
          pdfName = "Orchestra Timetable " + rawId + ".pdf";
        } else {
          for (var yi = 0; yi < lastEntries.length; yi++) {
            var ym = String((lastEntries[yi] && lastEntries[yi].exam_date) || "").match(/\\b(20\\d{2})\\b/);
            if (ym) { pdfName = "Orchestra Exam Timetable " + ym[1] + ".pdf"; break; }
          }
        }
        doc.save(pdfName);
        window.orchestraTrack("pdf_downloaded", { mode: currentMode, exam_count: lastEntries.length });
      }
    } catch (err) {"""
assert old_dl in html, "old_dl not found"
html = html.replace(old_dl, new_dl, 1)

DST.write_text(html, encoding="utf-8")
print(f"Built {DST} ({len(html):,} bytes)")
