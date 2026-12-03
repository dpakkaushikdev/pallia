// EEE-Taxi -> Uber & Rapido (what drivers earned on the two platforms, day by day) and -> Driver Revenue (the
// month's report: Uber, Rapido and the MIS together, in the columns of the ops team's revenue workbook).
// Uber comes from its "driver performance" file, checked first and added on confirming; Rapido is typed in.
// Uses $, api, authToken from index.html and hrEsc, hrMoney, hrToday, hrDayText from the salary script.

const UE_API = "/api/eee-taxi/revenue";
const UE_NAMES = { uber: "Uber", rapido: "Rapido" };
// editing: the row in the form (null for a new entry). file: Uber's file checked and waiting to be added.
const _ue = { rows: [], drivers: [], started: false, editing: null, file: null };
const _dr = { report: null, started: false };

function ueLoader(pane) {   // the same waiting cab as the other pages, copied without its ids
  const box = $(`${pane} .mis-tablebox`), loader = $("#chPane .mis-loader").cloneNode(true);
  loader.querySelectorAll("[id]").forEach(node => { node.removeAttribute("id"); node.textContent = "Getting the data…"; });
  box.appendChild(loader);
}

function ueNum(value, digits = 2) { return Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: digits }); }
function ueMonthText(month) { return hrDayText(month + "-01").replace(/^1 /, ""); }

// ---- Uber & Rapido: the entries of a month ----

function ueInit() {
  if (_ue.started) return;
  _ue.started = true;
  $("#ueMonth").value = hrToday().slice(0, 7);
  $("#ueMonth").max = hrToday().slice(0, 7);
  ueLoader("#uePane");
  $("#ueModal").addEventListener("input", () => { $("#ueFormMessage").textContent = ""; });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && (!$("#ueModal").classList.contains("hidden") || !$("#ueUploadModal").classList.contains("hidden"))) ueClose();
  });
  ueLoad();
}

function ueSay(text) { $("#ueMessage").textContent = text || ""; }

async function ueLoad() {
  const month = $("#ueMonth").value;
  if (!month) { ueSay("Pick a month."); return; }
  $("#uePane").classList.add("mis-loading");
  try {
    const body = await api(`${UE_API}/earnings?month=${month}`);
    _ue.rows = body.rows;
    _ue.drivers = body.drivers;
    $("#ueDrivers").innerHTML = body.drivers.map(driver => `<option value="${hrEsc(ueDriverText(driver))}"></option>`).join("");
    ueRender();
    ueSay("");
  } catch (error) { ueSay(error.message); }
  finally { $("#uePane").classList.remove("mis-loading"); }
}

function ueDriverText(driver) { return `${driver.name} (${driver.id})`; }

function ueShown() {
  const q = $("#ueSearch").value.trim().toLowerCase(), platform = $("#uePlatform").value;
  return _ue.rows.filter(row => (!platform || row.platform === platform)
    && (!q || [row.driver_name, row.driver_id, row.driver_phone, row.day].some(text => text.toLowerCase().includes(q))));
}

function ueHours(hours) {   // 3.27 -> "3h 16m"
  const minutes = Math.round(hours * 60);
  return minutes ? `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m` : "–";
}

function ueRow(row) {
  const source = { upload: "Uber's file", workbook: "Revenue workbook", manual: "Typed in" }[row.source] || row.source;
  return `<tr class="${row.driver_id ? "" : "hr-flag"}">
    <td class="ch-when">${hrEsc(hrDayText(row.day))}</td>
    <td><span class="ue-tag ue-${row.platform}">${UE_NAMES[row.platform] || hrEsc(row.platform)}</span></td>
    <td><b>${hrEsc(row.driver_name || "Not named")}</b><span class="hr-sub">${hrEsc(row.driver_id || "not in the driver master")}${row.driver_phone ? " · " + hrEsc(row.driver_phone) : ""}</span></td>
    <td class="num"><b>${hrMoney(row.earnings)}</b></td>
    <td class="num">${ueHours(row.hours)}</td>
    <td class="num">${row.trips == null ? "–" : row.trips}</td>
    <td>${hrEsc(source)}<span class="hr-sub">${hrEsc(row.updated_by)}</span></td>
    <td><button type="button" class="btn secondary xs" onclick="ueOpen(this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Edit ${hrEsc(row.driver_name)} on ${hrEsc(row.day)}">Edit</button></td>
  </tr>`;
}

