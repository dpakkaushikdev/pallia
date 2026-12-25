// What the dashboard of one driver or one cab says (25 Dec 2026). eee_about.js picks who and reads; here every tile, box and
// card is made from what was read, and no element is touched, so the tests run this file in Node on replies the server
// itself made (tests/test_driver_and_cab_dashboards.py).
//
// Each function takes a view: { kind, whose, row, live, seen, licence, papers, copies, main, month, pay, can, today, clock, wide,
// narrow, lit, current }. `main` is the first reply (what stands now, the year, the running month), `month` the month on show,
// `pay` the attendance and the pay asked of Truein, `can(page)` whether the user may open a page; `row`, `live`, `licence`,
// `papers` and `copies` are what the master's own page has read; `lit` is the month pressed and `current` the one running. A part the user may not see
// is not in a reply and has no tile; one that could not be read says so and does not take the page with it.
//
// A tile, a box and a card's own link open the page behind the figure on this driver or cab alone, and on the month when
// the figure is a month's (pg_band.js, "One driver or one cab alone").
//
// LOAD ORDER: this file only declares; $ does not exist yet when it is read.

const AB_LIVE = { moving: ["On the road", "ok"], idling: ["Engine on", "warn"], parked: ["Parked", ""], no_signal: ["No signal", "bad"] };
const AB_CASH = [["mmt", "MMT"], ["uber", "Uber"], ["rapido", "Rapido"], ["other", "Other"]];
const AB_ENTRY_PAGES = ["ops.debit_credit", "maint.debit", "ops.uniform_kit"];   // the three pages of debits and credits, the plain one first
const AB_TELLS = ["ops.in_out", "mis.trips", "ops.fleet", "masters.vehicles", "maint.master"];   // who sees one of these knows which cab is with whom
const AB_CLIENTS = 6;      // the lines a card of clients has: with more clients than that, the last line is the rest together
const AB_UNREAD = "Not read";

// ---- words ----

function abMany(n, one, many = `${one}s`) { return `${fmtNum(n)} ${n === 1 ? one : many}`; }
function abSum(values) { return values.reduce((sum, one) => sum + (Number(one) || 0), 0); }
function abOrdinal(n) {
  const tens = n % 100, unit = n % 10;
  return `${n}${tens >= 11 && tens <= 13 ? "th" : unit === 1 ? "st" : unit === 2 ? "nd" : unit === 3 ? "rd" : "th"}`;
}
// Money in the little room over a month's bar: ₹650, ₹61k, ₹1.0L. Nothing reads as a dash.
function abShort(amount) {
  const value = Math.round(Number(amount) || 0), size = Math.abs(value), sign = value < 0 ? "-" : "";
  if (!value) return "–";
  if (size >= 99500) return `${sign}₹${(size / 100000).toFixed(1)}L`;
  return size >= 1000 ? `${sign}₹${Math.round(size / 1000)}k` : `${sign}₹${size}`;
}
// A step of a chart's axis: ₹0, ₹500, ₹2.5k, ₹1.2L.
function abAxis(value) {
  if (value >= 100000) return `₹${Number((value / 100000).toFixed(1))}L`;
  return value >= 1000 ? `₹${Number((value / 1000).toFixed(1))}k` : `₹${Math.round(value)}`;
}
// "24 December"; with its year when `today` is given and is of another year; abDayYear always says the year.
function abDay(iso, today = "") {
  const p = isoParts(iso);
  return p ? `${p[2]} ${MONTHS_LONG[p[1] - 1]}${today && Number(today.slice(0, 4)) !== p[0] ? ` ${p[0]}` : ""}` : "";
}
function abDayYear(iso) { const p = isoParts(iso); return p ? `${abDay(iso)} ${p[0]}` : ""; }
// "1 to 25 December", "7 December to 6 January".
function abSpan(from, to) {
  const a = isoParts(from), b = isoParts(to);
  if (!a || !b) return "";
  if (a[0] === b[0] && a[1] === b[1]) return a[2] === b[2] ? abDay(from) : `${a[2]} to ${abDay(to)}`;
  return `${abDay(from)} to ${abDay(to)}`;
}
function abDaysIn(from, to) { return Math.round((Date.parse(to) - Date.parse(from)) / 86400000) + 1; }
function abMonthName(iso) { return MONTHS_LONG[Number(String(iso).slice(5, 7)) - 1] || ""; }
function abDaysOff(days) { return `${fmtNum(days, { places: 1 })} ${days === 1 ? "day" : "days"} off the road`; }

// ---- what a tile or a card opens ----

// A page of the app on this one's own records. The address says whose and of which month, so a new tab opens the same.
function abTo(page, whose, month = "") {
  const who = month ? { ...whose, month } : whose;
  return `href="#${esc(shellPage(page).address + pgWhoQuery(who))}" data-page="${esc(page)}" data-who="${esc(JSON.stringify(who))}"`;
}
// The other master's dashboard: a driver's from a cab's and a cab's from a driver's, for whoever may open that master.
function abDash(v, kind, whose) {
  const page = kind === "driver" ? ["masters.drivers"].find(v.can) : ["masters.vehicles", "maint.master"].find(v.can);
  return page ? abTo(page, whose) : "";
}
function abMore(v, page, label, month = "") { return page && v.can(page) ? `<a ${abTo(page, v.whose, month)}>${esc(label)} ›</a>` : ""; }
function abPill(text, tone) { return `<span class="pg-pill ${tone}">${esc(text)}</span>`; }

// ---- what stands now: a tile a question ----

// to: the attributes of the page it opens (a link); fn: of the function it calls (a button); neither: it only says.
function abTile({ icon, tone, label, value, note = "", cls = "", to = "", fn = "" }) {
  const inner = `<i>${shellSvg(icon)}</i><span>${esc(label)}</span><b${cls ? ` class="${cls}"` : ""}>${esc(value)}</b><small>${esc(note)}</small>`;
  if (to) return `<a class="ab-tile ${tone}" ${to}>${inner}</a>`;
  return fn ? `<button type="button" class="ab-tile ${tone}" ${fn}>${inner}</button>` : `<div class="ab-tile ${tone}">${inner}</div>`;
}
function abFailed(base) { return abTile({ ...base, value: AB_UNREAD, note: "the page itself still opens" }); }
// The guard's gate first, else today's trips, else the cab a Daily Rental driver has: the best word there is.
function abWithNote(found) {
  if (found.why === "out") return whenText(found.since) ? `out of the hub since ${whenText(found.since)}` : "out of the hub";
  return found.why === "trip" ? "on today's trips" : "on daily rent";
}

function abDriverTiles(v) {
  return [abDutyTile(v), abCabNowTile(v), abCashTile(v), abOwedTile(v), abPapersTile(v), abJobsTile(v)].filter(Boolean).join("");
}

