var __defProp = Object.defineProperty;
var __name = (target, value) => __defProp(target, "name", { value, configurable: true });

// cloudflare/worker.js
var STS_GENERATE_URL = "https://sts.ug.edu.gh/timetable/generate";
var BATCH_SIZE = 25;
function timingSafeEqual(a, b) {
  if (!a || !b || a.length !== b.length) return false;
  let out = 0;
  for (let i = 0; i < a.length; i++) out |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return out === 0;
}
__name(timingSafeEqual, "timingSafeEqual");
function normCode(s) {
  return String(s || "").replace(/\s+/g, "").toUpperCase();
}
__name(normCode, "normCode");
function normTime(s) {
  return String(s || "").replace(/\s+/g, "").toUpperCase();
}
__name(normTime, "normTime");
function normDate(s) {
  const cleaned = String(s || "").replace(/(\d+)(st|nd|rd|th)/i, "$1").trim();
  const d = new Date(cleaned);
  if (isNaN(d.getTime())) return cleaned.toUpperCase();
  return d.toISOString().slice(0, 10);
}
__name(normDate, "normDate");
function stripTags(html) {
  return String(html || "").replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/&nbsp;/g, " ").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/\s+/g, " ").trim();
}
__name(stripTags, "stripTags");
function expandCourseCell(text) {
  const head = String(text || "").split(/\s*-\s*/)[0] || "";
  const parts = head.split("/").map((p) => p.trim().toUpperCase()).filter(Boolean);
  const out = [];
  let lastPrefix = "";
  for (const p of parts) {
    const m = p.match(/^([A-Z]+)(\d+)$/);
    if (m) {
      lastPrefix = m[1];
      out.push(p);
    } else if (/^\d+$/.test(p) && lastPrefix) {
      out.push(lastPrefix + p);
    }
  }
  return out;
}
__name(expandCourseCell, "expandCourseCell");
function parseStsTable(html) {
  if (/Just a moment|Enable JavaScript and cookies|cf-browser-verification/i.test(html)) {
    return { blocked: true, rows: [] };
  }
  const rows = [];
  const tbodyMatch = html.match(/<tbody[^>]*>([\s\S]*?)<\/tbody>/i);
  if (!tbodyMatch) return { blocked: false, rows: [] };
  const trMatches = tbodyMatch[1].match(/<tr[^>]*>[\s\S]*?<\/tr>/gi) || [];
  for (const tr of trMatches) {
    const tds = tr.match(/<td[^>]*>[\s\S]*?<\/td>/gi) || [];
    if (tds.length < 3) continue;
    const courseText = stripTags(tds[0]);
    const dateText = stripTags(tds[1]);
    const timeText = stripTags(tds[2]);
    const codes = expandCourseCell(courseText);
    for (const code of codes) {
      rows.push({
        course_code: code,
        exam_date: dateText,
        exam_time: timeText,
        date_key: normDate(dateText),
        time_key: normTime(timeText)
      });
    }
  }
  return { blocked: false, rows };
}
__name(parseStsTable, "parseStsTable");
function escapeHtml(s) {
  return String(s || "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
}
__name(escapeHtml, "escapeHtml");
async function sendResendEmail(env, subject, htmlBody) {
  if (!env.RESEND_API_KEY || !env.ALERT_EMAIL_TO) {
    return { sent: false, reason: "RESEND_API_KEY or ALERT_EMAIL_TO not configured" };
  }
  const from = env.ALERT_EMAIL_FROM || "Orchestra Alerts <onboarding@resend.dev>";
  const res = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${env.RESEND_API_KEY}`,
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      from,
      to: env.ALERT_EMAIL_TO.split(",").map((s) => s.trim()).filter(Boolean),
      subject,
      html: htmlBody
    })
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    return { sent: false, status: res.status, error: data };
  }
  return { sent: true, id: data.id };
}
__name(sendResendEmail, "sendResendEmail");
function buildAlertEmailHtml(title, checkedCount, diffs) {
  const rowsHtml = diffs.slice(0, 60).map((d) => `
    <tr>
      <td style="padding:10px 12px;border-bottom:1px solid #e4e7ec;font-family:monospace;font-weight:700;color:#14161a">${escapeHtml(d.course_code)}</td>
      <td style="padding:10px 12px;border-bottom:1px solid #e4e7ec;color:#5e6572;font-size:13px">${escapeHtml(d.pdf_date)}<br><span style="color:#2b7a8e;font-family:monospace">${escapeHtml(d.pdf_time)}</span></td>
      <td style="padding:10px 12px;border-bottom:1px solid #e4e7ec;color:#14161a;font-size:13px;font-weight:600">${escapeHtml(d.sts_date)}<br><span style="color:#b43838;font-family:monospace">${escapeHtml(d.sts_time)}</span></td>
    </tr>
  `).join("");
  return `
    <div style="font-family:system-ui,-apple-system,sans-serif;background:#f1f2f4;padding:24px">
      <div style="max-width:640px;margin:0 auto;background:#ffffff;border:1.5px solid #14161a;border-radius:12px;overflow:hidden">
        <div style="background:#15171b;padding:20px 24px;border-bottom:3px solid #2b7a8e">
          <div style="color:#8cd0e2;font-family:monospace;font-size:11px;letter-spacing:0.12em;text-transform:uppercase;font-weight:700">Orchestra Discrepancy Monitor</div>
          <h1 style="margin:6px 0 0;color:#ffffff;font-size:20px">${diffs.length} schedule difference${diffs.length === 1 ? "" : "s"} found</h1>
        </div>
        <div style="padding:20px 24px">
          <p style="margin:0 0 16px;color:#2b3038;font-size:14px;line-height:1.5">
            Compared <strong>${checkedCount}</strong> course${checkedCount === 1 ? "" : "s"} on live STS against <strong>${escapeHtml(title)}</strong>.
          </p>
          <table style="width:100%;border-collapse:collapse;text-align:left">
            <thead>
              <tr style="background:#f1f2f4">
                <th style="padding:8px 12px;font-size:11px;font-family:monospace;color:#1f6070;text-transform:uppercase">Course</th>
                <th style="padding:8px 12px;font-size:11px;font-family:monospace;color:#1f6070;text-transform:uppercase">Loaded PDF</th>
                <th style="padding:8px 12px;font-size:11px;font-family:monospace;color:#b43838;text-transform:uppercase">Live STS</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
          ${diffs.length > 60 ? `<p style="margin:12px 0 0;color:#5e6572;font-size:12px">Showing first 60 of ${diffs.length} differences.</p>` : ""}
        </div>
        <div style="background:#f1f2f4;padding:12px 24px;color:#5e6572;font-size:12px;border-top:1px solid #d2d5dc">
          Update the published timetable JSON when ready so students see the latest schedule.
        </div>
      </div>
    </div>
  `;
}
__name(buildAlertEmailHtml, "buildAlertEmailHtml");
async function runDiscrepancyCheck(env, options = {}) {
  const ttRes = await env.ASSETS.fetch(new Request("https://orchestra.internal/timetable.json"));
  if (!ttRes.ok) {
    return { ok: false, error: "Could not load /timetable.json from assets" };
  }
  const published = await ttRes.json();
  const entries = published.entries || [];
  const pdfMap = /* @__PURE__ */ new Map();
  for (const e of entries) {
    const code = normCode(e.course_code);
    if (!pdfMap.has(code)) pdfMap.set(code, []);
    pdfMap.get(code).push({
      exam_date: e.exam_date,
      exam_time: e.exam_time,
      date_key: normDate(e.exam_date),
      time_key: normTime(e.exam_time)
    });
  }
  const allCodes = options.sampleCodes && options.sampleCodes.length ? options.sampleCodes.map(normCode) : Array.from(pdfMap.keys());
  const maxBatches = options.maxBatches || 8;
  const diffs = [];
  let checkedCount = 0;
  let blocked = false;
  for (let i = 0; i < allCodes.length && i / BATCH_SIZE < maxBatches; i += BATCH_SIZE) {
    const batch = allCodes.slice(i, i + BATCH_SIZE);
    const params = new URLSearchParams();
    batch.forEach((c) => params.append("course_code[]", c));
    const url = `${STS_GENERATE_URL}?${params.toString()}`;
    const res = await fetch(url, {
      headers: {
        "User-Agent": "OrchestraMonitor/1.0 (+https://orchestra.sedegahkimathi.workers.dev)",
        "Accept": "text/html,application/xhtml+xml"
      }
    });
    if (res.status === 403 || res.status === 503) {
      blocked = true;
      break;
    }
    if (!res.ok) continue;
    const html = await res.text();
    const parsed = parseStsTable(html);
    if (parsed.blocked) {
      blocked = true;
      break;
    }
    for (const sts of parsed.rows) {
      const pdfRows = pdfMap.get(sts.course_code);
      if (!pdfRows) continue;
      checkedCount++;
      const exactMatch = pdfRows.some(
        (p) => p.date_key === sts.date_key && p.time_key === sts.time_key
      );
      if (!exactMatch) {
        const ref = pdfRows[0];
        diffs.push({
          course_code: sts.course_code,
          pdf_date: ref.exam_date,
          pdf_time: ref.exam_time,
          sts_date: sts.exam_date,
          sts_time: sts.exam_time
        });
      }
    }
  }
  let emailResult = { sent: false, reason: "no_discrepancies" };
  if (diffs.length > 0 && !options.dryRun) {
    const subject = `[Orchestra] ${diffs.length} timetable discrepanc${diffs.length === 1 ? "y" : "ies"} detected`;
    emailResult = await sendResendEmail(env, subject, buildAlertEmailHtml(published.title || "Loaded PDF", checkedCount, diffs));
  } else if (options.sendTestEmail) {
    emailResult = await sendResendEmail(
      env,
      "[Orchestra] Discrepancy monitor test email",
      buildAlertEmailHtml(published.title || "Loaded PDF", checkedCount, diffs)
    );
  }
  return {
    ok: true,
    blocked_by_sts: blocked,
    checked_courses: checkedCount,
    discrepancy_count: diffs.length,
    discrepancies: diffs.slice(0, 50),
    email: emailResult
  };
}
__name(runDiscrepancyCheck, "runDiscrepancyCheck");
var worker_default = {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/__check-discrepancies" && request.method === "POST") {
      const expected = env.ADMIN_TOKEN || "";
      const provided = request.headers.get("X-Admin-Token") || "";
      if (!expected || !timingSafeEqual(expected, provided)) {
        return new Response(JSON.stringify({ error: "Forbidden" }), {
          status: 403,
          headers: { "Content-Type": "application/json" }
        });
      }
      const body = await request.json().catch(() => ({}));
      const report = await runDiscrepancyCheck(env, {
        dryRun: Boolean(body.dry_run),
        sendTestEmail: Boolean(body.send_test_email),
        sampleCodes: Array.isArray(body.course_codes) ? body.course_codes : void 0,
        maxBatches: body.max_batches || 8
      });
      return new Response(JSON.stringify(report, null, 2), {
        status: 200,
        headers: { "Content-Type": "application/json" }
      });
    }
    return env.ASSETS.fetch(request);
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runDiscrepancyCheck(env));
  }
};
export {
  worker_default as default
};
//# sourceMappingURL=worker.js.map
