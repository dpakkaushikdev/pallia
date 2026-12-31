// A driver's own pages (the user, 15 Dec 2026): what a driver signed in with his own login sees, read only.
// Notifications (a cash collection recorded for him, a debit or credit, kit issued, a salary slip ready), his
// cash collections, his debits and credits with the document, his salary slips of submitted months only, the
// uniform and kit issued to him, his cash pending. Everything comes from /api/eee-taxi/me, his own rows only.
// Uses $, api, authHeaders, hrEsc, hrMoney, pageAddress, switchTab from the page; the shell lists the pages.
const DV_API = "/api/eee-taxi/me";
const DV_VIEWS = { home: "Notifications", cash: "My cash collections", entries: "My debits and credits", salary: "My salary slips",
  kit: "My uniform and kit", pending: "My cash pending", issues: "Report a problem" };
const _dv = { view: "home", month: "", slip: "", unseen: 0, location: null };

function dvDay(iso) { return iso ? dayText(iso) : ""; }
function dvWhen(iso) { return whenText(iso); }
function dvMoney(value) { return hrMoney(Number(value) || 0); }

// switchTab ends here for the driver's pane: the view _dv.view is drawn.
function dvInit() {
  if (!DV_VIEWS[_dv.view]) _dv.view = "home";
  $("#contentTitle").textContent = `EEE-Taxi — ${DV_VIEWS[_dv.view]}`;
  pageAddress(`eee-me/${_dv.view}`);
  const pane = $("#dvPane");
  pane.innerHTML = `<div class="dv-nav">${Object.entries(DV_VIEWS).map(([key, label]) =>
    `<button type="button" class="mis-chip${key === _dv.view ? " on" : ""}" ${onAttr("dvGo", key)}>${hrEsc(label)}</button>`).join("")}</div>
    <div id="dvBody"></div>`;
  ({ home: dvHome, cash: dvCash, entries: dvEntries, salary: dvSalary, kit: dvKit, pending: dvPending, issues: dvIssues })[_dv.view]();
}
function dvGo(view) { _dv.view = view; _dv.slip = ""; dvInit(); }
function dvSay(text) { $("#dvBody").innerHTML = `<div class="dv-empty">${hrEsc(text)}</div>`; }

// ---- the home dashboard (the user, 15 Dec 2026) ----
// shell.js draws the card and an empty #dvDash on a driver's home; this fills both. The card gets his photo, his
// department, branch and cab, and a bell with the unseen count. Under it one grid of compact cards, the value on
// top and the label under it: Today, Days this month, Cash pending, Debits, Last salary slip, Kit, Location, and
// Deposit held for a rental driver. Tapping a card opens its details in the one panel under the grid: Today and
// Days this month open the attendance panel (the month's figures and the calendar, This month or Last month);
// a money card opens its figures and latest entries with a button to the full page. The tiles come after.
async function dvDashboard() {
  const box = $("#dvDash");
  if (!box) return;
  let home;
  try { home = await api(`${DV_API}/home`, { wait: false }); } catch (error) { box.innerHTML = `<div class="dv-empty">${hrEsc(error.message)}</div>`; return; }
  Object.assign(_dv, { home, attend: null, detail: "", monthIx: 0, cache: {}, unseen: home.unseen, location: home.location });
  const d = home.driver;
  const who = $("#homeWho");
  if (who) who.textContent = ["Driver", d.department, d.branch, d.cab ? `Cab ${d.cab}` : ""].filter(Boolean).join(" · ");
  dvHeroFace(d.photo);
  dvBell();
  box.innerHTML = `<div id="dvGrid">${dvSections()}</div><div class="dv-detail" id="dvDetail" hidden></div>`;
  dvAttendance();
  dvShareLocation();
  dvFlushQueue();
}

// The bell on the card: the unseen count on it, a tap opens the Notifications page.
function dvBell() {
  const acts = document.querySelector("#homePane .home-acts");
  if (!acts) return;
  const unseen = _dv.unseen;
  let bell = acts.querySelector(".dv-bell");
  if (!bell) { bell = document.createElement("button"); bell.type = "button"; bell.className = "home-act dv-bell"; bell.title = "Notifications"; bell.onclick = () => shellOpen("me.home"); acts.prepend(bell); }
  bell.innerHTML = `${shellSvg("bell")}${unseen ? `<b class="dv-bell-n">${unseen > 99 ? "99+" : unseen}</b>` : ""}`;
  const tile = document.querySelector('a.home-tile[data-page="me.home"] span');
  if (tile) tile.innerHTML = `Notifications${unseen ? ` <b class="dv-badge">${unseen} new</b>` : ""}`;
}

// The photo on the home card, in place of the initials.
async function dvHeroFace(photo) {
  const face = $("#homeAvatar");
  if (!photo || !face) return;
  try {
    const response = await fetch(`${DV_API}/photo`, { headers: authHeaders() });
    if (!response.ok) return;
    face.style.backgroundImage = `url("${URL.createObjectURL(await response.blob())}")`;
    face.classList.add("has");
  } catch (error) { console.warn("The driver's photo could not be fetched; the initials stay", error); }
}

function dvCard(key, value, label, small, cls) {
  return `<button type="button" class="dv-stat${_dv.detail === key ? " on" : ""}${cls ? " " + cls : ""}" ${onAttr("dvShow", key)}><b>${value}</b><span>${hrEsc(label)}</span><small>${small ? hrEsc(small) : "&nbsp;"}</small></button>`;
}