function abDutiesNote(duties, clock) {
  if (!duties) return "";
  if (duties.failed) return "the trips could not be read";
  if (!duties.n) return "no trip today";
  const next = duties.pickups.filter(at => at >= clock).sort()[0];
  if (next) return `${abMany(duties.n, "trip")}, the next at ${next}`;
  return `${abMany(duties.n, "trip")}, ${duties.open ? `${fmtNum(duties.open)} not closed yet` : "all closed"}`;
}
function abDutyTile(v) {
  const { punch, duties } = v.main.now, trips = abDutiesNote(duties, v.clock);
  const base = { icon: "calendar", tone: "violet", label: "Duty today", to: ["hr.attendance", "mis.trips"].filter(v.can).map(page => abTo(page, v.whose))[0] || "" };
  if (v.row && v.row.status === "Deactive") return abTile({ ...base, value: "Deactive", note: v.row.last_working_day ? `the last day was ${v.row.last_working_day}` : trips || "no duty" });
  if (!punch || punch.failed) return abTile({ ...base, value: "Truein not read", note: trips || "today's punches have not come yet" });
  if (!punch.in) return abTile({ ...base, value: "Not in today", note: trips });
  return punch.out ? abTile({ ...base, value: `Out ${punch.out}`, note: trips }) : abTile({ ...base, value: `In since ${punch.in}`, cls: "ok", note: trips });
}
function abCabNowTile(v) {
  const found = v.main.now.with, base = { icon: "car", tone: "blue", label: "Cab now" };
  if (found && found.cab) return abTile({ ...base, value: found.cab, note: abWithNote(found), to: abDash(v, "cab", { cab: found.cab }) });
  // Nothing found is "none" only for whoever may see the pages that would tell.
  return AB_TELLS.some(v.can) ? abTile({ ...base, value: "None", note: v.main.now.rental ? "no cab on rent" : "no trip today, not out of the hub" }) : "";
}
function abCashTile(v) {
  const cash = v.main.now.cash;
  if (!cash) return "";
  const base = { icon: "hourglass", tone: "amber", label: "Cash not handed in", to: abTo("ops.cash_pending", v.whose) };
  if (cash.failed) return abFailed(base);
  const each = AB_CASH.filter(([key]) => cash[key]), total = abSum(each.map(([key]) => cash[key]));
  const names = each.length === 1 ? each[0][1] : each.map(([key, name]) => `${name} ${fmtMoney(cash[key])}`).join(" · ");
  if (total > 0) return abTile({ ...base, value: fmtMoney(total), cls: "bad", note: names });
  if (total < 0) return abTile({ ...base, value: "Nothing", note: `${fmtMoney(-total)} handed in beyond the cash of the rides` });
  if (each.length) return abTile({ ...base, value: "Nothing in all", note: names });
  return v.main.now.rental ? abTile({ ...base, value: "Pays rent", note: "a Daily Rental driver hands in no cash of rides" }) : abTile({ ...base, value: "Nothing", note: "all handed in" });
}
// The debits no salary has taken yet and the challans set to a month and not taken. A driver with no pay from us (Daily
// Rental, or one who has left) has nothing they can come off: it is to be recovered, with the challans not debited at all.
function abOwedTile(v) {
  const { entries, challans, rental } = v.main.now;
  if (!entries && !challans) return "";
  const noPay = rental || !!(v.row && v.row.status === "Deactive");
  const first = entries && !entries.failed && entries.rows.find(row => row.status !== "settled" && row.type === "Debit");
  const page = (first && first.page) || (entries && AB_ENTRY_PAGES.find(v.can)) || "maint.challan";
  const base = { icon: "debit", tone: "amber", label: noPay ? "To recover" : "To come off the salary", to: v.can(page) ? abTo(page, v.whose) : "" };
  const debit = entries && !entries.failed ? entries.debit + (noPay ? Math.max(0, entries.recoverable) : 0) : 0;
  const fines = challans && !challans.failed ? (noPay ? challans.left_amount : challans.to_debit_amount) : 0;
  const unread = [entries && entries.failed && "the debits", challans && challans.failed && "the challans"].filter(Boolean);
  const parts = [debit && `debit ${fmtMoney(debit)}`, fines && `challan ${fmtMoney(fines)}`, entries && !entries.failed && entries.credit && `a credit of ${fmtMoney(entries.credit)} to come`,
    !noPay && entries && !entries.failed && entries.recoverable > 0 && `${fmtMoney(entries.recoverable)} to recover`, unread.length && `${unread.join(" and ")} could not be read`].filter(Boolean);
  if (debit + fines > 0) return abTile({ ...base, value: fmtMoney(debit + fines), cls: "bad", note: parts.join(" · ") });
  return abTile({ ...base, value: unread.length === 2 ? AB_UNREAD : "Nothing", note: parts.join(" · ") || "no debit or challan waiting" });
}
function abLicenceWords(licence) {
  if (licence.state === "ok") return `licence to ${licence.iso.slice(0, 4)}`;
  return licence.state === "due" ? `licence: ${licence.label.toLowerCase()}` : licence.state === "expired" ? "licence expired" : "no licence date";
}
// The hiring file's documents with the licence beside them; the licence alone for whoever may not open Driver Hiring.
function abPapersTile(v) {
  const papers = v.main.now.papers, licence = v.licence, worst = licence && licence.state === "expired" ? "bad" : licence && licence.state === "due" ? "warn" : "";
  if (!papers) {
    if (!licence) return "";
    const value = { ok: "Valid", due: licence.label, expired: "Expired", none: "No date" }[licence.state];
    return abTile({ icon: "personnel", tone: "violet", label: "Driving licence", value, cls: worst || (licence.state === "ok" ? "ok" : ""),
      note: licence.iso ? `${licence.state === "expired" ? "ran out on" : "valid to"} ${abDayYear(licence.iso)}` : "nobody has typed it in" });
  }
  const base = { icon: "personnel", tone: "violet", label: "Documents", to: v.can("hr.hiring") ? abTo("hr.hiring", v.whose) : "" };
  if (papers.failed) return abFailed(base);
  const words = licence ? abLicenceWords(licence) : "", missing = papers.missing;
  if (missing.length) return abTile({ ...base, value: `${fmtNum(missing.length)} missing`, cls: worst === "bad" ? "bad" : "warn",
    note: [missing.slice(0, 2).join("; ") + (missing.length > 2 ? ` and ${missing.length - 2} more` : ""), words].filter(Boolean).join(" · ") });   // a name has a comma of its own
  if (worst) return abTile({ ...base, value: licence.state === "expired" ? "Licence expired" : `Licence: ${licence.label.toLowerCase()}`, cls: worst, note: "the hiring documents are complete" });
  return abTile({ ...base, value: "Complete", cls: "ok", note: words });
}
function abJobsTile(v) {
  const jobs = v.main.now.jobs;
  if (!jobs) return "";
  const base = { icon: "tool", tone: "red", label: "Job cards", to: abTo("maint.jobs", v.whose) };
  if (jobs.failed) return abFailed(base);
  const cards = jobs.n ? `${abMany(jobs.n, "job card")}, all closed` : "no job card so far";
  if (jobs.open) return abTile({ ...base, value: `${fmtNum(jobs.open)} open`, cls: "warn",
    note: [jobs.first_open.number, jobs.first_open.complaint].filter(Boolean).join(", ") + (jobs.open > 1 ? ` and ${jobs.open - 1} more` : "") });
  if (jobs.waiting) return abTile({ ...base, value: `${abMany(jobs.waiting, "issue")} to decide`, cls: "warn", note: cards });
  return abTile({ ...base, value: "None open", cls: jobs.n ? "ok" : "", note: jobs.last_closed ? `the last closed ${abDay(jobs.last_closed, v.today)}` : cards });
}

