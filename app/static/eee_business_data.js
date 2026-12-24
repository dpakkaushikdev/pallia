// Reports -> Business dashboard, the numbers (24 Dec 2026). eee_business.js draws them.
//
// The server sends the trips of a month once, as short columns (app/services/eee_taxi_business.py). Everything the
// page shows -- the filters, the rankings, the charts, what the period before did -- is worked out here from those
// rows, so a click costs no request. This file touches no element of the page: it takes rows and gives sums, which is
// why tests/test_eee_taxi_business.py can run it in Node against figures added up by hand.
//
// **How the filters meet** (the way Power BI and the like do it): each row is marked with the filters it fails, one
// bit a filter. A figure counts the rows that fail none; a chart *of* a thing leaves its own filter out, so picking
// Capgemini in the client table narrows every other card to Capgemini while the table still shows the others to
// compare with, or to add.

// The filters, in the order of their bits. A dimension's key is a number: a place in one of bzNames' lists, or for
// date, hour, dow, slot, band, own and stream the figure itself. -1 is "this row has none" and passes no filter.
const BZ_DIMS = ["date", "client", "stream", "driver", "cab", "from", "to", "route", "dow", "hour", "slot", "team", "own", "band", "make"];
const BZ_BIT = Object.fromEntries(BZ_DIMS.map((dim, at) => [dim, 1 << at]));
const BZ_LATE = 1 << 15;       // a day of the period before that is past the day this one has reached
const BZ_ZONES = 64;           // a route is from * BZ_ZONES + to
const BZ_STREAMS = ["Corporate", "Uber", "Rapido", "Fixed contract"];
const BZ_FIXED = 3;
const BZ_OWN = ["Our own cabs", "Hired cabs"];
const BZ_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const BZ_DAYS_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const BZ_BANDS = [["Up to 10 km", 10], ["10 to 20 km", 20], ["20 to 30 km", 30], ["30 to 45 km", 45], ["45 to 60 km", 60],
                  ["60 to 100 km", 100], ["Over 100 km", Infinity]];
const BZ_CLOSED = 1, BZ_HIRED = 2;

// ---- the names: one list each for the visit, however many answers they came in ----

function bzNames() {
  return { client: [], driver: [], cab: [], zone: [], team: [], make: [], at: { client: new Map(), driver: new Map(), cab: new Map(), zone: new Map(), team: new Map(), make: new Map() } };
}
function bzPlace(names, kind, key, item) {
  const at = names.at[kind];
  if (!at.has(key)) { at.set(key, names[kind].length); names[kind].push(item); }
  return at.get(key);
}

// Takes one answer of the server: its own numbering is turned into the visit's, month by month.
function bzTake(names, have, reply) {
  const client = reply.clients.map(one => bzPlace(names, "client", one, one));
  const zone = reply.zones.map(one => bzPlace(names, "zone", one, one));
  const driver = reply.drivers.map(one => bzPlace(names, "driver", one.k,
    { ...one, team: one.team ? bzPlace(names, "team", one.team, one.team) : -1 }));
  const cab = reply.cabs.map(one => {
    const make = one.make || (one.ours ? "Make not given" : "Not in the vehicle master");
    return bzPlace(names, "cab", one.n, { ...one, make: bzPlace(names, "make", make, make) });
  });
  for (const [month, cols] of Object.entries(reply.months)) {
    const move = (list, to) => Int32Array.from(list, at => (at < 0 ? -1 : to[at]));
    have.set(month, { size: cols.d.length, d: Uint8Array.from(cols.d), c: move(cols.c, client), v: move(cols.v, driver),
      b: move(cols.b, cab), p: move(cols.p, zone), q: move(cols.q, zone), h: Int8Array.from(cols.h),
      k: Float64Array.from(cols.k), f: Float64Array.from(cols.f), t: Float64Array.from(cols.t),
      n: Int32Array.from(cols.n), x: Uint8Array.from(cols.x) });
  }
}

// ---- the calendar, in whole days since 1970 so a day is one number ----

