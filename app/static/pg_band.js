// The filter band (Q-12, 25 Dec 2026): the one dark strip under a page's title that says what period the page is showing and
// is where another one is asked for. The user, 24 and 25 Dec 2026: "at every place your filters date range, last month, this
// month and get data button this isnt shown very prominently ... user can get an idea like this is the last month data that is
// shown and i can filter from here", "cant you use filter symbols"; of the five samples drawn, "i can go with C".
//
// Until then seven patterns of dates stood in seven places: in the title, under the cards, a month list, a month box.
//
// The rules it keeps, so that no page has to:
//   - what is named on the left is what the page HAS LOADED, never what is typed;
//   - a quick choice or an arrow is itself the press and reads at once; a date typed, a client ticked or a word searched waits
//     for Get data, which turns orange beside a line saying what was picked and what is still on the page;
//   - it holds what the server is asked for. What only narrows the rows already here stays in .pg-filters, over the list.
//
// LOAD ORDER: like pg.js, this file only declares; $ does not exist yet when it is read.

const PG_BAND_SVG = {
  filter: '<path d="M3 5h18l-7 8.5V20l-4-2v-4.5z"/>',
  calendar: '<rect x="3" y="4.5" width="18" height="16.5" rx="2.5"/><path d="M8 2.5v4M16 2.5v4M3 10h18"/>',
  get: '<path d="M12 3v12M7 10.5l5 5 5-5M4 20.5h16"/>',
  warn: '<path d="M12 3.5 22 20.5H2zM12 10v4.5M12 17.6v.1"/>',
};
function pgBandIcon(name) { return `<svg viewBox="0 0 24 24" aria-hidden="true">${PG_BAND_SVG[name]}</svg>`; }

// ── Periods: [from, to], both days included, "" for no limit on that side ────

function pgMonthFirst(iso) { return iso.slice(0, 8) + "01"; }
function pgMonthEnd(iso) { return shiftDay(pgMonthFirst(shiftDay(pgMonthFirst(iso), 32)), -1); }
// A month as its days; the month still running is its days so far.
function pgMonthDays(iso, today) {
  const from = pgMonthFirst(iso), end = pgMonthEnd(iso);
  return [from, from <= today && today < end ? today : end];
}
// What a page says it shows: [from, to], one day "2026-12-24", a month "2026-12", or "" for everything.
function pgPeriodOf(value) {
  if (Array.isArray(value)) return value.map(day => day || "");
  if (!value) return ["", ""];
  return value.length === 7 ? [value + "-01", pgMonthEnd(value + "-01")] : [value, value];
}

const PG_QUICK = {
  yesterday: ["Yesterday", today => [shiftDay(today, -1), shiftDay(today, -1)]],
  today: ["Today", today => [today, today]],
  tomorrow: ["Tomorrow", today => [shiftDay(today, 1), shiftDay(today, 1)]],
  before: ["Day before", today => [shiftDay(today, -2), shiftDay(today, -2)]],
  month: ["This month", today => [pgMonthFirst(today), today]],
  last: ["Last month", today => pgMonthDays(shiftDay(pgMonthFirst(today), -1), today)],
  week: ["Last 7 days", today => [shiftDay(today, -6), today]],
  thirty: ["Last 30 days", today => [shiftDay(today, -29), today]],
  all: ["All dates", () => ["", ""]],
};
function pgIsMonth([from, to], today) {
  return !!from && from === pgMonthFirst(from) && (to === pgMonthEnd(from) || (to === today && to.slice(0, 7) === from.slice(0, 7) && to !== from));
}
// The words for a period, and what is said more quietly beside them. whole: it was asked for as a month, so the month still
// running is said to be so (its days so far read as such by themselves).
function pgPeriodName([from, to], { all = "All dates", whole = false, today = istToday() } = {}) {
  if (!from && !to) return { name: all, note: "" };
  if (!from) return { name: `Up to ${dayText(to)}`, note: "" };
  if (!to) return { name: `From ${dayText(from)}`, note: "" };
  if (from === to) return { name: `${dayWeek(from)} ${from.slice(0, 4)}`, note: from === today ? "today" : from === shiftDay(today, -1) ? "yesterday" : from === shiftDay(today, 1) ? "tomorrow" : "" };
  if (pgIsMonth([from, to], today)) return { name: monthText(from.slice(0, 7)), note: to !== pgMonthEnd(from) || (whole && from <= today && today < to) ? "so far" : "" };
  if (from.slice(0, 7) === to.slice(0, 7)) return { name: `${Number(from.slice(8))} to ${dayText(to)}`, note: "" };
  return { name: `${from.slice(0, 4) === to.slice(0, 4) ? dayShort(from) : dayText(from)} to ${dayText(to)}`, note: "" };
}
// The period before (-1) or after (1): the day beside a day, the month beside a month, else as many days again.
function pgPeriodStep([from, to], way, today = istToday()) {
  if (!from || !to) return null;
  if (from === to) return [shiftDay(from, way), shiftDay(from, way)];
  if (pgIsMonth([from, to], today)) return pgMonthDays(way < 0 ? shiftDay(from, -1) : shiftDay(pgMonthEnd(from), 1), today);
  const days = Math.round((new Date(to) - new Date(from)) / 86400000) + 1;
  return [shiftDay(from, way * days), shiftDay(to, way * days)];
}

