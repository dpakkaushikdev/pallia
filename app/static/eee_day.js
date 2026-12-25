// EEE-Taxi -> MIS -> Day report: one day in full, as the dispatcher's morning report (the user, 18 Dec 2026:
// "a dashboard screen which gives a very detailed last day insights, should have interactive filters").
// The server sends the day's trips and drivers once (Get data); every figure here is worked out from them, so
// the client, team and shift filters and the search recompute the cards, the client table, the bars and the
// driver table without asking again. Uses $, $$, api, authToken from index.html; hrEsc, hrMoney, hrDayText,
// hrToday from eee_hr.js; filterTable, hrHead, hrFilterMarks, hrPassesColumns, hrSorted from eee_hr_filter.js.

const DY_API = "/api/eee-taxi/mis/day";
const DY_TEAMS = ["ETS", "ADHOC", "TATA", "Rental", "Part Time", "Hired"];
const _dy = { report: null, started: false, clients: new Set(), teams: new Set(), shifts: new Set(), filters: {}, sort: null };

// The driver table's columns, with the Excel-like filter of eee_hr_filter.js on each.
const DY_COLUMNS = [
  { key: "name", name: "Driver", values: row => [row.name], cell: row => `<b>${hrEsc(row.name)}</b>` },
  { key: "id", name: "Truein ID", cls: "meta", values: row => [row.id] },
  { key: "team", name: "Team", values: row => [row.team] },
  { key: "shift", name: "Shift", values: row => [row.shift] },
  { key: "present", name: "Present", head: "Present<br>(Truein)", values: row => [row.present_text],
    cell: row => (row.present === true ? '<span class="dy-ok">Yes</span>' : row.present === false ? "No" : `<span class="dy-no">${hrEsc(row.present_text)}</span>`) },
  { key: "corp", name: "Corp trips", head: "Corp<br>trips", number: true, foot: "sum", values: row => [row.corp], cell: row => dyCell(row.corp) },
  { key: "corp_rev", name: "Corp revenue", head: "Corp<br>revenue", number: true, money: true, foot: "sum", values: row => [row.corp_rev], cell: row => dyCell(row.corp_rev, hrMoney) },
  { key: "uber", name: "Uber", number: true, money: true, foot: "sum", values: row => [row.uber], cell: row => dyCell(row.uber, hrMoney) },
  { key: "rapido", name: "Rapido", number: true, money: true, foot: "sum", values: row => [row.rapido], cell: row => dyCell(row.rapido, hrMoney) },
  { key: "revenue", name: "Total revenue", head: "Total<br>revenue", number: true, money: true, foot: "sum", values: row => [row.revenue], cell: row => `<b>${dyCell(row.revenue, hrMoney)}</b>` },
  { key: "hours", name: "Corp hours", head: "Corp<br>hours", number: true, foot: "sum", values: row => [row.hours], text: v => dyNum(v, 1), cell: row => dyCell(row.hours, v => dyNum(v, 1)) },
  { key: "truein_hours", name: "Truein hours", head: "Truein<br>hours", number: true, foot: "sum", values: row => [row.truein_hours], text: v => dyNum(v, 1), cell: row => dyCell(row.truein_hours, v => dyNum(v, 1)) },
  { key: "eph", name: "Earnings an hour", head: "Earnings<br>an hour", number: true, money: true, values: row => [row.eph],
    cell: row => (row.eph ? `<span class="dy-eph ${dyEphTone(row.eph)}">${hrMoney(row.eph)}</span>${row.no_punch ? '<div class="meta">trip hours</div>' : ""}` : DY_NONE) },
  { key: "note", name: "Note", values: row => [row.note], cell: row => (row.note ? `<span class="dy-note">${hrEsc(row.note)}</span>` : "") },
];
const DY_NONE = '<span class="dy-no">–</span>';
function dyCell(value, words = dyNum) { return value ? words(value) : DY_NONE; }