function abCabTiles(v) {
  return [abWhereTile(v), abDriverNowTile(v), abChargeTile(v), abCabPapersTile(v), abCabChallansTile(v), abJobsTile(v)].filter(Boolean).join("");
}
// The tracker's word comes with the vehicle master's own read (the fleet store); nothing here asks Intellicar.
function abWhereTile(v) {
  const live = v.live, base = { icon: "map-pin", tone: "blue", label: "Where it is", to: v.can("ops.fleet") ? abTo("ops.fleet", v.whose) : "" };
  if (!live || !live.status) return v.row ? abTile({ ...base, value: "No tracker", note: "nothing has come from the tracker yet" }) : "";
  const [value, cls] = AB_LIVE[live.status] || ["–", ""];
  const speed = live.status === "moving" && live.speed ? `${Math.round(live.speed)} km/h` : "", near = live.place ? `near ${live.place}` : "";
  const note = [speed, near, (live.status === "no_signal" || !near) && v.seen ? `seen ${v.seen}` : ""].filter(Boolean).join(", ");
  return abTile({ ...base, value, cls, note: note || (live.status === "no_signal" ? "the tracker has not reported yet" : "") });
}
function abDriverNowTile(v) {
  const found = v.main.now.with, base = { icon: "person", tone: "violet", label: "Driver now" };
  if (!found) return abTile({ ...base, value: "Nobody", note: "no trip today, not out of the hub" });
  return abTile({ ...base, value: found.driver_name || "Not named", note: abWithNote(found),
    to: idKey(found.driver_id) ? abDash(v, "driver", { driver: found.driver_id, name: found.driver_name }) : "" });
}
function abChargeTile(v) {
  const live = v.live, base = { icon: "bolt", tone: "blue", label: "Charge", to: v.can("ops.fleet") ? abTo("ops.fleet", v.whose) : "" };
  if (!live || live.soc == null) return v.row ? abTile({ ...base, value: "–", note: "no reading from the tracker" }) : "";
  const charging = live.charging ? (live.fast_charge ? ", fast charging" : ", charging") : "";
  return abTile({ ...base, value: `${fmtNum(live.soc)}%${charging}`, cls: live.soc < VM_LOW_CHARGE && !live.charging ? "bad" : "",
    note: [live.dte != null && `${fmtNum(live.dte)} km left`, live.km_today != null && `${fmtNum(live.km_today)} km run today`].filter(Boolean).join(" · ") });
}
// The dates typed on the cab, worst first: what has run out, what is about to, what nobody has typed. It opens the cab's documents.
function abCabPapersTile(v) {
  if (!v.papers) return "";
  const of = state => v.papers.filter(paper => paper.state === state), names = list => list.map(paper => paper.name).join(", ");
  const out = of("expired"), due = of("due"), undated = of("none"), next = of("ok").sort((a, b) => a.iso.localeCompare(b.iso))[0];
  const base = { icon: "doc", tone: "slate", label: "Documents", fn: onAttr("vmPapers", v.row.vehicle_no) };
  if (out.length) return abTile({ ...base, value: out.length === 1 ? `${out[0].name} expired` : `${out.length} expired`, cls: "bad", note: out.length === 1 ? `on ${abDayYear(out[0].iso)}` : names(out) });
  if (due.length) return abTile({ ...base, value: `${due[0].name}: ${due[0].label.toLowerCase()}`, cls: "warn", note: due.length > 1 ? `and ${names(due.slice(1))}` : `on ${abDayYear(due[0].iso)}` });
  if (undated.length === v.papers.length) return abTile({ ...base, value: "No dates typed", note: "nobody has typed their validity in" });
  // "In order" is said only when every date is there and good: one nobody typed may have run out long ago.
  if (undated.length) return abTile({ ...base, value: "None expired", note: `no date for ${names(undated)}` });
  return abTile({ ...base, value: "In order", cls: "ok", note: `the next is ${next.name}, ${abDayYear(next.iso)}` });
}
function abCabChallansTile(v) {
  const challans = v.main.now.challans;
  if (!challans) return "";
  const base = { icon: "challan", tone: "red", label: "Challans not paid", to: abTo("maint.challan", v.whose) };
  if (challans.failed) return abFailed(base);
  if (challans.unpaid) return abTile({ ...base, value: fmtMoney(challans.unpaid_amount), cls: "bad", note: abMany(challans.unpaid, "challan") });
  return abTile({ ...base, value: "None", cls: challans.n ? "ok" : "", note: challans.n ? `all ${fmtNum(challans.n)} paid` : "no challan on it" });
}

// ---- the month: its heading, the headline and the eight boxes ----

function abMonthHead(m, reading = "") {
  const name = monthText(m.month), was = abMonthName(m.was_from);
  if (reading) return `<h4 class="ab-h">Reading ${esc(monthText(reading))}… <small>${esc(name)} is still shown</small></h4>`;
  return m.running ? `<h4 class="ab-h">${esc(name)} so far <small>${esc(abSpan(m.from, m.to))}, against the same days of ${esc(was)}</small></h4>`
    : `<h4 class="ab-h">${esc(name)} <small>against the whole of ${esc(was)}</small></h4>`;
}

