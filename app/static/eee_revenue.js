// EEE-Taxi -> Driver Revenue: the month's report, in the columns of the ops team's revenue workbook. All of it is
// read from the MIS, where Uber and Rapido have one row for a driver's day (see eee_mis.js).
// Uses $, api, authToken from index.html and hrEsc, hrMoney, hrToday, hrDayText from the salary script.

const UE_API = "/api/eee-taxi/revenue";
const _dr = { report: null, started: false };

function ueLoader(pane) {   // the same waiting cab as the other pages, copied without its ids
  const box = $(`${pane} .mis-tablebox`), loader = $("#chPane .mis-loader").cloneNode(true);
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
  const of = q ? `<small class="hr-sub">for the search: ${new Set(rows.map(row => row.driver_key)).size} of ${totals.drivers} drivers</small>` : "";
  $("#drSums").innerHTML = [
    ["Total revenue", hrMoney(Math.round(shown.total_revenue)), of], ["Corporate (MIS)", hrMoney(Math.round(shown.corporate_revenue))],
    ["Uber", hrMoney(Math.round(shown.uber_earning))], ["Rapido", hrMoney(Math.round(shown.rapido_earning))],
    ["Total hours", ueNum(shown.total_hours, 0)], ["Revenue an hour (EPH)", hrMoney(Math.round(eph))],
  ].map(([label, value, note = ""]) => `<div class="hr-sum"><span>${label}</span><b>${value}</b>${note}</div>`).join("");
  const notes = [`${totals.drivers} drivers. Uber data for ${totals.uber_days} days and Rapido for ${totals.rapido_days} days of ${ueMonthText(_dr.month)}.`];
  if (report.hired_left_out.trips) notes.push(`${report.hired_left_out.trips} hired-cab trips (${hrMoney(Math.round(report.hired_left_out.fare))}) are left out: their driver is not ours.`);
  if (totals.no_code) notes.push(`${totals.no_code} rows have no Driver Code: the driver is not in the driver master.`);
  $("#drAbout").textContent = notes.join(" ");
  $("#drCount").textContent = `${rows.length} of ${all.length} rows`;
  $("#drHead").innerHTML = "<tr>" + report.columns.map(([key, label]) => `<th class="${DR_TEXT.includes(key) ? "" : "num"}">${hrEsc(byDriver && key === "date" ? "Days" : label)}</th>`).join("") + "</tr>";
  $("#drRows").innerHTML = rows.slice(0, 2500).map(row => `<tr>${report.columns.map(([key]) => drCell(row, key)).join("")}</tr>`).join("")
    || `<tr><td colspan="${report.columns.length}" class="hr-empty">${all.length ? "Nothing matches the search." : "No trips or earnings for this month."}</td></tr>`;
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
