// EEE-Taxi -> HR: the salary sheet for the days each driver was present.
// Attendance is read from Truein each time Get data is pressed, never by itself: every read is a few calls
// to Truein. Uses $, $$, api and authToken from index.html; the column filters are in eee_hr_filter.js.

// filters: column key -> the Set of values left ticked. sort: { key, dir } or null for the sheet's own order.
// tab: which of HR's two pages is on screen, "salary" or "attendance" (picked in the sidebar).
const _hr = { sheet: null, from: "", to: "", loadSeq: 0, started: false, filters: {}, sort: null, tab: "salary" };

function hrEsc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

function hrIso(year, month, day) {   // month is 1-12; day 0 gives the last day of the month before
  const d = new Date(Date.UTC(year, month - 1, day));
  return d.toISOString().slice(0, 10);
}

function hrToday() {   // today in India, whatever the PC's clock zone
  return new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
}

function hrMoney(amount) {
  return amount == null ? "–" : "₹" + Number(amount).toLocaleString("en-IN", { maximumFractionDigits: 2 });
}

function hrDayText(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

function hrInit() {
  if (_hr.started) return;
  _hr.started = true;
  const today = hrToday();
  $("#hrFrom").value = today.slice(0, 8) + "01";
  $("#hrTo").value = today;
  $("#hrFrom").max = $("#hrTo").max = today;
  hrFilterStart();
}

function hrSay(text, ok = false) {   // ok: news of something done, not a problem
  $("#hrMessage").textContent = text || "";
  $("#hrMessage").classList.toggle("ok", ok);
}

// Dates picked but not fetched yet: the sheet on screen still belongs to the earlier dates.
function hrDatesChanged() {
  const pending = !!_hr.sheet && ($("#hrFrom").value !== _hr.from || $("#hrTo").value !== _hr.to);
  $("#hrGet").textContent = pending ? "Get data for these dates" : "Get data";
}

function hrQuick(kind) {
  const today = hrToday();
  const [year, month] = today.split("-").map(Number);
  if (kind === "last") {
    $("#hrFrom").value = hrIso(year, month - 1, 1);
    $("#hrTo").value = hrIso(year, month, 0);
  } else {
    $("#hrFrom").value = today.slice(0, 8) + "01";
    $("#hrTo").value = today;
  }
  hrLoad();
}

function hrBusy(on) {
  $("#hrSalary").classList.toggle("mis-loading", on);
  $("#hrTableBox").setAttribute("aria-busy", on ? "true" : "false");
  $("#hrLoaderText").textContent = on ? "Getting attendance from Truein…" : "";
  $("#hrGet").disabled = on;
}

function hrCheckDates(from, to) {
  if (!from || !to) return "Pick both dates.";
  if (from > to) return "The From date is after the To date.";
  if (from.slice(0, 7) !== to.slice(0, 7)) return "Pick dates inside one month: salary is worked out month by month.";
  if (from > hrToday()) return "The From date is in the future: there is no attendance yet.";
  return "";
}

async function hrLoad() {
  const from = $("#hrFrom").value, to = $("#hrTo").value;
  const problem = hrCheckDates(from, to);
  if (problem) { hrSay(problem); return; }
  hrSay("");
  hrFilterClose();
  const request = ++_hr.loadSeq;
  hrBusy(true);
  try {
    const sheet = await api(`/api/eee-taxi/hr/salary?from=${from}&to=${to}`);
    if (request !== _hr.loadSeq) return;
    // Filters ticked on one set of dates would hide people on another, so new dates start with everyone.
    // The same dates fetched again (after a punch is corrected in Truein) keep them.
    if (from !== _hr.from || to !== _hr.to) { _hr.filters = {}; _hr.sort = null; }
    _hr.sheet = sheet;
    _hr.from = from;
    _hr.to = to;
    // A To date after today comes back as today.
    if (sheet.to !== to) { $("#hrTo").value = sheet.to; _hr.to = sheet.to; }
    hrRender();
    hrDatesChanged();
    $("#hrDownload").disabled = false;
  } catch (error) {
    if (request === _hr.loadSeq) hrSay(error.message);
  } finally {
    if (request === _hr.loadSeq) hrBusy(false);
  }
}

function hrSearched() {   // the rows the search box lets through
  const q = $("#hrSearch").value.trim().toLowerCase();
  return _hr.sheet.rows.filter(row => !q || row.name.toLowerCase().includes(q) || row.truein_id.toLowerCase().includes(q));
}

function hrShown() {
  return hrSorted(hrSearched().filter(row => hrPassesColumns(row)));
}

function hrIncentiveCell(row) {
  if (!row.incentive_status) return "–";
  const cls = row.incentive_status.toLowerCase().replace(/ /g, "-");
  const amount = row.incentive_status === "Earned" ? ` <b>${hrMoney(row.incentive)}</b>` : "";
  const later = row.incentive_status === "On track" ? ` for ${hrMoney(row.incentive_if_earned)}` : "";
  const granted = row.incentive_grant ? ' <span class="hr-pill hr-granted">Granted by HR</span>' : "";
  return `<span class="hr-pill ${cls}">${hrEsc(row.incentive_status)}${later}</span>${granted}${amount}<span class="hr-sub">${hrEsc(row.incentive_note)}</span>${hrGrantButton(row)}`;
}

// HR's grant of a missed attendance incentive (the user, 9 Dec 2026): on HR's judgment, with a remark for all
// to see. Offered on a whole month that is over and not submitted; kept apart from Truein, so it stays.
function hrGrantOpenMonth() { const sheet = _hr.sheet; return !!sheet && !sheet.submission && !!sheet.can_submit; }

function hrGrantButton(row) {
  if (!hrGrantOpenMonth()) return "";
  const id = hrEsc(row.truein_id), name = hrEsc(row.name);
  if (row.incentive_grant) {
    return ` <button type="button" class="btn secondary xs" onclick="hrGrantOpen(this.dataset.id)" data-id="${id}" aria-label="Change or withdraw the grant of ${name}">Change grant</button>`;
  }
  return row.can_grant ? ` <button type="button" class="btn secondary xs" onclick="hrGrantOpen(this.dataset.id)" data-id="${id}" aria-label="Grant the attendance incentive to ${name}">Grant</button>` : "";
}

function hrGrantOpen(trueinId) {
  const row = _hr.sheet && _hr.sheet.rows.find(found => found.truein_id === trueinId);
  if (!row) return;
  _hr.granting = row;
  $("#hrGrantTitle").textContent = `Grant the attendance incentive: ${row.name}`;
  $("#hrGrantWhat").textContent = `${hrMonthText(_hr.sheet.from.slice(0, 7))}: ${row.present_days} of ${row.target_days} days present. `
    + `Granting pays the attendance incentive of ${hrMoney(row.incentive_if_earned)}; the quality incentive then follows its own rules (no challan, no penalty).`;
  $("#hrGrantRemark").value = row.incentive_grant ? row.incentive_grant.remark : "";
  $("#hrGrantWithdraw").classList.toggle("hidden", !row.incentive_grant);
  $("#hrGrantMessage").textContent = "";
  $("#hrGrantModal").classList.remove("hidden");
  $("#hrGrantRemark").focus();
}

// HR's adjustment of the final salary (the user, 9 Dec 2026): plus or minus rupees on the Net pay, with a remark
// everyone sees. One a driver a month, on a month that is over and not submitted; it stays when Truein is read again.
function hrAdjustCell(row) {
  const note = row.adjustment_note, open = hrGrantOpenMonth() && row.total != null;
  const shown = row.adjustment ? `<b>${row.adjustment > 0 ? "+" : ""}${hrMoney(row.adjustment)}</b><span class="hr-sub">${hrEsc(row.adjustment_text)}</span>` : "–";
  if (!open) return shown;
  const id = hrEsc(row.truein_id), name = hrEsc(row.name);
  return `${shown} <button type="button" class="btn secondary xs" onclick="hrAdjustOpen(this.dataset.id)" data-id="${id}"
    aria-label="${note ? "Change the adjustment of" : "Adjust the salary of"} ${name}">${note ? "Change" : "Adjust"}</button>`;
}

function hrAdjustOpen(trueinId) {
  const row = _hr.sheet && _hr.sheet.rows.find(found => found.truein_id === trueinId);
  if (!row) return;
  _hr.adjusting = row;
  const note = row.adjustment_note, before = row.net_pay - (row.adjustment || 0);
  $("#hrAdjustTitle").textContent = `Adjust the salary: ${row.name}`;
  $("#hrAdjustWhat").textContent = `${hrMonthText(_hr.sheet.from.slice(0, 7))}: Net pay before the adjustment is ${hrMoney(before)}. `
    + "Enter a plus amount to pay more or a minus amount to take off. It is added to the Net pay.";
  $("#hrAdjustAmount").value = note ? note.amount : "";
  $("#hrAdjustRemark").value = note ? note.remark : "";
  $("#hrAdjustRemove").classList.toggle("hidden", !note);
  $("#hrAdjustMessage").textContent = "";
  hrAdjustPreview();
  $("#hrAdjustModal").classList.remove("hidden");
  $("#hrAdjustAmount").focus();
}

function hrAdjustPreview() {
  const row = _hr.adjusting;
  if (!row) return;
  const amount = Number($("#hrAdjustAmount").value || 0), before = row.net_pay - (row.adjustment || 0);
  $("#hrAdjustAfter").textContent = Number.isInteger(amount) ? `Net pay after: ${hrMoney(before + amount)}` : "";
}

function hrAdjustClose() { $("#hrAdjustModal").classList.add("hidden"); _hr.adjusting = null; }

async function hrAdjustSend(remove) {
  const row = _hr.adjusting, say = text => { $("#hrAdjustMessage").textContent = text || ""; };
  if (!row) return;
  const amount = Number($("#hrAdjustAmount").value || 0), remark = $("#hrAdjustRemark").value.trim();
  if (!remove && (!Number.isInteger(amount) || amount === 0)) { say("Enter the adjustment in whole rupees: plus to pay more, minus to take off."); return; }
  if (!remove && remark.length < 5) { say("Write why the salary is adjusted: everyone sees the remark."); return; }
  if (remove && !window.confirm(`Remove the adjustment of ${row.name}?`)) return;
  const buttons = document.querySelectorAll("#hrAdjustModal button");
  buttons.forEach(button => { button.disabled = true; });
  try {
    await api(`/api/eee-taxi/hr/salary/adjustments${remove ? "/remove" : ""}`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ month: _hr.sheet.from.slice(0, 7), truein_id: row.truein_id, amount: remove ? 0 : amount, remark }) });
    const name = row.name;
    hrAdjustClose();
    await hrLoad();
    hrSay(remove ? `Adjustment of ${name} removed.` : `Salary of ${name} adjusted. It stays for the month, whenever the sheet is read again.`, true);
  } catch (error) { say(error.message); }
  finally { buttons.forEach(button => { button.disabled = false; }); }
}