function bzEpoch(iso) { return Math.round(Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))) / 864e5); }
function bzIso(epoch) { return new Date(epoch * 864e5).toISOString().slice(0, 10); }
function bzDow(epoch) { return (epoch + 3) % 7; }        // 1 Jan 1970 was a Thursday; Monday is 0
function bzMonthDays(month) { return new Date(Date.UTC(Number(month.slice(0, 4)), Number(month.slice(5, 7)), 0)).getUTCDate(); }
function bzMonthShift(month, by) {
  const at = Number(month.slice(0, 4)) * 12 + Number(month.slice(5, 7)) - 1 + by;
  return `${Math.floor(at / 12)}-${String((at % 12) + 1).padStart(2, "0")}`;
}
function bzMonthsBetween(first, last) {
  const out = [];
  for (let at = first; at <= last; at = bzMonthShift(at, 1)) out.push(at);
  return out;
}

// The months shown and the ones they are measured against. against: "before" is as many months just before; "year" the
// same months of last year. While the last month is still running, the other side is cut at the same day of its month,
// so 1 to 24 December is set against 1 to 24 November and never against all of it. months: consecutive, oldest first.
function bzPeriod(months, today, against = "before") {
  const now = today.slice(0, 7), last = months[months.length - 1];
  const running = last === now;
  const day = running ? Number(today.slice(8, 10)) : bzMonthDays(last);
  const back = against === "year" ? 12 : months.length;
  const was = months.map(month => bzMonthShift(month, -back));
  const wasLast = was[was.length - 1];
  const wasDay = running ? Math.min(day, bzMonthDays(wasLast)) : bzMonthDays(wasLast);
  return { months, was, running, from: `${months[0]}-01`, to: `${last}-${String(day).padStart(2, "0")}`,
           wasFrom: `${was[0]}-01`, wasTo: `${wasLast}-${String(wasDay).padStart(2, "0")}` };
}

// ---- the rows of a period, every filter's key worked out once ----

function bzBand(km) {
  if (!(km > 0)) return -1;
  return BZ_BANDS.findIndex(([, top]) => km <= top);
}
function bzStream(client) { return client === "Uber" ? 1 : client === "Rapido" ? 2 : 0; }