// ── The band ─────────────────────────────────────────────────────────────────

// The page's markup is <div class="pg-band" id="xBand"> with its date boxes, its own server-side choices (a client, a search)
// and its Get data button; pgBand draws the rest around them, once.
//   boxes     ["#xFrom", "#xTo"], or one box: a day (a date input) or a month (a <select> of "2026-12")
//   quick     keys of PG_QUICK, or [key, label, today => [from, to]]
//   shown()   what is on the page now: [from, to], a day, a month, "" for everything; null before the first read
//   load()    reads what the boxes hold
//   also()    what else the page is narrowed to by the server ("PWC, “sharma”"), said beside the period
//   waiting() words for another choice not read yet ("the client or the search"), or ""
//   future    days still to come may be asked for;  blank  a side may be left empty;  oneMonth  both days in one month
//   months    how many months back a month box offers, when the page does not fill it itself
//   label     in place of "You are seeing";  all  in place of "All dates";  arrows  false: no arrows;  open  the phone's
//             button, in place of "Filter", on a page whose other filters are in the phone's own bar
//   only      the page can be opened for one driver or one cab alone: how (the end of this file)
const _pgBands = new Map();   // selector -> { spec, band, boxes, kind, turn, busy, asking, who, read, kept }

function pgBand(sel, spec) {
  const band = $(sel);
  if (!band || _pgBands.has(sel)) return;
  const boxes = spec.boxes.map(box => $(box)), get = band.querySelector(".get-data");
  const kind = boxes.length === 2 ? "range" : boxes[0].tagName === "SELECT" ? "month" : "day";
  const own = [...band.children].filter(child => child !== get && !boxes.includes(child));
  if (spec.months) pgBandMonths(boxes[0], spec.months);
  const now = document.createElement("div"), inner = document.createElement("div"), say = document.createElement("p"), dates = document.createElement("div");
  const step = (way, mark, words) => (spec.arrows === false ? "" : `<button type="button" class="band-step" data-step="${way}" aria-label="${words}" title="${words}">${mark}</button>`);
  now.className = "band-now";
  now.innerHTML = step(-1, "‹", "The period before") + pgBandIcon("calendar") + '<span class="band-what" role="status"><i></i><b></b></span>' + step(1, "›", "The period after")
    + (spec.only ? '<button type="button" class="band-who" hidden></button>' : "")
    + `<button type="button" class="band-open" aria-expanded="false">${pgBandIcon(spec.open ? "calendar" : "filter")}<span>${spec.open || "Filter"}</span></button>`;
  inner.className = "band-in";
  inner.innerHTML = `<span class="band-sign"><i>${pgBandIcon("filter")}</i>Filter</span>`
    + `<div class="band-quick" role="group" aria-label="Quick periods">${pgBandQuick(spec).map(([key, label]) => `<button type="button" class="band-pick" data-quick="${key}">${pgEsc(label)}</button>`).join("")}</div>`;
  dates.className = "band-dates";
  boxes.forEach((box, at) => {
    if (at) dates.insertAdjacentHTML("beforeend", "<span>to</span>");
    if (kind === "month") { const wrap = document.createElement("label"); wrap.className = "band-month"; wrap.innerHTML = pgBandIcon("calendar"); wrap.append(box); dates.append(wrap); return; }
    dates.append(box);
    pgDate(box);
  });
  get.innerHTML = pgBandIcon("get") + "<span>Get data</span>";
  inner.append(dates, ...own, get);
  say.className = "band-say";
  say.setAttribute("role", "status");
  band.append(now, inner, say);
  _pgBands.set(sel, { spec, band, boxes, kind, turn: 0, busy: false, asking: false, who: null, read: null, kept: null });
  band.addEventListener("click", event => pgBandClick(sel, event));
  band.addEventListener("input", () => pgBandShow(sel));
  band.addEventListener("change", event => { if (boxes.includes(event.target)) pgBandTyped(sel, event.target); else pgBandShow(sel); });
  // Enter in a box is Get data (keyup: a typed date has been taken by then).
  band.addEventListener("keyup", event => { if (event.key === "Enter" && event.target.matches('.pg-date-text, input[type="search"]')) pgBandGet(sel); });
  pgBandShow(sel);
}
// One driver's or one cab's records may be asked for whole, which everyone's may not: "All dates" is there for them.
function pgBandQuick(spec) {
  const quick = spec.quick.map(one => (Array.isArray(one) ? one : [one, ...PG_QUICK[one]]));
  return pgBandWhole(spec) ? [...quick, ["all", ...PG_QUICK.all]] : quick;
}
function pgBandWhole(spec) { return !!spec.only && !spec.quick.includes("all"); }
function pgBandMonths(select, count) {
  const first = pgMonthFirst(istToday()), months = [first.slice(0, 7)];
  for (let day = first; months.length < count;) { day = pgMonthFirst(shiftDay(day, -1)); months.push(day.slice(0, 7)); }
  select.innerHTML = months.map(month => `<option value="${month}">${pgEsc(monthText(month))}</option>`).join("");
}