// On a phone a driver's line is a card (Q-16): who, the day's revenue and earnings an hour on the right, and under the
// name what it was made of, the attendance and the note.
const DY_DRIVER_CARD = {
  main: row => hrEsc(row.name),
  meta: row => [row.id, row.team, row.shift].filter(Boolean).map(hrEsc).join(" · "),
  line: row => [
    [row.corp ? `${dyNum(row.corp)} corp trip${row.corp === 1 ? "" : "s"}\u00a0${hrMoney(row.corp_rev)}` : "", row.uber ? `Uber\u00a0${hrMoney(row.uber)}` : "",
      row.rapido ? `Rapido\u00a0${hrMoney(row.rapido)}` : ""].filter(Boolean).join(" · "),
    [`Present: ${hrEsc(row.present_text)}`, row.truein_hours ? `${dyNum(row.truein_hours, 1)} Truein hours` : "",
      row.hours ? `${dyNum(row.hours, 1)} trip hours` : ""].filter(Boolean).join(" · "),
    row.note ? `<span class="dy-note">${hrEsc(row.note)}</span>` : "",
  ],
  side: row => dyCell(row.revenue, hrMoney),
  note: row => (row.eph ? `<span class="dy-eph ${dyEphTone(row.eph)}">${hrMoney(row.eph)}</span> an hour${row.no_punch ? ", trip hours" : ""}` : ""),
};

// Revenue by client: a line a client, and a click on one shows its drivers alone.
const DY_CLIENT_COLUMNS = [
  { key: "client", name: "Client", cell: l => hrEsc(l.client) + (l.fixed ? '<span class="hr-sub">fixed monthly contract</span>' : ""), title: l => l.title || "Show this client's drivers alone" },
  { key: "trips", name: "Trips", number: true, foot: "sum", values: l => [l.trips], cell: l => dyNum(l.trips) },
  { key: "revenue", name: "Revenue", number: true, money: true, foot: "sum", values: l => [l.revenue], cell: l => hrMoney(l.revenue) },
  { key: "fare", name: "Avg / trip", number: true, cell: l => (l.trips ? hrMoney(l.revenue / l.trips) : "–") },
  { key: "kms", name: "Avg kms", number: true, cell: l => (l.kmsTrips ? dyNum(l.kms / l.kmsTrips, 1) : "–") },
  { key: "share", name: "Share", number: true, foot: lines => (lines.some(l => l.revenue) ? "<b>100%</b>" : ""), cell: l => (l.all ? `${(l.revenue / l.all * 100).toFixed(1)}%` : "–") },
  { key: "hours", name: "Hours", number: true, foot: lines => `<b>${dyNum(lines.reduce((s, l) => s + l.hours, 0), 1)}</b>`, cell: l => (l.fixed ? "–" : dyNum(l.hours, 1)) },
];

function dyInit() {
  if (_dy.started) return;
  _dy.started = true;
  filterTable({ name: "dy", state: _dy, columns: DY_COLUMNS, searched: dyDriverRows, render: dyRender, head: "#dyHead",
    clear: "#dyClear", search: "#dySearch", ready: () => !!_dy.report });
  filterListen();
  pgBand("#dyBand", { boxes: ["#dyDate"], quick: ["today", "yesterday", "before"], load: dyLoad, shown: () => _dy.report && _dy.report.date });
  pgBandSet("#dyBand", shiftDay(hrToday(), -1));   // yesterday: the morning report
  dyLoad();
}