// The four questions a driver asks, in order (the user, 20 Dec 2026, "driver dashboard changes, yes go"):
// Today (his punch and his duties), This month (days, hours, his revenue, where the incentives stand), My money
// (pending, debits, the last slip, the deposit), My things (kit, licence). Location is a line, not a figure.
function dvSections() {
  const h = _dv.home, t = h.today, m = h.money, a = _dv.attend, slip = h.last_slip, d = h.driver;
  // A reply from a server not yet carrying the month (a deploy half-way): the home still draws.
  h.month = h.month || { revenue: 0, trips: 0, from: t.date, to: t.date };
  const on = t.in && !t.out, over = t.in && t.out;
  const month = a && a.available ? a.months[0] : null;
  const trips = h.trips_today || [], next = trips.find(one => !one.closed && !one.platform);
  const dl = dvLicence(d), inc = dvIncentives(month, a);
  const section = (title, cards) => `<div class="dv-section"><h4>${title}</h4><div class="dv-grid">${cards.join("")}</div></div>`;
  return dvPunchBar() + section("Today", [
    dvCard("today", on ? "On duty" : over ? "Duty over" : "Not in", "Attendance", on ? `In at ${t.in}` : over ? `In ${t.in} · Out ${t.out}` : "No punch in Truein yet", on ? "ok" : over ? "" : "dim"),
    dvCard("trips", String(trips.length), "Trips today", trips.length ? (next ? `Next ${next.pickup_time || "–"} · ${next.company}` : "All closed") : "No duty booked yet", trips.length ? "" : "dim"),
  ]) + section("This month", [
    dvCard("month", month ? `${month.present}<i>/${month.days_to_work}</i>` : a ? "–" : "…", "Days present",
      month ? `${month.absent} absent${month.missed.length ? ` · ${month.missed.length} no punch-out` : ""}` : a ? "Truein not read" : "Reading Truein…"),
    dvCard("hours", month ? dvHours(month.hours_worked) : a ? "–" : "…", "Hours worked",
      month ? (month.ot_hours ? `Overtime ${dvHours(month.ot_hours)}` : `${dvHours(month.hours_due)} owed for the days present`) : a ? "Truein not read" : "Reading Truein…"),
    dvCard("revenue", dvMoney(h.month.revenue), "My revenue", `${h.month.trips} trip${h.month.trips === 1 ? "" : "s"} · ${dvShort(h.month.from)} to ${dvShort(h.month.to)}`),
    dvCard("incentives", inc.value, "Incentives", inc.line, inc.cls),
  ]) + section("My money", [
    dvCard("pending", dvMoney(m.cash_pending), "Cash pending", m.cash_recoverable > 0 ? `To be recovered ${dvMoney(m.cash_recoverable)}` : m.cash_pending > 0 ? "To hand in at the branch" : "Nothing pending", m.cash_pending > 0 ? "bad" : ""),
    dvCard("entries", dvMoney(m.open_debit), "Debits not taken", m.open_credit ? `Credits due ${dvMoney(m.open_credit)}` : m.recoverable ? `To be recovered ${dvMoney(m.recoverable)}` : "Against you, not yet taken", m.open_debit > 0 ? "bad" : ""),
    dvCard("salary", slip ? dvMoney(slip.net_pay) : "–", "Last salary slip", slip ? `${slip.month_text} · net pay` : "No slip submitted yet"),
    d.deposit_held ? dvCard("deposit", dvMoney(d.deposit_held), "Deposit held", "Rental security deposit") : "",
  ]) + section("My things", [
    dvCard("kit", String(h.kit_pieces), "Kit pieces with you", "Uniform and kit issued"),
    dvCard("licence", dl.value, "Driving licence", dl.line, dl.cls),
  ]) + dvLocationLine();
}
// ---- attendance in this app (20 Dec 2026): punch in and out on his own phone, beside Truein ----
const DV_QUEUE = "eee-punch-queue-v1";
function dvPunchBar() {
  const t = _dv.home.app_today || { open: false, in: null, out: null, geofence: false };
  const open = t.open, last = open ? t.in : t.out;
  const waiting = dvQueue().length;
  const said = last ? `${open ? "In" : "Out"} ${hrEsc(last.time)}${last.branch ? ` at ${hrEsc(last.branch)}` : ""}${last.within ? "" : ` <span class="dv-warn">· ${hrEsc(last.note || "outside the geofence")}</span>`}` : "No punch in the app today";
  return `<div class="dv-punch" id="dvPunch"><button type="button" class="btn${open ? " out" : ""}" ${onAttr("dvPunch", open ? "out" : "in")} ${_dv.punching ? "disabled" : ""}>${_dv.punching ? "Sending…" : open ? "Punch out" : "Punch in"}</button>
    <span><b>${said}</b><br><small>${waiting ? `${waiting} punch${waiting === 1 ? "" : "es"} waiting to be sent · ` : ""}<b>Trial beside Truein — punch on Truein as usual.</b> ${t.geofence ? "Counts within a branch location; a selfie goes with it." : "A selfie goes with it."}${_dv.punchNote ? ` <span class="dv-warn">${hrEsc(_dv.punchNote)}</span>` : ""}</small></span>
    <input type="file" accept="image/*" capture="user" id="dvSelfie" hidden></div>`;
}
// The queue is kept by driver: a punch one driver's phone could not send must never go in under the next
// driver to sign in on that phone.
function dvQueueKey() { return `${DV_QUEUE}:${(currentUser && currentUser.id) || ""}`; }
function dvQueue() { try { return JSON.parse(localStorage.getItem(dvQueueKey()) || "[]"); } catch (error) { console.warn("The punch queue could not be read", error); return []; } }
function dvQueueSet(items) { try { localStorage.setItem(dvQueueKey(), JSON.stringify(items)); } catch (error) { console.warn("The punch queue could not be kept (a full store): the punch is lost, the next one tries again", error); } }
function dvPosition() {
  return new Promise(resolve => {
    if (!navigator.geolocation) { resolve(null); return; }
    navigator.geolocation.getCurrentPosition(p => resolve({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy_m: Math.round(p.coords.accuracy) }),
      () => resolve(null), { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
  });
}
// The button: the camera opens for the selfie, the phone says where it is, and both go with the punch.
function dvPunch(kind) {
  const input = $("#dvSelfie");
  if (!input) return;
  input.value = "";
  input.onchange = async () => {
    const picked = input.files[0];
    if (!picked) return;
    _dv.punching = true; _dv.punchNote = ""; dvGrid();
    const where = await dvPosition();
    const item = { kind, ...(where || {}), device_at: new Date().toISOString() };
    try {
      const file = await dcShrink(picked);
      item.selfie = await dvDataUrl(file);
    } catch (error) { _dv.punching = false; _dv.punchNote = "The selfie could not be read. Try again."; dvGrid(); return; }
    await dvSendPunch(item, true);
  };
  input.click();
}
function dvDataUrl(blob) { return new Promise((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(r.result); r.onerror = reject; r.readAsDataURL(blob); }); }
async function dvSendPunch(item, fresh) {
  const form = new FormData();
  for (const key of ["kind", "lat", "lng", "accuracy_m", "device_at"]) if (item[key] != null) form.append(key, item[key]);
  try {
    const blob = await (await fetch(item.selfie)).blob();
    form.append("selfie", blob, "selfie.jpg");
    const body = await api(`${DV_API}/punch`, { method: "POST", body: form });
    _dv.home.app_today = body.today;
    _dv.punchNote = "";       // the bar reads the last punch's own note; nothing to say twice
  } catch (error) {
    // Refused by the server: say why. Not reached at all, or told to come back later (429): keep it and send it on the next open.
    if (error.status && error.status < 500 && error.status !== 429) _dv.punchNote = error.message;
    else if (fresh) { dvQueueSet([...dvQueue(), item]); _dv.punchNote = "No network: the punch is kept on the phone and goes when you next open the app."; }
    else return false;
  } finally { _dv.punching = false; dvGrid(); }
  return true;
}
// What the phone could not send before goes now, oldest first, with the time it was pressed.
async function dvFlushQueue() {
  const items = dvQueue();
  if (!items.length) return;
  for (const item of items) {
    const sent = await dvSendPunch(item, false);
    // Taken off the queue as it stands now, so a punch queued while this ran is kept.
    if (sent) dvQueueSet(dvQueue().filter(one => one.device_at !== item.device_at));
  }
  dvGrid();
}

function dvLocationLine() {
  const loc = _dv.home.location;
  return `<button type="button" class="dv-loc${_dv.detail === "location" ? " on" : ""}" onclick="dvShow('location')">${shellSvg("map-pin")}<span>${loc ? `Location shared ${hrEsc(dvWhen(loc.at))}` : "Location not shared — allow it on the phone"}</span></button>`;
}
// The licence against today, the same reading as a cab's papers (vmExpiry, eee_vehicles.js).
function dvLicence(d) {
  const e = vmExpiry(d.dl_expiry);
  if (e.state === "none") return { value: "No date", line: d.dl_number ? `DL ${d.dl_number} · ask HR to add the expiry` : "No licence on your file", cls: "dim" };
  if (e.state === "expired") return { value: "Expired", line: `${e.label} · ${d.dl_expiry}`, cls: "bad" };
  if (e.state === "due") return { value: e.days === 0 ? "Today" : `${e.days} day${e.days === 1 ? "" : "s"}`, line: `Renew before ${d.dl_expiry}`, cls: "bad" };
  return { value: "Valid", line: `Till ${d.dl_expiry}`, cls: "ok" };
}
// Where the incentives stand, in the salary sheet's own words. Never an amount: pay is on a submitted slip.
const DV_INCENTIVES = [["attendance", "Attendance"], ["quality", "Quality"], ["senior", "Senior driver"], ["top", "Top revenue"]];
function dvIncentiveState(word) {
  const w = String(word || "").toLowerCase();
  if (!w || /not known/.test(w)) return "unknown";
  if (/not earned|missed/.test(w)) return "lost";
  if (/earned|granted/.test(w)) return "earned";
  return "open";
}
function dvIncentives(month, a) {
  if (!month) return { value: a ? "–" : "…", line: a ? "Truein not read" : "Reading Truein…", cls: "dim" };
  const states = DV_INCENTIVES.map(([key, name]) => [name, dvIncentiveState(month.incentives[key]), month.incentives[key]]);
  const earned = states.filter(one => one[1] === "earned").length, lost = states.filter(one => one[1] === "lost");
  const left = Math.max(0, month.days_to_work - month.present);
  if (!month.full) return { value: left ? `${left} day${left === 1 ? "" : "s"}` : "On track", line: left ? `more for the attendance incentive${lost.length ? ` · ${lost[0][0]} at risk` : ""}` : "Days to work complete", cls: lost.length ? "bad" : left ? "" : "ok" };
  return { value: `${earned} of ${states.length}`, line: lost.length ? `${lost.map(one => one[0]).join(", ")} not earned` : "earned this month", cls: lost.length ? "bad" : "ok" };
}

function dvGrid() { const grid = $("#dvGrid"); if (grid) grid.innerHTML = dvSections(); }

// A card tapped: its details in the panel under the grid; the same card again closes it.
async function dvShow(key) {
  _dv.detail = _dv.detail === key ? "" : key;
  dvGrid();
  const panel = $("#dvDetail");
  if (!panel) return;
  if (!_dv.detail) { panel.hidden = true; panel.innerHTML = ""; return; }
  panel.hidden = false;
  panel.innerHTML = appTaxi("Getting the details…");
  const html = await ({ today: dvAttendancePanel, month: dvAttendancePanel, hours: dvAttendancePanel, pending: dvPendingPanel, entries: dvEntriesPanel,
    salary: dvSalaryPanel, kit: dvKitPanel, location: dvLocationPanel, deposit: dvDepositPanel, trips: dvTripsPanel,
    revenue: dvRevenuePanel, incentives: dvIncentivesPanel, licence: dvLicencePanel })[key]();
  if (_dv.detail === key) { panel.innerHTML = html; if (window.innerWidth <= 760) panel.scrollIntoView({ behavior: "smooth", block: "nearest" }); }
}
function dvPanel(title, body, page, pageLabel) {
  return `<div class="dv-top"><div class="dv-kicker">${title}</div><div class="dv-acts" style="margin:0">${page ? `<button type="button" class="ch-quick" ${onAttr("shellOpen", page)}>${hrEsc(pageLabel || "Open the page")}</button>` : ""}<button type="button" class="ch-quick" ${onAttr("dvShow", _dv.detail)} aria-label="Close">×</button></div></div>${body}`;
}
async function dvGet(path) {
  if (!_dv.cache[path]) _dv.cache[path] = await api(`${DV_API}${path}`, { wait: false });
  return _dv.cache[path];
}

// ---- attendance: the month's figures and the calendar, This month or Last month ----
async function dvAttendance() {
  let body;
  try { body = await api(`${DV_API}/attendance`, { wait: false }); } catch (error) { body = { available: false, reason: error.message, months: [] }; }
  _dv.attend = body;
  dvGrid();
  const panel = $("#dvDetail");
  if (panel && ["today", "month", "hours"].includes(_dv.detail)) panel.innerHTML = dvAttendancePanel();
  if (panel && _dv.detail === "incentives") panel.innerHTML = dvIncentivesPanel();
}
function dvPickMonth(ix) { _dv.monthIx = ix; const panel = $("#dvDetail"); if (panel) panel.innerHTML = dvAttendancePanel(); }
function dvAttendancePanel() {
  const a = _dv.attend, t = _dv.home.today;
  const today = t.in && !t.out ? `On duty since ${t.in}` : t.in ? `In ${t.in}, Out ${t.out}` : "No punch in Truein today yet";
  if (!a) return dvPanel("Attendance", '<div class="meta">Reading this month and last month from Truein…</div>');
  if (!a.available) return dvPanel("Attendance", `<div class="meta">${hrEsc(today)}</div><div class="meta dv-warn">${hrEsc(a.reason)}</div>`);
  const m = a.months[_dv.monthIx] || a.months[0], current = m === a.months[0];
  const pct = m.days_to_work ? Math.min(100, Math.round(m.present / m.days_to_work * 100)) : 0;
  const left = Math.max(0, m.days_to_work - m.present);
  const line = !left ? "Days to work complete" : current ? `${left} more day${left === 1 ? "" : "s"} to complete ${m.days_to_work}` : `${left} day${left === 1 ? "" : "s"} short of ${m.days_to_work}`;
  const facts = [["Present", m.present], ["Absent", m.absent], ["Hours", dvHours(m.hours_worked)], ["Overtime", dvHours(m.ot_hours)], ["No punch-out", m.missed.length]];
  const tabs = a.months.map((one, ix) => `<button type="button" class="mis-chip${ix === _dv.monthIx ? " on" : ""}" ${onAttr("dvPickMonth", ix)}>${ix === 0 ? "This month" : "Last month"}</button>`).join("");
  return dvPanel(`Attendance · ${hrEsc(m.month_text)}`, `<div class="dv-nav" style="margin:8px 0">${tabs}</div>
    ${current ? `<div class="meta">Today: ${hrEsc(today)}</div>` : ""}
    <div class="dv-days"><b>${m.present}</b><span>of ${m.days_to_work} days to work${current ? ` · ${m.days_so_far} day${m.days_so_far === 1 ? "" : "s"} gone` : ""} · ${m.shift_hours} h a day, ${m.weekly_offs} offs</span></div>
    <div class="dv-bar"><i style="width:${pct}%"></i></div><div class="meta">${hrEsc(line)}</div>
    <div class="dv-facts">${facts.map(([k, v]) => `<div><span>${k}</span><b>${hrEsc(String(v))}</b></div>`).join("")}</div>
    ${m.missed.length ? `<div class="meta dv-warn">No punch-out on ${m.missed.map(x => hrEsc(dvShort(x.date))).join(", ")}: counted absent until HR corrects it in Truein.</div>` : ""}
    ${dvCalendar(m)}`);
}
const DV_DAY_WORDS = { paired: "worked", open: "on duty", missed: "no punch-out", none: "no duty" };   // a day's colour, in words
function dvCalendar(m) {
  const lead = (new Date(`${m.from}T00:00:00`).getDay() + 6) % 7;   // Monday first
  const said = c => `${dvShort(c.date)}: ${[DV_DAY_WORDS[c.state], c.in ? `in ${c.in}${c.out ? ", out " + c.out : ""}` : ""].filter(Boolean).join(", ")}`;
  const cells = m.days.map(c => `<i class="${c.state}" title="${hrEsc(said(c))}">${Number(c.date.slice(8))}</i>`);
  return `<div class="dv-cal"><s>M</s><s>T</s><s>W</s><s>T</s><s>F</s><s>S</s><s>S</s>${'<i class="blank"></i>'.repeat(lead)}${cells.join("")}</div>
    <div class="dv-legend"><i class="paired"></i>Worked <i class="open"></i>On duty <i class="missed"></i>No punch-out <i class="none"></i>No duty</div>`;
}
function dvHours(hours) { const n = Number(hours) || 0, whole = Math.floor(n), mins = Math.round((n - whole) * 60); return mins ? `${whole} h ${mins} m` : `${whole} h`; }
function dvShort(iso) { return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" }); }

// ---- the money cards' details: the figures and the latest entries, the full page a button away ----
function dvRows(rows, line, empty) {
  return rows.length ? rows.slice(0, 5).map(line).join("") + (rows.length > 5 ? `<div class="meta">and ${rows.length - 5} more on the page</div>` : "") : `<div class="meta">${hrEsc(empty)}</div>`;
}
function dvRecover(amount) { return amount > 0 ? `<div class="dv-sum"><span>To be recovered</span><b class="dc-debit">${dvMoney(amount)}</b></div>` : ""; }
async function dvPendingPanel() {
  let body;
  try { body = await dvGet("/cash-pending"); } catch (error) { return dvPanel("Cash pending", `<div class="meta">${hrEsc(error.message)}</div>`); }
  return dvPanel("Cash pending", `<div class="dv-sums">${Object.entries(body.pending).map(([name, amount]) => `<div class="dv-sum"><span>${hrEsc(name.replace(" Cash Pending", ""))}</span><b class="${amount > 0 ? "dc-debit" : ""}">${dvMoney(amount)}</b></div>`).join("")}${dvRecover(body.recoverable)}</div>
    ${dvRows(body.rows, r => `<div class="dv-line"><b>${hrEsc(r.reason.replace(" Cash Pending", ""))} · ${hrEsc(dvDay(r.entry_at))}<small class="meta"> ${hrEsc(dvState(r))}</small></b><span class="${r.amount_type === "Debit" ? "dc-debit" : "dc-credit"}">${r.amount_type === "Credit" ? "-" : ""}${dvMoney(r.amount)}</span></div>`, "No cash pending.")}`,
    "me.pending", "My cash pending");
}
async function dvEntriesPanel() {
  let body;
  try { body = await dvGet("/entries"); } catch (error) { return dvPanel("Debits and credits", `<div class="meta">${hrEsc(error.message)}</div>`); }
  const t = body.totals;
  return dvPanel("Debits and credits", `<div class="dv-sums"><div class="dv-sum"><span>Debits not taken yet</span><b class="dc-debit">${dvMoney(t.open_debit)}</b></div>
      <div class="dv-sum"><span>Credits not paid yet</span><b class="dc-credit">${dvMoney(t.open_credit)}</b></div>
      ${t.recoverable ? `<div class="dv-sum"><span>To be recovered</span><b class="dc-debit">${dvMoney(t.recoverable)}</b></div>` : ""}</div>
    ${dvRows(body.rows, r => `<div class="dv-line"><b>${hrEsc(r.reason)} · ${hrEsc(dvDay(r.entry_at))}<small class="meta"> ${hrEsc(dvState(r))}</small></b><span class="${r.amount_type === "Debit" ? "dc-debit" : "dc-credit"}">${dvMoney(r.amount)}</span></div>`, "No debit or credit against you.")}`,
    "me.entries", "My debits and credits");
}
// A month on the home's salary panel: remembers the slip and opens My salary slips on it.
function dvSlipOpen(month) { _dv.slip = month; shellOpen("me.salary"); }
async function dvSalaryPanel() {
  let body;
  try { body = await dvGet("/salary"); } catch (error) { return dvPanel("Salary slips", `<div class="meta">${hrEsc(error.message)}</div>`); }
  return dvPanel("Salary slips", dvRows(body.months, m => `<button type="button" class="dv-line dv-click" ${onAttr("dvSlipOpen", m.month)}><b>${hrEsc(m.month_text)}<small class="meta"> ${m.days_present != null ? m.days_present + " days present" : ""}</small></b><span>${dvMoney(m.net_pay)}</span></button>`,
    "No salary slip yet. A slip shows once HR has submitted the month's salary."), "me.salary", "My salary slips");
}
async function dvKitPanel() {
  let body;
  try { body = await dvGet("/assets"); } catch (error) { return dvPanel("Uniform and kit", `<div class="meta">${hrEsc(error.message)}</div>`); }
  return dvPanel("Uniform and kit", body.pieces.length ? `<div class="dv-facts dv-kit">${body.pieces.map(([item, n]) => `<div><span>${hrEsc(item)}</span><b>${n}</b></div>`).join("")}</div>` : '<div class="meta">No uniform or kit issued to you yet.</div>',
    "me.kit", "My uniform and kit");
}
function dvLocationPanel() {
  const loc = _dv.home.location;
  return dvPanel("My location", `<div class="meta">${loc ? `Shared ${hrEsc(dvWhen(loc.at))}${loc.accuracy_m ? ` · within ${loc.accuracy_m} m` : ""}` : "Not shared yet"}${_dv.locationNote ? ` · <span class="dv-warn">${hrEsc(_dv.locationNote)}</span>` : ""}</div>
    ${loc ? `<div class="dv-acts"><a class="ch-quick" href="${hrEsc(loc.map_url)}" target="_blank" rel="noopener">Open map</a></div>` : ""}
    <div class="meta">Your phone's location is sent to the office each time you open the app.</div>`);
}
// ---- today's duties, the month's revenue, the incentives and the licence ----
function dvTripsPanel() {
  const trips = _dv.home.trips_today || [];
  const pill = one => one.platform ? '<span class="pg-pill off">Day</span>' : one.closed ? '<span class="pg-pill ok">Closed</span>' : one.in_pipeline ? '<span class="pg-pill warn">Pipeline</span>' : '<span class="pg-pill warn">Open</span>';
  return dvPanel(`Trips today · ${hrEsc(dvDay(_dv.home.today.date))}`, trips.length
    ? trips.map(one => `<div class="dv-line dv-trip"><b>${hrEsc(one.pickup_time || "–")} · ${hrEsc(one.company)}${one.guest ? ` · ${hrEsc(one.guest)}` : ""}<small class="meta">${one.platform ? "Your day on the platform" : `${hrEsc(one.from || "?")} → ${hrEsc(one.to || "?")}`}${one.cab ? ` · ${hrEsc(one.cab)}` : ""}</small></b>${pill(one)}</div>`).join("")
    : '<div class="meta">No duty booked for you today. A trip the dispatcher opens for you shows here.</div>');
}
function dvRevenuePanel() {
  const m = _dv.home.month;
  return dvPanel("My revenue this month", `<div class="dv-days"><b>${dvMoney(m.revenue)}</b><span>${m.trips} trip${m.trips === 1 ? "" : "s"} · ${hrEsc(dvShort(m.from))} to ${hrEsc(dvShort(m.to))}</span></div>
    <div class="meta">The Trip Fare of your corporate trips and your Uber and Rapido days in the MIS, as the office has entered them. This is what the senior driver and top revenue incentives are decided on.</div>`);
}
function dvIncentivesPanel() {
  const a = _dv.attend, month = a && a.available ? a.months[0] : null;
  if (!month) return dvPanel("Incentives", `<div class="meta">${a ? hrEsc(a.reason || "Truein not read") : "Reading this month from Truein…"}</div>`);
  const left = Math.max(0, month.days_to_work - month.present);
  const tone = { earned: "ok", lost: "bad", open: "warn", unknown: "off" };
  return dvPanel(`Incentives · ${hrEsc(month.month_text)}`, `<div class="dv-facts dv-kit">${DV_INCENTIVES.map(([key, name]) => {
      const word = month.incentives[key] || "Not known";
      return `<div><span>${name}</span><b><span class="pg-pill ${tone[dvIncentiveState(word)]}">${hrEsc(word)}</span></b></div>`; }).join("")}</div>
    <div class="meta">${month.full ? "Decided on the whole month." : left ? `${left} more day${left === 1 ? "" : "s"} present completes the days to work for the attendance incentive. The rest are decided when the month is over.` : "Days to work complete. The rest are decided when the month is over."}</div>
    <div class="meta">A challan or a penalty in the month costs the quality incentive; the senior and top revenue incentives go by your revenue.</div>`);
}
function dvLicencePanel() {
  const d = _dv.home.driver, dl = dvLicence(d);
  return dvPanel("Driving licence", `<div class="dv-facts dv-kit"><div><span>DL number</span><b>${hrEsc(d.dl_number || "–")}</b></div><div><span>Valid till</span><b>${hrEsc(d.dl_expiry || "–")}</b></div><div><span>Standing</span><b>${hrEsc(dl.value)}</b></div></div>
    <div class="meta">${dl.cls === "bad" ? "Renew it and give HR the new licence, or you cannot be put on a duty." : "The expiry is what HR holds in Truein or on your file. Tell HR if it is wrong."}</div>`);
}
function dvDepositPanel() {
  const d = _dv.home.driver;
  return dvPanel("Deposit held", `<div class="meta">The security deposit held for your rental cab${d.cab ? ` ${hrEsc(d.cab)}` : ""}: ${dvMoney(d.deposit_held)}.</div>`);
}

// Where the phone is: sent once each time the home opens (the phone asks the driver's leave the first time).
function dvShareLocation() {
  if (!navigator.geolocation) return;
  const refresh = () => { dvGrid(); if (_dv.detail === "location") { const panel = $("#dvDetail"); if (panel) panel.innerHTML = dvLocationPanel(); } };
  navigator.geolocation.getCurrentPosition(async position => {
    const { latitude: lat, longitude: lng, accuracy } = position.coords;
    try {
      const body = await api(`${DV_API}/location`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lat, lng, accuracy_m: accuracy }) });
      _dv.home.location = _dv.location = body.location;
      _dv.locationNote = "";
    } catch (error) { _dv.locationNote = "Could not send it just now."; }
    refresh();
  }, error => {
    if (error.code === 1) { _dv.locationNote = "Location is blocked for this app on your phone. Allow it in the phone's settings."; refresh(); }
  }, { enableHighAccuracy: false, timeout: 15000, maximumAge: 60000 });
}