function hrGrantClose() { $("#hrGrantModal").classList.add("hidden"); _hr.granting = null; }

async function hrGrantSend(withdraw) {
  const row = _hr.granting, remark = $("#hrGrantRemark").value.trim(), say = text => { $("#hrGrantMessage").textContent = text || ""; };
  if (!row) return;
  if (!withdraw && remark.length < 5) { say("Write why the incentive is granted: everyone sees the remark."); return; }
  if (withdraw && !window.confirm(`Withdraw the grant of ${row.name}? The attendance incentive goes back to Not earned.`)) return;
  const buttons = document.querySelectorAll("#hrGrantModal button");
  buttons.forEach(button => { button.disabled = true; });
  try {
    await api(`/api/eee-taxi/hr/salary/grants${withdraw ? "/withdraw" : ""}`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ month: _hr.sheet.from.slice(0, 7), truein_id: row.truein_id, remark }) });
    const name = row.name;
    hrGrantClose();
    await hrLoad();
    hrSay(withdraw ? `Grant of ${name} withdrawn.` : `Attendance incentive granted to ${name}. It stays for the month, whenever the sheet is read again.`, true);
  } catch (error) { say(error.message); }
  finally { buttons.forEach(button => { button.disabled = false; }); }
}

// The quality and the senior driver incentive: earned or not, the amount, and why in a line.
function hrBonusCell(status, amount, why) {
  if (!status) return "–";
  const earned = status === "Earned" ? ` <b>${hrMoney(amount)}</b>` : "";
  return `<span class="hr-pill ${status.toLowerCase().replace(/ /g, "-")}">${hrEsc(status)}</span>${earned}<span class="hr-sub">${hrEsc(why)}</span>`;
}