// A row with no client is a run to the workshop: ``f``, ``n``, ``k`` and ``t`` (the business) hold nothing for it, and
// ``df``, ``dn``, ``dk`` and ``dt`` (the driver's own) hold its fare, run, kms and hours, as Driver Revenue counts them.
// For every other row the two are the same.
//
// The trips of the months from the first day to the last, and a line a day for each fixed contract. Days after
// ``cut`` are kept and marked late, so one set of rows answers both "the same days" and "the whole of it".
// ``share`` is how much of its month the period on show has reached (24 of 31 days). A contract is worth the same every
// month, so the month before gives that same share of it: by its own days November would read as 25,806 more than
// December, which is only December being a day longer. What is left of it is marked late, so the whole stays whole.
function bzRows(names, have, months, contracts, end, cut = end, share = 0) {
  const held = months.map(month => [month, have.get(month)]).filter(([, one]) => one);
  const last = bzEpoch(end), lateFrom = bzEpoch(cut);
  const fixed = [];
  for (const month of months) {
    for (const one of contracts) {
      if (month < one.from) continue;
      const first = bzEpoch(`${month}-01`), days = bzMonthDays(month);
      const client = bzPlace(names, "client", one.name, one.name);
      const part = share && month === months[months.length - 1], met = part ? lateFrom - first + 1 : days, early = one.monthly * (part ? share : 1);
      for (let day = 0; day < met && first + day <= last; day++) fixed.push([first + day, client, early / met, 0]);
      if (early < one.monthly) fixed.push([first + days - 1, client, one.monthly - early, 1]);
    }
  }
  const size = held.reduce((sum, [, one]) => sum + one.size, 0) + fixed.length;
  const keys = Object.fromEntries(BZ_DIMS.map(dim => [dim, new Int32Array(size).fill(-1)]));
  const rows = { size: 0, keys, f: new Float64Array(size), k: new Float64Array(size), t: new Float64Array(size),
                 n: new Int32Array(size), df: new Float64Array(size), dk: new Float64Array(size), dt: new Float64Array(size),
                 dn: new Int32Array(size), x: new Uint8Array(size), late: new Uint8Array(size), first: bzEpoch(`${months[0]}-01`), last };
  const streams = names.client.map(bzStream);
  let at = 0;
  for (const [month, one] of held) {
    const first = bzEpoch(`${month}-01`) - 1;
    for (let i = 0; i < one.size; i++) {
      const date = first + one.d[i];
      if (date > last) continue;
      const own = one.c[i] >= 0, stream = own ? streams[one.c[i]] : -1, dow = bzDow(date), hour = one.h[i], from = one.p[i], to = one.q[i];
      const driver = one.v[i], cab = one.b[i], hired = one.x[i] & BZ_HIRED;
      keys.date[at] = date; keys.client[at] = one.c[i]; keys.stream[at] = stream; keys.driver[at] = driver; keys.cab[at] = cab;
      keys.from[at] = from; keys.to[at] = to; keys.route[at] = from < 0 || to < 0 ? -1 : from * BZ_ZONES + to;
      keys.dow[at] = dow; keys.hour[at] = hour; keys.slot[at] = hour < 0 ? -1 : dow * 24 + hour;
      keys.team[at] = driver < 0 ? -1 : names.driver[driver].team;
      keys.own[at] = hired ? 1 : 0;
      keys.band[at] = stream === 0 ? bzBand(one.k[i]) : -1;
      keys.make[at] = cab < 0 ? -1 : names.cab[cab].make;
      rows.df[at] = one.f[i]; rows.dk[at] = one.k[i]; rows.dt[at] = one.t[i]; rows.dn[at] = one.n[i]; rows.x[at] = one.x[i];
      if (own) { rows.f[at] = one.f[i]; rows.k[at] = one.k[i]; rows.t[at] = one.t[i]; rows.n[at] = one.n[i]; }
      rows.late[at] = date > lateFrom ? 1 : 0;
      at++;
    }
  }
  for (const [date, client, amount, late] of fixed) {
    keys.date[at] = date; keys.client[at] = client; keys.stream[at] = BZ_FIXED; keys.dow[at] = bzDow(date);
    rows.f[at] = amount; rows.x[at] = BZ_CLOSED; rows.late[at] = late;
    at++;
  }
  rows.size = at;
  return rows;
}

// Which filters each row fails. picks: Map of dimension -> Set of keys; a dimension with nothing picked lets all by.
function bzFail(rows, picks) {
  const fail = new Uint16Array(rows.size);
  for (const [dim, chosen] of picks) {
    if (!chosen.size) continue;
    const keys = rows.keys[dim], bit = BZ_BIT[dim];
    for (let i = 0; i < rows.size; i++) if (!chosen.has(keys[i])) fail[i] |= bit;
  }
  for (let i = 0; i < rows.size; i++) if (rows.late[i]) fail[i] |= BZ_LATE;
  return fail;
}
function bzBits(dims) { return dims.reduce((sum, dim) => sum | BZ_BIT[dim], 0); }

// ---- the sums ----
// f revenue, n trips, k kms, t hours; j and jf a corporate duty's count and fare once it is closed (an open one has no
// fare yet, so it would drag an average down); jk its kms; o the trips still open; ef, en, ek and et the revenue, trips,
// kms and hours of our own drivers with their runs to the workshop, as Driver Revenue has them; w what those runs gave.
const BZ_SUMS = ["f", "n", "k", "t", "j", "jf", "jk", "o", "ef", "en", "ek", "et", "w"];
const BZ_DRIVERS = { f: "ef", n: "en", k: "ek", t: "et" };   // the same measure, of the drivers