// What was earned, as a running total against the days it is measured by. A driver's is the Trip Fare under their Driver ID,
// as the salary sheet reads it, a cab's the company's income: the server's rule (eee_taxi_about_month.py).
function abHero(v) {
  const m = v.month, { now, was } = m.trips, tall = 74, wide = Math.max(220, v.narrow ? v.wide - 40 : v.wide / 3 - 40);
  const running = list => { let sum = 0; return list.map(one => (sum += one)); };
  const line = running(now.daily), old = running(was.daily), many = Math.max(line.length, old.length);
  const most = Math.max(...line, ...old, 1), x = at => (many < 2 ? 3 : 3 + (at / (many - 1)) * (wide - 10)), y = value => tall - 6 - (value / most) * (tall - 14);
  const path = list => list.map((value, at) => `${at ? "L" : "M"}${x(at).toFixed(1)},${y(value).toFixed(1)}`).join("");
  const day = Number(m.to.slice(8, 10)), whole = bzMonthDays(m.month), best = now.daily.indexOf(Math.max(...now.daily));
  const words = m.running ? (day >= 5 && day < whole && now.fare ? `At this pace ${abMonthName(m.month)} ends near ${abShort((now.fare / day) * whole)}` : "")
    : now.fare ? `The best day was ${abDay(shiftDay(m.from, best))}, ${fmtMoney(now.daily[best])}` : "";
  const change = was.fare ? `<small>${now.fare >= was.fare ? "+" : "−"}${esc(fmtMoney(Math.abs(now.fare - was.fare)))} on ${esc(fmtMoney(was.fare))}</small>`
    : `<small>nothing in ${esc(m.running ? "those days" : "the whole")} of ${esc(abMonthName(m.was_from))}</small>`;
  const tip = bzTipAttr("Revenue", [[abSpan(m.from, m.to), fmtMoney(now.fare)], [abSpan(m.was_from, m.was_to), fmtMoney(was.fare)]]);
  const page = v.kind === "driver" ? "mis.revenue" : "mis.trips", to = v.can(page) ? abTo(page, v.whose, m.month) : "";
  const inner = `<span>Revenue</span><b>${esc(fmtMoney(now.fare))}</b><div>${bzDelta(now.fare, was.fare)}${change}</div>
    ${many > 1 ? `<svg viewBox="0 0 ${wide.toFixed(0)} ${tall}" width="100%" height="${tall}" aria-hidden="true">
      ${old.length ? `<path d="${path(old)}" class="was"/>` : ""}<path d="${path(line)}" class="now"/><circle cx="${x(line.length - 1).toFixed(1)}" cy="${y(line[line.length - 1]).toFixed(1)}" r="4"/></svg>
    <p><i class="now"></i>${esc(abMonthName(m.month))}, running total <i class="was"></i>${esc(abMonthName(m.was_from))}</p>` : ""}
    ${words ? `<p>${esc(words)}</p>` : ""}`;
  return to ? `<a class="bz-kpi hero" ${to} ${tip}>${inner}</a>` : `<div class="bz-kpi hero" ${tip}>${inner}</div>`;
}

function abBox({ label, value, delta = "", note = "", cls = "", to = "" }) {
  const inner = `<span>${esc(label)}</span><b>${esc(value)}</b><div>${delta}<small>${esc(note)}</small></div>`;
  return to ? `<a class="bz-kpi ${cls}" ${to}>${inner}</a>` : `<div class="bz-kpi ${cls}">${inner}</div>`;
}
// Where one stands among all who earned in these days. In the first quarter of them it reads green.
function abPlaceBox(team, noun) {
  const label = `Place in the ${noun === "cab" ? "fleet" : "team"}`;
  if (!team || team.failed) return abBox({ label, value: "–", note: "could not be read" });
  if (!team.of) return abBox({ label, value: "–", note: `no ${noun} earned in these days` });
  return abBox({ label, value: team.place ? abOrdinal(team.place) : "–", cls: team.place && team.of >= 4 && team.place <= Math.ceil(team.of / 4) ? "good" : "",
    note: `${team.place ? "" : "earned nothing · "}of ${abMany(team.of, noun)} · an average ${noun} earned ${fmtMoney(team.average)}` });
}
// Which of Uber and Rapido the rides of these days were on, in words: a cab's are Rapido's alone where an Uber day names no cab.
function abRidesOn(trips) {
  const names = trips.clients.filter(one => one.platform).map(one => one.name);
  return names.length ? names.join(" and ") : "";
}
function abTripsBox(v) {
  const m = v.month, { now, was } = m.trips, on = abRidesOn(m.trips);
  const note = [now.open && `${fmtNum(now.open)} not closed yet`, now.rides && `${fmtNum(now.rides)} of them ${on || "Uber and Rapido"} rides`].filter(Boolean).join(" · ");
  return abBox({ label: "Trips", value: fmtNum(now.n), delta: bzDelta(now.n, was.n), note: note || (now.n ? "all closed" : "none in these days"), to: v.can("mis.trips") ? abTo("mis.trips", v.whose, m.month) : "" });
}
function abChallansBox(v, left) {   // left: what is still to happen to them, "not debited yet" of a driver's and "not paid" of a cab's
  const m = v.month, found = m.challans, open = left === "not paid" ? found.unpaid : found.left;
  if (!found.n) return abBox({ label: "Challans", value: "None", cls: "good", note: "in these days", to: abTo("maint.challan", v.whose, m.month) });
  return abBox({ label: "Challans", value: fmtNum(found.n), cls: "poor", note: `${fmtMoney(found.amount)}${open ? `, ${open === found.n ? "" : `${fmtNum(open)} `}${left}` : left === "not paid" ? ", paid" : ", debited"}`,
    to: abTo("maint.challan", v.whose, m.month) });
}
function abPer(label, sum, by, note) { return abBox({ label, value: by ? fmtMoney(sum / by) : "–", note }); }

function abDriverBoxes(v) {
  const m = v.month, { now, was } = m.trips, days = abDaysIn(m.from, m.to), revenue = v.can("mis.revenue") ? abTo("mis.revenue", v.whose, m.month) : "";
  const hourly = bzRatio(now.fare, now.hours), before = bzRatio(was.fare, was.hours);
  const boxes = [
    abPlaceBox(m.team, "driver"),
    abTripsBox(v),
    abBox({ label: "Km", value: fmtNum(now.km), delta: bzDelta(now.km, was.km), note: now.km_trips ? `${fmtNum(now.km / now.km_trips)} km a trip` : "no km typed in the trips" }),
    abBox({ label: "Days worked", value: fmtNum(now.days), note: `of ${days}${m.running ? " so far" : ""}`, to: revenue }),
    abBox({ label: "Earned an hour", value: hourly ? fmtMoney(hourly) : "–", delta: bzDelta(hourly, before || null), note: `the line is ${fmtMoney(BZ_EPH_FAIR)}`,
      cls: !hourly ? "" : hourly >= BZ_EPH_GOOD ? "good" : hourly >= BZ_EPH_FAIR ? "fair" : "poor", to: revenue }),
    abBox({ label: "Hours on trips", value: fmtNum(now.hours), delta: bzDelta(now.hours, was.hours), note: now.days ? `${fmtNum(now.hours / now.days, { places: 1 })} a day worked` : "", to: revenue }),
  ];
  if (m.challans && !m.challans.failed) boxes.push(abChallansBox(v, "not debited yet"));
  if (m.entries && !m.entries.failed) {
    const found = m.entries;
    boxes.push(abBox({ label: "Debits and credits", value: found.n ? fmtMoney(found.debit) : "None",
      note: !found.n ? "that this month's salary takes" : found.credit ? `and a credit of ${fmtMoney(found.credit)}` : found.left ? `${fmtMoney(found.left)} not taken yet` : abMany(found.n, "entry", "entries") }));
  }
  // Whoever may not see those pages still gets the eight: what a trip and a day came to.
  const on = abRidesOn(m.trips);
  return [...boxes, abPer("Earned a trip", now.fare, now.n, on ? `rides on ${on} among them` : "of the trips of these days"), abPer("Earned a day", now.fare, now.days, "of the days worked")].slice(0, 8).join("");
}