function pgBandHeld({ boxes, kind }) { return kind === "range" ? boxes.map(box => box.value) : pgPeriodOf(boxes[0].value); }
// A month box offers the months it lists and no other.
function pgBandHas({ boxes, kind }, [from]) { return kind !== "month" || [...boxes[0].options].some(option => option.value === from.slice(0, 7)); }
// Puts a period in the boxes, or says it could not.
function pgBandPut(one, [from, to]) {
  const { boxes, kind, band } = one, values = kind === "range" ? [from, to] : [kind === "month" ? from.slice(0, 7) : from];
  if (!pgBandHas(one, [from])) return false;
  boxes.forEach((box, at) => { box.value = values[at]; });
  pgDateSync(band, true);
  return true;
}
// The page sets its own period (the one it opens on, a figure pressed elsewhere) without reading it.
function pgBandSet(sel, value) { pgBandPut(_pgBands.get(sel), pgPeriodOf(value)); pgBandShow(sel); }

function pgBandClick(sel, event) {
  const one = _pgBands.get(sel), hit = event.target.closest("button"), today = istToday();
  if (!hit) { if (event.target.closest(".band-what")) pgBandOpen(sel); return; }
  if (hit.classList.contains("band-open")) pgBandOpen(sel);
  else if (hit.classList.contains("band-who")) pgBandEveryone(sel);
  else if (hit.classList.contains("get-data")) pgBandGet(sel);
  else if (hit.dataset.quick) pgBandPress(sel, pgBandQuick(one.spec).find(([key]) => key === hit.dataset.quick)[2](today));
  else if (hit.dataset.step) pgBandPress(sel, pgBandBeside(one, Number(hit.dataset.step)));
}
// On a phone the choices open under the period; on a computer they are always out.
function pgBandOpen(sel, on = !_pgBands.get(sel).band.classList.contains("open")) {
  const { band, spec } = _pgBands.get(sel), button = band.querySelector(".band-open");
  band.classList.toggle("open", on);
  button.setAttribute("aria-expanded", String(on));
  button.querySelector("span").textContent = on ? "Close" : spec.open || "Filter";
}
// A quick choice or an arrow is the press itself.
function pgBandPress(sel, period) {
  const one = _pgBands.get(sel);
  if (!period || !pgBandPut(one, period)) return;
  pgBandOpen(sel, false);
  one.asking = true;
  one.spec.load();
}
function pgBandGet(sel) {
  const one = _pgBands.get(sel), { band, spec, boxes } = one;
  if (band.querySelector(".pg-date-text.bad")) { appSay("Type the date as DD/MM/YYYY, then press Get data."); return; }
  if (!spec.blank && !one.who && boxes.some(box => box.type === "date" && !box.value)) { appSay(boxes.length === 2 ? "Pick both dates, then press Get data." : "Pick the day, then press Get data."); return; }
  pgBandOpen(sel, false);
  one.asking = true;
  spec.load();
}
// The period the arrow goes to, or null when there is none: nothing has happened after today yet. Where a page works a month
// at a time (the salary), an arrow is a month even from a few days of one.
function pgBandBeside(one, way) {
  const today = istToday(), held = pgBandHeld(one), month = one.spec.oneMonth && held[0] ? [pgMonthFirst(held[0]), pgMonthEnd(held[0])] : held;
  const next = pgPeriodStep(month, way, today);
  if (!next || (!one.spec.future && next[0] > today)) return null;
  if (!one.spec.future && next[1] > today) next[1] = today;
  return pgBandHas(one, next) ? next : null;
}
// A date typed or picked. The other box follows where the two would not make a period, so nothing typed is refused.
function pgBandTyped(sel, box) {
  const one = _pgBands.get(sel), { spec, boxes, kind, band } = one, today = istToday();
  if (kind !== "month" && box.value > today && !spec.future) { box.value = today; appSay("There is nothing after today yet, so the date is today."); }
  if (kind === "range" && box.value) {
    const first = box === boxes[0], other = boxes[first ? 1 : 0];
    if (other.value && (first ? box.value > other.value : other.value > box.value)) other.value = box.value;
    if (spec.oneMonth && other.value.slice(0, 7) !== box.value.slice(0, 7)) other.value = first ? pgMonthDays(box.value, today)[1] : pgMonthFirst(box.value);
  }
  pgDateSync(band, true);
  pgBandShow(sel);
}

