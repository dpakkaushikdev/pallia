// EEE-Taxi -> Driver Revenue: the month's report, in the columns of the ops team's revenue workbook. All of it is
// read from the MIS, where Uber and Rapido have one row for a driver's day (see eee_mis.js).
// Uses $, api, authToken from index.html and hrEsc, hrMoney, hrToday, hrDayText from the salary script.

const UE_API = "/api/eee-taxi/revenue";
const _dr = { report: null, started: false };

function ueLoader(pane) {   // the same waiting cab as the other pages, copied without its ids
  const box = $(`${pane} .mis-tablebox`) || $(`${pane} .pg-body`), source = $("#chPane .mis-loader");
  if (!box || !source) return;
  const loader = source.cloneNode(true);
  loader.querySelectorAll("[id]").forEach(node => { node.removeAttribute("id"); node.textContent = "Getting the data…"; });
  box.appendChild(loader);
}

function ueNum(value, digits = 2) { return Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: digits }); }
function ueMonthText(month) { return hrDayText(month + "-01").replace(/^1 /, ""); }

// ---- Driver Revenue: the month's report ----

const DR_TEXT = ["date", "driver_name", "driver_phone", "driver_code", "updated_by"];
const DR_EMPTY = ["bench", "ot", "bench_hour", "truein_hours", "ot_after"];
const DR_RATES = ["earnings_per_hour", "trips_per_hour", "confirmation_rate", "cancellation_rate", "eph"];   // not added up over days

function drInit() {
  if (_dr.started) return;
  _dr.started = true;
  $("#drMonth").value = hrToday().slice(0, 7);
  $("#drMonth").max = hrToday().slice(0, 7);
  // Overview is the month at a glance; Data is the ops team's own sheet, which the Excel copies.
  pgTabs({ key: "dr", nav: "#drTabs", start: "overview",
           views: { overview: "#drOverview", data: "#drData" },
           labels: { overview: "Overview", data: "Data" } });
  ueLoader("#drPane");
  drLoad();
}

function drSay(text) { $("#drMessage").textContent = text || ""; }

async function drLoad() {
  const month = $("#drMonth").value;
  if (!month) { drSay("Pick a month."); return; }
  $("#drPane").classList.add("mis-loading");
  try {
    _dr.report = await api(`${UE_API}/report?month=${month}`);
    _dr.month = month;
    drRender();
    drSay("");
  } catch (error) { drSay(error.message); }
  finally { $("#drPane").classList.remove("mis-loading"); }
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
  return [...drivers.values()].map(total => ({ ...total, date: `${total.days} days`,
    earnings_per_hour: total.hours_online ? total.uber_earning / total.hours_online : 0,
    trips_per_hour: total.hours_online ? total.trips_taken / total.hours_online : 0,
    confirmation_rate: null, cancellation_rate: null, eph: total.total_hours ? total.total_revenue / total.total_hours : 0,
  })).sort((a, b) => b.total_revenue - a.total_revenue);
}

function drCell(row, key) {
  const value = row[key];
  if (key === "date") return `<td class="ch-when">${/^\d{4}-/.test(value) ? hrEsc(hrDayText(value)) : hrEsc(value)}</td>`;
  if (key === "driver_name") return `<td><b>${hrEsc(value)}</b></td>`;
  if (DR_TEXT.includes(key)) return `<td>${hrEsc(value)}</td>`;
  if (DR_EMPTY.includes(key) || value == null) return '<td class="num"></td>';
  return `<td class="num${key === "total_revenue" ? " dr-strong" : ""}">${value ? ueNum(value) : '<span class="ch-no">0</span>'}</td>`;
}

function drRender() {
  const report = _dr.report, totals = report.totals, byDriver = $("#drView").value === "driver";
  const q = $("#drSearch").value.trim().toLowerCase();
  const all = byDriver ? drByDriver(report.rows) : report.rows;
  const rows = all.filter(row => !q || [row.driver_name, row.driver_code, row.driver_phone, row.date].some(text => String(text).toLowerCase().includes(q)));
  // The cards add up the rows the search shows, so a driver searched for has his own totals.
  const sum = key => rows.reduce((total, row) => total + (row[key] || 0), 0);
  const shown = { total_revenue: sum("total_revenue"), corporate_revenue: sum("corporate_revenue"), uber_earning: sum("uber_earning"),
                  rapido_earning: sum("rapido_earning"), total_hours: sum("total_hours") };
  const eph = shown.total_hours ? shown.total_revenue / shown.total_hours : 0;
  drOverview();
  const notes = [`${totals.drivers} drivers. Uber data for ${totals.uber_days} days and Rapido for ${totals.rapido_days} days of ${ueMonthText(_dr.month)}.`];
  if (report.hired_left_out.trips) notes.push(`${report.hired_left_out.trips} hired-cab trips (${hrMoney(Math.round(report.hired_left_out.fare))}) are left out: their driver is not ours.`);
  if (totals.no_code) notes.push(`${totals.no_code} rows have no Driver Code: the driver is not in the driver master.`);
  $("#drAbout").textContent = notes.join(" ");
  $("#drCount").textContent = `${rows.length} of ${all.length} rows`;
  $("#drHead").innerHTML = "<tr>" + report.columns.map(([key, label]) => `<th class="${DR_TEXT.includes(key) ? "" : "num"}">${hrEsc(byDriver && key === "date" ? "Days" : label)}</th>`).join("") + "</tr>";
  $("#drRows").innerHTML = rows.slice(0, 2500).map(row => `<tr>${report.columns.map(([key]) => drCell(row, key)).join("")}</tr>`).join("")
    || `<tr><td colspan="${report.columns.length}" class="hr-empty">${all.length ? "Nothing matches the search." : "No trips or earnings for this month."}</td></tr>`;
}