// When each missed punch-out was clocked in, so HR can find the punch in Truein.
function hrMissedCell(row) {
  if (!row.missed_punches.length) return "";
  const times = row.missed_punches.map(punch => `${hrDayText(punch.date).replace(/ \d{4}$/, "")} in at ${punch.in_time}`);
  return `<span class="hr-sub">${hrEsc(times.join(" · "))}</span>`;
}

function hrRow(row) {
  // paid: has a total at all. salaried: on the hourly salary (a Part Time driver is paid, but by Trip Fare).
  const paid = row.total != null, salaried = row.base_salary != null;
  // A share of the Trip Fare of the driver's trips in the MIS (Part Time: the driver master's %, usually 35; Tata Play 35%).
  const share = row.revenue_share != null
    ? `<b>${hrMoney(row.revenue_share)}</b><span class="hr-sub">${row.share_percent ?? 35}% of ${hrMoney(row.trip_fare)} · ${row.mis_trips} ${row.mis_trips === 1 ? "trip" : "trips"}</span>` : "–";
  const short = salaried && row.hours_short ? `<span class="hr-sub hr-short">${row.hours_short} short of ${row.hours_due}</span>`
    : `<span class="hr-sub">${salaried ? "of " + row.hours_due + " to work" : ""}</span>`;
  return `<tr class="${row.notes.length ? "hr-flag" : ""}">
    <td><b>${hrEsc(row.name)}</b><span class="hr-sub">${hrEsc(row.truein_id)}${row.status === "Deactive" ? " · left" : ""}</span></td>
    <td>${row.mobile ? hrEsc(row.mobile) : "–"}</td>
    <td>${hrEsc(row.group)}<span class="hr-sub">${hrEsc(row.department)}${row.gender === "F" ? " · Female" : ""}</span></td>
    <td>${row.shift_hours} hours<span class="hr-sub">${hrEsc(row.shift || "No shift in Truein")}</span></td>
    <td class="num"><b>${row.present_days}</b> of ${row.days_in_range}<span class="hr-sub">${row.target_days} days to work</span></td>
    <td class="num"><b>${hrEsc(row.worked_hours || "0")}</b>${short}</td>
    <td class="num">${hrMoney(row.hour_rate)}<span class="hr-sub">${salaried ? hrMoney(row.base_salary) + " for " + row.month_hours + " h" : ""}</span></td>
    <td class="num">${salaried ? hrMoney(row.attendance_pay) : "–"}<span class="hr-sub">${salaried ? row.hours_paid + " h paid" : ""}</span></td>
    <td class="num">${salaried && row.ot_pay ? hrMoney(row.ot_pay) : "–"}<span class="hr-sub">${salaried && row.ot_hours ? row.ot_hours + " h at ₹60" : ""}</span></td>
    <td>${hrIncentiveCell(row)}</td>
    <td>${hrBonusCell(row.quality_status, row.quality, row.quality_note)}</td>
    <td>${hrBonusCell(row.senior_status, row.senior, row.senior_note)}</td>
    <td>${hrBonusCell(row.top_status, row.top, row.top_note)}</td>
    <td class="num">${share}</td>
    <td class="num"><b>${hrMoney(row.total)}</b>${paid ? "" : `<span class="hr-sub hr-nosalary">${hrEsc(row.no_salary || "")}</span>`}</td>
    <td class="num">${row.challan_debit ? `<b>${hrMoney(row.challan_debit)}</b><span class="hr-sub hr-nosalary">${hrEsc(row.challan_debit_list)}</span>` : "–"}</td>
    <td class="num">${row.debit ? `<b>${hrMoney(row.debit)}</b><span class="hr-sub hr-nosalary">${hrEsc(row.debit_list)}</span>` : "–"}</td>
    <td class="num">${row.salary_advance ? `<b>${hrMoney(row.salary_advance)}</b><span class="hr-sub hr-nosalary">${hrEsc(row.salary_advance_list)}</span>` : "–"}</td>
    <td class="num">${row.maintenance_debit ? `<b>${hrMoney(row.maintenance_debit)}</b><span class="hr-sub hr-nosalary">${hrEsc(row.maintenance_debit_list)}</span>` : "–"}</td>
    <td class="num">${row.uniform_debit ? `<b>${hrMoney(row.uniform_debit)}</b><span class="hr-sub hr-nosalary">${hrEsc(row.uniform_debit_list)}</span>` : "–"}</td>
    <td class="num">${row.credit ? `<b>${hrMoney(row.credit)}</b><span class="hr-sub">${hrEsc(row.credit_list)}</span>` : "–"}</td>
    <td class="num">${row.arrear ? `<b>${hrMoney(row.arrear)}</b>` : "–"}</td>
    <td class="num">${row.room_charge ? `<b>${hrMoney(row.room_charge)}</b><span class="hr-sub hr-nosalary">of ${hrMoney(row.room_charge_month)} a month</span>` : "–"}</td>
    ${["cash_mmt", "cash_uber", "cash_rapido"].map(field => `<td class="num">${row[field] ? `<b>${hrMoney(row[field])}</b>` : "–"}</td>`).join("")}
    <td class="num">${hrAdjustCell(row)}</td>
    <td class="num"><b>${hrMoney(row.net_pay)}</b></td>
    <td>${row.notes.map(note => `<span class="hr-note">${hrEsc(note)}</span>`).join("")}${hrMissedCell(row)}</td>
  </tr>`;
}

