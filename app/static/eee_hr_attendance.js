// EEE-Taxi -> HR -> Attendance: the month's register, one box a day for each driver, as Truein counts it.
// Read from Truein when the tab is opened, when Refresh is pressed, and by itself every few minutes while the
// current month is on screen (there are no background jobs on the server, so the page does the asking).
// Uses $, $$, api from index.html and hrEsc, hrToday, hrFilterClose from the salary scripts.

const AT_REFRESH_MS = 5 * 60 * 1000;
const AT_MONTHS_BACK = 12;
const AT_CODES = {
  P: { text: "P", cls: "p", label: "Present" },
  H: { text: "½", cls: "h", label: "Half day" },
  A: { text: "A", cls: "a", label: "Absent or off" },
  M: { text: "M", cls: "m", label: "No punch-out" },
  D: { text: "In", cls: "d", label: "On duty now" },
  O: { text: "O", cls: "o", label: "Weekly off" },
  L: { text: "L", cls: "o", label: "Leave" },
  PH: { text: "H", cls: "o", label: "Holiday" },
  N: { text: "", cls: "x", label: "Not on the rolls" },
  Y: { text: "·", cls: "y", label: "Not in yet today" },
  "": { text: "", cls: "e", label: "" },
};
const AT_FLAGS = { fix: "To fix in Truein", check: "To check" };

// kind: which corrections the list shows ("fix", "check" or "all"); readAt: when Truein was last read;
// triedAt: when it was last asked, so a refresh that fails waits its five minutes too.
const _at = { sheet: null, month: "", loadSeq: 0, started: false, loading: false, readAt: 0, triedAt: 0, kind: "fix" };

function hrTab(name) {
  const titles = { salary: "Salary", attendance: "Attendance", hiring: "Driver Hiring" };
  _hr.tab = titles[name] ? name : "salary";
  $("#hrSalary").hidden = _hr.tab !== "salary";
  $("#hrAttendance").hidden = _hr.tab !== "attendance";
  $("#hrHiring").hidden = _hr.tab !== "hiring";
  $("#contentTitle").textContent = `EEE-Taxi — HR — ${titles[_hr.tab]}`;
  pageAddress(`eee-hr/${_hr.tab}`);
  hrFilterClose();
  if (_hr.tab === "attendance") atInit();
  if (_hr.tab === "hiring") dhInit();
  railSync();   // the rail and the phone's bar follow the page (shell.js)
}

function atMonthText(month) {   // "2026-11" -> "November 2026"
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1, 1)).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
}

function atDayText(iso) {   // "2026-11-19" -> "Thu 19 Nov"
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
}

function atInit() {
  if (_at.started) { atRefreshIfStale(); return; }
  _at.started = true;
  const [year, month] = hrToday().split("-").map(Number);
  const months = Array.from({ length: AT_MONTHS_BACK }, (_, back) => new Date(Date.UTC(year, month - 1 - back, 1)).toISOString().slice(0, 7));
  $("#atMonth").innerHTML = months.map(value => `<option value="${value}">${hrEsc(atMonthText(value))}</option>`).join("");
  setInterval(atRefreshIfStale, 60 * 1000);
  document.addEventListener("visibilitychange", atRefreshIfStale);
  atLoad();
}

// The current month goes stale as drivers punch; a past month changes only when HR corrects it, so that waits for Refresh.
function atRefreshIfStale() {
  const onScreen = document.visibilityState === "visible" && $("#hrAttendance").offsetParent !== null;
  const current = _at.month === hrToday().slice(0, 7) && $("#atMonth").value === _at.month;
  if (onScreen && current && !_at.loading && _at.sheet && Date.now() - Math.max(_at.readAt, _at.triedAt) >= AT_REFRESH_MS) atLoad(true);
}

function atSay(text) { $("#atMessage").textContent = text || ""; }