// ---- notifications and the driver's card ----
async function dvHome() {
  let home;
  try { home = await api(`${DV_API}/home`); } catch (error) { dvSay(error.message); return; }
  const d = home.driver;
  const notes = home.notifications;
  $("#dvBody").innerHTML = `<div class="dv-card dv-me">
      <span class="drv-face lg none" id="dvFace">${hrEsc((d.name || "?").split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase())}</span>
      <div><b>${hrEsc(d.name)}</b><span class="hr-sub">${hrEsc(d.truein_id)} · ${hrEsc(d.department || "")}${d.branch ? " · " + hrEsc(d.branch) : ""}</span>
      ${d.cab ? `<span class="hr-sub">Cab ${hrEsc(d.cab)}${d.deposit_held ? ` · deposit held ${dvMoney(d.deposit_held)}` : ""}</span>` : ""}</div></div>
    <h3 class="dv-h">Notifications ${home.unseen ? `<span class="dv-badge">${home.unseen} new</span>` : ""}</h3>
    ${notes.length ? notes.map(n => `<div class="dv-card dv-note${n.seen ? "" : " unread"}">
        <div class="dv-top"><span class="hr-pill ${n.kind === "debit" ? "missed" : n.kind === "credit" || n.kind === "salary" ? "earned" : "on-track"}">${hrEsc(n.what)}</span><span class="meta">${hrEsc(dvWhen(n.at))}</span></div>
        <b>${hrEsc(n.title)}</b>${n.text ? `<div class="meta">${hrEsc(n.text)}</div>` : ""}
        ${n.kind === "debit" || n.kind === "credit" ? '<button type="button" class="ch-quick" onclick="dvGo(\'entries\')">See the entry</button>' : n.kind === "cash_collection" ? '<button type="button" class="ch-quick" onclick="dvGo(\'cash\')">See the collection</button>' : n.kind === "salary" ? '<button type="button" class="ch-quick" onclick="dvGo(\'salary\')">See the slip</button>' : n.kind === "asset" ? '<button type="button" class="ch-quick" onclick="dvGo(\'kit\')">See the kit</button>' : n.kind === "maint_decision" ? '<button type="button" class="ch-quick" onclick="dvGo(\'issues\')">See the issue</button>' : ""}
      </div>`).join("") : '<div class="dv-empty">Nothing yet. You will see here every cash collection recorded for you, every debit or credit against you, kit issued to you and your salary slips.</div>'}`;
  dvFace(d.photo);
  if (home.unseen) {
    try { await api(`${DV_API}/notifications/seen`, { method: "POST" }); _dv.unseen = 0; } catch (error) { console.warn("The notifications could not be marked seen; next time", error); }
  }
}
async function dvFace(photo) {
  if (!photo) return;
  try {
    const response = await fetch(`${DV_API}/photo`, { headers: authHeaders() });
    if (!response.ok) return;
    const face = $("#dvFace");
    if (!face) return;
    face.style.backgroundImage = `url("${URL.createObjectURL(await response.blob())}")`;
    face.classList.add("has");
    face.classList.remove("none");
  } catch (error) { console.warn("The driver's photo could not be fetched; the initials stay", error); }
}

