// EEE-Taxi -> Driver Revenue: the month's report, in the columns of the ops team's revenue workbook. All of it is
// read from the MIS, where Uber and Rapido have one row for a driver's day (see eee_mis.js).
// Uses $, api, authToken from index.html and hrEsc, hrMoney, hrToday, hrDayText from the salary script.

const UE_API = "/api/eee-taxi/revenue";
const _dr = { report: null, started: false, sheet: [],   // sheet: the rows of the Data tab as chosen, a day or a driver a row
              clients: new Set(), models: new Set(), teams: new Set() };

function ueLoader(pane) {   // the same waiting cab as the other pages, copied without its ids
  const box = $(`${pane} .mis-tablebox`) || $(`${pane} .pg-body`), source = $("#chPane .mis-loader");
  if (!box || !source) return;
  const loader = source.cloneNode(true);
  loader.querySelectorAll("[id]").forEach(node => { node.removeAttribute("id"); node.textContent = "Getting the data…"; });
  box.appendChild(loader);
}

function ueNum(value, digits = 2) { return fmtNum(value || 0, { places: digits }); }
function ueMonthText(month) { return monthText(month, true); }
function drShiftDay(iso, days) { return shiftDay(iso, days); }
function drMonthStart(iso) { return `${iso.slice(0, 7)}-01`; }
function drMonthEnd(iso) { return drShiftDay(drMonthStart(drShiftDay(drMonthStart(iso), 32)), -1); }

// ---- Driver Revenue: the month's report ----

const DR_TEXT = ["date", "driver_name", "driver_phone", "driver_code", "updated_by"];
const DR_EMPTY = ["bench", "ot", "bench_hour", "truein_hours", "ot_after"];
const DR_RATES = ["earnings_per_hour", "trips_per_hour", "confirmation_rate", "cancellation_rate", "eph"];   // not added up over days

// The fixed periods (the user, 19 Dec 2026: "today, yesterday, This Month, Last Month fixed filter over
// that, Date range based filter"). A chip is a deliberate press, so it fetches at once; typing a From and To
// by hand waits for Get data, as every other page does.
const DR_PERIODS = [
  ["today", "Today", () => [hrToday(), hrToday()]],
  ["yesterday", "Yesterday", () => [drShiftDay(hrToday(), -1), drShiftDay(hrToday(), -1)]],
  ["month", "This month", () => [drMonthStart(hrToday()), hrToday()]],
  ["last", "Last month", () => { const back = drShiftDay(drMonthStart(hrToday()), -1); return [drMonthStart(back), back]; }],
];

function drInit() {
  if (_dr.started) return;
  _dr.started = true;
  $("#drFrom").max = hrToday();
  $("#drTo").max = hrToday();
  drPeriod("month", false);
  // Overview is the period at a glance; Data is the ops team's own sheet, which the Excel copies.
  pgTabs({ key: "dr", nav: "#drTabs", start: "overview",
           views: { overview: "#drOverview", data: "#drData" },
           labels: { overview: "Overview", data: "Data" } });
  ueLoader("#drPane");
  drLoad();
}

function drPeriod(key, load = true) {
  const found = DR_PERIODS.find(one => one[0] === key);
  if (!found) return;
  const [from, to] = found[2]();
  $("#drFrom").value = from;
  $("#drTo").value = to;
  drDays();
  if (load) drLoad();
}
// The chip whose range the boxes hold is lit, as on the MIS and the Day report (pgMarkChips): from the boxes,
// so a typed range that is this month lights This month, and one that is nothing lights nothing.
function drActivePeriod() {
  const from = $("#drFrom").value, to = $("#drTo").value;
  const found = DR_PERIODS.find(([, , range]) => { const [a, b] = range(); return a === from && b === to; });
  return found ? found[0] : "";
}
function drDays() {
  if (!$("#drDays").children.length) {
    $("#drDays").innerHTML = DR_PERIODS.map(([key, label]) =>
      `<button type="button" class="mis-chip" onclick="drPeriod(this.dataset.key)" data-key="${key}">${hrEsc(label)}</button>`).join("");
  }
  pgMarkChips("#drDays", drActivePeriod() || null);
}
function drDatesTyped() { drDays(); }