function hrRender() {
  if (!_hr.sheet) return;
  const sheet = _hr.sheet, totals = sheet.totals, rows = hrShown();
  const range = sheet.from === sheet.to ? hrDayText(sheet.from) : `${hrDayText(sheet.from)} to ${hrDayText(sheet.to)}`;
  const about = sheet.full_month
    ? `Salary for ${range}, the whole month. Attendance was read from Truein just now.`
    : sheet.running_today
      ? `Salary for ${range}. Today is still running, so today's attendance can still change and the attendance incentive is not decided yet. Attendance was read from Truein just now.`
      : `Salary for ${range}, part of the month: pay is for these days only, and the attendance incentive is decided on the whole month. Attendance was read from Truein just now.`;
  const rule = " Pay is by the hour: a driver is paid for the hours worked, up to the hours of the days present, and hours beyond those are overtime at ₹60 an hour.";
  const missed = !sheet.missed_punches_read
    ? " Missed punch-outs could not be read from Truein just now: press Get data again to see them."
    : totals.missed_punches
      ? " A missed punch-out is a day with an In and no Out: Truein counts it absent until the punch is corrected there. Correct it in Truein, then press Get data again."
      : "";
  const challans = !sheet.challans_read
    ? " The challan register could not be read just now, so the quality incentive is not decided: press Get data again."
    : sheet.challans_without_driver
      ? ` ${sheet.challans_without_driver} ${sheet.challans_without_driver === 1 ? "challan" : "challans"} in these dates name no driver from the master, so they count against nobody: name the driver on the Challans page.`
      : "";
  $("#hrAbout").textContent = sheet.submission
    ? `Salary for ${range} as submitted by ${sheet.submission.submitted_by} on ${hrStampText(sheet.submission.submitted_at)}. `
      + "It is locked: attendance changed in Truein since then does not change it."
    : about + rule + missed + challans;
  hrSubmitBar(sheet);
  $("#hrSums").innerHTML = [
    ["", "Drivers", totals.drivers],
    ["", "Pay for hours", hrMoney(totals.attendance_pay)],
    ["", "Overtime (OT)", hrMoney(totals.ot_pay)],
    ["", "Share of Trip Fare", hrMoney(totals.revenue_share)],
    ["", sheet.full_month ? "Attendance incentive" : "Attendance incentive (whole month only)", hrMoney(totals.incentive)],
    ["", sheet.full_month ? "Quality incentive" : "Quality incentive (whole month only)", hrMoney(totals.quality)],
    ["", sheet.full_month ? "Senior driver incentive" : "Senior driver incentive (whole month only)", hrMoney(totals.senior)],
    ["", sheet.full_month ? "Top revenue incentive" : "Top revenue incentive (whole month only)", hrMoney(totals.top)],
    ["", "Total", hrMoney(totals.total)],
    // The order the user set on 7 Dec 2026: Debit, Credit, Challan debit, Maintenance debit, Salary advance, Room
    // charge, Net pay. Debit is the debits of Driver Debit Credit (penalties and operation advances); HR's salary
    // advances and the debits of Maintenance -> Maintenance Debit are cards of their own.
    [totals.debit ? "check" : "", "Debit", hrMoney(totals.debit || 0)],
    // Credit is every credit of Driver Debit Credit; the arrears among them in small type (the user, 9 Dec 2026)
    ["", "Credit", hrMoney((totals.credit || 0) + (totals.arrear || 0)), `of which Arrear ${hrMoney(totals.arrear || 0)}`],
    [totals.challan_debit ? "check" : "", "Challan debit", hrMoney(totals.challan_debit || 0)],
    [totals.maintenance_debit ? "check" : "", "Maintenance debit", hrMoney(totals.maintenance_debit || 0)],
    [totals.uniform_debit ? "check" : "", "Uniform and kit debit", hrMoney(totals.uniform_debit || 0)],
    [totals.salary_advance ? "check" : "", "Salary advance (HR)", hrMoney(totals.salary_advance || 0)],
    [totals.room_charge ? "check" : "", "Driver room charge", hrMoney(totals.room_charge || 0)],
    [totals.cash_mmt ? "check" : "", "MMT cash pending", hrMoney(totals.cash_mmt || 0)],
    [totals.cash_uber ? "check" : "", "Uber cash pending", hrMoney(totals.cash_uber || 0)],
    [totals.cash_rapido ? "check" : "", "Rapido cash pending", hrMoney(totals.cash_rapido || 0)],
    ["check", "Drivers to check", totals.to_check],
    [totals.missed_punches ? "check" : "", sheet.missed_punches_read ? "Missed punch-outs" : "Missed punch-outs (not read)",
      sheet.missed_punches_read ? totals.missed_punches : "–"],
    [totals.hr_grant ? "check" : "", `HR grants${totals.hr_grant_drivers ? ` (${totals.hr_grant_drivers} drivers)` : ""}`, hrMoney(totals.hr_grant || 0)],   // grant and adjustment: HR's changes after the system's salary (the user, 9 Dec 2026)
    [totals.adjustment ? "check" : "", `Adjustment${totals.adjustment_drivers ? ` (${totals.adjustment_drivers} drivers)` : ""}`, hrMoney(totals.adjustment || 0)],
    ["total", "Net pay", hrMoney(totals.net_pay)],   // the last card (the user, 8 Dec 2026)
  ].map(([cls, label, value, sub]) => `<div class="hr-sum ${cls}"><span>${label}</span><b>${value}</b>${sub ? `<small>${sub}</small>` : ""}</div>`).join("");
  $("#hrCount").textContent = rows.length === sheet.rows.length ? `${rows.length} people` : `${rows.length} of ${sheet.rows.length} people`;
  $("#hrRows").innerHTML = rows.map(hrRow).join("") || '<tr><td colspan="40" class="hr-empty">Nobody matches. Press Clear filters to see everyone.</td></tr>';
  hrTopScroll();
  hrFilterMarks();
}