// The document of an entry or the photo of a collection: fetched with the sign-in token, shown in a new tab.
async function dvOpen(url, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await fetch(url, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open it. Try again.");
    const address = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = address; else window.location.assign(address);
    setTimeout(() => URL.revokeObjectURL(address), 60000);
  } catch (error) { if (tab) tab.close(); appSay(error.message, { tone: "err" }); }
  finally { button.disabled = false; }
}

// ---- cash collections ----
async function dvCash() {
  let body;
  try { body = await api(`${DV_API}/cash-collections?month=${encodeURIComponent(_dv.month)}`); } catch (error) { dvSay(error.message); return; }
  const months = body.months.map(m => `<option value="${m}"${m === _dv.month ? " selected" : ""}>${hrEsc(dvMonthText(m))}</option>`).join("");
  $("#dvBody").innerHTML = `<div class="dv-tools"><select onchange="_dv.month = this.value; dvCash()"><option value="">All months</option>${months}</select>
      <span class="meta">${body.totals.rows} collection${body.totals.rows === 1 ? "" : "s"} · cash ${dvMoney(body.totals.cash)} · online ${dvMoney(body.totals.online)}</span></div>
    ${body.rows.length ? body.rows.map(r => `<div class="dv-card">
        <div class="dv-top"><b>${hrEsc(r.client || "Several clients")}</b><b class="dv-amt">${dvMoney(r.cash + r.online)}</b></div>
        <div class="meta">${hrEsc(dvWhen(r.collected_at))} · ${hrEsc(r.branch)}${r.vehicle_no ? " · " + hrEsc(r.vehicle_no) : ""}</div>
        <div class="meta">Cash ${dvMoney(r.cash)} · Online ${dvMoney(r.online)}${r.order_ids ? " · Order " + hrEsc(r.order_ids) : ""}${r.parking_toll + r.misc_expense ? " · Expenses " + dvMoney(r.parking_toll + r.misc_expense) : ""}</div>
        ${r.remarks ? `<div class="meta">${hrEsc(r.remarks)}</div>` : ""}
        <div class="dv-acts">${r.files.map(f => `<button type="button" class="btn secondary xs" ${onAttr("dvOpen", `${DV_API}/cash-collections/${r.id}/files/${f.id}`)} data-el>${f.kind === "online" ? "Payment photo" : "Expense photo"}</button>`).join("")}${!r.files.length && r.in_appsheet ? '<span class="meta">Photos in AppSheet</span>' : ""}</div>
      </div>`).join("") : '<div class="dv-empty">No cash collection recorded for you yet.</div>'}`;
}
function dvMonthText(month) {
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1, 1)).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
}