async function atLoad(quiet) {   // quiet: a refresh by itself, which must not blank the table being read
  const month = $("#atMonth").value, request = ++_at.loadSeq;
  _at.loading = true;
  _at.triedAt = Date.now();
  if (!quiet) {
    atSay("");
    $("#hrAttendance").classList.add("mis-loading");
    $("#atLoaderText").textContent = "Getting attendance from Truein…";
  }
  $("#atRefresh").disabled = true;
  try {
    const sheet = await api(`/api/eee-taxi/hr/attendance?month=${month}`);
    if (request !== _at.loadSeq) return;
    const fresh = _at.month !== sheet.month;
    Object.assign(_at, { sheet, month: sheet.month, readAt: Date.now() });
    if (fresh) { _at.kind = sheet.totals.fix ? "fix" : "all"; $("#atSearch").value = ""; $("#atShow").value = "all"; }
    if (/^https?:\/\//.test(sheet.truein_url || "")) $("#atTruein").href = sheet.truein_url;
    atFillGroups();
    atRender();
    atSay("");
    apLoad(sheet.month);
  } catch (error) {
    // A refresh by itself that fails leaves the last reading on screen and says how old it is.
    if (request !== _at.loadSeq) return;
    atSay(quiet ? `Truein could not be read just now, so this is the reading from ${atClock(_at.readAt)}. ${error.message}` : error.message);
    if (_at.month) $("#atMonth").value = _at.month;   // the table on screen is still that month's
  } finally {
    if (request === _at.loadSeq) {
      _at.loading = false;
      $("#hrAttendance").classList.remove("mis-loading");
      $("#atRefresh").disabled = false;
    }
  }
}

function atClock(when) {
  return new Date(when).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
}

function atFillGroups() {
  const picked = $("#atGroup").value, groups = [...new Set(_at.sheet.rows.map(row => row.group))].sort();
  $("#atGroup").innerHTML = '<option value="">All groups</option>' + groups.map(g => `<option value="${hrEsc(g)}">${hrEsc(g)}</option>`).join("");
  if (groups.includes(picked)) $("#atGroup").value = picked;
}

function atShown() {
  const q = $("#atSearch").value.trim().toLowerCase(), group = $("#atGroup").value, show = $("#atShow").value;
  return _at.sheet.rows.filter(row => (!q || row.name.toLowerCase().includes(q) || row.truein_id.toLowerCase().includes(q))
    && (!group || row.group === group) && (show === "all" || row[show] > 0));
}

function atCellTitle(row, index, code) {
  const day = _at.sheet.days[index], known = row.info[String(day.day)] || {};
  const times = [known.in && `in ${known.in}`, known.out && `out ${known.out}`, known.hours && `${known.hours} hours`].filter(Boolean).join(", ");
  return [atDayText(day.date), AT_CODES[code].label, times, known.note].filter(Boolean).join(" · ");
}

function atCell(row, rowIndex, code, index) {
  const look = AT_CODES[code] || AT_CODES[""], known = row.info[String(index + 1)] || {};
  if (!code) return '<td class="at-c at-e"></td>';
  const flag = known.flag ? ` at-${known.flag}` : "";
  return `<td class="at-c at-${look.cls}${flag}" data-r="${rowIndex}" data-d="${index}" title="${hrEsc(atCellTitle(row, index, code))}">${look.text}</td>`;
}

function atRow(row, rowIndex) {
  return `<tr>
    <th scope="row" class="at-name"><b>${hrEsc(row.name)}</b><span class="hr-sub">${hrEsc(row.truein_id)} · ${hrEsc(row.group)}${row.left ? " · left" : ""}</span></th>
    ${row.codes.map((code, index) => atCell(row, rowIndex, code, index)).join("")}
    <td class="at-t"><b>${row.present}</b></td><td class="at-t">${row.half_days || ""}</td><td class="at-t">${row.absent || ""}</td>
    <td class="at-t${row.fix ? " at-tfix" : ""}">${row.fix || ""}</td><td class="at-t${row.check ? " at-tcheck" : ""}">${row.check || ""}</td>
  </tr>`;
}

function atHead() {
  const sheet = _at.sheet;
  return `<tr><th class="at-name">Driver</th>${sheet.days.map(day => `<th class="at-day${day.weekday === "Sun" ? " at-sun" : ""}${day.date === sheet.today ? " at-today" : ""}"
    title="${hrEsc(atDayText(day.date))}"><span>${day.weekday[0]}</span>${day.day}</th>`).join("")}
    <th class="at-t" title="Days present, as Truein counts them">Present</th><th class="at-t" title="Half days">Half</th>
    <th class="at-t" title="Days absent or off">Absent<br>or off</th><th class="at-t" title="Days to fix in Truein">To fix</th><th class="at-t" title="Days to check">To check</th></tr>`;
}

function atLegend() {
  const used = new Set(_at.sheet.rows.flatMap(row => row.codes));
  const codes = ["P", "H", "A", "M", "D", "O", "L", "PH", "Y", "N"].filter(code => used.has(code) || ["P", "H", "A", "M"].includes(code));
  return codes.map(code => `<span class="at-key"><i class="at-c at-${AT_CODES[code].cls}">${AT_CODES[code].text}</i>${AT_CODES[code].label}</span>`).join("")
    + '<span class="at-key"><i class="at-c at-a at-fix">A</i>Red edge: fix in Truein</span><span class="at-key"><i class="at-c at-h at-check">½</i>Amber edge: check</span>';
}

function atCorrections() {
  const all = _at.sheet.corrections, counts = { fix: _at.sheet.totals.fix, check: _at.sheet.totals.check, all: all.length };
  const days = count => `${count} ${count === 1 ? "day" : "days"}`;
  $("#atFixCount").textContent = all.length ? `${days(counts.fix)} to fix in Truein, ${days(counts.check)} to check` : "Nothing this month";
  const kinds = [["fix", "To fix in Truein"], ["check", "To check"], ["all", "All"]];
  $("#atKinds").innerHTML = kinds.map(([kind, label]) => `<button type="button" class="mis-chip${_at.kind === kind ? " on" : ""}" aria-pressed="${_at.kind === kind}" onclick="atKind('${kind}')">${label} (${counts[kind]})</button>`).join("");
  const shown = all.filter(item => _at.kind === "all" || item.flag === _at.kind);
  $("#atFixRows").innerHTML = shown.map(item => `<tr>
    <td class="at-when">${hrEsc(atDayText(item.date))}</td>
    <td><button type="button" class="at-who" onclick="atFind(this.dataset.id)" data-id="${hrEsc(item.truein_id)}" title="Show this driver in the register"><b>${hrEsc(item.name)}</b><span class="hr-sub">${hrEsc(item.truein_id)}</span></button></td>
    <td><span class="hr-pill ${item.flag === "fix" ? "not-earned" : "at-pcheck"}">${hrEsc(item.kind)}</span></td>
    <td>${hrEsc(item.text)}</td></tr>`).join("")
    || `<tr><td colspan="4" class="hr-empty">${all.length ? "Nothing of this kind." : _at.sheet.punches_read ? "Nothing needs correcting this month." : "Nothing found, but the punches could not be read."}</td></tr>`;
}

function atKind(kind) {
  _at.kind = kind;
  atCorrections();
}

function atFind(trueinId) {   // from a correction to that driver's row
  $("#atSearch").value = trueinId;
  $("#atGroup").value = "";
  $("#atShow").value = "all";
  atRender();
  $("#atGridBox").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function atPick(event) {   // a box that was clicked or tapped says what it is under the legend
  const cell = event.target.closest("td[data-d]");
  if (!cell) return;
  const row = atShown()[Number(cell.dataset.r)], index = Number(cell.dataset.d);
  if (row) $("#atDetail").textContent = `${row.name} · ${atCellTitle(row, index, row.codes[index])}`;
}

function atRender() {
  if (!_at.sheet) return;
  const sheet = _at.sheet, totals = sheet.totals, rows = atShown(), current = sheet.month === hrToday().slice(0, 7);
  const upTo = sheet.read_to === sheet.to ? "" : ` up to ${atDayText(sheet.read_to)}`;
  $("#atAbout").textContent = `Attendance for ${atMonthText(sheet.month)}${upTo}, as Truein counts it. Read from Truein at ${atClock(_at.readAt)}`
    + (current ? ", and again every 5 minutes while this page is open." : ". Press Refresh after correcting a punch in Truein.")
    + (sheet.punches_read ? "" : " The punches could not be read just now, so the reasons for absent days are missing: press Refresh.")
    + " Truein has no weekly offs marked, so a day off shows as absent.";
  $("#atSums").innerHTML = [
    ["", "People", totals.people],
    ...(totals.in_today == null ? [] : [["", "In today", totals.in_today]]),
    [totals.fix ? "check" : "", "Days to fix in Truein", totals.fix],
    ["", "Drivers with a day to fix", totals.fix_people],
    ["", "Days to check", totals.check],
  ].map(([cls, label, value]) => `<div class="hr-sum ${cls}"><span>${label}</span><b>${value}</b></div>`).join("");
  atCorrections();
  $("#atLegend").innerHTML = atLegend();
  $("#atCount").textContent = rows.length === sheet.rows.length ? `${rows.length} people` : `${rows.length} of ${sheet.rows.length} people`;
  $("#atHead").innerHTML = atHead();
  $("#atRows").innerHTML = rows.map(atRow).join("") || `<tr><td colspan="${sheet.days.length + 6}" class="hr-empty">Nobody matches.</td></tr>`;
  $("#atDetail").textContent = "Click a box to see that day's punches.";
}

// ---- App punches beside Truein's (attendance in this app, 20 Dec 2026): the parallel run ----
// Our punches of the month come once the register has; a day differs when one side has a punch the other
// has not, or their times are more than AP_MINUTES apart. Nothing here moves the salary: HR reads and decides.
const AP_MINUTES = 15;
const _ap = { month: "", body: null, kind: "all" };

function apMinutes(text) { const [h, m] = String(text || "").split(":").map(Number); return Number.isFinite(h) ? h * 60 + (m || 0) : null; }
function apDiffers(truein, app) {
  const sides = [["in", truein.in, app.in && app.in.time], ["out", truein.out, app.out && app.out.time]];
  return sides.some(([, a, b]) => (a && !b) || (!a && b) || (a && b && Math.abs(apMinutes(a) - apMinutes(b)) > AP_MINUTES));
}
async function apLoad(month) {
  _ap.month = month;
  try { _ap.body = await api(`/api/eee-taxi/hr/app-punches?month=${month}`); }
  catch (error) { $("#apRows").innerHTML = `<tr><td colspan="7" class="hr-empty">${hrEsc(error.message)}</td></tr>`; return; }
  apRender();
}
function apRows() {
  const body = _ap.body, sheet = _at.sheet;
  if (!body || !sheet) return [];
  const byId = {};
  for (const row of sheet.rows) byId[row.truein_id.toUpperCase().replace(/[^A-Z0-9]/g, "")] = row;   // id_key, as the server keys
  const out = [];
  for (const [key, days] of Object.entries(body.rows)) {
    const row = byId[key];
    for (const [day, cell] of Object.entries(days)) {
      const n = Number(day.slice(8)), known = row ? (row.info[String(n)] || {}) : {};
      out.push({ day, n, key, name: row ? row.name : body.names[key] || key, truein: { in: known.in || "", out: known.out || "" }, app: cell,
                 differs: apDiffers({ in: known.in || "", out: known.out || "" }, cell), outside: cell.outside > 0, late: cell.late > 0, inTruein: !!row });
    }
  }
  return out.sort((a, b) => b.day.localeCompare(a.day) || a.name.localeCompare(b.name));
}
function apPick(kind) { _ap.kind = kind; apRender(); }
function apRender() {
  const all = apRows();
  const counts = { all: all.length, differs: all.filter(r => r.differs).length, outside: all.filter(r => r.outside).length, late: all.filter(r => r.late).length };
  const rows = all.filter(r => _ap.kind === "all" || r[_ap.kind]);
  $("#apCount").textContent = _ap.body ? `${_ap.body.punches} punch${_ap.body.punches === 1 ? "" : "es"} · ${counts.differs} day${counts.differs === 1 ? "" : "s"} differ` : "";
  $("#apKinds").innerHTML = [["all", "All days"], ["differs", "Differs from Truein"], ["outside", "Outside the geofence"], ["late", "Sent late"]]
    .map(([kind, label]) => `<button type="button" class="mis-chip${_ap.kind === kind ? " on" : ""}" onclick="apPick('${kind}')">${label}<b>${counts[kind]}</b></button>`).join("");
  const punch = p => p ? `${hrEsc(p.time)}${p.late ? ' <span class="pg-pill warn" title="Sent late from the phone">late</span>' : ""}` : "–";
  const where = cell => { const p = cell.in || cell.out; if (!p) return "–"; return p.branch ? `${hrEsc(p.branch)} · ${hrEsc(p.spot)} · ${p.distance_m} m` : hrEsc(p.note || "No position"); };
  const selfie = cell => { const p = cell.in || cell.out; return p && p.has_selfie ? `<img class="ap-selfie" alt="Selfie" loading="lazy" data-id="${p.id}" title="Open the selfie">` : "–"; };
  $("#apRows").innerHTML = rows.map(r => `<tr${r.differs ? ' class="ap-differs"' : ""}><td>${hrEsc(atDayText(r.day))}</td><td><b>${hrEsc(r.name)}</b>${r.inTruein ? "" : ' <span class="meta">not in Truein this month</span>'}</td>
      <td>${r.truein.in ? `In ${hrEsc(r.truein.in)}` : "–"}${r.truein.out ? ` · Out ${hrEsc(r.truein.out)}` : ""}</td>
      <td>In ${punch(r.app.in)} · Out ${punch(r.app.out)}${r.app.extra ? ` <span class="meta">+${r.app.extra} more</span>` : ""}</td>
      <td>${where(r.app)}${r.outside ? ' <span class="pg-pill bad">outside</span>' : ""}</td><td>${selfie(r.app)}</td>
      <td>${r.differs ? '<span class="pg-pill warn">Differs</span>' : '<span class="pg-pill ok">Agrees</span>'}</td></tr>`).join("")
    || `<tr><td colspan="7" class="hr-empty">${all.length ? "Nothing of that kind." : "No punch in this app this month yet."}</td></tr>`;
  if (_ap.body && !_ap.body.geofence) $("#apAbout").textContent = "No branch location is set up yet (Masters, Attendance master), so every punch counts wherever it was made. " + $("#apAbout").textContent.replace(/^No branch location[^.]*\. /, "");
  $$("#apRows img.ap-selfie").forEach(img => { apThumb(img); img.onclick = () => apOpen(img.dataset.id); });
}
async function apThumb(img) {
  try {
    const response = await fetch(`/api/eee-taxi/hr/app-punches/${img.dataset.id}/thumb`, { headers: authHeaders() });
    if (response.ok) img.src = URL.createObjectURL(await response.blob());
  } catch (error) { /* the grey box stays */ }
}
async function apOpen(id) {
  const tab = window.open("", "_blank");
  try {
    const response = await fetch(`/api/eee-taxi/hr/app-punches/${id}/selfie`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the selfie.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); atSay(error.message); }
}