function ueRender() {
  const rows = ueShown(), sum = platform => _ue.rows.filter(row => row.platform === platform).reduce((total, row) => total + row.earnings, 0);
  const days = platform => new Set(_ue.rows.filter(row => row.platform === platform).map(row => row.day)).size;
  const unplaced = _ue.rows.filter(row => !row.driver_id).length;
  $("#ueSums").innerHTML = [
    ["Uber, " + ueMonthText($("#ueMonth").value), hrMoney(Math.round(sum("uber")))], ["Days with Uber data", days("uber")],
    ["Rapido", hrMoney(Math.round(sum("rapido")))], ["Days with Rapido data", days("rapido")],
    ["Driver not in the master", unplaced],
  ].map(([label, value]) => `<div class="hr-sum"><span>${label}</span><b>${value}</b></div>`).join("");
  $("#ueCount").textContent = `${rows.length} of ${_ue.rows.length} entries`;
  $("#ueRows").innerHTML = rows.slice(0, 1500).map(ueRow).join("")
    || `<tr><td colspan="8" class="hr-empty">${_ue.rows.length ? "Nothing matches the search." : "Nothing entered for this month yet. Upload Uber's file or add Rapido."}</td></tr>`;
}

// ---- the form: Rapido from its portal (and Uber by hand, should a file be missing) ----

function ueOpen(id) {
  const row = id ? _ue.rows.find(found => found.id === id) : null;
  _ue.editing = row;
  const driver = row && _ue.drivers.find(found => found.id === row.driver_id), minutes = Math.round((row ? row.hours : 0) * 60);
  $("#ueModalTitle").textContent = row ? "Change entry" : "Add Rapido earnings";
  $("#uePlatformIn").value = row ? row.platform : "rapido";
  $("#ueDay").value = row ? row.day : hrToday();
  $("#ueDay").max = hrToday();
  $("#ueDriver").value = driver ? ueDriverText(driver) : "";
  $("#ueEarnings").value = row ? row.earnings : "";
  $("#ueTrips").value = row && row.trips != null ? row.trips : "";
  $("#ueHoursIn").value = row ? Math.floor(minutes / 60) : "";
  $("#ueMinutesIn").value = row ? minutes % 60 : "";
  $("#ueFormMessage").textContent = row && !row.driver_id ? `"${row.driver_name}" is not in the driver master: pick who it is to change this entry.` : "";
  $("#ueDelete").classList.toggle("hidden", !row);
  $("#ueModal").classList.remove("hidden");
  $(row ? "#ueEarnings" : "#ueDriver").focus();
}

function ueClose() {
  $("#ueModal").classList.add("hidden");
  $("#ueUploadModal").classList.add("hidden");
  _ue.editing = null;
  _ue.file = null;
}