function dySay(text, retry = null) { appSay(text, { tone: retry ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }
function dyNum(value, digits = 0) { return fmtNum(value || 0, { places: digits, exact: true }); }

// Get data: the one request. Everything else on the page works on what it brings.
async function dyLoad() {
  const day = $("#dyDate").value;
  const turn = pgBandStart("#dyBand");
  $("#dyPane").classList.add("mis-loading");
  try {
    const report = await api(`${DY_API}?date=${day}`);
    if (!pgBandLast("#dyBand", turn)) return;   // asked again meanwhile
    _dy.report = report;
    _dy.clients.clear(); _dy.teams.clear(); _dy.shifts.clear();
    dyChips();
    dyRender();
    dySay(_dy.report.attendance.available ? "" : `Drivers present and Truein hours are not shown: ${_dy.report.attendance.reason}`);
  } catch (error) { dySay("Could not load the day report: " + error.message, () => dyLoad()); }
  finally { if (pgBandEnd("#dyBand", turn)) $("#dyPane").classList.remove("mis-loading"); }
}

// ---- the filters: client, team and shift chips, each a set; the search is on the driver table ----

function dyChips() {
  const r = _dy.report;
  const clients = [...new Set(dyIncome(r.trips).map(t => t.company).concat((r.contracts || []).map(c => c.client)))].sort((a, b) => dyClientRevenue(b) - dyClientRevenue(a));
  const teams = DY_TEAMS.filter(team => r.drivers.some(d => d.team === team) || r.trips.some(t => t.team === team));
  const shifts = ["Day", "Night"].filter(shift => r.drivers.some(d => d.shift === shift));
  const chip = (set, kind, value, label) => `<button type="button" class="mis-chip${set.has(value) ? " on" : ""}" ${onAttr("dyToggle", kind, value)} data-v="${hrEsc(value)}" aria-pressed="${set.has(value)}">${hrEsc(label)}</button>`;
  $("#dyClients").innerHTML = chip(_dy.clients, "clients", "", "All") + clients.map(c => chip(_dy.clients, "clients", c, c)).join("");
  $("#dyTeams").innerHTML = chip(_dy.teams, "teams", "", "All") + teams.map(t => chip(_dy.teams, "teams", t, t)).join("");
  $("#dyShifts").innerHTML = chip(_dy.shifts, "shifts", "", "All") + shifts.map(s => chip(_dy.shifts, "shifts", s, s)).join("");
  $$("#dyClients .mis-chip, #dyTeams .mis-chip, #dyShifts .mis-chip").forEach(b => { if (b.dataset.v === "") b.classList.toggle("on", !{ clients: _dy.clients, teams: _dy.teams, shifts: _dy.shifts }[b.closest("[id]").id.replace("dy", "").toLowerCase()].size); });
}
function dyClientRevenue(client) {
  return _dy.report.trips.filter(t => t.company === client).reduce((s, t) => s + t.fare, 0)
    + (_dy.report.contracts || []).filter(c => c.client === client).reduce((s, c) => s + c.revenue, 0);
}
// The fixed monthly contracts as a client line a day ("Tata Play (fix)": the user, 24 Dec 2026 -- 10,00,000 over
// the days of the month, 48 trips). No trip of the MIS stands behind it, so no team or shift chip can hold it:
// it shows with no team or shift chosen, and with its own client chip or none.
function dyFixLines() {
  if (_dy.teams.size || _dy.shifts.size) return [];
  return (_dy.report.contracts || []).filter(c => !_dy.clients.size || _dy.clients.has(c.client));
}
function dyFixRevenue() { return dyFixLines().reduce((s, c) => s + c.revenue, 0); }
function dyToggle(kind, value) {
  const set = _dy[kind];
  if (!value) set.clear(); else if (set.has(value)) set.delete(value); else set.add(value);
  dyChips();
  dyRender();
}
function dyClearFilters() {
  _dy.clients.clear(); _dy.teams.clear(); _dy.shifts.clear();
  _dy.filters = {}; _dy.sort = null;
  $("#dySearch").value = "";
  dyChips();
  dyRender();
}
function dyFiltered() { return _dy.clients.size || _dy.teams.size || _dy.shifts.size || Object.keys(_dy.filters).length || $("#dySearch").value.trim(); }

// A run to the workshop carries a fare for its driver and none for the business (the user, 24 Dec 2026), so the
// cards, the clients and the hours leave it out while the driver table keeps it.
function dyIncome(trips) { return trips.filter(t => !t.credit); }
// The trips the chips let through. A driver's team and shift are on each trip (hired cabs are team Hired).
function dyTrips() {
  return _dy.report.trips.filter(t => (!_dy.clients.size || _dy.clients.has(t.company))
    && (!_dy.teams.size || _dy.teams.has(t.team)) && (!_dy.shifts.size || _dy.shifts.has(t.shift)));
}

// ---- the driver lines: trips, revenue and hours added up a driver, over the trips the chips let through ----

function dyDriverRows() {
  const r = _dy.report, trips = dyTrips();
  const by = new Map();
  for (const t of trips) {
    if (!t.driver_key) continue;
    const line = by.get(t.driver_key) || { corp: 0, corp_rev: 0, uber: 0, rapido: 0, hours: 0, rides: 0 };
    if (t.platform) { line[t.company === "Uber" ? "uber" : "rapido"] += t.fare; line.rides += t.rides; }
    else { line.corp += 1; line.corp_rev += t.fare; line.hours += t.hours; }
    by.set(t.driver_key, line);
  }
  const q = $("#dySearch").value.trim().toLowerCase();
  const rows = [];
  for (const d of r.drivers) {
    if (_dy.teams.size && !_dy.teams.has(d.team)) continue;
    if (_dy.shifts.size && !_dy.shifts.has(d.shift)) continue;
    const line = by.get(d.key) || { corp: 0, corp_rev: 0, uber: 0, rapido: 0, hours: 0, rides: 0 };
    if (_dy.clients.size && !line.corp && !line.rides) continue;   // a client chosen: drivers who ran for it
    const revenue = line.corp_rev + line.uber + line.rapido;
    const base = d.truein_hours || line.hours;
    const note = !d.in_master ? "Not in the driver master" : d.present === false && (line.corp || line.rides) ? "Ran with no punch in Truein"
      : d.present === null && (line.corp || line.rides) && r.attendance.available ? "Not in Truein's day" : d.present && !line.corp && !line.rides ? "Present, no trip"
      : d.status === "Deactive" ? "Deactive in the master" : "";
    rows.push({ ...d, ...line, revenue, eph: base ? revenue / base : 0, no_punch: !d.truein_hours,
      present_text: d.present === null ? (r.attendance.available ? "Not in Truein" : "Truein not read") : d.present ? "Yes" : "No", note });
  }
  if (q) return rows.filter(row => `${row.name} ${row.id}`.toLowerCase().includes(q));
  return rows;
}

// ---- drawing ----

function dyRender() {
  if (!_dy.report) return;
  const r = _dy.report, trips = dyIncome(dyTrips());
  const rows = pgRender({ name: "dy", body: "#dyBody", table: "#dyRows", list: "#dyList", foot: "#dyFoot", noun: "drivers", key: row => row.key, rows: dyDriverRows,
    empty: r.drivers.length ? "No driver matches the filters." : "No trips and no attendance on this day.", ...DY_DRIVER_CARD });
  dyCards(trips, rows);
  dyClientTable(trips);
  dyBars(trips);
  $("#dyCount").textContent = `${rows.length.toLocaleString("en-IN")} driver${rows.length === 1 ? "" : "s"} of ${r.drivers.length.toLocaleString("en-IN")} · ${hrDayText(r.date)}${dyFiltered() ? " · filtered" : ""}`;
  // The one line of state under the page's title (the page standard).
  const read = r.attendance.available ? "" : " · Truein not read";
  $("#dySub").textContent = `${dyNum(trips.filter(t => !t.platform).length)} corporate trips · ${hrMoney(trips.reduce((s, t) => s + t.fare, 0) + dyFixRevenue())}${read}`;
  // After pgRender: it hides the Clear button with no column filtered or sorted, and the chips count here too.
  if (dyFiltered()) $("#dyClear").hidden = false;
}

function dyCards(trips, rows) {
  const r = _dy.report, add = (list, pick) => list.reduce((s, x) => s + pick(x), 0);
  const corp = trips.filter(t => !t.platform), uber = trips.filter(t => t.company === "Uber"), rapido = trips.filter(t => t.company === "Rapido");
  const revenue = add(trips, t => t.fare), corpRev = add(corp, t => t.fare), uberRev = add(uber, t => t.fare), rapidoRev = add(rapido, t => t.fare);
  const uberRides = add(uber, t => t.rides), rapidoRides = add(rapido, t => t.rides);
  const executed = new Set(corp.filter(t => t.driver_key && !t.hired).map(t => t.driver_key)).size;
  const present = r.attendance.available ? rows.filter(d => d.present).length : null;
  const presentNoTrip = rows.filter(d => d.present && !d.corp && !d.rides).length;
  const noPunch = rows.filter(d => (d.corp || d.rides) && d.present === false).length;
  const kmsTrips = corp.filter(t => t.kms > 0), kms = add(kmsTrips, t => t.kms);
  const credited = dyTrips().filter(t => t.credit), credit = add(credited, t => t.fare);
  const corpHours = add(corp, t => t.hours) + add(credited, t => t.hours), trueinHours = add(rows, d => d.truein_hours);
  const closed = corp.filter(t => t.closed).length, open = corp.length - closed;
  const fix = dyFixLines(), fixRev = dyFixRevenue(), fixTrips = fix.reduce((s, c) => s + c.trips, 0), all = revenue + fixRev;
  const share = part => all ? `${(part / all * 100).toFixed(1)}%` : "–";
  const streams = [["Corporate", corpRev], ["Uber", uberRev], ["Rapido", rapidoRev], ...fix.map(c => [c.client, c.revenue])].filter(([, money]) => money);
  const filtered = dyFiltered() ? " (filtered)" : "";
  pgCards("#dyCards", [
    { key: "trips", tone: "lead", label: "Corporate trips", value: dyNum(corp.length),
      line: `${closed} closed${open ? ` · ${open} open` : ""}`,
      note: `Every trip but Uber and Rapido${filtered}` },
    { key: "revenue", label: "Revenue", value: hrMoney(all),
      line: `${dyNum(corp.length + uberRides + rapidoRides + fixTrips)} trips in all`,
      note: streams.map(([name, money]) => `${name} ${hrMoney(Math.round(money))} (${share(money)})`).join(" · ") },
    { key: "present", label: "Drivers present", value: present === null ? "–" : dyNum(present),
      line: present === null ? r.attendance.reason : `${dyNum(executed)} ran a corporate trip`,
      note: present === null ? "" : `${presentNoTrip} present with no trip${noPunch ? ` · ${noPunch} ran with no punch` : ""}` },
    { key: "per_driver", label: "Trips a driver", value: executed ? dyNum(corp.length / executed, 2) : "–",
      line: `${dyNum(corp.length)} trips / ${dyNum(executed)} drivers`,
      note: "Corporate trips over the drivers who ran one" },
    { key: "avg_fare", label: "Average fare", value: corp.length ? hrMoney(corpRev / corp.length) : "–",
      line: "a corporate trip",
      note: `Uber ${uberRides ? hrMoney(uberRev / uberRides) : "–"} a ride · Rapido ${rapidoRides ? hrMoney(rapidoRev / rapidoRides) : "–"} a ride` },
    { key: "avg_kms", label: "Average kms", value: kmsTrips.length ? dyNum(kms / kmsTrips.length, 1) : "–",
      line: `a corporate trip · ${dyNum(kms)} km in all`,
      note: kmsTrips.length < corp.length ? `${corp.length - kmsTrips.length} trips with no kms yet` : "Every trip has its kms" },
    { key: "eph", label: "Earnings an hour",
      value: trueinHours ? hrMoney((revenue + credit) / trueinHours) : corpHours ? hrMoney((revenue + credit) / corpHours) : "–",
      line: trueinHours ? `${dyNum(trueinHours, 1)} Truein hours` : `${dyNum(corpHours, 1)} trip hours`,
      note: trueinHours ? `Revenue over the drivers' Truein hours · ${dyNum(corpHours, 1)} hours on corporate trips` : "Revenue over pick-up to drop of the corporate trips" },
  ]);
}

function dyClientTable(trips) {
  const by = new Map();
  for (const t of trips) {
    const line = by.get(t.company) || { client: t.company, trips: 0, revenue: 0, kms: 0, kmsTrips: 0, hours: 0 };
    line.trips += t.rides; line.revenue += t.fare; line.hours += t.hours;
    if (t.kms > 0) { line.kms += t.kms; line.kmsTrips += 1; }
    by.set(t.company, line);
  }
  for (const c of dyFixLines()) by.set(c.client, { client: c.client, trips: c.trips, revenue: c.revenue, kms: 0, kmsTrips: 0, hours: 0, fixed: true,
    title: `Fixed monthly contract: ${hrMoney(c.monthly)} over the ${c.days_in_month} days of the month, ${c.trips} trips a day. No trip of the MIS stands behind it.` });
  const lines = [...by.values()].sort((a, b) => b.revenue - a.revenue), all = lines.reduce((s, l) => s + l.revenue, 0);
  pgRender({ body: "#dyClientBody", table: "#dyClientRows", list: "#dyClientList", head: "#dyClientHead", foot: "#dyClientFoot", columns: DY_CLIENT_COLUMNS,
    key: l => l.client, rows: () => lines.map(l => ({ ...l, all })), empty: "No trips.", on: l => _dy.clients.has(l.client), rowClass: l => (l.fixed ? "dy-fixed" : ""),
    click: l => dyToggle("clients", l.client),
    // The phone's card: the client, its revenue and share of the day, and the trips behind it.
    main: l => hrEsc(l.client),
    meta: l => `${dyNum(l.trips)} trip${l.trips === 1 ? "" : "s"}${l.trips ? ` · ${hrMoney(l.revenue / l.trips)} a trip` : ""}`,
    line: l => (l.fixed ? "Fixed monthly contract" : [l.kmsTrips ? `${dyNum(l.kms / l.kmsTrips, 1)} km a trip` : "", `${dyNum(l.hours, 1)} hours`].filter(Boolean).join(" · ")),
    side: l => hrMoney(l.revenue), note: l => (l.all ? `${(l.revenue / l.all * 100).toFixed(1)}% of the day` : "") });
}

// Corporate pick-ups by hour of the day: a bar an hour, the busiest hour marked.
function dyBars(trips) {
  const counts = new Array(24).fill(0);
  let placed = 0;
  for (const t of trips) {
    if (t.platform || !/^\d{2}:\d{2}$/.test(t.pickup_time)) continue;
    counts[Number(t.pickup_time.slice(0, 2)) % 24] += 1; placed += 1;
  }
  const top = Math.max(...counts), peak = counts.indexOf(top);
  $("#dyBars").innerHTML = counts.map((n, h) => `<div class="dy-bar${n && h === peak ? " peak" : ""}" title="${n} pick-up${n === 1 ? "" : "s"} at ${String(h).padStart(2, "0")}:00"><b>${n || ""}</b><i style="height:${top ? Math.max(2, Math.round(n / top * 100)) : 2}%"></i><small>${h % 3 === 0 ? String(h).padStart(2, "0") : ""}</small></div>`).join("");
  $("#dyHoursNote").textContent = placed ? `${dyNum(placed)} corporate pick-ups; busiest ${String(peak).padStart(2, "0")}:00 to ${String(peak + 1).padStart(2, "0")}:00 with ${top}.` : "No corporate pick-ups with a time.";
}

// Earnings an hour, read as the team reads its own sheet (the user, 18 Dec 2026): 250 and over green,
// 200 to 249 amber, under 200 red. The Excel carries the same thresholds as conditional formatting.
const DY_EPH_GOOD = 250, DY_EPH_FAIR = 200;
function dyEphTone(value) { return value >= DY_EPH_GOOD ? "good" : value >= DY_EPH_FAIR ? "fair" : "poor"; }

async function dyDownload(button) {
  if (!_dy.report) return;
  const day = _dy.report.date;   // the day on the page, never one only typed
  button.disabled = true;
  try {
    const resp = await fetch(`${DY_API}/export?date=${day}`, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    const url = URL.createObjectURL(await resp.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = ((resp.headers.get("content-disposition") || "").match(/filename="([^"]+)"/) || [])[1] || `Day_report_${day}.xlsx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) { dySay("Download failed: " + error.message); }
  finally { button.disabled = false; }
}