// ---- debits and credits ----
function dvState(r) {
  if (r.status === "recoverable") return r.amount_type === "Debit" ? "Comes off your next salary" : "To be paid to you";
  if (r.status === "settled") return r.amount_type === "Debit" ? "Taken from the salary" : "Paid with the salary";
  return r.amount_type === "Debit" ? "Not taken from the salary yet" : "Not paid yet";
}
async function dvEntries() {
  let body;
  try { body = await api(`${DV_API}/entries`); } catch (error) { dvSay(error.message); return; }
  const t = body.totals;
  $("#dvBody").innerHTML = `<div class="dv-sums">
      <div class="dv-sum"><span>Debits not taken yet</span><b class="dc-debit">${dvMoney(t.open_debit)}</b></div>
      <div class="dv-sum"><span>Credits not paid yet</span><b class="dc-credit">${dvMoney(t.open_credit)}</b></div>
      ${t.recoverable ? `<div class="dv-sum"><span>To be recovered</span><b class="dc-debit">${dvMoney(t.recoverable)}</b></div>` : ""}</div>
    ${body.rows.length ? body.rows.map(r => `<div class="dv-card">
        <div class="dv-top"><span class="hr-pill ${r.amount_type === "Debit" ? "missed" : "earned"}">${hrEsc(r.amount_type)}</span><b class="dv-amt ${r.amount_type === "Debit" ? "dc-debit" : "dc-credit"}">${dvMoney(r.amount)}</b></div>
        <b>${hrEsc(r.reason)}</b>
        <div class="meta">${hrEsc(dvDay(r.entry_at))} · ${hrEsc(r.branch || "")}${r.debit_month ? " · from the salary of " + hrEsc(dvMonthText(r.debit_month)) : ""} · ${hrEsc(dvState(r))}</div>
        ${r.remarks ? `<div class="meta">${hrEsc(r.remarks)}</div>` : ""}
        <div class="dv-acts">${r.evidence ? `<button type="button" class="btn secondary xs" ${onAttr("dvOpen", `${DV_API}/entries/${r.id}/evidence`)} data-el>Document</button>` : r.in_appsheet ? '<span class="meta">Document in AppSheet</span>' : ""}</div>
      </div>`).join("") : '<div class="dv-empty">No debit or credit against you.</div>'}`;
}