function abCabBoxes(v) {
  const m = v.month, { now, was, drivers } = m.trips, days = abDaysIn(m.from, m.to), team = m.team && !m.team.failed ? m.team : null;
  const tracker = m.tracker && !m.tracker.failed ? m.tracker : {}, tracked = tracker.now;   // the tracker's own count, when it has every day
  const aKm = bzRatio(now.km_fare, now.km), before = bzRatio(was.km_fare, was.km), most = drivers.slice().sort((a, b) => b.days - a.days || b.fare - a.fare)[0];
  const boxes = [
    abPlaceBox(m.team, "cab"),
    abTripsBox(v),
    tracked ? abBox({ label: "Km", value: fmtNum(tracked.km), delta: tracker.was ? bzDelta(tracked.km, tracker.was.km) : "", note: `from the tracker${tracked.days ? ` · ${fmtNum(tracked.km / tracked.days)} a day` : ""}` })
      : abBox({ label: "Km", value: fmtNum(now.km), delta: bzDelta(now.km, was.km), note: now.km_trips ? `typed in the trips · ${fmtNum(now.km / now.km_trips)} a trip` : "no km typed in the trips" }),
    abBox({ label: "Days it ran", value: fmtNum(tracked ? tracked.days : now.days), note: `of ${days}${m.running ? " so far" : ""}${tracked ? ", by the tracker" : ""}` }),
    // Against the fleet's own figure as it is written, to one place: ₹36.4 beside ₹36.4 is not below it.
    abBox({ label: "Earned a km", value: aKm ? fmtMoney(aKm, { places: 1 }) : "–", delta: bzDelta(aKm, before || null), cls: aKm && team && team.a_km ? (Math.round(aKm * 10) / 10 >= team.a_km ? "good" : "fair") : "",
      note: team && team.a_km ? `the fleet earns ${fmtMoney(team.a_km, { places: 1 })}` : "by the km typed in the trips" }),
    abBox({ label: "Drivers", value: fmtNum(drivers.length), note: most ? `mostly ${most.name}` : "nobody drove it" }),
  ];
  if (m.repairs && !m.repairs.failed) {
    const found = m.repairs;
    boxes.push(abBox({ label: "Repairs", value: found.n ? fmtMoney(found.cost) : "None", note: found.n ? `${abMany(found.n, "job card")}, ${abDaysOff(found.days)}` : "no job card in these days",
      to: abTo("maint.jobs", v.whose, m.month) }));
  }
  if (v.live && v.live.odometer != null) boxes.push(abBox({ label: "Odometer", value: fmtNum(Math.round(v.live.odometer)), note: "km, as the tracker reads it" }));
  if (m.challans && !m.challans.failed) boxes.push(abChallansBox(v, "not paid"));
  return [...boxes, abPer("Earned a trip", now.fare, now.n, "of the trips in these days"), abPer("Earned a day", now.fare, now.days, "of the days it ran")].slice(0, 8).join("");
}

// ---- the cards ----

function abCard(wide, title, sub, link, body, foot = "") {
  return `<section class="bz-card bz-w${wide}"><div class="bz-head"><div><h3>${esc(title)}</h3><p>${esc(sub)}</p></div>${link}</div>${body}${foot ? `<p class="bz-foot">${foot}</p>` : ""}</section>`;
}
function abNone(words) { return `<p class="bz-none">${esc(words)}</p>`; }
function abRow(day, what, small, amount, pill) {
  return `<div class="ab-row"><time>${esc(day)}</time><span><b>${esc(what)}</b><small>${esc(small)}</small></span><em>${esc(amount)}</em>${pill}</div>`;
}
function abNewest(shown, all, noun) { return all > shown ? `The newest ${fmtNum(shown)} of ${fmtNum(all)} ${noun}` : ""; }

// The month's days as bars, every day of the month on the axis: the days to come are empty, today's bar is light. `wide` is
// the room in pixels, so the letters are the size of the page's own at any width.
function abDaysChart(m, { wide, average = 0, words = "" }) {
  const daily = m.trips.now.daily, whole = bzMonthDays(m.month), small = wide < 480;
  const W = Math.max(260, Math.round(wide)), H = small ? 170 : 214, L = small ? 36 : 42, B = 22, step = (W - L - 6) / whole, bar = Math.max(2, step - (small ? 2 : 3));
  const ticks = bzTicks(Math.max(...daily, average, 1), small ? 3 : 4), top = ticks[ticks.length - 1], y = value => H - B - (value / top) * (H - B - 12);
  const out = [`<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(`Trip Fare day by day, ${abSpan(m.from, m.to)}`)}">`];
  for (const at of ticks) out.push(`<line class="grid" x1="${L}" x2="${W}" y1="${y(at).toFixed(1)}" y2="${y(at).toFixed(1)}"/><text x="${L - 6}" y="${(y(at) + 4).toFixed(1)}" text-anchor="end">${abAxis(at)}</text>`);
  for (let day = 0; day < whole; day++) {
    const x = L + 3 + day * step, value = daily[day], iso = shiftDay(m.from, day);
    if (day % (small ? 5 : 2) === 0) out.push(`<text x="${(x + bar / 2).toFixed(1)}" y="${H - 6}" text-anchor="middle">${day + 1}</text>`);
    if (value == null) continue;   // a day still to come
    if (value > 0) {
      const tall = Math.max(1, H - B - y(value)), r = Math.min(3, tall, bar / 2), up = H - B - tall;
      out.push(`<path class="bar${m.running && day === daily.length - 1 ? " run" : ""}" d="M${x.toFixed(1)},${H - B} V${(up + r).toFixed(1)} q0,${-r} ${r},${-r} H${(x + bar - r).toFixed(1)} q${r},0 ${r},${r} V${H - B} Z"/>`);
    } else if (!small) out.push(`<text class="off" x="${(x + bar / 2).toFixed(1)}" y="${H - B - 5}" text-anchor="middle">–</text>`);
    out.push(`<rect class="hit" x="${(x - 1.5).toFixed(1)}" y="8" width="${step.toFixed(1)}" height="${H - B - 8}" ${bzTipAttr(dayWeek(iso, true), [["Trip Fare", value ? fmtMoney(value) : "no trip"]])}/>`);
  }
  if (average > 0) out.push(`<line class="avg" x1="${L}" x2="${W}" y1="${y(average).toFixed(1)}" y2="${y(average).toFixed(1)}"/>`);
  out.push(`</svg><div class="bz-legend"><span><i style="background:#257de0"></i>Trip Fare of the day</span>${average > 0 ? `<span><i class="dash"></i>${esc(words)}</span>` : ""}</div>`);
  return out.join("");
}
// The card is drawn empty and filled once the page knows how wide it is (abChart in eee_about.js).
function abDaysCard(v) {
  const m = v.month, sub = m.running ? "A light bar is today, still running" : `Every day of ${monthText(m.month)}`;
  return abCard(7, "Revenue, day by day", sub, abMore(v, "mis.trips", "Trip MIS", m.month), '<div class="ab-days" data-ab="days"></div>');
}
function abChartSpec(v) {
  const m = v.month, team = m.team && !m.team.failed ? m.team : null, noun = v.kind === "cab" ? "cab" : "driver";
  const average = team && team.of ? team.average / abDaysIn(m.from, m.to) : 0;
  return { average, words: `the average ${noun}, ${fmtMoney(Math.round(average))} a day` };
}