// ---- Overview: the month at a glance (the user, 19 Dec 2026: "Make complete dashboard") ----

const DR_LOW_EPH = 200;      // the Day report's own red line for earnings an hour
const DR_TOP = 10;

// Everything here is worked out from the report already fetched: the dashboard costs no second request.
function drOverview() {
  const report = _dr.report, rows = report.rows, totals = report.totals;
  const drivers = drByDriver(rows);
  const ran = drivers.filter(driver => driver.total_revenue > 0);
  const eph = totals.total_hours ? totals.total_revenue / totals.total_hours : 0;
  const share = part => (totals.total_revenue ? `${Math.round((part / totals.total_revenue) * 100)}% of the month` : "");

  pgCards("#drSums", [
    { key: "revenue", tone: "lead", label: "Total revenue", value: hrMoney(Math.round(totals.total_revenue)),
      note: `${ueMonthText(_dr.month)} · ${ran.length} drivers earned` },
    { key: "corp", label: "Corporate", value: hrMoney(Math.round(totals.corporate_revenue)),
      note: `${share(totals.corporate_revenue)} · ${ueNum(totals.corporate_trips, 0)} trips` },
    { key: "uber", label: "Uber", value: hrMoney(Math.round(totals.uber_earning)), note: share(totals.uber_earning) },
    { key: "rapido", label: "Rapido", value: hrMoney(Math.round(totals.rapido_earning)), note: share(totals.rapido_earning) },
    { key: "hours", label: "Hours", value: ueNum(totals.total_hours, 0), note: "Online and on corporate trips" },
    { key: "eph", label: "Earnings an hour", value: hrMoney(Math.round(eph)),
      note: eph >= DR_LOW_EPH ? "Over the line" : `Under ${hrMoney(DR_LOW_EPH)}`, tone: eph >= DR_LOW_EPH ? "ok" : "bad" },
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
  $("#drSub").textContent = `${ueMonthText(_dr.month)} · ${hrMoney(Math.round(totals.total_revenue))} · `
    + `${ran.length} of ${totals.drivers} drivers earned · ${hrMoney(Math.round(eph))} an hour`;
}

// Day by day: a bar a day of the month so far, so a quiet day is a gap and not a missing bar.
function drChart(rows) {
  const byDay = new Map();
  for (const row of rows) byDay.set(row.date, (byDay.get(row.date) || 0) + row.total_revenue);
  const days = [];
  for (let when = new Date(_dr.report.from + "T00:00:00Z"); when <= new Date(_dr.report.to + "T00:00:00Z");
       when.setUTCDate(when.getUTCDate() + 1)) {
    const iso = when.toISOString().slice(0, 10);
    days.push([iso, Math.round(byDay.get(iso) || 0)]);
  }
  if (!days.length) { $("#drBars").innerHTML = ""; $("#drChartFoot").textContent = "No day in this month yet."; return; }
  const top = Math.max(...days.map(one => one[1]), 1);
  const best = days.reduce((high, one) => (one[1] > high[1] ? one : high), days[0]);
  const earning = days.filter(one => one[1] > 0);
  const average = earning.length ? earning.reduce((sum, one) => sum + one[1], 0) / earning.length : 0;
  $("#drBars").innerHTML = days.map(one =>
    `<div style="height:${Math.max(3, Math.round((one[1] / top) * 100))}%" data-d="${Number(one[0].slice(8, 10))}"
      title="${hrEsc(hrDayText(one[0]))}: ${hrEsc(hrMoney(one[1]))}"></div>`).join("");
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
    : '<tbody><tr><td class="hr-empty">Nobody earned this month yet.</td></tr></tbody>';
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
    ? `Under ${hrMoney(DR_LOW_EPH)} an hour, with 8 hours or more in the month`
    : `Nobody is under ${hrMoney(DR_LOW_EPH)} an hour`;
  $("#drWatch").innerHTML = rows.length
    ? rows.map(one => `<div class="dash-row ${one.tone}"><i></i><span class="t">${hrEsc(one.t)}<small>${hrEsc(one.s)}</small></span><b>${hrEsc(one.n)}</b></div>`).join("")
    : '<p class="dash-none">Every driver with hours this month is over the line.</p>';
}

async function drDownload(button) {
  if (!_dr.report) return;
  button.disabled = true;
  drSay("");
  try {
    const resp = await fetch(`${UE_API}/report/export?month=${_dr.month}`, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      throw new Error(body.detail || "The Excel could not be made.");
    }
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await resp.blob());
    link.download = `Driver_Revenue_${_dr.month}.xlsx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 4000);
  } catch (error) { drSay(error.message); }
  finally { button.disabled = false; }
}