async function hrDownload(button) {
  if (!_hr.sheet) return;
  button.disabled = true;
  hrSay("");
  try {
    const resp = await fetch(`/api/eee-taxi/hr/salary/export?from=${_hr.from}&to=${_hr.to}`, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}));
      throw new Error(body.detail || "The Excel could not be made.");
    }
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await resp.blob());
    link.download = `Salary_${_hr.from}_to_${_hr.to}.xlsx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 4000);
  } catch (error) { hrSay(error.message); }
  finally { button.disabled = false; }
}

// ---- submitting a month's salary: kept as it is, with the proof of payment; an admin can reopen it ----

function hrStampText(iso) {   // a UTC time from the server, in the browser's own time
  return new Date(iso + "Z").toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function hrMonthText(month) {
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1, 1)).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
}

function hrSubmitBar(sheet) {
  const bar = $("#hrSubmitBar"), done = sheet.submission, month = sheet.from.slice(0, 7);
  if (done) {
    bar.className = "hr-submit hr-submitted";
    bar.innerHTML = `<b>${hrMonthText(month)} salary submitted</b>
      <span>by ${hrEsc(done.submitted_by)} on ${hrEsc(hrStampText(done.submitted_at))} · net pay ${hrMoney(done.net_pay)} · challans debited ${hrMoney(done.challan_debit)} · debits ${hrMoney(sheet.totals.debit || 0)} · salary advances ${hrMoney(sheet.totals.salary_advance || 0)} · maintenance debits ${hrMoney(sheet.totals.maintenance_debit || 0)} · credits ${hrMoney(sheet.totals.credit || 0)}</span>
      <button type="button" class="btn secondary xs" onclick="hrOpenSalaryProof('${hrEsc(done.id)}', this)">Open payment proof</button>
      ${isAdmin() ? `<button type="button" class="btn secondary xs" onclick="hrReopen('${month}')">Reopen</button>` : ""}`;
    bar.hidden = false;
    return;
  }
  if (sheet.can_submit) {
    bar.className = "hr-submit";
    bar.innerHTML = `<b>${hrMonthText(month)} is over.</b>
      <span>Once the salary is paid, submit it with the proof of payment: it is then locked, the challans in the Challan debit column are marked debited from the drivers, and the entries in the Debit and Credit columns are marked Debited and Credited in Driver Debit Credit. Entries of drivers with no pay on this sheet become Recoverable there.</span>
      <button type="button" class="btn xs" onclick="hrSubmitOpen()">Submit salary</button>`;
    bar.hidden = false;
    return;
  }
  bar.hidden = true;
}

function hrSubmitOpen() {
  const sheet = _hr.sheet;
  if (!sheet || !sheet.can_submit) return;
  $("#hrSubmitTitle").textContent = `Submit ${hrMonthText(sheet.from.slice(0, 7))} salary`;
  $("#hrSubmitWhat").textContent = `Net pay ${hrMoney(sheet.totals.net_pay)} for ${sheet.totals.drivers} drivers, after challans of ${hrMoney(sheet.totals.challan_debit || 0)}, debits of ${hrMoney(sheet.totals.debit || 0)}, salary advances of ${hrMoney(sheet.totals.salary_advance || 0)}, maintenance debits of ${hrMoney(sheet.totals.maintenance_debit || 0)}, uniform and kit debits of ${hrMoney(sheet.totals.uniform_debit || 0)}, credits of ${hrMoney(sheet.totals.credit || 0)}, arrears of ${hrMoney(sheet.totals.arrear || 0)}, cash pending of ${hrMoney((sheet.totals.cash_mmt || 0) + (sheet.totals.cash_uber || 0) + (sheet.totals.cash_rapido || 0))} and room charges of ${hrMoney(sheet.totals.room_charge || 0)}.`;
  $("#hrSubmitFile").value = "";
  $("#hrSubmitMessage").textContent = "";
  $("#hrSubmitModal").classList.remove("hidden");
  $("#hrSubmitFile").focus();
}

function hrSubmitClose() { $("#hrSubmitModal").classList.add("hidden"); }

async function hrSubmitSave() {
  const sheet = _hr.sheet, file = $("#hrSubmitFile").files[0], say = text => { $("#hrSubmitMessage").textContent = text || ""; };
  if (!sheet) return;
  if (!file) { say("Attach the proof of payment: a PDF or a photo."); return; }
  if (file.size > 5 * 1024 * 1024) { say("The proof of payment must be 5 MB or smaller."); return; }
  const form = new FormData();
  form.append("month", sheet.from.slice(0, 7));
  form.append("proof", file);
  $("#hrSubmitSave").disabled = true;
  try {
    const saved = await api("/api/eee-taxi/hr/salary/submit", { method: "POST", body: form });
    hrSubmitClose();
    _hr.sheet = saved;
    hrRender();
    hrSay(`Submitted. ${saved.challans_debited} ${saved.challans_debited === 1 ? "challan is" : "challans are"} now marked debited from the drivers, ${saved.entries_settled} debit credit ${saved.entries_settled === 1 ? "entry" : "entries"} Debited or Credited, and ${saved.entries_recoverable} left Recoverable (the driver had no pay on this sheet).`, true);
  } catch (error) { say(error.message); }
  finally { $("#hrSubmitSave").disabled = false; }
}

async function hrReopen(month) {
  const reason = window.prompt(`Reopen the ${hrMonthText(month)} salary? Its challans go back to not debited and HR must submit it again.\n\nWhy is it reopened?`);
  if (reason === null) return;
  if (reason.trim().length < 3) { hrSay("Give the reason for reopening."); return; }
  try {
    const done = await api("/api/eee-taxi/hr/salary/reopen", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ month, reason: reason.trim() }) });
    await hrLoad();
    hrSay(`Reopened. ${done.challans_given_back} ${done.challans_given_back === 1 ? "challan is" : "challans are"} and ${done.entries_given_back} debit credit ${done.entries_given_back === 1 ? "entry is" : "entries are"} no longer marked debited.`, true);
  } catch (error) { hrSay(error.message); }
}

async function hrOpenSalaryProof(id, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await fetch(`/api/eee-taxi/hr/salary/submissions/${id}/proof?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the proof of payment.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); hrSay(error.message); }
  finally { button.disabled = false; }
}

// A scrollbar above the salary table, moving with the table's own, so it can be scrolled
// left and right without going to the bottom of the page (the user, 9 Dec 2026).
function hrTopScroll() {
  const top = $("#hrTopScroll"), wrap = $("#hrTableBox .ed-table-wrap");
  if (!top || !wrap) return;
  top.firstElementChild.style.width = `${wrap.scrollWidth}px`;
  top.hidden = wrap.clientWidth > 0 && wrap.scrollWidth <= wrap.clientWidth;
  if (top.dataset.bound) return;
  top.dataset.bound = "1";
  let syncing = false;
  const follow = (from, to) => () => { if (syncing) { syncing = false; return; } syncing = true; to.scrollLeft = from.scrollLeft; };
  top.addEventListener("scroll", follow(top, wrap));
  wrap.addEventListener("scroll", follow(wrap, top));
  const watch = new ResizeObserver(hrTopScroll);   // also when the page is shown or the columns change
  watch.observe(wrap);
  watch.observe(wrap.querySelector("table"));
}