function abClientsCard(v) {
  const m = v.month, all = m.trips.clients, total = abSum(all.map(one => one.fare)), rest = all.length > AB_CLIENTS ? all.slice(AB_CLIENTS - 1) : [];
  const shown = rest.length ? [...all.slice(0, AB_CLIENTS - 1), { name: `${rest.length} more`, fare: abSum(rest.map(one => one.fare)), n: abSum(rest.map(one => one.n)), rest: true }] : all;
  const most = Math.max(...shown.map(one => one.fare), 1);
  const said = one => (one.platform ? (one.n ? abMany(one.n, "ride") : abMany(one.days, "day")) : abMany(one.n, "trip"));
  const name = one => (one.name === "Maintenance" && !one.rest ? "Runs to the workshop" : one.name || "No client named");
  const lines = shown.map(one => `<div class="bz-line"><span>${esc(name(one))} <small>${esc(said(one))}</small></span><b>${esc(fmtMoney(one.fare))}</b><em>${total ? Math.round((one.fare / total) * 100) : 0}%</em>`
    + `<i><s style="width:${Math.max(0, (one.fare / most) * 100).toFixed(0)}%"></s></i></div>`).join("");
  const driver = v.kind === "driver", on = abRidesOn(m.trips);
  return abCard(5, driver ? "Who they drove for" : "Who it drove for", driver && on ? `By client, ${on} among them` : "By client", abMore(v, "mis.trips", "Trip MIS", m.month),
    all.length ? `<div class="bz-list">${lines}</div>` : abNone("No trip in these days."), driver ? "" : "A day on Uber names no cab, so it is in no cab's figures.");
}

// What could not be read of Truein, with the reason and one more try.
function abUnread(v, why) { return `<p class="ab-say">${esc(why || "Truein did not answer.")} <button type="button" class="ab-go" ${onAttr("abAgain", v.kind, true)}>Try again</button></p>`; }

function abAttendanceCard(v, wide) {
  const m = v.month, link = abMore(v, "hr.attendance", "Attendance", m.month), pay = v.pay;
  if (pay.error) return abCard(wide, "Attendance", "Could not be read", link, abUnread(v, pay.error));
  if (!pay.data) return abCard(wide, "Attendance", "Asking Truein…", link, abNone("Reading the punches of the month."));
  const a = pay.data.attendance;
  if (a.unread != null) return abCard(wide, "Attendance", "Could not be read", link, abUnread(v, a.unread));
  const first = isoParts(a.from), gap = (new Date(Date.UTC(first[0], first[1] - 1, 1)).getUTCDay() + 6) % 7;   // Monday first
  const look = { paired: "w", missed: "m", open: "t", future: "n" };
  const cells = a.days.map(day => `<span${look[day.state] ? ` class="${look[day.state]}"` : ""} ${bzTipAttr(dayWeek(day.date, true), [[abDayWord(day), [day.in, day.out].filter(Boolean).join(" to ") || "–"]])}>${Number(day.date.slice(8, 10))}</span>`).join("");
  const has = state => a.days.some(day => day.state === state);
  const key = [has("paired") && '<span><i class="w"></i>worked</span>', has("open") && '<span><i class="t"></i>on duty now</span>', has("missed") && '<span><i class="m"></i>no punch-out</span>',
    '<span><i class="o"></i>no duty</span>'].filter(Boolean).join("");
  const short = Math.max(0, a.days_to_work - a.present), word = a.incentives.attendance || "Not known";
  const foot = [a.full ? `Attendance incentive: <b>${esc(word)}</b>` : short ? `<b>${esc(abMany(short, "day"))} more</b> for the attendance incentive` : "The days to work for the <b>attendance incentive</b> are done",
    a.missed.length ? `${abMany(a.missed.length, "punch-out")} missed` : "", a.ot_hours ? `${fmtNum(a.ot_hours, { places: 1 })} hours of overtime` : ""].filter(Boolean).join(" · ");
  return abCard(wide, "Attendance", `Present ${fmtNum(a.present)} of the ${fmtNum(a.days_to_work)} days to work · ${fmtNum(a.hours_worked)} hours`, link,
    `<div class="ab-cal">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(day => `<i>${day}</i>`).join("")}${'<span class="gap"></span>'.repeat(gap)}${cells}</div>
     ${a.log ? `<div class="ab-key">${key}</div>` : '<p class="ab-say">Truein\'s punch log could not be read, so the days are not marked.</p>'}`, foot);
}
function abDayWord(day) { return { paired: "Worked", missed: "No punch-out", open: "On duty", today: "No punch yet", future: "Still to come" }[day.state] || "No duty"; }

// The driver's own line of the salary sheet, in the order the pay is worked out (HR_FIGURES, as the Salary page's cards):
// each step with what it adds to the pay, a minus for what comes off, so that the steps add up to the sheet's own Net pay.
// An incentive is decided on a whole month, so while the month runs they are one line and no amount.
function abSalarySteps(row, whole) {
  const steps = [], plain = !row.pay_kind;
  for (const figure of HR_FIGURES) {
    const sum = abSum(figure.fields.map(field => row[field]));
    if (figure.whole && !whole) continue;
    if (!sum && !(plain && (figure.key === "pay" || figure.key === "ot"))) continue;
    const label = figure.key === "pay" ? `Pay for ${fmtNum(row.hours_paid, { places: 1 })} hours` : figure.key === "share" ? `Share of Trip Fare, ${fmtNum(row.share_percent)}%`
      : figure.key === "cash" ? `Cash pending, ${AB_CASH.filter(([key]) => row[`cash_${key}`]).map(([, name]) => name).join(" and ")}` : figure.label.replace(/ \(.*\)$/, "");
    steps.push({ key: figure.key, label, adds: figure.step === "off" ? -sum : sum, signed: figure.step !== "earned" || sum < 0 });
  }
  return steps;
}
function abSalaryLines(row, whole) {
  const lines = [];
  for (const step of abSalarySteps(row, whole)) {
    lines.push(`<span>${esc(step.label)}</span><b>${step.signed ? (step.adds < 0 ? "− " : "+ ") : ""}${esc(fmtMoney(Math.abs(step.adds)))}</b>`);
    if (step.key === "ot" && !whole && !row.pay_kind) lines.push("<span>Incentives</span><b>at month end</b>");
  }
  return lines.join("");
}
function abSalaryCard(v, wide) {
  const m = v.month, title = m.running ? "Salary so far" : "Salary", link = abMore(v, "hr.salary", "Salary", m.month), pay = v.pay;
  if (pay.error) return abCard(wide, title, "Could not be read", link, abUnread(v, pay.error));
  if (!pay.data) return abCard(wide, title, "Asking Truein…", link, abNone("Working out the salary sheet."));
  const { salary, last } = pay.data, foot = last ? `Last submitted, ${esc(last.month_text)}: <b>${esc(fmtMoney(last.net_pay))}</b>` : "";
  if (salary.unread != null) return abCard(wide, title, "Could not be worked out", link, abUnread(v, salary.unread), foot);
  const row = salary.row, sub = salary.submitted ? "As it was submitted" : m.running ? "As the salary sheet works it out today" : "Not submitted yet: as the sheet works it out today";
  if (!row) return abCard(wide, title, sub, link, abNone("Not on the salary sheet of this month."), foot);
  if (row.no_salary) return abCard(wide, title, row.pay_kind || "No salary from us", link, `<p class="ab-say">${esc(row.no_salary)}</p>`, foot);
  return abCard(wide, title, sub, link, `<div class="ab-sum">${abSalaryLines(row, salary.full)}<span class="end">${salary.full ? "Net pay" : "Net pay so far"}</span><b class="end">${esc(fmtMoney(row.net_pay))}</b></div>`, foot);
}