// ---- salary slips: submitted months only ----
async function dvSalary() {
  if (_dv.slip) { dvSlip(_dv.slip); return; }
  let body;
  try { body = await api(`${DV_API}/salary`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = body.months.length ? `<p class="meta">A slip shows once HR has submitted the month's salary.</p>` + body.months.map(m => `<button type="button" class="dv-card dv-click" ${onAttr("dvSlipShow", m.month)}>
      <div class="dv-top"><b>${hrEsc(m.month_text)}</b><b class="dv-amt">${dvMoney(m.net_pay)}</b></div>
      <div class="meta">Net pay · ${m.days_present != null ? m.days_present + " days present · " : ""}submitted ${hrEsc(dvWhen(m.submitted_at))}</div></button>`).join("")
    : '<div class="dv-empty">No salary slip yet. A slip shows here once HR has submitted the month\'s salary.</div>';
}
// A month on My salary slips: remembers the slip and redraws the page on it.
function dvSlipShow(month) { _dv.slip = month; dvSalary(); }
async function dvSlip(month) {
  let slip;
  try { slip = await api(`${DV_API}/salary/${encodeURIComponent(month)}`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = `<button type="button" class="mis-chip" onclick="_dv.slip = ''; dvSalary()">‹ All months</button>
    <div class="dv-card"><div class="dv-top"><b>Salary slip, ${hrEsc(slip.month_text)}</b><b class="dv-amt">${dvMoney(slip.net_pay)}</b></div>
      <div class="meta">Submitted ${hrEsc(dvWhen(slip.submitted_at))}</div>
      <div class="dv-acts"><button type="button" class="btn sm" ${onAttr("dvSlipPdf", month)} data-el>Download the slip (PDF)</button></div>
      <dl class="dm-facts dv-slip">${slip.lines.map(l => `<div><dt>${hrEsc(l.label)}</dt><dd>${hrEsc(typeof l.value === "number" ? l.value.toLocaleString("en-IN") : String(l.value))}</dd></div>`).join("")}</dl></div>`;
}

// The slip as the company's own PDF. It is behind the login, so it is fetched and then saved, the way
// the driver's other files are; the server names the file.
async function dvSlipPdf(month, button) {
  const was = button.textContent;
  button.disabled = true;
  button.textContent = "Getting it\u2026";
  try {
    const response = await fetch(`${DV_API}/salary/${encodeURIComponent(month)}/slip`, { headers: authHeaders() });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || "The slip could not be made.");
    const blob = await response.blob();
    const named = (response.headers.get("content-disposition") || "").match(/filename\*=UTF-8''([^;]+)/);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = named ? decodeURIComponent(named[1]) : `Salary slip ${month}.pdf`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 20000);
  } catch (error) { appSay(error.message, { tone: "err" }); }   // a toast: dvSay would replace the slip on screen
  button.disabled = false;
  button.textContent = was;
}

// ---- uniform and kit ----
async function dvKit() {
  let body;
  try { body = await api(`${DV_API}/assets`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = (body.pieces.length ? `<div class="dv-card"><b>With you</b><div class="meta">${body.pieces.map(([item, n]) => `${hrEsc(item)} ${n}`).join(" · ")}</div></div>` : "")
    + (body.rows.length ? body.rows.map(r => `<div class="dv-card">
        <div class="dv-top"><b>${hrEsc(dvDay(r.date))}</b><span class="meta">${r.quantity} piece${r.quantity === 1 ? "" : "s"}${r.history ? " · AppSheet" : ""}</span></div>
        <div class="meta">${r.lines.map(l => `${hrEsc(l.item)} × ${l.quantity}`).join(" · ")}</div>${r.remarks ? `<div class="meta">${hrEsc(r.remarks)}</div>` : ""}
      </div>`).join("") : '<div class="dv-empty">No uniform or kit issued to you yet.</div>');
}

// ---- cash pending ----
async function dvPending() {
  let body;
  try { body = await api(`${DV_API}/cash-pending`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = `<div class="dv-sums">${Object.entries(body.pending).map(([name, amount]) => `<div class="dv-sum"><span>${hrEsc(name.replace(" Cash Pending", ""))}</span><b class="${amount > 0 ? "dc-debit" : ""}">${dvMoney(amount)}</b></div>`).join("")}
      <div class="dv-sum"><span>Total pending</span><b class="${body.total > 0 ? "dc-debit" : ""}">${dvMoney(body.total)}</b></div>${dvRecover(body.recoverable)}</div>
    <p class="meta">Cash collected on MMT, Uber or Rapido and not handed in yet; a minus is cash handed in beyond what was collected.</p>
    ${body.rows.length ? body.rows.map(r => `<div class="dv-card"><div class="dv-top"><b>${hrEsc(r.reason)}</b><b class="dv-amt ${r.amount_type === "Debit" ? "dc-debit" : "dc-credit"}">${r.amount_type === "Credit" ? "-" : ""}${dvMoney(r.amount)}</b></div>
        <div class="meta">${hrEsc(dvDay(r.entry_at))} · ${hrEsc(dvState(r))}${r.remarks ? " · " + hrEsc(r.remarks) : ""}</div></div>`).join("") : '<div class="dv-empty">No cash pending.</div>'}`;
}

// ---- a problem with the cab (Maintenance, Job cards; 21 Dec 2026) ----
// The driver reports it with photos; the maintenance manager approves it into a job card or declines it with
// a reason, and he is told either way. His own issues are listed under the form with what became of each.
async function dvIssues() {
  let body;
  try { body = await api(`${DV_API}/issues`); } catch (error) { dvSay(error.message); return; }
  const pill = r => `<span class="hr-pill ${r.status === "approved" ? "earned" : r.status === "declined" ? "missed" : "on-track"}">${r.status === "pending" ? "Waiting" : r.status === "approved" ? "Taken up" : "Declined"}</span>`;
  $("#dvBody").innerHTML = `<form class="dv-card" id="dvIssueForm" novalidate>
      <b>Report a problem with the cab</b>
      <p class="meta">Say what is wrong and add photos. The maintenance manager decides and you are told here.</p>
      <label class="field">Cab${cabPickMarkup('<input type="text" id="dvIssueCab" placeholder="Type the number, e.g. 3509" />', "dvIssueCabList")}</label>
      <label class="field">What kind<select id="dvIssueKind"><option value="">–</option>${body.categories.map(c => `<option value="${hrEsc(c)}">${hrEsc(c)}</option>`).join("")}</select></label>
      <label class="field">What is wrong<textarea id="dvIssueText" rows="3" maxlength="1000" placeholder="Brakes, AC, a noise, a light…"></textarea></label>
      <label class="field">Photos<input type="file" id="dvIssuePhotos" accept="image/*" multiple capture="environment"></label>
      <div class="mis-foot"><span id="dvIssueErr"></span></div>
      <button type="submit" class="btn">Send to maintenance</button>
    </form>
    <h3 class="dv-h">My issues</h3>
    ${body.issues.length ? body.issues.map(r => `<div class="dv-card">
        <div class="dv-top"><b>${hrEsc(r.vehicle_no)}${r.category ? " · " + hrEsc(r.category) : ""}</b>${pill(r)}</div>
        <div class="meta">${hrEsc(dvWhen(r.created_at))}</div>
        <div>${hrEsc(r.complaint)}</div>
        ${r.status !== "pending" ? `<div class="meta">${r.status === "approved" ? "Taken up" : "Declined"} by ${hrEsc(r.decided_by || "")}${r.decision_note ? ": " + hrEsc(r.decision_note) : ""}</div>` : ""}
        ${r.job ? `<div class="meta">Job card ${hrEsc(r.job.number)} · ${hrEsc(r.job.status_label)}${r.job.workshop_name ? " · " + hrEsc(r.job.workshop_name) : ""}</div>` : ""}
        ${r.photos.length ? `<div class="meta">${r.photos.length} photo${r.photos.length === 1 ? "" : "s"}</div>` : ""}
      </div>`).join("") : '<div class="dv-empty">Nothing reported yet.</div>'}`;
  cabPick($("#dvIssueCab"), { cabs: () => body.cabs });
  let sending = false;   // a second tap on a slow line must not file the problem twice
  $("#dvIssueForm").onsubmit = async event => {
    event.preventDefault();
    if (sending) return;
    const err = $("#dvIssueErr");
    const data = { vehicle_no: (cabPicked($("#dvIssueCab")) || {}).vehicle_no || "", category: $("#dvIssueKind").value, complaint: $("#dvIssueText").value.trim() };
    if (!data.vehicle_no || data.complaint.length < 3) { err.textContent = "Pick the cab and say what is wrong."; return; }
    sending = true;
    err.textContent = "Sending…";
    try {
      const form = new FormData();
      form.append("data", JSON.stringify(data));
      for (const file of Array.from($("#dvIssuePhotos").files || [])) {
        form.append("photos", file.type.startsWith("image/") ? await dcShrink(file) : file, file.name);
      }
      await api(`${DV_API}/issues`, { method: "POST", body: form });
      dvIssues();
    } catch (error) { err.textContent = error.message; sending = false; }
  };
}