async function ueSave() {
  const say = text => { $("#ueFormMessage").textContent = text || ""; };
  let body;
  try {
    const typed = $("#ueDriver").value.trim();
    const driver = _ue.drivers.find(found => ueDriverText(found) === typed || found.id.toLowerCase() === typed.toLowerCase());
    if (!driver) throw new Error("Pick the driver from the list: drivers come from the driver master.");
    const hours = Number($("#ueHoursIn").value || 0), minutes = Number($("#ueMinutesIn").value || 0), trips = $("#ueTrips").value;
    if (!$("#ueDay").value) throw new Error("Enter the date.");
    if ($("#ueEarnings").value === "" || Number($("#ueEarnings").value) < 0) throw new Error("Enter the earnings.");
    if (!Number.isInteger(hours) || !Number.isInteger(minutes) || hours < 0 || minutes < 0 || minutes > 59 || hours * 60 + minutes > 1440)
      throw new Error("Login time is hours and minutes, at most 24 hours.");
    if (trips !== "" && (!Number.isInteger(Number(trips)) || Number(trips) < 0)) throw new Error("Trips completed is a whole number.");
    body = { platform: $("#uePlatformIn").value, day: $("#ueDay").value, driver_id: driver.id, earnings: Number($("#ueEarnings").value),
      hours: Math.round((hours + minutes / 60) * 100) / 100, trips: trips === "" ? null : Number(trips) };
  } catch (error) { say(error.message); return; }
  $("#ueSaveBtn").disabled = true;
  try {
    const row = _ue.editing;
    await api(row ? `${UE_API}/earnings/${row.id}` : `${UE_API}/earnings`, { method: row ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (body.day.slice(0, 7) !== $("#ueMonth").value) $("#ueMonth").value = body.day.slice(0, 7);
    ueClose();
    await ueLoad();
  } catch (error) { say(error.message); }
  finally { $("#ueSaveBtn").disabled = false; }
}

async function ueRemove() {
  const row = _ue.editing;
  if (!row || !window.confirm(`Remove ${row.driver_name}'s ${UE_NAMES[row.platform]} earnings of ${hrDayText(row.day)}? This cannot be undone.`)) return;
  try {
    await api(`${UE_API}/earnings/${row.id}`, { method: "DELETE" });
    ueClose();
    await ueLoad();
  } catch (error) { $("#ueFormMessage").textContent = error.message; }
}

// ---- Uber's driver performance file: checked first, added on confirming ----

async function ueSend(file, day, dryRun) {
  const form = new FormData();
  form.append("file", file);
  form.append("day", day || "");
  form.append("dry_run", dryRun ? "true" : "false");
  return api(`${UE_API}/uber/upload`, { method: "POST", body: form });
}

async function uePicked(input) {
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  ueSay("Reading Uber's file…");
  try {
    ueReport(await ueSend(file, "", true), file);
    ueSay("");
  } catch (error) {
    // A name that does not say the day: the day is asked for in the check window instead.
    if (/Pick the date/.test(error.message)) { ueSay(""); ueAskDay(file); } else ueSay(error.message);
  }
}

function ueAskDay(file) {
  _ue.file = file;
  $("#ueUploadTitle").textContent = "Which day is this file for?";
  $("#ueUploadBody").innerHTML = '<p class="meta">The file\'s name does not say the day, and Uber\'s file has no dates inside.</p>';
  $("#ueUploadDay").value = "";
  $("#ueUploadDay").max = hrToday();
  $("#ueUploadDay").disabled = false;
  $("#ueUploadAdd").classList.add("hidden");
  $("#ueUploadModal").classList.remove("hidden");
  $("#ueUploadDay").focus();
}

async function ueDayChanged() {   // the day was corrected: the file is checked again for that day
  if (!_ue.file || !$("#ueUploadDay").value) return;
  try { ueReport(await ueSend(_ue.file, $("#ueUploadDay").value, true), _ue.file); }
  catch (error) { $("#ueUploadBody").innerHTML = `<p class="ch-error" role="alert">${hrEsc(error.message)}</p>`; $("#ueUploadAdd").classList.add("hidden"); }
}

function ueReport(report, file) {
  _ue.file = report.dry_run ? file : null;
  const lines = [
    ["Drivers online in the file", report.read],
    ["Uber earnings in the file", hrMoney(report.amount)],
    [report.dry_run ? "New, to be added" : "Added", report.added],
    [report.dry_run ? "Already entered for this day, to be updated" : "Updated", report.updated],
    ["Already entered and the same", report.same],
    ["Driver not found in the driver master", report.not_in_master.length],
  ];
  $("#ueUploadTitle").textContent = report.dry_run ? "Check before adding" : "Uber earnings added";
  $("#ueUploadBody").innerHTML = `<ul class="ch-report">${lines.map(([label, value]) => `<li><span>${label}</span><b>${hrEsc(value)}</b></li>`).join("")}</ul>`
    + (report.not_in_master.length ? `<p class="meta">Not in the driver master (matched by phone): ${hrEsc(report.not_in_master.join(", "))}. They are still added, without a Driver Code.</p>` : "")
    + (report.dry_run && !report.day_from_name ? '<p class="meta">This day was picked by hand: make sure it is the day the file is for.</p>' : "");
  $("#ueUploadDay").value = report.day;
  $("#ueUploadDay").max = hrToday();
  $("#ueUploadDay").disabled = !report.dry_run;
  const changes = report.added + report.updated;
  $("#ueUploadAdd").classList.toggle("hidden", !report.dry_run || !changes);
  $("#ueUploadAdd").textContent = `Add for ${hrDayText(report.day)}`;
  $("#ueUploadModal").classList.remove("hidden");
  $("#ueUploadClose").focus();
}

async function ueAddFile() {
  if (!_ue.file) return;
  $("#ueUploadAdd").disabled = true;
  try {
    const report = await ueSend(_ue.file, $("#ueUploadDay").value, false);
    $("#ueMonth").value = report.day.slice(0, 7);
    await ueLoad();
    ueReport(report, null);
  } catch (error) { $("#ueUploadBody").insertAdjacentHTML("beforeend", `<p class="ch-error" role="alert">${hrEsc(error.message)}</p>`); }
  finally { $("#ueUploadAdd").disabled = false; }
}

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
  $("#drSums").innerHTML = [
    ["Total revenue", hrMoney(Math.round(totals.total_revenue))], ["Corporate (MIS)", hrMoney(Math.round(totals.corporate_revenue))],
    ["Uber", hrMoney(Math.round(totals.uber_earning))], ["Rapido", hrMoney(Math.round(totals.rapido_earning))],
    ["Total hours", ueNum(totals.total_hours, 0)], ["Revenue an hour (EPH)", hrMoney(Math.round(totals.eph))],
  ].map(([label, value]) => `<div class="hr-sum"><span>${label}</span><b>${value}</b></div>`).join("");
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