// The cash of the rides against what was handed in, over the salary month's own days (the 7th to the 6th). The last line's
// pending is the tile's own figure: what this period leaves and what was left before it.
function abCashCard(v, wide) {
  const m = v.month, cash = m.cash, link = abMore(v, "ops.cash_pending", "Cash Pending"), given = m.handed_in && !m.handed_in.failed ? m.handed_in : null;
  // The last visit to the counter, with the way to it: Cash Collection on this driver, in the month of that day.
  const foot = !given ? "" : [`Last handed in on <b>${esc(abDay(given.date, v.today))}</b>, ${esc(fmtMoney(given.amount))}`,
    abMore(v, "ops.cash_collection", "Cash Collection", given.date.slice(0, 7))].filter(Boolean).join(" · ");
  if (cash.failed) return abCard(wide, "Cash", "Could not be read", link, abNone("The page itself still opens."), foot);
  if (cash.rental) return abCard(wide, "Cash", "A Daily Rental driver", link, '<p class="ab-say">Runs our cab on rent and pays the rent, so there is no cash of rides to hand in.</p>', foot);
  const span = abSpan(cash.from, cash.to), money = value => fmtMoney(value || 0), bad = value => (value > 0 ? ' class="bad"' : "");
  if (!cash.rows.length) return abCard(wide, "Cash", `${span}`, link, abNone("No cash of rides in these days."), foot);
  if (cash.loaded) {   // before December 2026 the ops team worked it out themselves: only what was left is known
    const rows = cash.rows.map(row => `<tr><td>${esc(row.name)}</td><td${bad(row.left)}>${esc(money(row.left))}</td></tr>`).join("");
    return abCard(wide, "Cash", `What was left, ${span}`, link, `<table class="ab-cash"><tr><th>Platform</th><th>Pending</th></tr>${rows}</table>`, foot || "Worked out on the ops team's own cash sheet.");
  }
  const standing = v.main.now.cash, left = abSum(cash.rows.map(row => row.left));
  const before = m.running && standing && !standing.failed ? abSum(AB_CASH.map(([key]) => standing[key])) - left : 0;
  const rows = cash.rows.map(row => `<tr><td>${esc(row.name)}</td><td>${esc(money(row.owed))}</td><td>${esc(money(row.handed))}</td><td${bad(row.left)}>${esc(money(row.left))}</td></tr>`).join("")
    + (before ? `<tr><td>Before ${esc(abDay(cash.from))}</td><td></td><td></td><td${bad(before)}>${esc(money(before))}</td></tr>` : "");
  const end = cash.rows.length > 1 || before ? `<tr class="end"><td>Together</td><td>${esc(money(abSum(cash.rows.map(row => row.owed))))}</td><td>${esc(money(abSum(cash.rows.map(row => row.handed))))}</td><td>${esc(money(left + before))}</td></tr>` : "";
  return abCard(wide, "Cash", `To collect against handed in, ${span}`, link, `<table class="ab-cash"><tr><th>Platform</th><th>To collect</th><th>Handed in</th><th>Pending</th></tr>${rows}${end}</table>`, foot);
}

function abEntryPill(row) {
  const debit = row.type === "Debit";
  if (row.status === "recoverable") return abPill(debit ? "Recoverable" : "Payable", "bad");
  return row.status === "settled" ? abPill(debit ? "Debited" : "Credited", "ok") : abPill(debit ? "Not debited" : "Not credited", "warn");
}
function abEntriesCard(v, wide) {
  const found = v.main.now.entries, page = AB_ENTRY_PAGES.find(v.can), link = abMore(v, page, page ? shellPage(page).label : "");
  if (found.failed) return abCard(wide, "Debits and credits", "Could not be read", link, abNone("The page itself still opens."));
  const rows = found.rows.map(row => abRow(dayShort(row.date), row.reason || "No reason given", row.type === "Debit" ? "debit" : "credit", fmtMoney(row.amount), abEntryPill(row))).join("");
  return abCard(wide, "Debits and credits", found.n ? `${abMany(found.n, "entry", "entries")} in all, ${fmtMoney(found.debited)} debited` : "Penalties, advances and credits", link,
    rows || abNone("No debit or credit against them."), abNewest(found.rows.length, found.n, "entries"));
}
// A driver's challans say whether each was taken from a salary; a cab's whether each is paid, and who was driving.
function abChallansCard(v, wide) {
  const found = v.main.now.challans, driver = v.kind === "driver", link = abMore(v, "maint.challan", "Challan");
  if (found.failed) return abCard(wide, "Challans", "Could not be read", link, abNone("The page itself still opens."));
  const pill = row => (driver ? (row.debited ? abPill("Debited", "ok") : abPill("Not debited", "bad")) : row.paid ? abPill("Paid", "ok") : abPill("Not paid", "bad"));
  const rows = found.rows.map(row => abRow(row.date ? dayShort(row.date) : "No date", row.offence || "No offence written", driver ? row.cab : row.driver || row.driver_id || "no driver named", fmtMoney(row.amount), pill(row))).join("");
  const waiting = found.left - found.to_debit;
  const foot = [abNewest(found.rows.length, found.n, "challans"), driver && waiting > 0 ? `${abMany(waiting, "challan")} with no debit month yet, so no salary takes ${waiting === 1 ? "it" : "them"}` : ""].filter(Boolean).join(" · ");
  return abCard(wide, "Challans", found.n ? `${abMany(found.n, "challan")} in all, ${fmtMoney(found.amount)}` : "Traffic challans", link, rows || abNone(`No challan on ${driver ? "them" : "it"}.`), foot);
}
function abKitCard(v, wide) {
  const m = v.month, kit = v.main.now.kit && !v.main.now.kit.failed ? v.main.now.kit : null, cabs = m.trips.cabs;
  const lines = [...cabs.slice(0, 4).map(one => `<span>${esc(one.cab)}</span><b>${esc(abMany(one.days, "day"))}</b>`),
    ...(kit ? kit.pieces.slice(0, 3).map(([name, n]) => `<span>${esc(name)}</span><b>${esc(abMany(n, "piece"))}</b>`) : []),
    kit && kit.pieces.length > 3 ? `<span>${esc(abMany(kit.pieces.length - 3, "other item"))}</span><b>${esc(abMany(abSum(kit.pieces.slice(3).map(([, n]) => n)), "piece"))}</b>` : "",
    kit && kit.last ? `<span>Kit last given</span><b>${esc(dayText(kit.last))}</b>` : ""].filter(Boolean);
  return abCard(wide, kit ? "Cabs and kit" : "Cabs", kit ? "The cabs of the month, and the kit given to them" : "The cabs they drove in these days", kit ? abMore(v, "ops.uniform_kit", "Uniform & Kit") : "",
    lines.length ? `<div class="ab-sum">${lines.join("")}</div>` : abNone("No cab in these days, and no kit given."));
}

