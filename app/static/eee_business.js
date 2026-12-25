// Reports -> Business dashboard (24 Dec 2026). The numbers are eee_business_data.js's; this draws them.
//
// The user: "Make Business Dashboard the best what you can do for over all business scenario, yearly and monthly filter
// and more interactive filter, a very highly detailed overall overview of business". So: one period on top (a year's
// months as bars, press one), one row of filters under it, and below that every card is itself a filter. Press a
// client, a driver, a cab, a place, an hour or a day and all the others narrow to it; press it again to let go.
// Nothing is asked of the server but the months themselves, each once a visit.

const _bz = { started: false, today: "", span: null, names: null, have: null, years: null, contracts: [], fleet: [],
  months: [], against: "before", measure: "f", picks: null, sort: {}, more: {}, grain: "", plain: {}, seq: 0, view: null, drag: null, find: { at: 0, list: [] } };

const BZ_API = "/api/eee-taxi/reports/business";
const BZ_MEASURES = { f: "Revenue", n: "Trips", k: "Km", t: "Hours" };
const BZ_COLOURS = ["#257de0", "#f47230", "#00b894", "#f2a600"];           // Corporate, Uber, Rapido, the fixed contract
const BZ_RAMP = ["#eaf3fe", "#cce3fd", "#a3ccfa", "#76b1f5", "#4a94ea", "#257de0", "#1a61b8", "#0e3d7e"];
const BZ_CHIPS = { month: "This month", last: "Last month", three: "Last 3 months", year: "Whole year" };
const BZ_DIM_WORDS = { date: "Days", client: "Client", stream: "Business", driver: "Driver", cab: "Cab", from: "Pick-up in", to: "Drop in",
  route: "Route", dow: "Weekday", hour: "Hour", slot: "Time", team: "Team", own: "Cabs", band: "Distance", make: "Make" };
const BZ_MANY = { client: "clients", driver: "drivers", cab: "cabs", route: "routes", slot: "hours", hour: "hours", from: "places", to: "places" };
const BZ_EPH_GOOD = 250, BZ_EPH_FAIR = 200;     // the ops team's own lines, as on the Day report and the home
const BZ_CHUNK = 6;                             // months a request (MAX_MONTHS on the server)

// ---- words for figures ----