// A read begins and ends. The number pgBandStart gives says whether another read has begun since: only the last one counts,
// and once its answer is in, the page is of whom it was asked for (read).
function pgBandStart(sel) { const one = _pgBands.get(sel); one.busy = true; one.turn += 1; pgBandShow(sel); return one.turn; }
function pgBandLast(sel, turn) { const last = _pgBands.get(sel).turn === turn; if (last) pgBandRead(sel); return last; }
function pgBandRead(sel) { const one = _pgBands.get(sel); one.read = one.who; }
function pgBandEnd(sel, turn) {
  const one = _pgBands.get(sel);
  if (turn && one.turn !== turn) return false;
  one.busy = one.asking = false;
  pgBandShow(sel);
  return true;
}

function pgBandShow(sel) {
  const one = _pgBands.get(sel);
  if (!one) return;
  const { spec, band, busy, kind } = one, today = istToday(), held = pgBandHeld(one), loaded = spec.shown(), has = loaded != null;
  const words = period => pgPeriodName(period, { all: spec.all, whole: kind === "month", today });
  // While it reads, the period asked for is named; a page turned or a list read again is still of the period loaded.
  const shown = has ? pgPeriodOf(loaded) : held, named = words(busy && one.asking ? held : shown);
  const told = period => { const { name, note } = words(period); return note === "so far" ? `${name} so far` : name; };
  const other = has && String(shown) !== String(held), more = has && spec.waiting ? spec.waiting() : "", also = spec.also ? spec.also() : "";
  const elses = has && pgWhoKey(one.who) !== pgWhoKey(one.read);   // a read for someone else that failed
  const waits = !busy && (other || elses || !!more), what = band.querySelector(".band-what");
  what.children[0].textContent = busy ? "Getting" : has ? spec.label || "You are seeing" : "Not read yet";
  what.children[1].innerHTML = pgEsc(named.name) + ([named.note, also].some(Boolean) ? ` <small>${pgEsc([named.note, also].filter(Boolean).join(" · "))}</small>` : "");
  band.classList.toggle("waits", waits);
  const text = !waits ? "" : (elses ? `You asked for ${pgWhoText(one, one.who)}. The page still shows ${pgWhoText(one, one.read)}.`
    : other ? `You picked ${told(held)}. The page still shows ${told(shown)}.` : `You changed ${more}. The page does not show it yet.`) + " Press Get data.";
  const say = band.querySelector(".band-say");
  if (say.textContent !== text) say.innerHTML = text ? `${pgBandIcon("warn")}<span>${pgEsc(text)}</span>` : "";
  const get = band.querySelector(".get-data");
  get.disabled = busy;
  get.querySelector("span").textContent = busy ? "Getting…" : "Get data";
  // Lit from what the boxes hold, never from the last click: a month typed by hand lights This month as well.
  const same = range => (kind === "month" ? range[0].slice(0, 7) === held[0].slice(0, 7) : String(range) === String(held));
  const quick = pgBandQuick(spec), lit = quick.find(([, , range]) => same(range(today)));
  band.querySelectorAll(".band-pick").forEach((chip, at) => {
    const on = quick[at] === lit;
    chip.classList.toggle("on", on);
    chip.setAttribute("aria-pressed", String(on));
    chip.disabled = !pgBandHas(one, quick[at][2](today));
    chip.hidden = quick[at][0] === "all" && pgBandWhole(spec) && !one.who;
  });
  pgBandWhoShow(one, busy || !has ? one.who : one.read);
  band.querySelectorAll(".band-step").forEach(arrow => { arrow.disabled = !pgBandBeside(one, Number(arrow.dataset.step)); });
}