function bzSum(rows, fail, ignore = 0, keys = null, size = 1) {
  const out = Object.fromEntries(BZ_SUMS.map(key => [key, new Float64Array(size)]));
  const keep = 0xffff & ~ignore;
  for (let i = 0; i < rows.size; i++) {
    if (fail[i] & keep) continue;
    const at = keys ? keys[i] : 0;
    if (at < 0) continue;
    const fare = rows.f[i], stream = rows.keys.stream[i];
    out.f[at] += fare; out.n[at] += rows.n[i]; out.k[at] += rows.k[i]; out.t[at] += rows.t[i];
    if (stream === 0) {
      if (rows.x[i] & BZ_CLOSED) { out.j[at]++; out.jf[at] += fare; out.jk[at] += rows.k[i]; } else out.o[at]++;
    }
    if (rows.keys.driver[i] >= 0) { out.ef[at] += rows.df[i]; out.en[at] += rows.dn[i]; out.ek[at] += rows.dk[i]; out.et[at] += rows.dt[i]; }
    if (stream < 0) out.w[at] += rows.df[i];
  }
  return out;
}
// One group of a bzSum as a plain record.
function bzOne(sums, at = 0) { return Object.fromEntries(BZ_SUMS.map(key => [key, sums[key][at] || 0])); }

// How many different things of a dimension the rows name, and how many (thing, day) pairs: cabs that ran, days run. A day
// online on Uber with no ride and no fare is a row and is no work: the driver is not counted for it.
function bzCount(rows, fail, ignore, dim) {
  const keep = 0xffff & ~ignore, keys = rows.keys[dim], days = new Map(), seen = new Set();
  const span = rows.last - rows.first + 1;
  for (let i = 0; i < rows.size; i++) {
    if ((fail[i] & keep) || keys[i] < 0 || (!rows.dn[i] && !rows.df[i])) continue;
    const pair = keys[i] * span + rows.keys.date[i] - rows.first;
    if (seen.has(pair)) continue;
    seen.add(pair);
    days.set(keys[i], (days.get(keys[i]) || 0) + 1);
  }
  return days;
}

// The revenue, trips, kms or hours of each group in each stretch of days: rows of a chart, or sparklines.
function bzGrid(rows, fail, ignore, keys, size, bucketOf, buckets, measure) {
  const out = new Float64Array(size * buckets), keep = 0xffff & ~ignore, from = rows[measure];
  for (let i = 0; i < rows.size; i++) {
    if (fail[i] & keep) continue;
    const at = keys ? keys[i] : 0;
    if (at < 0) continue;
    const bucket = bucketOf(rows.keys.date[i]);
    if (bucket >= 0 && bucket < buckets) out[at * buckets + bucket] += from[i];
  }
  return out;
}

// ---- small arithmetic the cards share ----

function bzRatio(a, b) { return b ? a / b : 0; }
// The change as a per cent; null when there was nothing before to measure it against.
function bzChange(now, was) { return was > 0 ? ((now - was) / was) * 100 : null; }

// A stretch of days as buckets for a chart: each { from, to, label }. grain: "day", "week" (Monday first) or "month".
function bzBuckets(first, last, grain) {
  const out = [];
  if (grain === "day") for (let day = first; day <= last; day++) out.push({ from: day, to: day });
  if (grain === "week") {
    for (let day = first; day <= last;) {
      const to = Math.min(last, day + 6 - bzDow(day));
      out.push({ from: day, to });
      day = to + 1;
    }
  }
  if (grain === "month") {
    for (const month of bzMonthsBetween(bzIso(first).slice(0, 7), bzIso(last).slice(0, 7))) {
      const from = bzEpoch(`${month}-01`);
      out.push({ from: Math.max(first, from), to: Math.min(last, from + bzMonthDays(month) - 1), month });
    }
  }
  return out;
}
function bzBucketOf(buckets) {
  if (!buckets.length) return () => -1;
  const first = buckets[0].from, at = new Int32Array(buckets[buckets.length - 1].to - first + 1);
  buckets.forEach((one, n) => { for (let day = one.from; day <= one.to; day++) at[day - first] = n; });
  return day => (day < first || day - first >= at.length ? -1 : at[day - first]);
}

// Four or so round figures for an axis, from 0 to at least the most there is.
function bzTicks(most, many = 4) {
  if (!(most > 0)) return [0, 1];
  const rough = most / many, power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map(one => one * power).find(one => one >= rough) || rough;
  const out = [];
  for (let at = 0; at < most + step * 0.999; at += step) out.push(at);
  return out;
}
