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

// kind: which corrections the list shows ("fix", "check" or "all"); show: which drivers the register shows, by the same
// words; readAt: when Truein was last read;
// triedAt: when it was last asked, so a refresh that fails waits its five minutes too.
const _at = { sheet: null, month: "", loadSeq: 0, started: false, loading: false, readAt: 0, triedAt: 0, kind: "fix", show: "all" };

function hrTab(name) {
  const titles = { salary: "Salary", attendance: "Attendance", hiring: "Driver Hiring" };
  _hr.tab = titles[name] ? name : "salary";
  $("#hrSalary").hidden = _hr.tab !== "salary";
  $("#hrAttendance").hidden = _hr.tab !== "attendance";
  $("#hrHiring").hidden = _hr.tab !== "hiring";
  $("#contentTitle").textContent = `EEE-Taxi — HR — ${titles[_hr.tab]}`;
  pageAddress(`eee-hr/${_hr.tab}`);
  hrFilterClose();
  // Opened on one driver: that line of the sheet alone, whatever card or filter was on.
  if (_hr.tab === "salary" && pgFindFor("#hrSearch", pgWanted("driver"))) { Object.assign(_hr, { figure: "", filters: {} }); hrRender(); }
  const month = _hr.tab === "salary" && pgBandMonth("#hrBand");
  if (_hr.tab === "salary" && (month || !_hr.sheet)) hrLoad();   // the month is there when the page opens (Q-12)
  if (_hr.tab === "attendance") atInit();
  if (_hr.tab === "hiring") dhInit();
  railSync();   // the rail and the phone's bar follow the page (shell.js)
}

function atDayText(iso) { return dayWeek(iso); }