// ── One driver or one cab alone (Q-14, 25 Dec 2026) ──────────────────────────
//
// A tile or a card on a driver's or a cab's dashboard (eee_about.js) opens one of the app's pages with that driver's or cab's
// own records and nobody else's. The page's address says whose, and of which month when the figure pressed was a month's:
// #eee-maintenance/challan?driver=EEED/VK/0245&month=2026-10. So Back, a refresh, a bookmark and a new tab keep to that one, and
// the same page opened from the menu is everyone's again, as it was left.
//
// A page with a band is narrowed here, once for all of them, by `only` in its spec:
//   cab        true when the page can be asked for a cab as well as for a driver
//   period     today => the days it opens on when no month is asked for; every day when it is not given, one driver's records
//              being few
//   clear      its search boxes, and
//   reset()    [[state, { key: value }], ...], whatever else would hide some of the records: column filters, chips
//   drivers()  the page's own list of drivers, which gives the name when only the address was there to open it
// What everyone's page had in these is kept and put back with everyone. A page that asks the server for nobody in particular
// (the salary, a master) puts the driver's ID or the cab's number in its search box instead (pgFindFor).
//
// A tile pressed again opens its page afresh, whatever was narrowed on it since, so that it always shows what the tile counts;
// Back finds the page as it was left.

let _pgWanted = null;   // whom the page now being opened is for: { driver, name } or { cab }, and a month: "2026-10"; null is everyone

function pgOpenFor(who, open) {
  _pgWanted = who;
  try { return open(); } finally { _pgWanted = null; }
}
function pgWanted(kind) { return _pgWanted && _pgWanted[kind] ? _pgWanted : null; }
function pgWhoKey(who) { return who ? `${who.cab ? "cab" : "driver"}=${encodeURIComponent(who.cab || who.driver).replace(/%2F/g, "/")}` : ""; }   // whose, of any month
function pgWhoQuery(who) { return who ? `?${pgWhoKey(who)}${who.month ? `&month=${who.month}` : ""}` : ""; }
function pgWhoAsked(query) {
  const asked = new URLSearchParams(query), cab = asked.get("cab"), driver = asked.get("driver"), month = asked.get("month");
  const who = cab ? { cab } : driver ? { driver } : null;
  return who && /^\d{4}-(0[1-9]|1[0-2])$/.test(month || "") ? { ...who, month } : who;
}
function pgWhoDays(who) { return who && who.month ? pgMonthDays(`${who.month}-01`, istToday()) : null; }