function drSay(text, retry = null) { appSay(text, { tone: retry ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }

function drQuery() {
  const parts = [`date_from=${$("#drFrom").value}`, `date_to=${$("#drTo").value}`];
  for (const [kind, set] of [["clients", _dr.clients], ["models", _dr.models], ["teams", _dr.teams]]) {
    for (const value of set) parts.push(`${kind}=${encodeURIComponent(value)}`);
  }
  return parts.join("&");
}

// Get data: the one request. The chips under it work on what it brings, so none of them fetches again.
async function drLoad() {
  const from = $("#drFrom").value, to = $("#drTo").value;
  if (!from || !to) { drSay("Give a From and a To date."); return; }
  if (to < from) { drSay("To is before From."); return; }
  $("#drPane").classList.add("mis-loading");
  $("#drGet").disabled = true;
  try {
    _dr.report = await api(`${UE_API}/report?date_from=${from}&date_to=${to}`);
    drTables();
    drDropGone();
    drChips();
    drRender();
    drSay("");
  } catch (error) { drSay("Could not load the driver revenue: " + error.message, () => drLoad()); }
  finally { $("#drPane").classList.remove("mis-loading"); $("#drGet").disabled = false; }
}

// ---- the chips: client, cab model and team, each a set, all worked out in the browser ----

// A period of its own has its own clients: anything picked that this period has none of is dropped, or the
// page would show nothing with no way to see why.
function drDropGone() {
  const has = kind => new Set(_dr.report.choices[kind].map(one => one[0]));
  for (const [kind, set] of [["clients", _dr.clients], ["models", _dr.models], ["teams", _dr.teams]]) {
    const there = has(kind);
    for (const value of [...set]) if (!there.has(value)) set.delete(value);
  }
}
function drModelName(model) { return model || "No cab of ours"; }
function drChips() {
  const choices = _dr.report.choices;
  const chip = (set, kind, value, label, note) =>
    `<button type="button" class="mis-chip${set.has(value) ? " on" : ""}" ${onAttr("drPick", kind, value)}`
    + ` aria-pressed="${set.has(value)}">${hrEsc(label)}${note ? `<b>${hrEsc(note)}</b>` : ""}</button>`;
  const all = (set, kind) => `<button type="button" class="mis-chip${set.size ? "" : " on"}" ${onAttr("drPick", kind, "")}>All</button>`;
  $("#drClients").innerHTML = all(_dr.clients, "clients")
    + choices.clients.map(([name, money]) => chip(_dr.clients, "clients", name, name || "No client", hrMoney(Math.round(money)))).join("");
  $("#drModels").innerHTML = all(_dr.models, "models")
    + choices.models.map(([name, money]) => chip(_dr.models, "models", name, drModelName(name), hrMoney(Math.round(money)))).join("");
  $("#drTeams").innerHTML = all(_dr.teams, "teams")
    + choices.teams.map(([name, drivers]) => chip(_dr.teams, "teams", name, name || "No team", String(drivers))).join("");
  $("#drClearPicks").hidden = !(_dr.clients.size || _dr.models.size || _dr.teams.size);
}
function drPick(kind, value) {
  const set = _dr[kind];
  if (!value) set.clear(); else if (set.has(value)) set.delete(value); else set.add(value);
  drChips();
  drRender();
}
function drClearPicks() {
  _dr.clients.clear(); _dr.models.clear(); _dr.teams.clear();
  drChips();
  drRender();
}

// The rows the chips let through, with only the picked clients' and models' money on them. This is the
// server's own rule (_narrowed in eee_taxi_revenue_report.py); the keys it drops come with the report.
function drNarrow(rows) {
  const { clients, models, teams } = _dr, keys = _dr.report.narrow_keys;
  if (!clients.size && !models.size && !teams.size) return rows;
  const platforms = new Set(keys.platforms), out = [];
  for (const row of rows) {
    if (teams.size && !teams.has(row.team)) continue;
    const kept = row.splits.filter(one => (!clients.size || clients.has(one[0])) && (!models.size || models.has(one[1])));
    if (!kept.length) continue;
    if (kept.length === row.splits.length) { out.push(row); continue; }
    const names = new Set(kept.map(one => one[0])), corp = kept.filter(one => !platforms.has(one[0]));
    const made = { ...row, splits: kept,
      corporate_revenue: corp.reduce((total, one) => total + one[2], 0),
      corporate_trips: corp.reduce((total, one) => total + one[3], 0),
      corporate_hour: corp.reduce((total, one) => total + one[4], 0) };
    if (!names.has(keys.uber_name)) for (const key of keys.uber) made[key] = 0;
    if (!names.has(keys.rapido_name)) for (const key of keys.rapido) made[key] = 0;
    made.total_hours = made.rapido_hours + made.hours_online + made.corporate_hour;
    made.total_revenue = made.rapido_earning + made.uber_earning + made.corporate_revenue;
    made.eph = made.total_hours ? made.total_revenue / made.total_hours : 0;
    out.push(made);
  }
  return out;
}

// What a driver's day was credited for taking the cab to the workshop: his revenue, and no income of the company's.
function drMaintenance(row) { return row.splits.reduce((sum, one) => sum + (one[0] === "Maintenance" ? one[2] : 0), 0); }
// The totals of whatever is shown, in the shape the server sends for the whole period.
function drTotals(rows) {
  const sum = key => rows.reduce((total, row) => total + (row[key] || 0), 0);
  const days = { uber: new Set(), rapido: new Set() };
  for (const row of rows) {
    if (row.uber_earning) days.uber.add(row.date);
    if (row.rapido_earning) days.rapido.add(row.date);
  }
  const totals = { rapido_earning: sum("rapido_earning"), uber_earning: sum("uber_earning"),
                   corporate_revenue: sum("corporate_revenue"), total_revenue: sum("total_revenue"),
                   total_hours: sum("total_hours"), corporate_trips: sum("corporate_trips") };
  return { ...totals, maintenance: rows.reduce((total, row) => total + drMaintenance(row), 0), eph: totals.total_hours ? totals.total_revenue / totals.total_hours : 0,
           drivers: new Set(rows.map(row => row.driver_key)).size,
           uber_days: days.uber.size, rapido_days: days.rapido.size,
           no_code: rows.filter(row => !row.driver_code).length };
}

// "December 2026", "1 Dec - 19 Dec 2026", or the chip's own word when one is on.
function drPeriodText() {
  const report = _dr.report;
  if (!report) return "";
  const chip = DR_PERIODS.find(one => one[0] === drActivePeriod());
  if (chip && ["today", "yesterday"].includes(chip[0])) return chip[1];
  if (report.from === report.to) return hrDayText(report.from);
  if (report.from === drMonthStart(report.from)
      && (report.to === drMonthEnd(report.from) || report.to === hrToday())) return ueMonthText(report.from.slice(0, 7));
  return `${hrDayText(report.from)} - ${hrDayText(report.to)}`;
}

// A driver's month: the days added up; a rate is worked out again from the month's own totals.
function drByDriver(rows) {
  const drivers = new Map();
  for (const row of rows) {
    if (!drivers.has(row.driver_key)) drivers.set(row.driver_key, { ...row, days: 0, ...Object.fromEntries(Object.keys(row).filter(key => typeof row[key] === "number").map(key => [key, 0])) });
    const total = drivers.get(row.driver_key);
    total.days += 1;
    for (const key of Object.keys(row)) if (typeof row[key] === "number" && !DR_RATES.includes(key)) total[key] += row[key];
  }
  return [...drivers.values()].map(total => ({ ...total, date: "",
    earnings_per_hour: total.hours_online ? total.uber_earning / total.hours_online : 0,
    trips_per_hour: total.hours_online ? total.trips_taken / total.hours_online : 0,
    confirmation_rate: null, cancellation_rate: null, eph: total.total_hours ? total.total_revenue / total.total_hours : 0,
  })).sort((a, b) => b.total_revenue - a.total_revenue);
}

// The sheet's columns are the server's own (the ops team's workbook). A day by day and a driver by driver sheet are two
// tables, each with the filters, the sort and the columns its reader left it with; the first column of the second is
// how many days, and not a date.
const DR_SHEETS = { dr: { filters: {}, sort: null }, drd: { filters: {}, sort: null } };
function drSheet() { return $("#drView").value === "driver" ? "drd" : "dr"; }
function drColumns() { if (_dr.report) hrColumnsOpen(drSheet()); }
function drTables() {
  if (FILTER_TABLES.dr) return;
  const blank = '<span class="ch-no">0</span>';
  const column = ([key, label]) => {
    if (key === "date") return { key, name: label, dates: true, cls: "ch-when", text: dayText, values: row => [row.date] };
    if (DR_TEXT.includes(key)) return { key, name: label, cls: key === "driver_name" ? "dr-name" : "", values: row => [row[key]] };
    const rate = DR_RATES.includes(key), none = DR_EMPTY.includes(key);
    return { key, name: label, number: true, text: value => ueNum(Number(value)), cls: key === "total_revenue" ? "dr-strong" : "",
      values: row => [none ? null : row[key]], cell: row => (none || row[key] == null ? "" : row[key] ? ueNum(row[key]) : blank),
      foot: none || (rate && key !== "eph") ? "" : key === "eph" ? drFootEph : "sum" };
  };
  const day = _dr.report.columns.map(column);
  const driver = [{ key: "days", name: "Days", number: true, foot: "sum", values: row => [row.days] }, ...day.filter(col => col.key !== "date")];
  for (const [name, columns] of [["dr", day], ["drd", driver]]) {
    filterTable({ name, state: DR_SHEETS[name], columns, searched: drSearched, render: drRender, head: "#drHead", clear: "#drClear",
      search: "#drSearch", ready: () => !!_dr.report });
  }
  filterListen();
}
// The period's own earnings an hour, and never the sum of the days'.
function drFootEph(rows) {
  const hours = rows.reduce((sum, row) => sum + row.total_hours, 0);
  return hours ? `<b>${ueNum(rows.reduce((sum, row) => sum + row.total_revenue, 0) / hours)}</b>` : "";
}
function drSearched() {
  const q = $("#drSearch").value.trim().toLowerCase();
  return _dr.sheet.filter(row => !q || [row.driver_name, row.driver_code, row.driver_phone, row.date].some(text => String(text || "").toLowerCase().includes(q)));
}

function drPicked() { return _dr.clients.size || _dr.models.size || _dr.teams.size; }
function drPickedText() {
  const parts = [];
  for (const [label, set, name] of [["Client", _dr.clients, one => one || "No client"],
                                    ["Model", _dr.models, drModelName], ["Team", _dr.teams, one => one || "No team"]]) {
    if (set.size) parts.push(`${label}: ${[...set].map(name).join(", ")}`);
  }
  return parts.join(" · ");
}

function drRender() {
  const report = _dr.report;
  if (!report) return;
  // The chips narrow here, once; the cards, the chart, the sheet and the Excel all read the same rows.
  const kept = drNarrow(report.rows), totals = drTotals(kept);
  _dr.sheet = drSheet() === "drd" ? drByDriver(kept) : kept;
  drOverview(kept, totals);
  const notes = [`${totals.drivers} drivers. Uber data for ${totals.uber_days} days and Rapido for ${totals.rapido_days} days of ${drPeriodText()}.`];
  if (drPicked()) notes.push(`Narrowed to ${drPickedText()}; a client picked shows that client's money alone.`);
  if (report.hired_left_out.trips) notes.push(`${report.hired_left_out.trips} hired-cab trips (${hrMoney(Math.round(report.hired_left_out.fare))}) are left out: their driver is not ours.`);
  if (totals.no_code) notes.push(`${totals.no_code} rows have no Driver Code: the driver is not in the driver master.`);
  $("#drAbout").textContent = notes.join(" ");
  pgRender({ name: drSheet(), body: "#drBody", table: "#drRows", foot: "#drFoot", count: "#drCount", noun: "rows", size: 100, scope: drSheet(),
    key: row => `${row.driver_key} ${row.date}`, rows: drSearched, total: () => _dr.sheet.length,
    empty: _dr.sheet.length ? "Nothing matches the filters." : drPicked() ? "Nothing matches these chips." : "No trips or earnings in this period." });
}

// ---- Overview: the month at a glance (the user, 19 Dec 2026: "Make complete dashboard") ----

const DR_LOW_EPH = 200;      // the Day report's own red line for earnings an hour
const DR_TOP = 10;

// Everything here is worked out from the report already fetched: the dashboard costs no second request.
function drOverview(rows, totals) {
  const drivers = drByDriver(rows);
  const ran = drivers.filter(driver => driver.total_revenue > 0);
  const eph = totals.total_hours ? totals.total_revenue / totals.total_hours : 0;
  const share = part => (totals.total_revenue ? `${Math.round((part / totals.total_revenue) * 100)}% of the period` : "");

  pgCards("#drSums", [
    { key: "revenue", tone: "lead", label: "Total revenue", value: hrMoney(Math.round(totals.total_revenue)),
      note: `${drPeriodText()} · ${ran.length} drivers earned` },
    { key: "corp", label: "Corporate", value: hrMoney(Math.round(totals.corporate_revenue)),
      note: `${share(totals.corporate_revenue)} · ${ueNum(totals.corporate_trips, 0)} trips` },
    { key: "uber", label: "Uber", value: hrMoney(Math.round(totals.uber_earning)), note: share(totals.uber_earning) },
    { key: "rapido", label: "Rapido", value: hrMoney(Math.round(totals.rapido_earning)), note: share(totals.rapido_earning) },
    { key: "hours", label: "Hours", value: ueNum(totals.total_hours, 0), note: "Online and on corporate trips" },
    { key: "eph", label: "Earnings an hour", value: hrMoney(Math.round(eph)),
      note: eph >= DR_LOW_EPH ? "Over the line" : `Under ${hrMoney(DR_LOW_EPH)}`, tone: eph >= DR_LOW_EPH ? "ok" : "bad" },
    ...(totals.maintenance ? [{ key: "upkeep", label: "Maintenance runs", value: hrMoney(Math.round(totals.maintenance)),
      note: "In the drivers' total, not company income" }] : []),
  ]);

  drChart(rows);
  pgBreakdown("#drStreams", { money: true, items: [
    { key: "corp", label: "Corporate", value: Math.round(totals.corporate_revenue), note: share(totals.corporate_revenue) },
    { key: "uber", label: "Uber", value: Math.round(totals.uber_earning),
      note: `${totals.uber_days} day${totals.uber_days === 1 ? "" : "s"} of data` },
    { key: "rapido", label: "Rapido", value: Math.round(totals.rapido_earning),
      note: `${totals.rapido_days} day${totals.rapido_days === 1 ? "" : "s"} of data` },
  ] });

  drTop(ran);
  drWatch(drivers, ran);
  $("#drSub").textContent = `${drPeriodText()} · ${hrMoney(Math.round(totals.total_revenue))} · `
    + `${ran.length} of ${totals.drivers} drivers earned · ${hrMoney(Math.round(eph))} an hour`
    + (drPicked() ? ` · ${drPickedText()}` : "");
}

// Day by day: a bar a day, so a quiet day is a gap and not a missing bar; a bar a month once the period is over two.
function drChart(rows) {
  const byDay = new Map();
  for (const row of rows) byDay.set(row.date, (byDay.get(row.date) || 0) + row.total_revenue);
  const days = [];
  for (let when = new Date(_dr.report.from + "T00:00:00Z"); when <= new Date(_dr.report.to + "T00:00:00Z");
       when.setUTCDate(when.getUTCDate() + 1)) {
    const iso = when.toISOString().slice(0, 10);
    days.push([iso, Math.round(byDay.get(iso) || 0)]);
  }
  if (!days.length) { $("#drBars").innerHTML = ""; $("#drChartFoot").textContent = "No day in this period yet."; return; }
  const months = new Map();
  for (const [iso, sum] of days) months.set(iso.slice(0, 7), (months.get(iso.slice(0, 7)) || 0) + sum);
  const daily = days.length <= 62, bars = daily ? days : [...months], words = when => (daily ? hrDayText(when) : ueMonthText(when));
  $("#drChartCard h3").textContent = daily ? "Revenue, day by day" : "Revenue, month by month";
  const top = Math.max(...bars.map(one => one[1]), 1), tallest = bars.findIndex(one => one[1] === top);
  const best = days.reduce((high, one) => (one[1] > high[1] ? one : high), days[0]);
  const earning = days.filter(one => one[1] > 0);
  const average = earning.length ? earning.reduce((sum, one) => sum + one[1], 0) / earning.length : 0;
  $("#drBars").className = `dash-bars${daily ? " daily" : ""}${bars.length > 31 ? " many" : ""}`;
  $("#drBars").innerHTML = bars.map((one, at) =>
    `<div style="height:${Math.max(1, Math.round((one[1] / top) * 100))}%"${at === tallest ? ' class="best"' : ""} data-d="${daily ? Number(one[0].slice(8, 10)) : hrEsc(monthText(one[0]))}"
      title="${hrEsc(words(one[0]))}: ${hrEsc(hrMoney(one[1]))}"></div>`).join("")
    + (daily && average ? `<i style="bottom:${Math.round((average / top) * 100)}%"></i>` : "");
  $("#drChartFoot").innerHTML = `<span>Best day <b>${hrEsc(hrDayText(best[0]))} · ${hrEsc(hrMoney(best[1]))}</b></span>`
    + `<span>Average of the ${earning.length} days with revenue <b>${hrEsc(hrMoney(Math.round(average)))}</b></span>`;
}

// Who earned what: the best of the month, with the whole list one click away under Data.
function drTop(ran) {
  const top = ran.slice(0, DR_TOP);
  $("#drTopTable").innerHTML = top.length
    ? `<thead><tr><th>Driver</th><th class="r">Days</th><th class="r">Revenue</th><th class="r">Hours</th><th class="r">An hour</th></tr></thead>`
      + `<tbody>${top.map(driver => `<tr><td><b>${hrEsc(driver.driver_name)}</b></td>
          <td class="r">${driver.days}</td><td class="r">${hrEsc(hrMoney(Math.round(driver.total_revenue)))}</td>
          <td class="r">${ueNum(driver.total_hours, 0)}</td>
          <td class="r${driver.eph < DR_LOW_EPH ? " dr-low" : ""}">${hrEsc(hrMoney(Math.round(driver.eph)))}</td></tr>`).join("")}</tbody>`
    : '<tbody><tr><td class="hr-empty">Nobody earned in this period yet.</td></tr></tbody>';
}

// Drivers to look at: who is earning least for the hours they are out, and who is out with nothing to show.
function drWatch(drivers, ran) {
  const low = ran.filter(driver => driver.total_hours >= 8 && driver.eph < DR_LOW_EPH)
    .sort((a, b) => a.eph - b.eph).slice(0, 8);
  const idle = drivers.filter(driver => driver.total_hours >= 8 && driver.total_revenue <= 0);
  const rows = [
    ...low.map(driver => ({ tone: "amber", t: driver.driver_name, s: `${ueNum(driver.total_hours, 0)} hours · ${hrMoney(Math.round(driver.total_revenue))}`,
                            n: hrMoney(Math.round(driver.eph)) })),
    ...idle.slice(0, 4).map(driver => ({ tone: "red", t: driver.driver_name, s: `${ueNum(driver.total_hours, 0)} hours, nothing earned`, n: "–" })),
  ];
  $("#drWatchSub").textContent = rows.length
    ? `Under ${hrMoney(DR_LOW_EPH)} an hour, with 8 hours or more in the period`
    : `Nobody is under ${hrMoney(DR_LOW_EPH)} an hour`;
  $("#drWatch").innerHTML = rows.length
    ? rows.map(one => `<div class="dash-row ${one.tone}"><i></i><span class="t">${hrEsc(one.t)}<small>${hrEsc(one.s)}</small></span><b>${hrEsc(one.n)}</b></div>`).join("")
    : '<p class="dash-none">Every driver with hours in this period is over the line.</p>';
}

async function drDownload(button) {
  if (!_dr.report) return;
  button.disabled = true;
  drSay("");
  try {
    const resp = await fetch(`${UE_API}/report/export?${drQuery()}`, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      throw new Error(body.detail || "The Excel could not be made.");
    }
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await resp.blob());
    link.download = `Driver_Revenue_${_dr.report.from}_${_dr.report.to}.xlsx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 4000);
  } catch (error) { drSay(error.message); }
  finally { button.disabled = false; }
}