function abDriversCard(v, wide) {
  const m = v.month, drivers = m.trips.drivers;
  const rows = drivers.slice(0, 6).map(one => {
    const to = idKey(one.id) ? abDash(v, "driver", { driver: one.id, name: one.name }) : "";
    const inner = `${driverFace(one.name, one.photo)}<b>${esc(one.name || "Not named")}</b><em>${esc(fmtMoney(one.fare))}</em><small>${esc(abMany(one.days, "day"))}</small><small>${esc(abMany(one.n, "trip"))}</small>`;
    return to ? `<a class="ab-who" ${to}>${inner}</a>` : `<div class="ab-who">${inner}</div>`;
  }).join("");
  return abCard(wide, "Who drove it", "In these days, by what it earned with each", abMore(v, "mis.trips", "Trip MIS", m.month), rows || abNone("Nobody drove it in these days."),
    drivers.length > 6 ? `and ${abMany(drivers.length - 6, "more driver")}` : "");
}
function abCabPapersCard(v, wide) {
  const rows = v.papers.map(paper => `<div class="ab-row two"><span><b>${esc(paper.name)}</b><small>${esc(paper.iso ? abDayYear(paper.iso) : "nobody has typed it in")}</small></span>`
    + `${abPill({ ok: "Valid", none: "No date", due: paper.label, expired: "Expired" }[paper.state], { ok: "ok", none: "off", due: "warn", expired: "bad" }[paper.state])}</div>`).join("");
  const copies = v.copies, sub = copies.of ? `${fmtNum(copies.have)} of the ${fmtNum(copies.of)} copies are on file` : "The validity typed on the cab";
  return abCard(wide, "Documents", sub, `<button type="button" class="ab-go" ${onAttr("vmPapers", v.row.vehicle_no)}>Open the documents ›</button>`, rows,
    copies.missing.length ? `No copy of ${esc(copies.missing.join(", "))}` : "");
}
function abRepairsCard(v) {
  const found = v.main.now.jobs, link = abMore(v, "maint.jobs", "Job cards");
  if (found.failed) return abCard(12, "Repairs and spares", "Could not be read", link, abNone("The page itself still opens."));
  const rows = found.rows.map(row => abRow(dayShort(row.date), row.complaint || row.category || "No complaint written", [row.number, row.workshop, abDaysOff(row.days)].filter(Boolean).join(" · "),
    fmtMoney(row.cost), abPill(row.status_text, row.open ? "warn" : "ok"))).join("");
  return abCard(12, "Repairs and spares", found.n ? `${abMany(found.n, "job card")} in all: ${fmtMoney(found.cost)} and ${abDaysOff(found.days)}` : "Job cards, with the parts from the stores", link,
    rows || abNone("No job card on it so far."), abNewest(found.rows.length, found.n, "job cards"));
}

// The small cards share a row of twelve by how many there are: three a row, and what is left over is not left narrow.
function abWidths(many) {
  const widths = Array(many).fill(4);
  if (many % 3 === 1) widths.splice(Math.max(0, many - 4), 4, ...Array(Math.min(4, many)).fill(many === 1 ? 12 : 6));
  if (many % 3 === 2) widths.splice(many - 2, 2, 6, 6);
  return widths;
}
function abDriverCards(v) {
  const now = v.main.now, m = v.month;
  const small = [v.pay && v.can("hr.attendance") && abAttendanceCard, v.pay && v.can("hr.salary") && abSalaryCard, m.cash && abCashCard, now.entries && abEntriesCard, now.challans && abChallansCard, abKitCard].filter(Boolean);
  const widths = abWidths(small.length);
  return abDaysCard(v) + abClientsCard(v) + small.map((card, at) => card(v, widths[at])).join("");
}
function abCabCards(v) {
  const now = v.main.now, small = [abDriversCard, v.papers && abCabPapersCard, now.challans && abChallansCard].filter(Boolean), widths = abWidths(small.length);
  return abDaysCard(v) + abClientsCard(v) + small.map((card, at) => card(v, widths[at])).join("") + (now.jobs ? abRepairsCard(v) : "");
}

// ---- the page under the dark strip ----

// What stands now, whichever month is pressed.
function abNowHtml(v) {
  return `<h4 class="ab-h">Right now <small>the same whichever month you press</small></h4><div class="ab-now">${v.kind === "driver" ? abDriverTiles(v) : abCabTiles(v)}</div>`;
}
// One month: its heading, the headline and the cards. reading: another month is on its way, and this one stays till it lands.
function abMonthHtml(v, reading = "") {
  const m = v.month;
  if (!m.trips || m.trips.failed) return `${abMonthHead(m, reading)}<p class="ab-say">The trips of ${esc(monthText(m.month))} could not be read. <button type="button" class="ab-go" ${onAttr("abAgain", v.kind)}>Try again</button></p>`;
  return `${abMonthHead(m, reading)}<div class="bz-kpis">${abHero(v)}${v.kind === "driver" ? abDriverBoxes(v) : abCabBoxes(v)}</div>
    <div class="bz-grid">${v.kind === "driver" ? abDriverCards(v) : abCabCards(v)}</div>`;
}

// The twelve months as bars, each a button: the one on show is lit, the one still running is hatched.
function abStrip(v) {
  const year = v.main.year, most = Math.max(...year.map(one => one.fare), 1), two = new Set(year.map(one => one.month.slice(0, 4))).size > 1;
  const name = month => MONTHS_SHORT[Number(month.slice(5, 7)) - 1] + (two ? ` ’${month.slice(2, 4)}` : "");
  return `<p class="bz-hint">${v.kind === "driver" ? "Their" : "Its"} revenue, month by month. Press a month to see it.</p><div class="bz-months">${year.map(one =>
    `<button type="button" class="bz-month${one.month === v.lit ? " on" : ""}${one.month === v.current ? " run" : ""}" aria-pressed="${one.month === v.lit}" ${onAttr("abMonth", v.kind, one.month)} ${bzTipAttr(monthText(one.month), [["Revenue", fmtMoney(one.fare)]])}>`
    + `<span class="v">${abShort(one.fare)}</span><i style="height:${Math.max(4, Math.round((one.fare / most) * 100))}%"></i><span class="m">${esc(name(one.month))}</span></button>`).join("")}</div>`;
}