function bzShort(value, measure = _bz.measure) {
  if (measure === "f") return shellMoney(value);
  const n = Number(value) || 0;
  return Math.abs(n) >= 1e5 ? `${(n / 1e5).toFixed(1)}L` : fmtNum(Math.round(n));
}
function bzFull(value, measure = _bz.measure) { return measure === "f" ? fmtMoney(Math.round(value || 0)) : fmtNum(Math.round(value || 0)); }
function bzPer(value) { return value ? fmtMoney(value, { places: value < 100 ? 1 : 0 }) : "–"; }
function bzPct(value, places = 0) { return `${fmtNum(value, { places })}%`; }
function bzClock(hour) { return `${String(hour).padStart(2, "0")}:00`; }
function bzSpanText(from, to) {
  if (from === to) return dayText(from);
  if (from.slice(0, 7) === to.slice(0, 7)) return `${Number(from.slice(8))} to ${dayText(to)}`;
  return `${from.slice(0, 4) === to.slice(0, 4) ? dayShort(from) : dayText(from)} to ${dayText(to)}`;
}
function bzMonthsText(months) {
  const first = months[0], last = months[months.length - 1];
  if (months.length === 1) return monthText(first);
  return first.slice(0, 4) === last.slice(0, 4) ? `${MONTHS_SHORT[Number(first.slice(5)) - 1]} to ${monthText(last, true)}` : `${monthText(first, true)} to ${monthText(last, true)}`;
}
// "**Capgemini** added the most" with the stars as bold, everything else escaped.
function bzRich(text) { return esc(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>"); }

// ▲ 12% green, ▼ 8% red; plain when a rise is neither good nor bad (kms, drivers, cabs).
function bzDelta(now, was, { plain = false } = {}) {
  if (was == null) return "";
  const change = bzChange(now, was);
  if (change == null) return now > 0 ? '<em class="bz-delta new">new</em>' : "";
  const size = Math.abs(change);
  if (size < 0.5) return '<em class="bz-delta flat">no change</em>';
  const text = size >= 999 ? "×" + fmtNum(now / was, { places: 0 }) : bzPct(size, size < 10 ? 1 : 0);
  return `<em class="bz-delta ${plain ? "flat" : change > 0 ? "up" : "dn"}">${change > 0 ? "▲" : "▼"} ${text}</em>`;
}
// What a mark says when it is pointed at or reached with the keyboard: a heading and rows of label and value.
function bzTipAttr(head, rows) { return `data-tip="${esc(JSON.stringify([head, rows]))}"`; }
function bzInk(at) { return at >= 5 ? "#fff" : "var(--text)"; }
// A cell of a heat table: the root of its share, so the small places still show beside the one that dwarfs them.
function bzShade(value, most) { return value > 0 && most > 0 ? Math.min(BZ_RAMP.length - 1, Math.floor(Math.sqrt(value / most) * BZ_RAMP.length)) : -1; }

function bzKeyText(dim, key) {
  const names = _bz.names, zone = at => names.zone[at];
  if (dim === "client") return names.client[key];
  if (dim === "driver") return names.driver[key].n;
  if (dim === "cab") return names.cab[key].n;
  if (dim === "from" || dim === "to") return zone(key);
  if (dim === "route") return `${zone(Math.floor(key / BZ_ZONES))} to ${zone(key % BZ_ZONES)}`;
  if (dim === "dow") return BZ_DAYS_LONG[key];
  if (dim === "hour") return `${bzClock(key)} to ${bzClock((key + 1) % 24)}`;
  if (dim === "slot") return `${BZ_DAYS[Math.floor(key / 24)]} ${bzClock(key % 24)}`;
  if (dim === "team") return names.team[key];
  if (dim === "own") return BZ_OWN[key];
  if (dim === "band") return BZ_BANDS[key][0];
  if (dim === "make") return names.make[key];
  if (dim === "stream") return bzStreamName(key);
  return dayText(bzIso(key));
}
function bzStreamName(at) { return at === BZ_FIXED ? (_bz.contracts[0] || {}).name || BZ_STREAMS[at] : BZ_STREAMS[at]; }
function bzSay(text, retry = null) { appSay(text, { tone: retry ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }

// ---- opening, the period, reading the months ----

function bzInit() {
  if (_bz.started) { bzDraw(); return; }
  _bz.started = true;
  _bz.today = istToday();
  Object.assign(_bz, { names: bzNames(), have: new Map(), years: new Map(), picks: new Map(), months: [_bz.today.slice(0, 7)] });
  const pane = $("#bzPane");
  // One listener each for what a plain press cannot carry: Shift on a month, a drag over the days, the tooltip.
  $("#bzPeriod").addEventListener("click", event => {
    const month = event.target.closest("[data-month]");
    if (month && !month.disabled) bzMonthPick(month.dataset.month, event.shiftKey);
  });
  const trend = $("#bzTrend");
  trend.addEventListener("pointerdown", bzDragStart);
  trend.addEventListener("pointermove", bzDragMove);
  document.addEventListener("pointerup", bzDragEnd);
  trend.addEventListener("click", bzTrendClick);
  ["pointermove", "focusin"].forEach(kind => pane.addEventListener(kind, bzTipShow));
  ["pointerleave", "focusout"].forEach(kind => pane.addEventListener(kind, bzTipHide));
  // Where the pressed card stood, so that it stays under the finger when the cards above it change height.
  pane.addEventListener("click", event => { const card = event.target.closest("#bzPane [id]"); _bz.at = card ? [card.id, card.getBoundingClientRect().top] : null; }, true);
  const find = $("#bzFind");
  find.addEventListener("input", () => { _bz.find.at = 0; bzFindShow(); });
  find.addEventListener("focus", bzFindShow);
  find.addEventListener("keydown", bzFindKey);
  document.addEventListener("click", event => { if (!event.target.closest("#bzFindBox")) bzFindHide(); });
  let wide = 0;
  new ResizeObserver(entries => {        // the charts are drawn to the pixel, so a new width draws them again
    const now = Math.round(entries[0].contentRect.width);
    // On the next frame: drawing inside the observer changes what it observes, which the browser reports as an error.
    if (now && now !== wide) { wide = now; if (_bz.view) requestAnimationFrame(() => { bzDrawTrend(_bz.view); bzDrawKpis(_bz.view); }); }
  }).observe(trend);
  bzShow();
}

function bzRange() { return bzPeriod(_bz.months, _bz.today, _bz.against); }
// Whether the app holds the whole of what this period is measured against.
function bzHasBefore(range) { return !!_bz.span && range.was[0] >= _bz.span.first; }

// Reads the months not here yet (each once a visit) and the year's own table, then draws.
async function bzShow() {
  const seq = ++_bz.seq, range = bzRange(), now = _bz.today.slice(0, 7);
  const year = Number(range.months[range.months.length - 1].slice(0, 4));
  const want = [...new Set([...range.months, ...range.was])].filter(month => !_bz.have.has(month) && month <= now && (!_bz.span || month >= _bz.span.first)).sort();
  const parts = [];
  for (let at = 0; at < want.length; at += BZ_CHUNK) parts.push(want.slice(at, at + BZ_CHUNK));
  if (!_bz.years.has(year) && !parts.length) parts.push([]);
  bzDrawPeriod();
  if (parts.length) bzBusy(true, want);
  try {
    const answers = await Promise.all(parts.map((months, at) => {
      const params = new URLSearchParams({ months: months.join(",") });
      if (!at && !_bz.years.has(year)) params.set("year", year);
      return api(`${BZ_API}?${params}`);
    }));
    for (const reply of answers) {
      bzTake(_bz.names, _bz.have, reply);
      if (reply.fleet.length) _bz.fleet = reply.fleet;
      if (reply.year) { _bz.years.set(reply.year.year, reply.year); _bz.span = reply.span; _bz.contracts = reply.contracts; }
    }
    if (seq !== _bz.seq) return;
    bzBuild();
    bzDraw();
  } catch (error) { if (seq === _bz.seq) bzSay("Could not load the business dashboard: " + error.message, () => bzShow()); }
  finally { if (seq === _bz.seq) bzBusy(false); }
}
function bzBusy(on, months = []) {
  $("#bzPane").classList.toggle("bz-busy", on);
  $("#bzPane").setAttribute("aria-busy", on ? "true" : "false");
  if (on) $("#bzSub").textContent = months.length ? `Reading ${bzMonthsText(months)}…` : "Adding up the year…";
}
// Reads this month again: the trips closed since the page was opened.
function bzRefresh() {
  _bz.today = istToday();
  _bz.have.delete(_bz.today.slice(0, 7));
  _bz.years.clear();
  bzShow();
}

function bzSetMonths(months) {
  _bz.months = months;
  _bz.picks.delete("date");      // the days picked belong to the months left behind
  _bz.grain = "";
  bzShow();
}
function bzMonthPick(month, extend) {
  const now = _bz.months;
  if (extend && now.length) bzSetMonths(month < now[0] ? bzMonthsBetween(month, now[now.length - 1]) : bzMonthsBetween(now[0], month));
  else bzSetMonths([month]);
}
// The months a chip stands for; the chip that holds exactly the months on show is the one lit.
function bzChipMonths(key) {
  const now = _bz.today.slice(0, 7), year = _bz.months.length ? _bz.months[_bz.months.length - 1].slice(0, 4) : now.slice(0, 4);
  if (key === "month") return [now];
  if (key === "last") return [bzMonthShift(now, -1)];
  if (key === "three") return bzMonthsBetween(bzMonthShift(now, -2), now);
  const first = _bz.span && _bz.span.first > `${year}-01` ? _bz.span.first : `${year}-01`;
  return bzMonthsBetween(first, `${year}-12` < now ? `${year}-12` : now);
}
function bzChip(key) { bzSetMonths(bzChipMonths(key)); }
function bzYear(year) {
  const now = _bz.today.slice(0, 7), last = `${year}-12` < now ? `${year}-12` : now;
  const first = _bz.span && _bz.span.first > `${year}-01` ? _bz.span.first : `${year}-01`;
  bzSetMonths(bzMonthsBetween(first, last));
}
function bzAgainst(value) { _bz.against = value; bzShow(); }

// ---- the filters ----

function bzPick(dim, key) {
  const chosen = _bz.picks.get(dim) || new Set();
  if (chosen.has(key)) chosen.delete(key); else chosen.add(key);
  if (chosen.size) _bz.picks.set(dim, chosen); else _bz.picks.delete(dim);
  bzDraw();
}
function bzPickMany(dim, keys) { _bz.picks.set(dim, new Set(keys)); bzDraw(); }
function bzDrop(dim) { _bz.picks.delete(dim); bzDraw(); }
function bzClear() { _bz.picks.clear(); bzDraw(); }
function bzMeasure(key) { _bz.measure = key; bzDraw(); }
function bzSort(table, key, dir) {
  const now = _bz.sort[table];
  _bz.sort[table] = now && now.key === key ? { key, dir: -now.dir } : { key, dir: dir || -1 };
  bzDraw();
}
function bzMore(table) { _bz.more[table] = !_bz.more[table]; bzDraw(); }
function bzPlain(card) { _bz.plain[card] = !_bz.plain[card]; bzDraw(); }
function bzGrain(grain) { _bz.grain = grain; bzDraw(); }
function bzPicked(dim, key) { const chosen = _bz.picks.get(dim); return !!chosen && chosen.has(key); }
// "on" for a row or a mark that is picked, "off" for the ones beside it that are not, "" while nothing is picked.
function bzMark(dim, key) { const chosen = _bz.picks.get(dim); return !chosen ? "" : chosen.has(key) ? " on" : " off"; }

// The trips behind the figures, in the MIS: the clients picked and the days on show.
function bzOpenTrips() {
  const range = bzRange(), days = _bz.picks.get("date");
  const from = days ? bzIso(Math.min(...days)) : range.from, to = days ? bzIso(Math.max(...days)) : range.to;
  const fixed = new Set(_bz.contracts.map(one => one.name));
  const streams = _bz.picks.get("stream");
  let clients = [...(_bz.picks.get("client") || [])].map(key => _bz.names.client[key]);
  if (!clients.length && streams && !streams.has(0)) clients = [...streams].map(at => BZ_STREAMS[at]);
  misOpenFor(clients.filter(name => !fixed.has(name) && name !== BZ_STREAMS[BZ_FIXED]), from, to);
}

// ---- the search box: any client, driver, cab, team or place, as a filter ----

function bzFindList(text) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean), names = _bz.names, out = [];
  if (!words.length || !names) return out;
  const add = (dim, key, label, more = "") => {
    const all = `${label} ${more}`.toLowerCase();
    if (words.every(word => all.includes(word))) out.push({ dim, key, label, more, rank: all.startsWith(words[0]) ? 0 : 1 });
  };
  names.client.forEach((name, key) => add("client", key, name, "Client"));
  names.driver.forEach((one, key) => add("driver", key, one.n, `Driver · ${one.id || "not in the driver master"}`));
  names.cab.forEach((one, key) => add("cab", key, one.n, `Cab · ${names.make[one.make]}`));
  names.zone.forEach((name, key) => { add("from", key, name, "Pick-up in"); add("to", key, name, "Drop in"); });
  names.team.forEach((name, key) => add("team", key, name, "Team"));
  return out.sort((a, b) => a.rank - b.rank || a.label.localeCompare(b.label)).slice(0, 12);
}
function bzFindShow() {
  const list = _bz.find.list = bzFindList($("#bzFind").value), box = $("#bzFindList");
  box.innerHTML = list.map((one, at) => `<button type="button" role="option" aria-selected="${at === _bz.find.at}" class="${at === _bz.find.at ? "on" : ""}" ${onAttr("bzFindTake", at)}>
      <b>${esc(one.label)}</b><small>${esc(one.more)}</small></button>`).join("") || ($("#bzFind").value.trim() ? '<p>Nothing on record by that name.</p>' : "");
  box.hidden = !box.innerHTML;
  $("#bzFind").setAttribute("aria-expanded", String(!box.hidden));
}
function bzFindHide() { $("#bzFindList").hidden = true; $("#bzFind").setAttribute("aria-expanded", "false"); }
function bzFindTake(at) {
  const one = _bz.find.list[at];
  if (!one) return;
  $("#bzFind").value = "";
  bzFindHide();
  if (!bzPicked(one.dim, one.key)) bzPick(one.dim, one.key);
}
function bzFindKey(event) {
  const many = _bz.find.list.length;
  if (event.key === "Escape") { bzFindHide(); return; }
  if (event.key === "Enter") { event.preventDefault(); bzFindTake(_bz.find.at); return; }
  if (!many || !["ArrowDown", "ArrowUp"].includes(event.key)) return;
  event.preventDefault();
  _bz.find.at = (_bz.find.at + (event.key === "ArrowDown" ? 1 : many - 1)) % many;
  bzFindShow();
}

// ---- the tooltip ----

function bzTipShow(event) {
  const mark = event.target.closest ? event.target.closest("[data-tip]") : null;
  if (!mark || event.pointerType === "touch") { bzTipHide(); return; }
  let tip = document.getElementById("bzTip");
  if (!tip) { tip = document.createElement("div"); tip.id = "bzTip"; tip.setAttribute("role", "status"); document.body.append(tip); }
  if (tip.dataset.of !== mark.dataset.tip) {
    tip.dataset.of = mark.dataset.tip;
    const [head, rows] = JSON.parse(mark.dataset.tip);
    const title = document.createElement("b");
    title.textContent = head;
    tip.replaceChildren(title, ...rows.map(([label, value, colour]) => {
      const row = document.createElement("div"), what = document.createElement("span"), much = document.createElement("strong");
      if (colour) { const dot = document.createElement("i"); dot.style.background = colour; what.append(dot); }
      what.append(label);
      much.textContent = value;
      row.append(what, much);
      return row;
    }));
  }
  tip.hidden = false;
  const box = mark.getBoundingClientRect(), x = event.clientX ?? box.left + box.width / 2, y = event.clientY ?? box.top;
  const wide = tip.offsetWidth, tall = tip.offsetHeight;
  tip.style.left = `${Math.max(8, Math.min(innerWidth - wide - 8, x + 14))}px`;
  tip.style.top = `${y + tall + 24 > innerHeight ? Math.max(8, y - tall - 12) : y + 16}px`;
}
function bzTipHide() { const tip = document.getElementById("bzTip"); if (tip) tip.hidden = true; }

// ---- what every card reads ----

// The rows of the period and of the one before it: made again only when the months change.
function bzBuild() {
  const range = bzRange(), before = bzHasBefore(range);
  const rows = bzRows(_bz.names, _bz.have, range.months, _bz.contracts, range.to);
  const lastWas = range.was[range.was.length - 1];
  const was = before ? bzRows(_bz.names, _bz.have, range.was, _bz.contracts, `${lastWas}-${String(bzMonthDays(lastWas)).padStart(2, "0")}`, range.wasTo, range.running ? Number(range.to.slice(8, 10)) / bzMonthDays(range.to) : 0) : null;
  _bz.view = { range, rows, was };
}
function bzMarkRows() {
  const v = _bz.view;
  v.fail = bzFail(v.rows, _bz.picks);
  // A day picked is a day of this period: there is no same day of the one before, so nothing is compared.
  v.compare = !!v.was && !_bz.picks.has("date");
  v.failWas = v.compare ? bzFail(v.was, _bz.picks) : null;
  v.now = bzOne(bzSum(v.rows, v.fail));
  v.before = v.compare ? bzOne(bzSum(v.was, v.failWas)) : null;
}
// A dimension's groups as records, each with its sums and what it did before. ignore: filters this card leaves out.
// A driver's figures are his own (BZ_DRIVERS), the runs to the workshop with them, so they are Driver Revenue's.
function bzGroups(dim, size, ignore = [dim], measure = _bz.measure) {
  const v = _bz.view, bits = bzBits(ignore), out = [];
  const add = (rows, fail) => {
    const sums = bzSum(rows, fail, bits, rows.keys[dim], size);
    if (dim === "driver") for (const [key, own] of Object.entries(BZ_DRIVERS)) sums[key] = sums[own];
    return sums;
  };
  const now = add(v.rows, v.fail), was = v.compare ? add(v.was, v.failWas) : null;
  for (let key = 0; key < size; key++) {
    if (!now.f[key] && !now.n[key] && !(was && (was.f[key] || was.n[key]))) continue;
    out.push({ key, ...bzOne(now, key), was: was ? was[measure][key] : null, wasf: was ? was.f[key] : null });
  }
  return out;
}

function bzDraw() {
  if (!_bz.view) return;
  bzMarkRows();
  const v = _bz.view, held = document.activeElement && document.activeElement.closest && document.activeElement.closest("#bzPane [data-fn]");
  const back = held ? [held.dataset.fn, held.dataset.args, held.tagName] : null, pane = $("#bzPane");
  const slid = [...pane.querySelectorAll(".bz-scroll")].map(box => [box.closest("[id]").id, box.scrollLeft, box.scrollTop]);
  bzTipHide();
  bzDrawHead(v); bzDrawPeriod(); bzDrawBar(v); bzDrawKpis(v); bzDrawTrend(v); bzDrawStands(v); bzDrawClients(v); bzDrawMoves(v);
  bzDrawYear(v); bzDrawDrivers(v); bzDrawCabs(v); bzDrawPlaces(v); bzDrawRoutes(v); bzDrawTimes(v); bzDrawBands(v); bzDrawMix(v); bzDrawAround(v);
  facesWatch($("#bzDrivers"));
  // The cards are drawn afresh, so the button that was pressed from the keyboard is found again and keeps the focus.
  slid.forEach(([id, left, top]) => { const box = $(`#${id} .bz-scroll`); if (box) { box.scrollLeft = left; box.scrollTop = top; } });
  if (_bz.at) { const card = document.getElementById(_bz.at[0]); if (card) window.scrollBy(0, card.getBoundingClientRect().top - _bz.at[1]); _bz.at = null; }
  if (back) { const again = [...pane.querySelectorAll(`[data-fn="${back[0]}"]`)].find(one => one.dataset.args === back[1] && one.tagName === back[2]); if (again) (again.matches("button, a") ? again : again.querySelector("button")).focus({ preventScroll: true }); }
}

// ---- the head, the period, the filter bar ----

function bzDrawHead(v) {
  const { range, now } = v, picked = [..._bz.picks.keys()].length;
  $("#bzSub").textContent = `${bzSpanText(range.from, range.to)} · ${fmtNum(now.n)} trips${picked ? " in the filters chosen" : ""}`
    + (v.was ? ` · measured against ${bzSpanText(range.wasFrom, range.wasTo)}` : ` · nothing before ${monthText(_bz.span.first)} is on record to measure against`);
}

// The year as twelve bars, each a button: the strip is the month filter and the first chart at once.
function bzDrawPeriod() {
  const now = _bz.today.slice(0, 7), last = _bz.months[_bz.months.length - 1], year = Number(last.slice(0, 4));
  const table = _bz.years.get(year), measure = _bz.measure === "t" ? "f" : _bz.measure, values = bzYearMonths(year, measure);
  const most = Math.max(...values, 1);
  const years = _bz.span ? bzMonthsBetween(_bz.span.first, now).map(one => Number(one.slice(0, 4))).filter((one, at, all) => all.indexOf(one) === at) : [year];
  const bars = values.map((value, at) => {
    const month = `${year}-${String(at + 1).padStart(2, "0")}`, off = month > now || (_bz.span && month < _bz.span.first);
    const on = _bz.months.includes(month), was = at ? values[at - 1] : 0;
    const change = !off && was && month !== now ? bzChange(value, was) : null;
    return `<button type="button" class="bz-month${on ? " on" : ""}${month === now ? " run" : ""}" data-month="${month}" aria-pressed="${on}" ${off ? "disabled" : ""}
      ${table && !off ? bzTipAttr(monthText(month), [[BZ_MEASURES[measure], bzFull(value, measure)], ...(change == null ? [] : [["On the month before", `${change > 0 ? "+" : "−"}${bzPct(Math.abs(change), 1)}`]]),
        ...(month === now ? [["Still running", `to ${dayShort(_bz.today)}`]] : [])]) : ""}>
      <span class="v">${table && !off ? esc(bzShort(value, measure)) : ""}</span><i style="height:${table && !off ? Math.max(4, Math.round((value / most) * 100)) : 0}%"></i><span class="m">${MONTHS_SHORT[at]}</span></button>`;
  }).join("");
  const yearAgo = _bz.span && bzMonthShift(_bz.months[0], -12) >= _bz.span.first;
  // The look of every other page's filter band (pg_band.js); here every choice is itself the press, so there is no Get data.
  const range = bzRange(), { name, note } = pgPeriodName([range.from, range.to], { today: _bz.today });
  const lit = Object.keys(BZ_CHIPS).find(key => bzChipMonths(key).join() === _bz.months.join());
  $("#bzPeriod").innerHTML = `<div class="pg-band bz-when">
      <div class="band-now">${pgBandIcon("calendar")}<span class="band-what" role="status"><i>You are seeing</i><b>${esc(name)}${note ? ` <small>${esc(note)}</small>` : ""}</b></span></div>
      <span class="band-sign"><i>${pgBandIcon("filter")}</i>Filter</span>
      <div class="band-quick" id="bzChips" role="group" aria-label="Quick periods">${Object.entries(BZ_CHIPS).map(([key, label]) => `<button type="button" class="band-pick${key === lit ? " on" : ""}" aria-pressed="${key === lit}" ${onAttr("bzChip", key)}>${label}</button>`).join("")}</div>
      ${years.length > 1 ? `<div class="seg bz-seg" role="group" aria-label="Year">${years.map(one => `<button type="button" class="seg-btn${one === year ? " active" : ""}" ${onAttr("bzYear", one)}>${one}</button>`).join("")}</div>` : `<b class="bz-year">${year}</b>`}
      ${yearAgo ? `<label class="pg-pick">Against<select onchange="bzAgainst(this.value)"><option value="before">the months before</option><option value="year" ${_bz.against === "year" ? "selected" : ""}>the same months last year</option></select></label>` : ""}
    </div><p class="bz-hint">Press a month. Shift and press a second for the months between.</p><div class="bz-months" role="group" aria-label="Months of ${year}, by ${BZ_MEASURES[measure].toLowerCase()}">${bars}</div>`;
}
// The year's months for the strip: added up by the server, following the client and the business filter alone, since
// the year's trips are not in the browser until the whole year is asked for.
function bzYearMonths(year, measure) {
  const out = new Array(12).fill(0), table = _bz.years.get(year), column = { n: 2, f: 4, k: 5 }[measure];
  if (!table) return out;
  for (const row of table.clients) if (bzYearPasses(row[1], bzStream(row[1]))) out[row[0] - 1] += row[column];
  if (measure === "f") _bz.contracts.forEach(one => { if (bzYearPasses(one.name, BZ_FIXED)) for (let at = 0; at < 12; at++) out[at] += bzContractIn(one, `${year}-${String(at + 1).padStart(2, "0")}`); });
  return out;
}
function bzYearPasses(client, stream) {
  const clients = _bz.picks && _bz.picks.get("client"), streams = _bz.picks && _bz.picks.get("stream");
  return (!clients || clients.has(_bz.names.at.client.get(client))) && (!streams || streams.has(stream));
}
// A fixed contract's worth of one month: by its days while the month is running.
function bzContractIn(one, month) {
  const now = _bz.today.slice(0, 7);
  if (month < one.from || month > now) return 0;
  return month === now ? (one.monthly * Number(_bz.today.slice(8, 10))) / bzMonthDays(month) : one.monthly;
}

function bzDrawBar(v) {
  $("#bzMeasure").innerHTML = Object.entries(BZ_MEASURES).map(([key, label]) =>
    `<button type="button" class="seg-btn${_bz.measure === key ? " active" : ""}" aria-pressed="${_bz.measure === key}" ${onAttr("bzMeasure", key)}>${label}</button>`).join("");
  const chips = [];
  for (const [dim, chosen] of _bz.picks) {
    const keys = [...chosen];
    const chip = (text, attr) => chips.push(`<button type="button" class="bz-chip" ${attr} title="Take this filter off"><small>${esc(BZ_DIM_WORDS[dim])}</small>${esc(text)}<i aria-hidden="true">×</i></button>`);
    if (dim === "date") chip(bzDaysText(keys), onAttr("bzDrop", dim));
    else if (keys.length > 3) chip(`${keys.length} ${BZ_MANY[dim] || "chosen"}`, onAttr("bzDrop", dim));
    else keys.forEach(key => chip(bzKeyText(dim, key), onAttr("bzPick", dim, key)));
  }
  $("#bzPicks").innerHTML = chips.length ? chips.join("") + `<button type="button" class="bz-clear" ${onAttr("bzClear")}>Clear all</button>`
    : '<span class="bz-hint">Press anything below to narrow the whole page to it: a client, a driver, a cab, a place, an hour, a day.</span>';
  const all = bzOne(bzSum(v.rows, v.fail, 0x7fff)), share = bzRatio(v.now.f, all.f) * 100;
  $("#bzCount").innerHTML = _bz.picks.size ? `<b>${esc(shellMoney(v.now.f))}</b> of ${esc(shellMoney(all.f))} · ${bzPct(share, share < 10 ? 1 : 0)}` : "";
  const open = $("#bzTrips");
  open.hidden = !eeeCan("mis.trips");
}
function bzDaysText(keys) {
  const days = [...keys].sort((a, b) => a - b), first = days[0], last = days[days.length - 1];
  if (days.length === 1) return dayWeek(bzIso(first));
  return last - first + 1 === days.length ? bzSpanText(bzIso(first), bzIso(last)) : `${days.length} days`;
}

// ---- the headline figures ----

function bzDrawKpis(v) {
  const { now, before, rows, fail, range } = v, was = (pick, fallback = null) => (before ? pick(before) : fallback);
  const drivers = bzCount(rows, fail, 0, "driver"), cabs = bzCount(rows, fail, 0, "cab");
  const driversWas = before ? bzCount(v.was, v.failWas, 0, "driver").size : null, cabsWas = before ? bzCount(v.was, v.failWas, 0, "cab").size : null;
  const ours = new Set(_bz.fleet), ran = [...cabs.keys()].filter(key => ours.has(_bz.names.cab[key].n)).length;
  const by = bzSum(rows, fail, 0, rows.keys.stream, 4), eph = bzRatio(now.ef, now.et);
  const split = [0, 1, 2].filter(at => by.n[at]).map(at => `${fmtNum(by.n[at])} ${BZ_STREAMS[at].toLowerCase()}`).join(" · ").replace("uber", "Uber").replace("rapido", "Rapido");
  const tile = (label, value, delta, note, tone = "") => `<div class="bz-kpi${tone ? " " + tone : ""}"><span>${esc(label)}</span><b>${esc(value)}</b><div>${delta}<small>${esc(note)}</small></div></div>`;
  const cabDays = [...cabs.values()].reduce((sum, one) => sum + one, 0), driverDays = [...drivers.values()].reduce((sum, one) => sum + one, 0);
  $("#bzKpis").innerHTML = bzHero(v, by) + [
    tile("Trips", fmtNum(now.n), bzDelta(now.n, was(b => b.n)), split || "none"),
    tile("Average fare", now.j ? fmtMoney(Math.round(now.jf / now.j)) : "–", bzDelta(bzRatio(now.jf, now.j), was(b => bzRatio(b.jf, b.j))), "a closed corporate trip"),
    tile("Earned a km", bzPer(bzRatio(now.jf, now.jk)), bzDelta(bzRatio(now.jf, now.jk), was(b => bzRatio(b.jf, b.jk))), "corporate trips"),
    tile("Km run", fmtNum(Math.round(now.k)), bzDelta(now.k, was(b => b.k), { plain: true }), now.j ? `${fmtNum(now.jk / now.j, { places: 0 })} km a trip` : "corporate trips"),
    tile("Drivers who worked", fmtNum(drivers.size), bzDelta(drivers.size, driversWas, { plain: true }), drivers.size ? `${shellMoney(now.ef / drivers.size)} each · ${fmtNum(driverDays / drivers.size, { places: 0 })} days` : ""),
    tile("Earnings an hour", eph ? fmtMoney(Math.round(eph)) : "–", bzDelta(eph, was(b => bzRatio(b.ef, b.et))), `the line is ₹${BZ_EPH_FAIR}`, !eph ? "" : eph >= BZ_EPH_GOOD ? "good" : eph >= BZ_EPH_FAIR ? "fair" : "poor"),
    tile("Cabs that ran", fmtNum(cabs.size), bzDelta(cabs.size, cabsWas, { plain: true }), cabs.size ? `${fmtNum(ran)} of our ${fmtNum(_bz.fleet.length)} · ${fmtNum(cabDays / cabs.size, { places: 0 })} days each` : ""),
    tile("Not closed yet", fmtNum(now.o), "", now.o ? `no fare in yet, near ${shellMoney(now.o * bzRatio(now.jf, now.j))}` : "every trip has its fare", now.o ? "wait" : ""),
  ].join("");
}

// The revenue, and under it the running total of the period against the one before: ahead or behind, at a glance.
function bzHero(v, by) {
  const { now, before, range } = v, fixed = by.f[BZ_FIXED];
  const days = v.rows.last - v.rows.first + 1, row = $("#bzKpis").clientWidth || 900, tall = 74;
  const wide = Math.max(220, matchMedia("(max-width:1180px)").matches ? row - 40 : row / 3 - 40);      // under that the revenue has a row of its own
  const running = (rows, fail, many) => { let sum = 0; return [...bzGrid(rows, fail, 0, null, 1, date => date - rows.first, many, "f")].map(one => (sum += one)); };
  const line = running(v.rows, v.fail, days), old = before ? running(v.was, v.failWas, v.was.last - v.was.first + 1).slice(0, days) : [];
  const most = Math.max(...line, ...old, 1), x = at => (days < 2 ? 0 : (at / (days - 1)) * (wide - 10) + 3), y = value => tall - 6 - (value / most) * (tall - 14);
  const path = list => list.map((value, at) => `${at ? "L" : "M"}${x(at).toFixed(1)},${y(value).toFixed(1)}`).join("");
  const pace = bzPace(v);
  const words = [fixed ? `${shellMoney(now.f - fixed)} from trips and ${shellMoney(fixed)} ${bzStreamName(BZ_FIXED)}` : "", pace ? `at this pace ${MONTHS_LONG[Number(range.to.slice(5, 7)) - 1]} ends near ${shellMoney(pace)}` : ""].filter(Boolean);
  return `<div class="bz-kpi hero" ${bzTipAttr("Running total", [[bzSpanText(range.from, range.to), fmtMoney(Math.round(now.f))], ...(before ? [[bzSpanText(range.wasFrom, range.wasTo), fmtMoney(Math.round(before.f))]] : [])])}>
    <span>Revenue</span><b>${esc(shellMoney(now.f))}</b>
    <div>${before ? bzDelta(now.f, before.f) + `<small>${now.f >= before.f ? "+" : "−"}${esc(shellMoney(Math.abs(now.f - before.f)))} on ${esc(shellMoney(before.f))}</small>` : ""}</div>
    ${days > 1 ? `<svg viewBox="0 0 ${wide.toFixed(0)} ${tall}" width="100%" height="${tall}" aria-hidden="true">
      ${old.length ? `<path d="${path(old)}" class="was"/>` : ""}<path d="${path(line)}" class="now"/><circle cx="${x(line.length - 1).toFixed(1)}" cy="${y(line[line.length - 1]).toFixed(1)}" r="4"/></svg>
    <p>${old.length ? '<i class="now"></i>running total <i class="was"></i>the period before' : '<i class="now"></i>running total'}</p>` : ""}
    ${words.length ? `<p>${esc(words.join(" · "))}</p>` : ""}</div>`;
}
// Where a month still running ends if the rest of it goes as it has: said from the 5th, never of a finished month.
function bzPace(v) {
  const { range } = v, day = Number(range.to.slice(8, 10)), whole = bzMonthDays(range.months[0]);
  return range.running && range.months.length === 1 && day >= 5 && day < whole && !_bz.picks.has("date") ? (v.now.f / day) * whole : 0;
}

// ---- day by day ----

function bzTrendGrain(v) {
  const days = v.rows.last - v.rows.first + 1;
  return _bz.grain || (days <= 62 ? "day" : "week");
}
function bzTrendData(v) {
  const grain = bzTrendGrain(v), measure = _bz.measure, own = bzBits(["date"]);
  const buckets = bzBuckets(v.rows.first, v.rows.last, grain), at = bzBucketOf(buckets);
  const grid = bzGrid(v.rows, v.fail, own, v.rows.keys.stream, 4, at, buckets.length, measure);
  let old = null;
  if (v.was && !_bz.picks.has("date")) {
    const months = v.range.was.map(month => bzEpoch(`${month}-01`));
    old = bzGrid(v.was, v.failWas, own, null, 1, grain === "month"
      ? date => { let n = -1; months.forEach((first, k) => { if (date >= first) n = k; }); return n; }
      : date => at(date - v.was.first + v.rows.first), buckets.length, measure);
  }
  const total = buckets.map((_, n) => [0, 1, 2, 3].reduce((sum, stream) => sum + grid[stream * buckets.length + n], 0));
  const label = one => (grain === "day" ? dayWeek(bzIso(one.from)) : grain === "month" ? monthText(one.month) : one.from === one.to ? dayShort(bzIso(one.from)) : `${dayShort(bzIso(one.from))} to ${dayShort(bzIso(one.to))}`);
  return { grain, buckets, grid, old, total, label };
}
function bzDrawTrend(v) {
  const data = v.trend = bzTrendData(v), { grain, buckets, grid, old, total, label } = data, many = buckets.length;
  const streams = [0, 1, 2, 3].filter(at => buckets.some((_, n) => grid[at * many + n] > 0));
  const days = v.rows.last - v.rows.first + 1;
  $("#bzTrendHead").innerHTML = bzHead(`${BZ_MEASURES[_bz.measure]} ${grain === "day" ? "day by day" : grain === "week" ? "week by week" : "month by month"}`,
    "Press a bar for that day, or drag across several",
    `<div class="seg bz-seg" role="group" aria-label="Step">${["day", "week", "month"].filter(one => one === "day" ? days <= 186 : one === "week" ? days > 13 : days > 31).map(one =>
      `<button type="button" class="seg-btn${one === grain ? " active" : ""}" ${onAttr("bzGrain", one)}>${one[0].toUpperCase() + one.slice(1)}</button>`).join("")}</div>${bzPlainButton("trend")}`);
  const box = $("#bzTrend");
  if (_bz.plain.trend) {
    box.innerHTML = `<div class="bz-scroll"><table class="bz-table"><thead><tr><th>${grain === "day" ? "Day" : grain === "week" ? "Week" : "Month"}</th>${streams.map(at => `<th class="num">${esc(bzStreamName(at))}</th>`).join("")}<th class="num">All</th>${old ? '<th class="num">Before</th>' : ""}</tr></thead>
      <tbody>${buckets.map((one, n) => `<tr><td>${esc(label(one))}</td>${streams.map(at => `<td class="num">${esc(bzFull(grid[at * many + n]))}</td>`).join("")}<td class="num"><b>${esc(bzFull(total[n]))}</b></td>${old ? `<td class="num">${esc(bzFull(old[n]))}</td>` : ""}</tr>`).join("")}</tbody></table></div>`;
    return;
  }
  const wide = Math.max(280, box.clientWidth), tall = wide < 560 ? 220 : 310, left = 50, right = 8, top = 16, foot = 24;
  const ticks = bzTicks(Math.max(...total, ...(old || [0]))), most = ticks[ticks.length - 1], floor = tall - foot;
  const y = value => floor - (value / most) * (floor - top), slot = (wide - left - right) / many, thick = Math.max(2, Math.min(24, slot * 0.72));
  const mid = n => left + slot * (n + 0.5), filled = total.filter(one => one > 0), average = filled.length ? filled.reduce((a, b) => a + b, 0) / filled.length : 0;
  const chosen = _bz.picks.get("date");
  const bars = buckets.map((one, n) => {
    let base = 0;
    const parts = streams.filter(at => grid[at * many + n] > 0), out = parts.map((at, k) => {
      const value = grid[at * many + n], from = y(base), to = y(base += value), head = k === parts.length - 1;
      const high = Math.max(1, from - to - (head ? 0 : 2)), x0 = mid(n) - thick / 2, r = head ? Math.min(4, thick / 2, high) : 0, y0 = from - high;
      return `<path fill="${BZ_COLOURS[at]}" d="M${x0.toFixed(1)},${from.toFixed(1)}V${(y0 + r).toFixed(1)}q0,${-r} ${r},${-r}h${(thick - 2 * r).toFixed(1)}q${r},0 ${r},${r}V${from.toFixed(1)}z"/>`;
    }).join("");
    const off = chosen && !bzDaysIn(one).some(day => chosen.has(day));
    const tip = bzTipAttr(label(one), [...parts.map(at => [bzStreamName(at), bzFull(grid[at * many + n]), BZ_COLOURS[at]]), ...(parts.length === 1 ? [] : [[`All ${BZ_MEASURES[_bz.measure].toLowerCase()}`, bzFull(total[n])]]), ...(old ? [["The period before", bzFull(old[n])]] : [])]);
    return `<g class="${off ? "off" : ""}">${out}</g><rect class="hit" data-bucket="${n}" x="${(left + slot * n).toFixed(1)}" y="${top}" width="${slot.toFixed(1)}" height="${floor - top}" ${tip}/>`;
  }).join("");
  const every = Math.max(1, Math.ceil(many / Math.floor((wide - left) / (grain === "day" ? 30 : 58))));
  const names = buckets.map((one, n) => (n % every ? "" : `<text x="${mid(n).toFixed(1)}" y="${tall - 7}" text-anchor="middle">${esc(grain === "month" ? MONTHS_SHORT[Number(one.month.slice(5)) - 1] : grain === "week" || (days > 31 && Number(bzIso(one.from).slice(8)) <= every) ? dayShort(bzIso(one.from)) : String(Number(bzIso(one.from).slice(8))))}</text>`)).join("");
  const past = old ? [...old].map((value, n) => `${n ? "L" : "M"}${mid(n).toFixed(1)},${y(value).toFixed(1)}`).join("") : "";
  box.innerHTML = `<svg viewBox="0 0 ${wide} ${tall}" width="${wide}" height="${tall}" role="img" aria-label="${esc(BZ_MEASURES[_bz.measure])} by ${grain}; the Table button gives the figures">
      ${ticks.map(one => `<line class="grid" x1="${left}" x2="${wide - right}" y1="${y(one).toFixed(1)}" y2="${y(one).toFixed(1)}"/><text x="${left - 7}" y="${(y(one) + 3.5).toFixed(1)}" text-anchor="end">${esc(bzShort(one))}</text>`).join("")}
      <rect class="band" id="bzBand" y="${top}" height="${floor - top}" width="0"/>
      ${bars}
      ${average ? `<line class="avg" x1="${left}" x2="${wide - right}" y1="${y(average).toFixed(1)}" y2="${y(average).toFixed(1)}"/>` : ""}
      ${past ? `<path class="past" d="${past}"/>` : ""}
      ${names}</svg>
    <div class="bz-legend">${streams.map(at => `<span><i style="background:${BZ_COLOURS[at]}"></i>${esc(bzStreamName(at))}</span>`).join("")}
      ${past ? `<span><i class="line"></i>${esc(bzSpanText(v.range.wasFrom, v.range.wasTo))}</span>` : ""}${average ? `<span><i class="dash"></i>average ${esc(bzShort(average))} a ${grain}</span>` : ""}</div>`;
}
function bzDaysIn(bucket) { return Array.from({ length: bucket.to - bucket.from + 1 }, (_, n) => bucket.from + n); }
function bzTrendClick(event) {
  const hit = event.target.closest("[data-bucket]");
  if (!hit || (_bz.drag && _bz.drag.moved)) { _bz.drag = null; return; }
  _bz.drag = null;
  const days = bzDaysIn(_bz.view.trend.buckets[Number(hit.dataset.bucket)]), chosen = new Set(_bz.picks.get("date") || []);
  const all = days.every(day => chosen.has(day));
  days.forEach(day => { if (all) chosen.delete(day); else chosen.add(day); });
  if (chosen.size) _bz.picks.set("date", chosen); else _bz.picks.delete("date");
  bzDraw();
}
function bzDragStart(event) {
  const hit = event.target.closest("[data-bucket]");
  if (hit && event.pointerType === "mouse" && event.button === 0) { event.preventDefault(); _bz.drag = { from: Number(hit.dataset.bucket), to: Number(hit.dataset.bucket), moved: false }; }
}
function bzDragMove(event) {
  const hit = _bz.drag && event.buttons ? event.target.closest("[data-bucket]") : null;
  if (!hit || Number(hit.dataset.bucket) === _bz.drag.to) return;
  Object.assign(_bz.drag, { to: Number(hit.dataset.bucket), moved: true });
  const boxes = $("#bzTrend").querySelectorAll("[data-bucket]"), a = boxes[Math.min(_bz.drag.from, _bz.drag.to)], b = boxes[Math.max(_bz.drag.from, _bz.drag.to)];
  const x = Number(a.getAttribute("x"));
  $("#bzBand").setAttribute("x", x);
  $("#bzBand").setAttribute("width", Number(b.getAttribute("x")) + Number(b.getAttribute("width")) - x);
}
function bzDragEnd() {
  const drag = _bz.drag;
  if (!drag || !drag.moved) return;
  const buckets = _bz.view.trend.buckets, [a, b] = [Math.min(drag.from, drag.to), Math.max(drag.from, drag.to)];
  _bz.picks.set("date", new Set(bzDaysIn({ from: buckets[a].from, to: buckets[b].to })));
  bzDraw();
  setTimeout(() => { _bz.drag = null; }, 0);       // after the click the browser sends at the end of a drag
}

// ---- a card's heading, and a table every ranked card shares ----

function bzHead(title, note, tools = "") { return `<div class="bz-head"><div><h3>${esc(title)}</h3>${note ? `<p>${esc(note)}</p>` : ""}</div>${tools ? `<div class="bz-tools">${tools}</div>` : ""}</div>`; }
function bzPlainButton(card) { return `<button type="button" class="bz-tool" aria-pressed="${!!_bz.plain[card]}" ${onAttr("bzPlain", card)}>${_bz.plain[card] ? "Chart" : "Table"}</button>`; }

// cols: { key, label, of(row) the figure sorted by (null sinks), cell(row) its HTML, sm false to hide it on a phone, first the
// way it sorts first }. A press on a row is its filter; the name is a button, so the keyboard reaches it too.
function bzTable({ id, dim, rows, cols, sort, show = 10, empty = "Nothing here for these filters." }) {
  const by = _bz.sort[id] || sort, col = cols.find(one => one.key === by.key) || cols[1];
  const sorted = [...rows].sort((a, b) => {
    const x = col.of(a), y = col.of(b);
    if (x == null || y == null) return x == null ? (y == null ? 0 : 1) : -1;
    return (typeof x === "string" ? x.localeCompare(y) : x - y) * by.dir || b.f - a.f;
  });
  const open = _bz.more[id], shown = open ? sorted : sorted.slice(0, show), chosen = _bz.picks.get(dim);
  if (chosen && !open) sorted.slice(show).forEach(row => { if (chosen.has(row.key)) shown.push(row); });    // a row picked is never out of sight
  if (!rows.length) return `<p class="bz-none">${esc(empty)}</p>`;
  return `<div class="bz-scroll${open ? " tall" : ""}"><table class="bz-table"><thead><tr>${cols.map(one => `<th class="${one.num === false ? "" : "num"}${one.sm === false ? " wide" : ""}" ${one.key === by.key ? `aria-sort="${by.dir < 0 ? "descending" : "ascending"}"` : ""}>
      <button type="button" ${onAttr("bzSort", id, one.key, one.first || (one.num === false ? 1 : -1))}>${esc(one.label)}${one.key === by.key ? `<i aria-hidden="true">${by.dir < 0 ? "↓" : "↑"}</i>` : ""}</button></th>`).join("")}</tr></thead>
    <tbody>${shown.map(row => `<tr class="pick${bzMark(dim, row.key)}" ${onAttr("bzPick", dim, row.key)}>${cols.map(one => `<td class="${one.num === false ? "" : "num"}${one.sm === false ? " wide" : ""}">${one.cell(row)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
    ${rows.length > show ? `<button type="button" class="bz-more" ${onAttr("bzMore", id)}>${open ? `Show the first ${show}` : `Show all ${fmtNum(rows.length)}`}</button>` : ""}`;
}
// The measure's column: the figure over a thin bar of its share of the largest.
function bzBarCell(value, most) { return `<span class="bz-bar-cell"><b>${esc(bzFull(value))}</b><i><s style="width:${most > 0 ? Math.max(value > 0 ? 2 : 0, (value / most) * 100).toFixed(1) : 0}%"></s></i></span>`; }
function bzName(text, small = "", lead = "") { return `<span class="bz-name">${lead}<button type="button">${esc(text)}</button>${small ? `<small>${esc(small)}</small>` : ""}</span>`; }

// ---- clients ----

function bzClientRows() {
  const rows = bzGroups("client", _bz.names.client.length), whole = rows.reduce((sum, row) => sum + row[_bz.measure], 0);
  const fixed = new Set(_bz.contracts.map(one => _bz.names.at.client.get(one.name)));
  return rows.map(row => ({ ...row, name: _bz.names.client[row.key], fixed: fixed.has(row.key), share: bzRatio(row[_bz.measure], whole) * 100, change: row.was == null ? null : bzChange(row[_bz.measure], row.was),
    avg: row.j ? row.jf / row.j : null, rate: row.jk ? row.jf / row.jk : null }));
}
function bzSpark(values) {
  const wide = 84, tall = 22, most = Math.max(...values, 1), step = wide / Math.max(1, values.length - 1);
  return `<svg class="bz-spark" viewBox="0 0 ${wide} ${tall}" width="${wide}" height="${tall}" aria-hidden="true"><path d="${values.map((value, at) => `${at ? "L" : "M"}${(at * step).toFixed(1)},${(tall - 2 - (value / most) * (tall - 4)).toFixed(1)}`).join("")}"/></svg>`;
}
function bzDrawClients(v) {
  const rows = v.clients = bzClientRows(), m = _bz.measure, most = Math.max(...rows.map(row => row[m]), 1), size = _bz.names.client.length;
  const buckets = bzBuckets(v.rows.first, v.rows.last, v.rows.last - v.rows.first <= 62 ? "day" : "week"), many = buckets.length;
  const grid = bzGrid(v.rows, v.fail, bzBits(["client"]), v.rows.keys.client, size, bzBucketOf(buckets), many, m);
  const ranked = [...rows].sort((a, b) => b[m] - a[m]), whole = ranked.reduce((sum, row) => sum + row[m], 0);
  const top = n => bzPct(bzRatio(ranked.slice(0, n).reduce((sum, row) => sum + row[m], 0), whole) * 100);
  const running = rows.filter(row => row.f || row.n).length;
  $("#bzClients").innerHTML = bzHead("Clients", running > 5 ? `${running} clients · the first 3 bring ${top(3)}, the first 5 ${top(5)} and the first 10 ${top(10)} of the ${BZ_MEASURES[m].toLowerCase()}` : `${running} clients`)
    + bzTable({ id: "clients", dim: "client", rows, show: 15, sort: { key: "value", dir: -1 }, cols: [
      { key: "name", label: "Client", num: false, of: row => row.name, cell: row => bzName(row.name, row.fixed ? "a fixed monthly contract" : row.o ? `${fmtNum(row.o)} not closed` : "") },
      { key: "value", label: BZ_MEASURES[m], of: row => row[m], cell: row => bzBarCell(row[m], most) },
      { key: "share", label: "Share", of: row => row.share, cell: row => bzPct(row.share, row.share < 10 ? 1 : 0) },
      { key: "change", label: "Change", of: row => row.change, cell: row => bzDelta(row[m], row.was) || "–" },
      { key: "trips", label: "Trips", of: row => (row.fixed ? null : row.n), cell: row => (row.fixed ? "–" : fmtNum(row.n)), sm: false },
      { key: "avg", label: "Average fare", of: row => row.avg, cell: row => bzPer(row.avg), sm: false },
      { key: "rate", label: "A km", of: row => row.rate, cell: row => bzPer(row.rate), sm: false },
      { key: "trend", label: "Trend", of: row => row[m], cell: row => bzSpark([...grid.slice(row.key * many, (row.key + 1) * many)]), sm: false },
    ] });
}

// What moved the figure: each client's change on the period before, or each month's on the last when nothing is before.
function bzDrawMoves(v) {
  const m = _bz.measure;
  let rows, note, total;
  if (v.compare) {
    rows = (v.clients || []).map(row => ({ name: row.name, by: row[m] - row.was, now: row[m], was: row.was, attr: onAttr("bzPick", "client", row.key), mark: bzMark("client", row.key) }));
    total = rows.reduce((sum, row) => sum + row.by, 0);       // of every client, the ones a filter leaves out of the headline too
    note = `Against ${bzSpanText(v.range.wasFrom, v.range.wasTo)}`;
  } else {
    const buckets = bzBuckets(v.rows.first, v.rows.last, "month");
    const sums = bzGrid(v.rows, v.fail, bzBits(["date"]), null, 1, bzBucketOf(buckets), buckets.length, m);
    rows = buckets.slice(1).map((one, at) => ({ name: monthText(one.month), by: sums[at + 1] - sums[at], now: sums[at + 1], was: sums[at], attr: "", mark: "", run: one.month === _bz.today.slice(0, 7) })).filter(row => !row.run);
    note = _bz.picks.has("date") ? "A day chosen has no day before it to measure against" : "Each month against the one before it";
    if (_bz.picks.has("date")) rows = [];
  }
  const shown = v.compare ? [...rows].filter(row => Math.round(row.by)).sort((a, b) => Math.abs(b.by) - Math.abs(a.by)).slice(0, 10).sort((a, b) => b.by - a.by) : rows;
  const most = Math.max(...shown.map(row => Math.abs(row.by)), 1);
  $("#bzMoves").innerHTML = bzHead(v.compare ? "What moved it" : "Month on month", note)
    + (shown.length ? `<div class="bz-moves">${shown.map(row => {
      const wide = (Math.abs(row.by) / most) * 50, sign = row.by > 0 ? "+" : "−", tag = row.attr ? "button" : "div";
      return `<${tag} ${row.attr ? 'type="button"' : ""} class="bz-move${row.mark}" ${row.attr} ${bzTipAttr(row.name, [["Now", bzFull(row.now)], ["Before", bzFull(row.was)], ["Change", `${sign}${bzFull(Math.abs(row.by))}`]])}>
        <span>${esc(row.name)}</span><i><s class="${row.by > 0 ? "up" : "dn"}" style="width:${wide.toFixed(1)}%"></s></i><b>${sign}${esc(bzShort(Math.abs(row.by)))}</b></${tag}>`;
    }).join("")}</div>${total != null ? `<p class="bz-foot">All clients together <b>${total >= 0 ? "+" : "−"}${esc(bzShort(Math.abs(total)))}</b></p>` : ""}` : '<p class="bz-none">Nothing to measure.</p>');
}

// Every client by every month of the year, whatever months are on show: the year at a glance, and a way into any of it.
function bzYearRows(year, measure) {
  const table = _bz.years.get(year), column = { n: 2, f: 4, k: 5 }[measure], found = new Map();
  if (!table) return [];
  const put = (name, at, value) => { if (!found.has(name)) found.set(name, new Array(12).fill(0)); found.get(name)[at] += value; };
  table.clients.forEach(row => put(row[1], row[0] - 1, row[column]));
  if (measure === "f") _bz.contracts.forEach(one => { for (let at = 0; at < 12; at++) { const worth = bzContractIn(one, `${year}-${String(at + 1).padStart(2, "0")}`); if (worth) put(one.name, at, worth); } });
  return [...found].map(([name, months]) => ({ name, months, total: months.reduce((sum, one) => sum + one, 0) })).filter(row => row.total).sort((a, b) => b.total - a.total);
}
function bzDrawYear(v) {
  const year = Number(v.range.to.slice(0, 4)), measure = _bz.measure === "t" ? "f" : _bz.measure, all = bzYearRows(year, measure), open = _bz.more.year, now = _bz.today.slice(0, 7);
  const rows = open ? all : all.slice(0, 12), most = Math.max(...all.flatMap(row => row.months), 1);
  const sum = at => all.reduce((total, row) => total + row.months[at], 0);
  $("#bzYear").innerHTML = bzHead(`${year}, client by month`, `${BZ_MEASURES[measure]} of the whole year. Press a figure for that client in that month, or a month for all of it`)
    + `<div class="bz-scroll"><table class="bz-heat bz-yearly"><thead><tr><th></th>${MONTHS_SHORT.map((name, at) => {
      const month = `${year}-${String(at + 1).padStart(2, "0")}`;
      return `<th class="${_bz.months.includes(month) ? "on" : ""}"><button type="button" ${month > now ? "disabled" : ""} ${onAttr("bzSetMonths", [month])}>${name}</button></th>`;
    }).join("")}<th>Year</th></tr></thead><tbody>${rows.map(row => {
      const key = _bz.names.at.client.get(row.name);
      return `<tr class="${key == null ? "" : bzMark("client", key)}"><th><button type="button" ${onAttr("bzClientMonth", row.name, "")}>${esc(row.name)}</button></th>${row.months.map((value, at) => {
        const shade = bzShade(value, most), month = `${year}-${String(at + 1).padStart(2, "0")}`;
        return `<td>${value ? `<button type="button" style="background:${BZ_RAMP[Math.max(0, shade)]};color:${bzInk(shade)}" ${onAttr("bzClientMonth", row.name, month)} ${bzTipAttr(row.name, [[monthText(month), bzFull(value, measure)], ["Of that month", bzPct(bzRatio(value, sum(at)) * 100, 1)]])}>${esc(bzShort(value, measure))}</button>` : ""}</td>`;
      }).join("")}<td class="sum">${esc(bzShort(row.total, measure))}</td></tr>`;
    }).join("")}</tbody><tfoot><tr><th>All ${all.length} clients</th>${MONTHS_SHORT.map((_, at) => `<td>${sum(at) ? esc(bzShort(sum(at), measure)) : ""}</td>`).join("")}<td class="sum">${esc(bzShort(all.reduce((total, row) => total + row.total, 0), measure))}</td></tr></tfoot></table></div>
    ${all.length > 12 ? `<button type="button" class="bz-more" ${onAttr("bzMore", "year")}>${open ? "Show the first 12" : `Show all ${all.length}`}</button>` : ""}`;
}
// A client of the year table: picked, and in that month when one was pressed (a client may be new to the browser then).
function bzClientMonth(name, month) {
  const key = bzPlace(_bz.names, "client", name, name);
  if (!month) { bzPick("client", key); return; }
  _bz.picks.set("client", new Set([key]));
  bzSetMonths([month]);
}

// ---- drivers and cabs ----

function bzEphTone(value) { return value >= BZ_EPH_GOOD ? "good" : value >= BZ_EPH_FAIR ? "fair" : "poor"; }
function bzDriverRows(v) {
  const days = bzCount(v.rows, v.fail, bzBits(["driver"]), "driver");
  return bzGroups("driver", _bz.names.driver.length).map(row => ({ ...row, one: _bz.names.driver[row.key], days: days.get(row.key) || 0, change: row.was == null ? null : bzChange(row[_bz.measure], row.was),
    eph: row.et ? row.ef / row.et : null, perday: days.get(row.key) ? row.f / days.get(row.key) : null }));
}
function bzDrawDrivers(v) {
  const rows = v.drivers = bzDriverRows(v), m = _bz.measure, most = Math.max(...rows.map(row => row[m]), 1), worked = rows.filter(row => row.eph != null && row.et >= 8);
  const band = { good: [], fair: [], poor: [] };
  worked.forEach(row => band[bzEphTone(row.eph)].push(row.key));
  const strip = [["good", `₹${BZ_EPH_GOOD} an hour and over`], ["fair", `₹${BZ_EPH_FAIR} to ${BZ_EPH_GOOD - 1}`], ["poor", `under ₹${BZ_EPH_FAIR}`]].map(([tone, words]) =>
    `<button type="button" class="${tone}" ${onAttr("bzPickMany", "driver", band[tone])} ${band[tone].length ? "" : "disabled"} title="Narrow the page to these drivers"><b>${fmtNum(band[tone].length)}</b><span>${words}</span></button>`).join("");
  $("#bzDrivers").innerHTML = bzHead("Drivers", `${fmtNum(rows.filter(row => row.days).length)} drove · press a heading to sort, twice for the lowest first${rows.some(row => row.w) ? ` · ${shellMoney(rows.reduce((sum, row) => sum + row.w, 0))} of it is Maintenance runs, credited to the driver and no revenue of ours` : ""}`) + `<div class="bz-bands">${strip}</div>`
    + bzTable({ id: "drivers", dim: "driver", rows, sort: { key: "value", dir: -1 }, cols: [
      { key: "name", label: "Driver", num: false, of: row => row.one.n, cell: row => bzName(row.one.n, row.one.team < 0 ? (row.one.id ? "" : "not in the driver master") : _bz.names.team[row.one.team], driverFace(row.one.n, row.one.photo, "sm")) },
      { key: "value", label: BZ_MEASURES[m], of: row => row[m], cell: row => bzBarCell(row[m], most) },
      { key: "change", label: "Change", of: row => row.change, cell: row => bzDelta(row[m], row.was) || "–", sm: false },
      { key: "trips", label: "Trips", of: row => row.n, cell: row => fmtNum(row.n), sm: false },
      { key: "days", label: "Days", of: row => row.days, cell: row => fmtNum(row.days), sm: false },
      { key: "eph", label: "An hour", of: row => (row.et >= 8 ? row.eph : null), cell: row => (row.eph == null ? "–" : `<span class="bz-pill ${row.et >= 8 ? bzEphTone(row.eph) : ""}">${esc(fmtMoney(Math.round(row.eph)))}</span>`) },
    ] });
}
function bzCabRows(v) {
  const days = bzCount(v.rows, v.fail, bzBits(["cab"]), "cab");
  return bzGroups("cab", _bz.names.cab.length).map(row => ({ ...row, one: _bz.names.cab[row.key], days: days.get(row.key) || 0, change: row.was == null ? null : bzChange(row[_bz.measure], row.was),
    rate: row.jk ? row.jf / row.jk : null, perday: days.get(row.key) ? row.f / days.get(row.key) : null }));
}
function bzDrawCabs(v) {
  const rows = v.cabs = bzCabRows(v), m = _bz.measure, most = Math.max(...rows.map(row => row[m]), 1);
  // Idle is asked of the whole period, whatever is picked: a cab that ran for another client is not idle.
  const ran = new Set(), keys = v.rows.keys.cab;
  for (let i = 0; i < v.rows.size; i++) if (keys[i] >= 0) ran.add(_bz.names.cab[keys[i]].n);
  const idle = _bz.fleet.filter(plate => !ran.has(plate));
  $("#bzCabs").innerHTML = bzHead("Cabs", `${fmtNum(rows.filter(row => row.n).length)} ran · Uber and most Rapido days name no cab, so they are not in this list`)
    + bzTable({ id: "cabs", dim: "cab", rows, sort: { key: "value", dir: -1 }, cols: [
      { key: "name", label: "Cab", num: false, of: row => row.one.n, cell: row => bzName(row.one.n, _bz.names.make[row.one.make]) },
      { key: "value", label: BZ_MEASURES[m], of: row => row[m], cell: row => bzBarCell(row[m], most) },
      { key: "change", label: "Change", of: row => row.change, cell: row => bzDelta(row[m], row.was) || "–", sm: false },
      { key: "days", label: "Days", of: row => row.days, cell: row => fmtNum(row.days) },
      { key: "perday", label: "A day", of: row => row.perday, cell: row => bzPer(row.perday), sm: false },
      { key: "km", label: "Km", of: row => row.k, cell: row => fmtNum(Math.round(row.k)), sm: false },
    ] })
    + (idle.length ? `<details class="bz-idle"><summary><b>${fmtNum(idle.length)}</b> of our ${fmtNum(_bz.fleet.length)} cabs have no trip in this period</summary><p>${idle.map(esc).join(", ")}</p></details>` : "");
}

// ---- places ----

// From down the side, to across the top. The two outer lines are the totals, and each is a filter as well.
function bzDrawPlaces(v) {
  const m = _bz.measure, ignore = bzBits(["from", "to", "route"]), zones = _bz.names.zone.length;
  const cells = bzSum(v.rows, v.fail, ignore, v.rows.keys.route, BZ_ZONES * BZ_ZONES)[m];
  const from = new Float64Array(zones), to = new Float64Array(zones);
  for (let a = 0; a < zones; a++) for (let b = 0; b < zones; b++) { const value = cells[a * BZ_ZONES + b]; from[a] += value; to[b] += value; }
  const order = [...Array(zones).keys()].filter(at => from[at] || to[at]).sort((a, b) => from[b] + to[b] - from[a] - to[a]);
  const down = order.filter(at => from[at]), across = order.filter(at => to[at]);       // a place nobody is picked up at has no line
  const most = Math.max(...order.flatMap(a => order.map(b => cells[a * BZ_ZONES + b])), 1), whole = from.reduce((sum, one) => sum + one, 0);
  v.places = { order, from, to, whole };
  $("#bzPlaces").innerHTML = bzHead("Where the trips run", `${BZ_MEASURES[m]} of corporate trips, pick-up down the side and drop across the top. Press a figure for that route, a place for all of it`)
    + (order.length ? `<div class="bz-scroll"><table class="bz-heat"><thead><tr><th>From \\ To</th>${across.map(b => `<th class="${bzPicked("to", b) ? "on" : ""}"><button type="button" ${onAttr("bzPick", "to", b)}>${esc(_bz.names.zone[b])}</button></th>`).join("")}<th>All</th></tr></thead>
    <tbody>${down.map(a => `<tr><th class="${bzPicked("from", a) ? "on" : ""}"><button type="button" ${onAttr("bzPick", "from", a)}>${esc(_bz.names.zone[a])}</button></th>${across.map(b => {
      const key = a * BZ_ZONES + b, value = cells[key], shade = bzShade(value, most);
      return `<td class="${bzMark("route", key)}">${value ? `<button type="button" style="background:${BZ_RAMP[Math.max(0, shade)]};color:${bzInk(shade)}" ${onAttr("bzPick", "route", key)} ${bzTipAttr(bzKeyText("route", key), [[BZ_MEASURES[m], bzFull(value)], ["Of all", bzPct(bzRatio(value, whole) * 100, 1)]])}>${esc(bzShort(value))}</button>` : ""}</td>`;
    }).join("")}<td class="sum">${esc(bzShort(from[a]))}</td></tr>`).join("")}</tbody>
    <tfoot><tr><th>All</th>${across.map(b => `<td>${esc(bzShort(to[b]))}</td>`).join("")}<td class="sum">${esc(bzShort(whole))}</td></tr></tfoot></table></div>` : '<p class="bz-none">No corporate trip for these filters.</p>');
}
function bzRouteRows() {
  return bzGroups("route", BZ_ZONES * BZ_ZONES, ["route", "from", "to"]).map(row => ({ ...row, name: bzKeyText("route", row.key), avg: row.j ? row.jf / row.j : null, rate: row.jk ? row.jf / row.jk : null, km: row.j ? row.jk / row.j : null,
    change: row.was == null ? null : bzChange(row[_bz.measure], row.was) }));
}
function bzDrawRoutes(v) {
  const rows = v.routes = bzRouteRows(), m = _bz.measure, most = Math.max(...rows.map(row => row[m]), 1);
  $("#bzRoutes").innerHTML = bzHead("Routes", `${fmtNum(rows.filter(row => row.n).length)} pairs of places`) + bzTable({ id: "routes", dim: "route", rows, show: 8, sort: { key: "value", dir: -1 }, cols: [
    { key: "name", label: "Route", num: false, of: row => row.name, cell: row => bzName(row.name) },
    { key: "value", label: BZ_MEASURES[m], of: row => row[m], cell: row => bzBarCell(row[m], most) },
    { key: "avg", label: "Average fare", of: row => row.avg, cell: row => bzPer(row.avg), sm: false },
    { key: "rate", label: "A km", of: row => row.rate, cell: row => bzPer(row.rate) },
    { key: "km", label: "Km a trip", of: row => row.km, cell: row => (row.km == null ? "–" : fmtNum(row.km, { places: 0 })), sm: false },
  ] });
}

// ---- when ----

function bzDrawTimes(v) {
  const m = _bz.measure, ignore = bzBits(["slot", "hour", "dow"]), cells = bzSum(v.rows, v.fail, ignore, v.rows.keys.slot, 168)[m];
  const most = Math.max(...cells, 1), hours = [...Array(24).keys()], whole = cells.reduce((sum, one) => sum + one, 0), plain = _bz.plain.times;
  const line = of => of.reduce((sum, at) => sum + cells[at], 0), byDay = BZ_DAYS.map((_, day) => line(hours.map(hour => day * 24 + hour)));
  v.times = cells;
  $("#bzTimes").innerHTML = bzHead("When the trips start", `${BZ_MEASURES[m]} of corporate trips by weekday and pick-up hour`, `<button type="button" class="bz-tool" aria-pressed="${!!plain}" ${onAttr("bzPlain", "times")}>${plain ? "Hide figures" : "Show figures"}</button>`)
    + (whole ? `<div class="bz-scroll"><table class="bz-heat bz-clock${plain ? " plain" : ""}"><thead><tr><th></th>${hours.map(hour => `<th class="${bzPicked("hour", hour) ? "on" : ""}"><button type="button" ${onAttr("bzPick", "hour", hour)} aria-label="${bzClock(hour)}">${hour}</button></th>`).join("")}<th>All</th></tr></thead><tbody>
    ${BZ_DAYS.map((name, day) => `<tr><th class="${bzPicked("dow", day) ? "on" : ""}"><button type="button" ${onAttr("bzPick", "dow", day)}>${name}</button></th>${hours.map(hour => {
      const key = day * 24 + hour, value = cells[key], shade = bzShade(value, most);
      return `<td class="${bzMark("slot", key)}">${value ? `<button type="button" style="background:${BZ_RAMP[Math.max(0, shade)]};color:${bzInk(shade)}" ${onAttr("bzPick", "slot", key)} aria-label="${esc(`${BZ_DAYS_LONG[day]} ${bzClock(hour)}: ${bzFull(value)}`)}"
        ${bzTipAttr(`${BZ_DAYS_LONG[day]}, ${bzClock(hour)} to ${bzClock((hour + 1) % 24)}`, [[BZ_MEASURES[m], bzFull(value)], ["Of all", bzPct(bzRatio(value, whole) * 100, 1)]])}>${plain ? esc(bzShort(value).replace("₹", "")) : ""}</button>` : ""}</td>`;
    }).join("")}<td class="sum">${esc(bzShort(byDay[day]))}</td></tr>`).join("")}</tbody></table></div>
    <div class="bz-scale"><span>Fewer</span>${BZ_RAMP.map(one => `<i style="background:${one}"></i>`).join("")}<span>More</span></div>` : '<p class="bz-none">No corporate trip for these filters.</p>');
}
function bzDrawBands(v) {
  const m = _bz.measure, rows = v.bands = bzGroups("band", BZ_BANDS.length), most = Math.max(...rows.map(row => row[m]), 1), whole = rows.reduce((sum, row) => sum + row[m], 0);
  $("#bzBands").innerHTML = bzHead("How far they go", "Corporate trips by their kms, and what each distance pays")
    + (rows.length ? `<table class="bz-table"><thead><tr><th>Distance</th><th class="num">${BZ_MEASURES[m]}</th><th class="num">Share</th><th class="num wide">Average fare</th><th class="num">A km</th></tr></thead><tbody>${rows.map(row =>
      `<tr class="pick${bzMark("band", row.key)}" ${onAttr("bzPick", "band", row.key)}><td>${bzName(BZ_BANDS[row.key][0])}</td><td class="num">${bzBarCell(row[m], most)}</td><td class="num">${bzPct(bzRatio(row[m], whole) * 100)}</td><td class="num wide">${bzPer(bzRatio(row.jf, row.j))}</td><td class="num">${bzPer(bzRatio(row.jf, row.jk))}</td></tr>`).join("")}</tbody></table>` : '<p class="bz-none">No closed corporate trip for these filters.</p>');
}

// ---- what it is made of ----

function bzDrawMix() {
  const m = _bz.measure, names = _bz.names;
  const block = (title, dim, size, label, colour) => {
    const rows = bzGroups(dim, size).filter(row => row[m]).sort((a, b) => b[m] - a[m]), whole = rows.reduce((sum, row) => sum + row[m], 0), most = Math.max(...rows.map(row => row[m]), 1);
    return `<section class="bz-card">${bzHead(title)}<div class="bz-list">${rows.map(row => `<button type="button" class="bz-line${bzMark(dim, row.key)}" ${onAttr("bzPick", dim, row.key)} ${bzTipAttr(label(row.key), [[BZ_MEASURES[m], bzFull(row[m])], ["Trips", fmtNum(row.n)], ...(row.was == null ? [] : [["The period before", bzFull(row.was)]])])}>
      <span>${esc(label(row.key))}</span><b>${esc(bzShort(row[m]))}</b><em>${bzPct(bzRatio(row[m], whole) * 100)}</em><i><s style="width:${((row[m] / most) * 100).toFixed(1)}%;${colour ? `background:${colour(row.key)}` : ""}"></s></i></button>`).join("") || '<p class="bz-none">Nothing for these filters.</p>'}</div></section>`;
  };
  $("#bzMix").innerHTML = block("By business", "stream", 4, bzStreamName, at => BZ_COLOURS[at]) + block("By team of drivers", "team", names.team.length, at => names.team[at])
    + block("Our cabs or hired", "own", 2, at => BZ_OWN[at]) + block("By make of cab", "make", names.make.length, at => names.make[at]);
}

// ---- beside the trips: what else the app holds of these months ----

function bzDrawAround(v) {
  const add = months => months.reduce((sum, month) => {
    const table = _bz.years.get(Number(month.slice(0, 4))), one = table && table.around.find(row => row.month === Number(month.slice(5)));
    Object.keys(sum).forEach(key => { sum[key] += one ? one[key] : 0; });
    return sum;
  }, { challans: 0, penalty: 0, handed_in: 0, debits: 0, expenses: 0, runs: 0, credited: 0 });
  const now = add(v.range.months), page = (id, text) => (shellPage(id) && shellPage(id).can() ? `<a href="#${shellPage(id).address}" ${onAttr("shellOpen", id)}>${text} ›</a>` : "");
  const tile = (label, value, note, link) => `<div class="bz-aside"><span>${esc(label)}</span><b>${esc(value)}</b><small>${esc(note)}</small>${link}</div>`;
  $("#bzAround").innerHTML = tile("Traffic challans", fmtNum(now.challans), `${fmtMoney(now.penalty)} in penalties, by the day of the offence`, page("maint.challan", "Challans"))
    + tile("Cash handed in", shellMoney(now.handed_in), "by drivers, cash and online", page("ops.cash_collection", "Cash Collection"))
    + tile("Debited to drivers", shellMoney(now.debits), "penalties, advances, kit and repairs", page("ops.debit_credit", "Debit Credit"))
    + tile("Branch expenses", shellMoney(now.expenses), "approved, by their date", page("accounts.expenses", "Branch expenses"))
    + tile("Maintenance runs", shellMoney(now.credited), `${fmtNum(now.runs)} runs to the workshop, credited to the drivers and not in the revenue`, page("mis.revenue", "Driver Revenue"));
  $("#bzAroundNote").textContent = `Of ${bzMonthsText(v.range.months)} as a whole: these follow the months, not the filters.`;
}

// ---- what stands out: sentences written from the figures on show ----

function bzStands(v) {
  const { now, before, range } = v, out = [], m = "f", names = _bz.names, say = (tone, text, acts = []) => out.push({ tone, text, acts });
  const clients = (v.clientsOf = bzGroups("client", names.client.length, [], m)).map(row => ({ ...row, name: names.client[row.key] }));
  const fixed = new Set(_bz.contracts.map(one => names.at.client.get(one.name))), lone = clients.filter(row => row.f || row.n).length < 4;
  if (before && before.f) {
    const change = bzChange(now.f, before.f);
    const moved = clients.map(row => ({ ...row, by: row.f - row.wasf })).sort((a, b) => b.by - a.by), up = moved[0], down = moved[moved.length - 1], acts = [];
    let text = `Revenue is **${change >= 0 ? "up" : "down"} ${bzPct(Math.abs(change), 1)}** on ${bzSpanText(range.wasFrom, range.wasTo)}.`;
    if (!lone && up && up.by > 0) { text += ` **${up.name}** added the most, ${shellMoney(up.by)}`; acts.push([up.name, "bzPick", "client", up.key]); }
    if (!lone && down && down.by < 0) { text += `${up && up.by > 0 ? ";" : ""} **${down.name}** fell the most, ${shellMoney(-down.by)}`; acts.push([down.name, "bzPick", "client", down.key]); }
    say(change >= 0 ? "good" : "bad", text.replace(/([^.])$/, "$1."), acts);
  }
  const pace = bzPace(v);
  if (pace && v.was) {
    const whole = bzOne(bzSum(v.was, v.failWas || bzFail(v.was, _bz.picks), BZ_LATE)).f;
    if (whole) say(pace >= whole ? "good" : "bad", `At this pace ${MONTHS_LONG[Number(range.to.slice(5, 7)) - 1]} ends near **${shellMoney(pace)}**, against ${shellMoney(whole)} for the whole of ${MONTHS_LONG[Number(range.wasTo.slice(5, 7)) - 1]}.`);
  }
  const ranked = [...clients].sort((a, b) => b.f - a.f), three = bzRatio(ranked.slice(0, 3).reduce((sum, row) => sum + row.f, 0), now.f) * 100;
  if (!lone && ranked.length > 5) say(three > 50 ? "warn" : "info", `**${bzPct(three)}** of the revenue comes from three clients: ${ranked.slice(0, 3).map(row => row.name).join(", ")}.`);
  if (before && !lone) {
    const gone = clients.filter(row => !row.f && !row.n && row.wasf > before.f * 0.005 && !fixed.has(row.key)).sort((a, b) => b.wasf - a.wasf), fresh = clients.filter(row => row.f > now.f * 0.005 && !row.wasf);
    if (gone.length) say("bad", `**${gone.slice(0, 3).map(row => row.name).join(", ")}** had no trip here, after ${shellMoney(gone.reduce((sum, row) => sum + row.wasf, 0))} in the period before.`);
    if (fresh.length) say("good", `New in this period: **${fresh.slice(0, 3).map(row => row.name).join(", ")}**, ${shellMoney(fresh.reduce((sum, row) => sum + row.f, 0))}.`, fresh.slice(0, 2).map(row => [row.name, "bzPick", "client", row.key]));
  }
  const rated = clients.filter(row => row.j >= 20 && row.jk).map(row => ({ ...row, rate: row.jf / row.jk })).sort((a, b) => b.rate - a.rate);
  if (rated.length > 2) {
    const best = rated[0], worst = rated[rated.length - 1];
    say("info", `**${best.name}** pays the most a km, ${bzPer(best.rate)}; **${worst.name}** the least, ${bzPer(worst.rate)}. All corporate trips together: ${bzPer(bzRatio(now.jf, now.jk))}.`, [[worst.name, "bzPick", "client", worst.key]]);
  }
  const drivers = bzGroups("driver", names.driver.length, [], m).filter(row => row.et >= 8), poor = drivers.filter(row => row.ef / row.et < BZ_EPH_FAIR);
  if (poor.length && drivers.length > 3) say("warn", `**${fmtNum(poor.length)} of ${fmtNum(drivers.length)} drivers** earned under ₹${BZ_EPH_FAIR} an hour: ${fmtNum(Math.round(poor.reduce((sum, row) => sum + row.et, 0)))} hours for ${shellMoney(poor.reduce((sum, row) => sum + row.ef, 0))}.`, [["These drivers", "bzPickMany", "driver", poor.map(row => row.key)]]);
  if (now.o) say("warn", `**${fmtNum(now.o)} ${now.o === 1 ? "trip" : "trips"}** ${now.o === 1 ? "is not closed and carries" : "are not closed and carry"} no fare yet: near ${shellMoney(now.o * bzRatio(now.jf, now.j))} at the average fare.`);
  if (!_bz.picks.has("date") && v.rows.last - v.rows.first >= 20 && !_bz.picks.has("dow")) {
    const days = v.rows.last - v.rows.first + 1, sums = bzGrid(v.rows, v.fail, 0, null, 1, date => date - v.rows.first, days, "f");
    const byDay = BZ_DAYS.map(() => []);
    sums.forEach((sum, at) => { const date = v.rows.first + at; if (bzIso(date) < _bz.today) byDay[bzDow(date)].push(sum); });      // today is still being closed
    const mean = byDay.map(list => bzRatio(list.reduce((a, b) => a + b, 0), list.length)), all = bzRatio(mean.reduce((a, b) => a + b, 0), 7);
    const high = mean.indexOf(Math.max(...mean)), low = mean.indexOf(Math.min(...mean));
    if (all) say("info", `**${BZ_DAYS_LONG[high]}** is the best day of the week, ${shellMoney(mean[high])}; **${BZ_DAYS_LONG[low]}** the weakest, ${shellMoney(mean[low])}, ${bzPct((1 - bzRatio(mean[low], mean[high])) * 100)} less.`, [[BZ_DAYS_LONG[low], "bzPick", "dow", low]]);
  }
  const hours = bzSum(v.rows, v.fail, 0, v.rows.keys.hour, 24).n, picked = hours.reduce((a, b) => a + b, 0);
  if (picked > 20 && !_bz.picks.has("hour") && !_bz.picks.has("slot")) {
    let at = 0;
    for (let hour = 1; hour < 22; hour++) if (hours[hour] + hours[hour + 1] + hours[hour + 2] > hours[at] + hours[at + 1] + hours[at + 2]) at = hour;
    say("info", `**${bzPct(bzRatio(hours[at] + hours[at + 1] + hours[at + 2], picked) * 100)}** of corporate pick-ups fall between ${bzClock(at)} and ${bzClock((at + 3) % 24)}.`, [["These hours", "bzPickMany", "hour", [at, at + 1, at + 2]]]);
  }
  const hired = bzOne(bzSum(v.rows, v.fail, 0, v.rows.keys.own, 2), 1);
  if (hired.n > 4 && !_bz.picks.has("own")) say("info", `**${fmtNum(hired.n)} trips** ran on hired cabs, ${shellMoney(hired.f)} of the revenue; what they cost us is not in the app.`, [["Hired cabs", "bzPick", "own", 1]]);
  return out.slice(0, 8);        // the order they are written in is the order they matter in
}
function bzDrawStands(v) {
  const list = v.stands = bzStands(v);
  $("#bzStands").innerHTML = bzHead("What stands out", "Written from the figures on show, so it changes with every filter")
    + (list.length ? `<ul class="bz-stands">${list.map(one => `<li class="${one.tone}"><p>${bzRich(one.text)}</p>${one.acts.length ? `<div>${one.acts.map(([label, fn, ...args]) => `<button type="button" ${onAttr(fn, ...args)}>${esc(label)}</button>`).join("")}</div>` : ""}</li>`).join("")}</ul>` : '<p class="bz-none">Nothing out of the ordinary for these filters.</p>');
}

// ---- Excel: the tables on show, with the filters written on the first sheet ----

// A driver's own figures by business: [corporate with the runs to the workshop, Uber, Rapido], each { f, n, t }.
function bzDriverStreams(v, key) {
  if (!v.streams || v.streams.fail !== v.fail) {
    const keys = v.rows.keys, at = keys.driver.map((driver, i) => (driver < 0 ? -1 : driver * 3 + Math.max(0, keys.stream[i])));
    v.streams = { fail: v.fail, sums: bzSum(v.rows, v.fail, bzBits(["driver"]), at, _bz.names.driver.length * 3) };
  }
  return [0, 1, 2].map(stream => { const one = bzOne(v.streams.sums, key * 3 + stream); return { f: one.ef, n: one.en, t: one.et }; });
}
function bzSheets(v) {
  const m = _bz.measure, before = v.compare, round = value => (value == null ? null : Math.round(value * 100) / 100);
  const day = v.trend, many = day.buckets.length, sheets = [], add = (name, columns, rows) => { if (rows.length) sheets.push({ name, columns, rows: rows.slice(0, 3000) }); };
  const was = before ? [["Before", "money"], ["Change", "money"]] : [], old = row => (before ? [round(row.wasf), round(row.f - row.wasf)] : []);
  add("Summary", [["Figure", "text"], ["Value", "rate"], ...(before ? [["Before", "rate"]] : [])], [["Revenue", "f"], ["Trips", "n"], ["Corporate kms", "k"], ["Hours", "t"], ["Closed corporate trips", "j"], ["Trips not closed", "o"]].map(([label, key]) => [label, round(v.now[key]), ...(before ? [round(v.before[key])] : [])])
    .concat([["Average fare", b => bzRatio(b.jf, b.j)], ["Earned a km", b => bzRatio(b.jf, b.jk)], ["Earnings an hour", b => bzRatio(b.ef, b.et)]].map(([label, of]) => [label, round(of(v.now)), ...(before ? [round(of(v.before))] : [])])));
  add(`${BZ_MEASURES[m]} by ${day.grain}`, [["Days", "text"], ...[0, 1, 2, 3].map(at => [bzStreamName(at), "number"]), ["All", "number"], ...(day.old ? [["Before", "number"]] : [])],
    day.buckets.map((one, n) => [day.label(one), ...[0, 1, 2, 3].map(at => round(day.grid[at * many + n])), round(day.total[n]), ...(day.old ? [round(day.old[n])] : [])]));
  const sorted = rows => [...rows].sort((a, b) => b.f - a.f);
  add("Clients", [["Client", "text"], ["Revenue", "money"], ...was, ["Trips", "number"], ["Not closed", "number"], ["Average fare", "money"], ["Earned a km", "rate"], ["Kms", "number"]], sorted(v.clients).map(row => [row.name, round(row.f), ...old(row), row.n, row.o, round(row.avg), round(row.rate), round(row.k)]));
  add("Driver revenue", [["Driver", "text"], ["Truein ID", "text"], ["Team", "text"], ["Days", "number"], ["Corporate revenue", "money"], ["Corporate trips", "number"], ["Corporate hours", "rate"], ["Uber", "money"], ["Uber hours", "rate"],
    ["Rapido", "money"], ["Rapido hours", "rate"], ["Total hours", "rate"], ["Total revenue", "money"], ["Earnings an hour", "rate"], ["Of it Maintenance runs", "money"], ...was, ["Kms", "number"]],
    sorted(v.drivers).map(row => { const [corp, uber, rapido] = bzDriverStreams(v, row.key); return [row.one.n, row.one.id, row.one.team < 0 ? "" : _bz.names.team[row.one.team], row.days, round(corp.f), corp.n, round(corp.t), round(uber.f), round(uber.t),
      round(rapido.f), round(rapido.t), round(row.t), round(row.f), round(row.eph), round(row.w), ...old(row), round(row.k)]; }));
  add("Cabs", [["Cab", "text"], ["Make", "text"], ["Revenue", "money"], ...was, ["Trips", "number"], ["Days", "number"], ["Revenue a day", "money"], ["Kms", "number"], ["Earned a km", "rate"]], sorted(v.cabs).map(row => [row.one.n, _bz.names.make[row.one.make], round(row.f), ...old(row), row.n, row.days, round(row.perday), round(row.k), round(row.rate)]));
  add("Routes", [["Route", "text"], ["Revenue", "money"], ...was, ["Trips", "number"], ["Average fare", "money"], ["Earned a km", "rate"], ["Kms a trip", "rate"]], sorted(v.routes).map(row => [row.name, round(row.f), ...old(row), row.n, round(row.avg), round(row.rate), round(row.km)]));
  add("Distance", [["Kms", "text"], ["Revenue", "money"], ...was, ["Trips", "number"], ["Average fare", "money"], ["Earned a km", "rate"]], v.bands.map(row => [BZ_BANDS[row.key][0], round(row.f), ...old(row), row.n, round(bzRatio(row.jf, row.j)), round(bzRatio(row.jf, row.jk))]));
  add(`${BZ_MEASURES[m]} by hour`, [["Weekday", "text"], ...Array.from({ length: 24 }, (_, hour) => [bzClock(hour), "number"])], BZ_DAYS_LONG.map((name, at) => [name, ...Array.from({ length: 24 }, (_, hour) => round(v.times[at * 24 + hour]))]));
  const year = Number(v.range.to.slice(0, 4));
  add(`${year} by month`, [["Client", "text"], ...MONTHS_SHORT.map(name => [name, "money"]), ["Year", "money"]], bzYearRows(year, "f").map(row => [row.name, ...row.months.map(round), round(row.total)]));
  return sheets;
}
async function bzExport(button) {
  const v = _bz.view;
  if (!v) return;
  if (button) button.disabled = true;
  try {
    const filters = [..._bz.picks].map(([dim, keys]) => [BZ_DIM_WORDS[dim], dim === "date" ? bzDaysText([...keys]) : [...keys].slice(0, 12).map(key => bzKeyText(dim, key)).join(", ") + (keys.size > 12 ? ` and ${keys.size - 12} more` : "")]);
    const about = [["Period", bzSpanText(v.range.from, v.range.to)], ["Measured against", v.compare ? bzSpanText(v.range.wasFrom, v.range.wasTo) : "nothing"], ...(filters.length ? filters : [["Filters", "none"]]),
      ["Revenue", "Trip Fare of corporate trips and of drivers' days on Uber and Rapido, with the fixed monthly contract spread over its days. It is not profit. Runs to the workshop (Maintenance) are in the drivers' revenue alone."], ["Made", whenText(new Date().toISOString(), { year: true })]];
    const resp = await fetch(`${BZ_API}/export`, { method: "POST", headers: { ...authHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ title: "Business dashboard", period: bzMonthsText(v.range.months), about: about.map(([label, value]) => [label, String(value).slice(0, 400)]), sheets: bzSheets(v) }) });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await resp.blob());
    link.download = ((resp.headers.get("content-disposition") || "").match(/filename="([^"]+)"/) || [])[1] || "Business_Dashboard.xlsx";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  } catch (error) { bzSay("Could not make the Excel: " + error.message, () => bzExport(button)); }
  finally { if (button) button.disabled = false; }
}