// The page is being opened: true when it has to be read again, being for someone else than it was or pressed again.
function pgBandFor(sel, who = _pgWanted) {
  const one = _pgBands.get(sel), { only } = one.spec, was = one.who;
  if (who && who.cab && !only.cab) who = null;   // no page of a cab's: everyone's
  if (pgWhoQuery(who) === pgWhoQuery(was) && (!who || _navPopping)) return false;
  const boxes = (only.clear || []).map(box => $(box)), states = only.reset ? only.reset() : [];
  if (!was) {   // what everyone's page shows now, and not a date only typed in it
    const shown = one.spec.shown();
    one.kept = { period: shown == null ? pgBandHeld(one) : pgPeriodOf(shown), texts: boxes.map(box => box.value),
      states: states.map(([state, values]) => Object.fromEntries(Object.keys(values).map(key => [key, state[key]]))) };
  }
  const back = who ? null : one.kept;
  Object.assign(one, { who, asking: true, kept: who ? one.kept : null });
  pgBandPut(one, back ? back.period : pgWhoDays(who) || (only.period ? only.period(istToday()) : ["", ""]));
  boxes.forEach((box, at) => { box.value = back ? back.texts[at] : ""; });
  states.forEach(([state, values], at) => Object.assign(state, back ? back.states[at] : values));
  pgBandShow(sel);
  return true;
}
// The page has become another one under the same band (the four pages of the debits and credits): nobody is asked for yet.
function pgBandForget(sel) { Object.assign(_pgBands.get(sel), { who: null, read: null, kept: null }); }
// What the loader adds to its request, and who the page is of now ({ driver, name } or { cab, name }), null for everyone.
function pgBandAsk(sel, params, who = _pgBands.get(sel).who) { if (who) params.set(who.cab ? "cab" : "driver", who.cab || who.driver); return params; }
function pgBandWho(sel) { const one = _pgBands.get(sel); return one && one.read ? { ...one.read, name: pgWhoName(one, one.read) } : null; }

function pgWhoName({ spec }, who) {
  if (who.cab || who.name) return who.cab || who.name;
  const known = (spec.only.drivers() || []).find(driver => idKey(driver.id || driver.truein_id) === idKey(who.driver));
  return (known && known.name) || who.driver;
}
function pgWhoText(one, who) { return who ? `only ${pgWhoName(one, who)}` : "everyone"; }
function pgBandWhoShow(one, who) {
  const chip = one.band.querySelector(".band-who");
  one.band.classList.toggle("of-one", !!who);
  if (!chip) return;
  chip.hidden = !who;
  if (!who) return;
  const name = pgWhoName(one, who), back = `Show ${who.cab ? "every cab" : "everyone"} again`;
  chip.innerHTML = `Only <b>${pgEsc(name)}</b><i aria-hidden="true">×</i>`;
  chip.title = back;
  chip.setAttribute("aria-label", `Only ${name}. ${back}`);
}
// The x beside the name. The page's address changes with it, and is no new step of the history.
function pgBandEveryone(sel) {
  pgBandFor(sel, null);
  pageAddress(_navAddress.split("?")[0], true);
  _pgBands.get(sel).spec.load();
}

// A page with no such band: the ID or the cab's number goes into its search box, and out of it when the page is next opened
// plainly, unless other words have been typed there since. True when the list is to be drawn afresh.
const _pgFound = {};   // search box -> what was put in it here
function pgFindHeld(box) { return !!_pgFound[box] && $(box).value === _pgFound[box]; }
function pgFindFor(box, who = _pgWanted) {
  const input = $(box), put = who ? who.cab || who.driver : "";
  if (!put && input.value !== _pgFound[box]) return false;
  _pgFound[box] = put;
  if (input.value === put && (!put || _navPopping)) return false;
  input.value = put;
  return true;
}
// The month such a page was opened for, put in its band: true when it has to be read (the salary, the attendance, Driver
// Revenue, which read a period for everyone). Back finds the page as it was left.
function pgBandMonth(sel, who = _pgWanted) {
  const one = _pgBands.get(sel), days = pgWhoDays(who), asked = pgWhoQuery(who), left = _navPopping && asked === one.asked, shown = one.spec.shown();
  one.asked = asked;
  if (!days || left || !pgBandHas(one, days)) return false;
  pgBandSet(sel, days);
  return shown == null || pgPeriodOf(shown).slice(0, one.boxes.length).join() !== days.slice(0, one.boxes.length).join();
}