function atInit() {
  const found = pgFindFor("#atSearch", pgWanted("driver"));   // one driver's month, or everyone's again
  if (found) { _at.show = "all"; $("#atGroup").value = ""; }
  if (_at.started) { if (found) atRender(); if (pgBandMonth("#atBand")) atLoad(); else atRefreshIfStale(); return; }
  _at.started = true;
  pgBand("#atBand", { boxes: ["#atMonth"], months: AT_MONTHS_BACK, quick: ["month", "last"], load: atLoad, shown: () => _at.month || null });
  pgBandMonth("#atBand");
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

function atSay(text, retry = null) { appSay(text, { tone: retry ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }

async function atLoad(quiet) {   // quiet: a refresh by itself, which must not blank the table being read
  const month = quiet ? _at.month : $("#atMonth").value, request = ++_at.loadSeq;   // never a month picked and not asked for yet
  $("#apAddBtn").hidden = !eeeCan("hr.attendance", "a");
  _at.loading = true;
  _at.triedAt = Date.now();
  if (!quiet) {
    atSay("");
    $("#hrAttendance").classList.add("mis-loading");
    $("#atLoaderText").textContent = "Getting attendance from Truein…";
  }
  if (!quiet) pgBandStart("#atBand");
  try {
    const sheet = await api(`/api/eee-taxi/hr/attendance?month=${month}`);
    if (request !== _at.loadSeq) return;
    const fresh = _at.month !== sheet.month;
    Object.assign(_at, { sheet, month: sheet.month, readAt: Date.now() });
    if (fresh) { _at.kind = sheet.totals.fix ? "fix" : "all"; if (!pgFindHeld("#atSearch")) $("#atSearch").value = ""; _at.show = "all"; }
    if (/^https?:\/\//.test(sheet.truein_url || "")) $("#atTruein").href = sheet.truein_url;
    atFillGroups();
    atRender();
    atSay("");
    apLoad(sheet.month);
  } catch (error) {
    // A refresh by itself that fails leaves the last reading on screen and says how old it is.
    if (request !== _at.loadSeq) return;
    if (quiet) atSay(`Truein could not be read just now, so this is the reading from ${atClock(_at.readAt)}. ${error.message}`);
    else atSay("Could not load the attendance: " + error.message, () => atLoad());
  } finally {
    if (request === _at.loadSeq) {
      _at.loading = false;
      $("#hrAttendance").classList.remove("mis-loading");
      pgBandEnd("#atBand");
    }
  }
}

function atClock(when) { return whenText(new Date(when).toISOString()).slice(-5); }

function atFillGroups() {
  const picked = $("#atGroup").value, groups = [...new Set(_at.sheet.rows.map(row => row.group))].sort();
  $("#atGroup").innerHTML = '<option value="">All groups</option>' + groups.map(g => `<option value="${hrEsc(g)}">${hrEsc(g)}</option>`).join("");
  if (groups.includes(picked)) $("#atGroup").value = picked;
}

function atShown() {
  const q = $("#atSearch").value.trim().toLowerCase(), group = $("#atGroup").value;
  return _at.sheet.rows.filter(row => (!q || row.name.toLowerCase().includes(q) || row.truein_id.toLowerCase().includes(q))
    && (!group || row.group === group) && (_at.show === "all" || row[_at.show] > 0));
}

function atCellTitle(row, index, code) {
  const day = _at.sheet.days[index], known = row.info[String(day.day)] || {};
  const times = [known.in && `in ${known.in}`, known.out && `out ${known.out}`, known.hours && `${known.hours} hours`].filter(Boolean).join(", ");
  return [atDayText(day.date), AT_CODES[code].label, times, known.note].filter(Boolean).join(" · ");
}

// The register's columns: the driver, a box a day, and the five counts of the month.
function atColumns() {
  const sheet = _at.sheet, count = (key, name, hint, cls = () => "") => ({ key, name, hint, headCls: "at-t", cls: row => `at-t ${cls(row)}`,
    cell: row => (key === "present" ? `<b>${row.present}</b>` : String(row[key] || "")) });
  return [
    { key: "name", name: "Driver", headCls: "at-name", cls: "at-name",
      cell: row => `<b>${hrEsc(row.name)}</b><span class="hr-sub">${hrEsc(row.truein_id)} · ${hrEsc(row.group)}${row.left ? " · left" : ""}</span>` },
    ...sheet.days.map((day, index) => ({
      key: `${day.date}${day.date === sheet.today ? "*" : ""}`, head: `<span>${day.weekday[0]}</span>${day.day}`, hint: atDayText(day.date),
      headCls: `at-day${day.weekday === "Sun" ? " at-sun" : ""}${day.date === sheet.today ? " at-today" : ""}`,
      cls: row => (row.codes[index] ? `at-c at-${(AT_CODES[row.codes[index]] || AT_CODES[""]).cls}${atFlag(row, index)}` : "at-c"),
      title: row => (row.codes[index] ? atCellTitle(row, index, row.codes[index]) : ""),
      cell: row => (AT_CODES[row.codes[index]] || AT_CODES[""]).text })),
    count("present", "Present", "Days present, as Truein counts them"), count("half_days", "Half", "Half days"),
    { ...count("absent", "Absent", "Days absent or off"), head: "Absent<br>or off" },
    count("fix", "To fix", "Days to fix in Truein", row => (row.fix ? "at-tfix" : "")), count("check", "To check", "Days to check", row => (row.check ? "at-tcheck" : "")),
  ];
}
function atFlag(row, index) {
  const known = row.info[String(index + 1)] || {};
  return known.flag ? ` at-${known.flag}` : "";
}

function atLegend() {
  const used = new Set(_at.sheet.rows.flatMap(row => row.codes));
  const codes = ["P", "H", "A", "M", "D", "O", "L", "PH", "Y", "N"].filter(code => used.has(code) || ["P", "H", "A", "M"].includes(code));
  return codes.map(code => `<span class="at-key"><i class="at-c at-${AT_CODES[code].cls}">${AT_CODES[code].text}</i>${AT_CODES[code].label}</span>`).join("")
    + '<span class="at-key"><i class="at-c at-a at-fix">A</i>Red edge: fix in Truein</span><span class="at-key"><i class="at-c at-h at-check">½</i>Amber edge: check</span>';
}

const AT_FIX_COLUMNS = [
  { key: "date", name: "Day", cls: "at-when", card: "meta", cell: item => hrEsc(atDayText(item.date)) },
  { key: "driver", name: "Driver", card: "main", cell: item => `<b>${hrEsc(item.name)}</b><span class="hr-sub">${hrEsc(item.truein_id)}</span>`, cardCell: item => hrEsc(item.name) },
  { key: "kind", name: "What", card: "side", cell: item => `<span class="hr-pill ${item.flag === "fix" ? "not-earned" : "at-pcheck"}">${hrEsc(item.kind)}</span>` },
  { key: "text", name: "Details", card: "line", cell: item => hrEsc(item.text) },
];

function atCorrections() {
  const all = _at.sheet.corrections, counts = { fix: _at.sheet.totals.fix, check: _at.sheet.totals.check, all: all.length };
  const days = count => `${count} ${count === 1 ? "day" : "days"}`;
  $("#atFixCount").textContent = all.length ? `${days(counts.fix)} to fix in Truein, ${days(counts.check)} to check` : "Nothing this month";
  pgChips("#atKinds", [["fix", "To fix in Truein"], ["check", "To check"], ["all", "All"]].map(([key, label]) => ({ key, label, count: counts[key] })), _at.kind, atKind);
  pgRender({ body: "#atFixBody", head: "#atFixHead", table: "#atFixRows", list: "#atFixList", columns: AT_FIX_COLUMNS, key: item => `${item.truein_id} ${item.date} ${item.kind}`,
    rows: () => all.filter(item => _at.kind === "all" || item.flag === _at.kind), click: item => atFind(item.truein_id),
    empty: all.length ? "Nothing of this kind." : _at.sheet.punches_read ? "Nothing needs correcting this month." : "Nothing found, but the punches could not be read." });
}

function atKind(kind) {
  _at.kind = kind;
  atCorrections();
}

function atShow(kind) {   // the register's drivers: a card or a chip
  _at.show = kind;
  atRender();
}

function atFind(trueinId) {   // from a correction to that driver's row
  $("#atSearch").value = trueinId;
  $("#atGroup").value = "";
  _at.show = "all";
  atRender();
  $("#atGridBody").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function atPick(event) {   // a box that was clicked or tapped says what it is above the register
  const cell = event.target.closest("td.at-c"), at = cell && cell.closest("tr").dataset.key;
  const row = cell && _at.sheet.rows.find(found => found.truein_id === at);
  if (row && cell.title) $("#atDetail").textContent = `${row.name} · ${cell.title}`;
}

function atRender() {
  if (!_at.sheet) return;
  const sheet = _at.sheet, totals = sheet.totals, current = sheet.month === hrToday().slice(0, 7);
  const upTo = sheet.read_to === sheet.to ? "" : `Up to ${atDayText(sheet.read_to)} · `;
  $("#atSub").textContent = `${upTo}read from Truein at ${atClock(_at.readAt)}${current ? ", and again every 5 minutes while this page is open" : ""}`
    + (sheet.punches_read ? "" : ". The punches could not be read just now, so the reasons for absent days are missing: press Refresh");
  pgCards("#atCards", [
    { key: "all", label: "People", value: fmtNum(totals.people), note: "On the register this month", tone: "lead", onClick: atShow },
    ...(totals.in_today == null ? [] : [{ key: "today", label: "In today", value: fmtNum(totals.in_today), note: "Punched in at Truein today" }]),
    { key: "fix", label: "Days to fix in Truein", value: fmtNum(totals.fix), note: `${fmtNum(totals.fix_people)} ${totals.fix_people === 1 ? "driver has" : "drivers have"} one`, tone: totals.fix ? "bad" : "", on: _at.show === "fix", onClick: atShow },
    { key: "check", label: "Days to check", value: fmtNum(totals.check), note: "Odd, and may be right", on: _at.show === "check", onClick: atShow },
  ]);
  pgChips("#atShows", [["all", "Everyone"], ["fix", "With a day to fix"], ["check", "With a day to check"]]
    .map(([key, label]) => ({ key, label, count: sheet.rows.filter(row => key === "all" || row[key] > 0).length })), _at.show, atShow);
  atCorrections();
  $("#atLegend").innerHTML = atLegend();
  pgRender({ body: "#atGridBody", head: "#atHead", table: "#atRows", columns: atColumns(), key: row => row.truein_id, rows: atShown,
    total: () => sheet.rows.length, count: "#atCount", noun: "people", empty: "Nobody matches." });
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
  catch (error) { atSay("Could not load the app punches: " + error.message, () => apLoad(month)); return; }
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
// A punch with HR's hand on it says so: the original time struck through, HR's reason in the tooltip.
function apPunch(p) {
  if (!p) return "–";
  return `${p.original_time ? `<span class="ap-was"><s>${hrEsc(p.original_time)}</s></span> ` : ""}${hrEsc(p.time)}`
    + (p.late ? ' <span class="pg-pill warn" title="Sent late from the phone">late</span>' : "")
    + (p.source === "hr" ? ` <span class="pg-pill off" title="${hrEsc(p.edit_reason)}">by HR</span>` : p.edited_by ? ` <span class="pg-pill off" title="${hrEsc(p.edit_reason)}">corrected</span>` : "");
}
function apPunches(row) {
  const cell = row.app, gone = (cell.removed || []).map(p => `<div class="ap-gone" title="${hrEsc(p.remove_reason)}">${p.kind === "in" ? "In" : "Out"} ${hrEsc(p.time)} removed by ${hrEsc((p.removed_by || "").split("@")[0])}</div>`);
  return `In ${apPunch(cell.in)} · Out ${apPunch(cell.out)}${cell.extra ? ` <span class="meta">+${fmtNum(cell.extra)} more</span>` : ""}${gone.join("")}`;
}
function apWhere(row) {
  const p = row.app.in || row.app.out;
  return (!p ? "–" : p.branch ? `${hrEsc(p.branch)} · ${hrEsc(p.spot)} · ${fmtNum(p.distance_m)} m` : hrEsc(p.note || "No position")) + (row.outside ? ' <span class="pg-pill bad">outside</span>' : "");
}
function apSelfie(row) {
  const p = row.app.in || row.app.out;
  return p && p.has_selfie ? `<img class="ap-selfie" alt="Open the selfie" loading="lazy" data-id="${hrEsc(p.id)}" ${onAttr("apOpen", p.id)} title="Open the selfie">` : "–";
}
function apTruein(row) { return `${row.truein.in ? `In ${hrEsc(row.truein.in)}` : "–"}${row.truein.out ? ` · Out ${hrEsc(row.truein.out)}` : ""}`; }
const AP_COLUMNS = [
  { key: "day", name: "Day", card: "meta", cell: row => hrEsc(atDayText(row.day)) },
  { key: "name", name: "Driver", card: "main", cell: row => `<b>${hrEsc(row.name)}</b>${row.inTruein ? "" : ' <span class="meta">not in Truein this month</span>'}` },
  { key: "truein", name: "Truein", card: "line", cell: apTruein, cardCell: row => `Truein: ${apTruein(row)}` },
  { key: "app", name: "App", card: "line", cell: apPunches, cardCell: row => `App: ${apPunches(row)}` },
  { key: "where", name: "Where", card: "line", cell: apWhere },
  { key: "selfie", name: "Selfie", cell: apSelfie },
  { key: "standing", name: "Standing", card: "side", cell: row => (row.differs ? '<span class="pg-pill warn">Differs</span>' : '<span class="pg-pill ok">Agrees</span>') },
];
function apActs(row) {
  const canEdit = eeeCan("hr.attendance", "e"), canDelete = eeeCan("hr.attendance", "d");
  return [row.app.in, row.app.out].filter(Boolean).map(p => (canEdit ? pgAct(`Correct ${p.kind}`, onAttr("apCorrect", p.id)) : "")
    + (canDelete ? pgAct(`Remove ${p.kind}`, onAttr("apRemove", p.id), "del") : "")).join("");
}
function apRender() {
  const all = apRows(), of = { all: all.length };
  for (const kind of ["differs", "outside", "late"]) of[kind] = all.filter(row => row[kind]).length;
  $("#apCount").textContent = _ap.body ? `${fmtNum(_ap.body.punches)} punch${_ap.body.punches === 1 ? "" : "es"} · ${of.differs} day${of.differs === 1 ? "" : "s"} differ` : "";
  pgChips("#apKinds", [["all", "All days"], ["differs", "Differs from Truein"], ["outside", "Outside the geofence"], ["late", "Sent late"]]
    .map(([key, label]) => ({ key, label, count: of[key] })), _ap.kind, apPick);
  pgRender({ body: "#apBody", head: "#apHead", table: "#apRows", list: "#apList", columns: AP_COLUMNS, key: row => `${row.key} ${row.day}`,
    rows: () => all.filter(row => _ap.kind === "all" || row[_ap.kind]), rowClass: row => (row.differs ? "ap-differs" : ""), acts: apActs, face: apSelfie,
    empty: all.length ? "Nothing of that kind." : "No punch in this app this month yet." });
  $("#apNoSpot").hidden = !_ap.body || !!_ap.body.geofence;
  $$("#apBody img.ap-selfie").forEach(apThumb);
}
async function apThumb(img) {
  try {
    const response = await fetch(`/api/eee-taxi/hr/app-punches/${img.dataset.id}/thumb`, { headers: authHeaders() });
    if (response.ok) img.src = URL.createObjectURL(await response.blob());
  } catch (error) { console.warn("The selfie's small picture could not be fetched; the grey box stays", error); }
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

// ---- HR's hand on a punch (21 Dec 2026): a time corrected, a punch added, a wrong one removed, each with a reason ----
function apFind(id) {
  for (const days of Object.values(_ap.body.rows)) for (const cell of Object.values(days)) for (const p of [cell.in, cell.out]) if (p && p.id === id) return p;
  return null;
}
async function apSend(path, method, body, said) {
  await api(`/api/eee-taxi/hr/app-punches${path}`, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  atSay(said);
  await apLoad(_ap.month);
}
function apCorrect(id) {
  const p = apFind(id);
  if (!p) return;
  rcModal({
    title: `Correct the ${p.kind === "in" ? "In" : "Out"} of ${hrEsc(atDayText(p.day))}`,
    sub: `It reads ${p.time} now${p.original_time ? ` (first ${p.original_time})` : ""}. The time it was is kept with your reason.`,
    fields: [{ id: "time", label: "Time (HH:MM)", value: p.time, type: "text" }, { id: "reason", label: "Why", value: "", type: "text" }],
    okText: "Correct",
    onOk: values => apSend(`/${id}`, "PUT", { time: values.time.trim(), reason: values.reason }, "Punch corrected."),
  });
}
function apRemove(id) {
  const p = apFind(id);
  if (!p) return;
  rcModal({
    title: `Remove the ${p.kind === "in" ? "In" : "Out"} of ${hrEsc(atDayText(p.day))} at ${p.time}?`,
    sub: "It stays on the record as removed, with your reason, and counts for nothing.",
    fields: [{ id: "reason", label: "Why", value: "", type: "text" }],
    okText: "Remove",
    onOk: values => apSend(`/${id}/remove`, "POST", { reason: values.reason }, "Punch removed."),
  });
}
// A punch the driver could not make: a forgotten punch-out, a phone that died. The driver from the master.
async function apAddForm() {
  let drivers;
  try { drivers = (await api("/api/eee-taxi/drivers")).rows.filter(d => d.status !== "Deactive"); }
  catch (error) { atSay(error.message); return; }
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="apAddTitle" novalidate style="max-width:560px;">
      <h3 id="apAddTitle">Add a punch for a driver</h3>
      <p class="modal-sub">For a punch he could not make. It is marked as HR's, with your reason, and counts like any other.</p>
      <fieldset><legend>Punch</legend><div class="mis-grid">
        <label class="wide">Driver${driverPickMarkup('<input type="text" data-f="driver" placeholder="Type a name" autocomplete="off" />', "apDriverList")}</label>
        <label>Day<input type="date" data-f="day" value="${hrToday()}" max="${hrToday()}"></label>
        <label>In or out<select data-f="kind"><option value="in">In</option><option value="out">Out</option></select></label>
        <label>Time (HH:MM)<input type="text" data-f="time" placeholder="08:30" inputmode="numeric"></label>
        <label class="wide">Why<input type="text" data-f="reason" maxlength="200" placeholder="Phone died at the hub; seen in by the guard"></label>
      </div></fieldset>
      <div class="text-err" data-err style="min-height:18px;margin-top:10px;" aria-live="assertive"></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Add punch</button></div>
    </form>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.querySelector("[data-cancel]").onclick = close;
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  const box = wrap.querySelector('[data-f="driver"]');
  // The shared list wants a function and an id (as the Users page hands it); the master's rows carry truein_id.
  driverPick(box, { drivers: () => drivers.map(d => ({ id: d.truein_id, name: d.name, mobile: d.mobile, active: d.status !== "Deactive" })),
                    label: d => `${d.name} (${d.id})` });
  wrap.querySelector("form").addEventListener("submit", async event => {
    event.preventDefault();
    const err = wrap.querySelector("[data-err]"), button = wrap.querySelector("[type=submit]");
    const driver = driverPicked(box);
    if (!driver) { err.textContent = "Pick the driver from the list."; return; }
    const value = f => wrap.querySelector(`[data-f="${f}"]`).value.trim();
    button.disabled = true;
    err.textContent = "";
    try {
      await apSend("", "POST", { driver_id: driver.id, day: value("day"), kind: value("kind"), time: value("time"), reason: value("reason") }, `Punch added for ${driver.name}.`);
      close();
    } catch (error) { err.textContent = error.message; button.disabled = false; }
  });
  box.focus();
}
