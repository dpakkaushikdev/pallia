// EEE-Taxi -> HR: the salary sheet for the days each driver was present.
// Attendance is read from Truein each time Get data is pressed, never by itself: every read is a few calls
// to Truein. Uses $, $$, api and authToken from index.html; the column filters are in eee_hr_filter.js.

// filters: column key -> the Set of values left ticked. sort: { key, dir } or null for the sheet's own order.
// tab: which of HR's two pages is on screen, "salary" or "attendance" (picked in the sidebar).
// figure: the card or line pressed (HR_FIGURES), which narrows the sheet to the drivers who have it.
const _hr = { sheet: null, from: "", to: "", loadSeq: 0, started: false, filters: {}, sort: null, tab: "salary", figure: "" };

function hrEsc(value) { return esc(value); }

function hrIso(year, month, day) {   // month is 1-12; day 0 gives the last day of the month before
  const d = new Date(Date.UTC(year, month - 1, day));
  return d.toISOString().slice(0, 10);
}

function hrToday() { return istToday(); }

function hrMoney(amount) { return fmtMoney(amount, { places: 2 }); }

function hrDayText(iso) { return dayText(iso); }

function hrInit() {
  if (_hr.started) return;
  _hr.started = true;
  const today = hrToday();
  $("#hrFrom").value = today.slice(0, 8) + "01";
  $("#hrTo").value = today;
  $("#hrFrom").max = $("#hrTo").max = today;
  hrShowDates();
  filterTable({ name: "hr", state: _hr, columns: HR_COLUMNS, searched: hrSearched, render: hrRender, head: "#hrHead",
    clear: "#hrClear", search: "#hrSearch", ready: () => !!_hr.sheet });
  filterListen();
}

function hrClearFilters() {
  _hr.figure = "";
  hrFilterClear("hr");
}

// ok: news of something done, not a problem; retry: a function the toast offers as Retry (a failed load).
function hrSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

// Dates picked but not fetched yet light Get data; the chip whose range the boxes hold is lit.
function hrShowDates() {
  const from = $("#hrFrom").value, to = $("#hrTo").value, today = hrToday(), [year, month] = today.split("-").map(Number);
  $("#hrGet").classList.toggle("secondary", !!_hr.sheet && from === _hr.from && to === _hr.to);
  pgMarkChips("#hrQuick", from === today.slice(0, 8) + "01" && to === today ? "month"
    : from === hrIso(year, month - 1, 1) && to === hrIso(year, month, 0) ? "last" : null);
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
  $("#hrBody").setAttribute("aria-busy", on ? "true" : "false");
  $("#hrLoaderText").textContent = on ? "Getting attendance from Truein…" : "";
  $("#hrGet").disabled = on;
  hrShowDates();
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
    if (from !== _hr.from || to !== _hr.to) { _hr.filters = {}; _hr.sort = null; _hr.figure = ""; }
    _hr.sheet = sheet;
    _hr.from = from;
    _hr.to = to;
    // A To date after today comes back as today.
    if (sheet.to !== to) { $("#hrTo").value = sheet.to; _hr.to = sheet.to; }
    hrRender();
    $("#hrDownload").disabled = false;
  } catch (error) {
    if (request === _hr.loadSeq) hrSay("Could not load the salary sheet: " + error.message, false, () => hrLoad());
  } finally {
    if (request === _hr.loadSeq) hrBusy(false);
  }
}

function hrSearched() {   // the rows the search box lets through
  const q = $("#hrSearch").value.trim().toLowerCase();
  const figure = HR_FIGURES.find(f => f.key === _hr.figure), has = figure && figure.has ? figure.has : () => true;
  return _hr.sheet.rows.filter(row => has(row) && (!q || row.name.toLowerCase().includes(q) || row.truein_id.toLowerCase().includes(q)));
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
  if (remove && !(await ask(`Remove the adjustment of ${row.name}?`, { title: "Remove the adjustment", okText: "Remove", danger: true }))) return;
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
  if (withdraw && !(await ask(`Withdraw the grant of ${row.name}? The attendance incentive goes back to Not earned.`, { title: "Withdraw the grant", okText: "Withdraw", danger: true }))) return;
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

// ── The sheet's columns: what each shows, is filtered by and adds up to ──────

const HR_NOTHING = "Nothing to check";
const HR_MISSED = "Missed punch-out";

// The dates in a missed punch-out note differ from driver to driver, so they are filtered as one kind.
function hrNoteKind(note) { return note.startsWith("No punch-out") ? HR_MISSED : note; }

function hrHoursNumber(text) {   // "371:30" -> 371.5, so the column sorts by time and not by spelling
  const [hours, minutes] = String(text || "0").split(":").map(Number);
  return (hours || 0) + (minutes || 0) / 60;
}

function hrSub(text, cls = "") { return `<span class="hr-sub${cls ? " " + cls : ""}">${hrEsc(text)}</span>`; }
// An amount with where it came from in small type; a dash when there is none.
function hrFigure(amount, why = "", cls = "hr-nosalary") { return amount ? `<b>${hrMoney(amount)}</b>${why ? hrSub(why, cls) : ""}` : "–"; }
// On the hourly salary. A Part Time driver is paid as well, but by Trip Fare.
function hrSalaried(row) { return row.base_salary != null; }

// A column of money with its list under it, and its total at the foot.
function hrMoneyColumn(key, name, field, more = {}) {
  return { key, name, number: true, money: true, foot: "sum", values: row => [row[field] || 0],
    cell: row => hrFigure(row[field], row[`${field}_list`]), ...more };
}

const HR_COLUMNS = [
  { key: "name", name: "Driver", values: row => [row.name],
    cell: row => `<b>${hrEsc(row.name)}</b>${hrSub(row.truein_id + (row.status === "Deactive" ? " · left" : ""))}` },
  // The driver master's mobile, beside the name and the Truein ID (the user, 18 Dec 2026).
  { key: "mobile", name: "Mobile", values: row => [row.mobile || HR_BLANK], cell: row => (row.mobile ? hrEsc(row.mobile) : "–") },
  { key: "group", name: "Group", values: row => [row.group], cell: row => hrEsc(row.group) + hrSub(row.department + (row.gender === "F" ? " · Female" : "")) },
  { key: "shift", name: "Hours", values: row => [`${row.shift_hours} hours`], order: row => row.shift_hours,
    cell: row => `${row.shift_hours} hours${hrSub(row.shift || "No shift in Truein")}` },
  { key: "present", name: "Days present", head: "Days<br>present", number: true, values: row => [row.present_days],
    cell: row => `<b>${row.present_days}</b> of ${row.days_in_range}${hrSub(`${row.target_days} days to work`)}` },
  { key: "hours", name: "Hours worked", head: "Hours<br>worked", number: true, values: row => [row.worked_hours || "0"], order: row => hrHoursNumber(row.worked_hours),
    cell: row => `<b>${hrEsc(row.worked_hours || "0")}</b>${!hrSalaried(row) ? "" : row.hours_short
      ? hrSub(`${row.hours_short} short of ${row.hours_due}`, "hr-short") : hrSub(`of ${row.hours_due} to work`)}` },
  { key: "rate", name: "Pay per hour", head: "Pay per<br>hour", number: true, money: true, values: row => [row.hour_rate],
    cell: row => hrMoney(row.hour_rate) + (hrSalaried(row) ? hrSub(`${hrMoney(row.base_salary)} for ${row.month_hours} h`) : "") },
  { key: "pay", name: "Pay for hours", head: "Pay for<br>hours", number: true, money: true, foot: "sum", values: row => [row.attendance_pay],
    cell: row => (hrSalaried(row) ? hrMoney(row.attendance_pay) + hrSub(`${row.hours_paid} h paid`) : "–") },
  { key: "ot", name: "OT", number: true, money: true, foot: "sum", values: row => [row.ot_pay],
    cell: row => (hrSalaried(row) && row.ot_pay ? hrMoney(row.ot_pay) + hrSub(`${row.ot_hours} h at ₹60`) : "–") },
  { key: "incentive", name: "Attendance incentive", head: "Attendance<br>incentive", values: row => [row.incentive_status], cell: hrIncentiveCell },
  { key: "quality", name: "Quality incentive", head: "Quality<br>incentive", values: row => [row.quality_status],
    cell: row => hrBonusCell(row.quality_status, row.quality, row.quality_note) },
  { key: "senior", name: "Senior driver incentive", head: "Senior<br>incentive", values: row => [row.senior_status],
    cell: row => hrBonusCell(row.senior_status, row.senior, row.senior_note) },
  // The three ETS and ADHOC drivers with the most revenue in the month. Sorted by the place, so the winners come first.
  { key: "top", name: "Top revenue incentive", head: "Top revenue<br>incentive", values: row => [row.top_status || "Not in the ranking"],
    order: row => (row.top_status ? -(row.trip_fare || 0) : Infinity), cell: row => hrBonusCell(row.top_status, row.top, row.top_note) },
  // A share of the Trip Fare of the driver's trips in the MIS (Part Time: the driver master's %, usually 35; Tata Play 35%).
  { key: "share", name: "Share of Trip Fare", head: "Share of<br>Trip Fare", number: true, money: true, foot: "sum", values: row => [row.revenue_share],
    cell: row => (row.revenue_share == null ? "–" : `<b>${hrMoney(row.revenue_share)}</b>`
      + hrSub(`${row.share_percent ?? 35}% of ${hrMoney(row.trip_fare)} · ${row.mis_trips} ${row.mis_trips === 1 ? "trip" : "trips"}`)) },
  { key: "total", name: "Total", number: true, money: true, foot: "sum", values: row => [row.total],
    cell: row => `<b>${hrMoney(row.total)}</b>${row.total == null ? hrSub(row.no_salary || "", "hr-nosalary") : ""}` },
  hrMoneyColumn("debit", "Challan debit", "challan_debit", { head: "Challan<br>debit" }),
  // The month's entries of Operations -> Driver Debit Credit. A sheet kept before these columns has neither.
  hrMoneyColumn("dcdebit", "Debit", "debit"),
  // HR's salary advances and the debits of Maintenance -> Maintenance Debit have columns of their own.
  hrMoneyColumn("dcadvance", "Salary advance", "salary_advance", { head: "Salary<br>advance" }),
  hrMoneyColumn("dcmaint", "Maintenance debit", "maintenance_debit", { head: "Maintenance<br>debit" }),
  hrMoneyColumn("dcuniform", "Uniform and kit debit", "uniform_debit", { head: "Uniform<br>and kit" }),
  hrMoneyColumn("dccredit", "Credit", "credit", { cell: row => hrFigure(row.credit, row.credit_list, "") }),
  hrMoneyColumn("dcarrear", "Arrear", "arrear"),
  // The rent of a driver living in the driver room, for the days present. A sheet kept before this column has none.
  hrMoneyColumn("room", "Room charge", "room_charge", { head: "Room<br>charge", cell: row => hrFigure(row.room_charge, `of ${hrMoney(row.room_charge_month)} a month`) }),
  // Cash the driver collected on a platform and has not handed in (Operations -> Cash Pending), by its debit month.
  hrMoneyColumn("cashmmt", "MMT cash pending", "cash_mmt", { head: "MMT cash<br>pending" }),
  hrMoneyColumn("cashuber", "Uber cash pending", "cash_uber", { head: "Uber cash<br>pending" }),
  hrMoneyColumn("cashrapido", "Rapido cash pending", "cash_rapido", { head: "Rapido cash<br>pending" }),
  // HR's adjustment of the final salary (the user, 9 Dec 2026): plus or minus on the Net pay, with a remark.
  hrMoneyColumn("adjust", "Adjustment", "adjustment", { cell: hrAdjustCell }),
  { key: "net", name: "Net pay", head: "Net<br>pay", number: true, money: true, foot: "sum", values: row => [row.net_pay], cell: row => `<b>${hrMoney(row.net_pay)}</b>` },
  { key: "check", name: "To check", cls: "hr-check", values: row => (row.notes.length ? [...new Set(row.notes.map(hrNoteKind))] : [HR_NOTHING]), order: row => row.notes.length,
    cell: row => row.notes.map(note => `<span class="hr-note">${hrEsc(note)}</span>`).join("") + hrMissedCell(row) },
];

// ── The figures of the sheet: six cards, and the other eighteen in the list under them ──────
// The user, 19 Dec 2026: "Salary's cards: I propose, he corrects". Nothing left the sheet or the Excel. The order is
// his of 7 and 8 Dec 2026, Net pay last. Pressing a figure shows the drivers who have it (has); pressing it again, everyone.
//   { key, label, group, amount(totals, sheet), line, note, has(row) };  no group: a card
const HR_FIGURES = [
  { key: "total", label: "Total", amount: t => hrMoney(t.total), note: t => `${fmtNum(t.drivers)} drivers, before anything is taken off` },
  { key: "debit", label: "Debit", amount: t => hrMoney(t.debit || 0), note: () => "Penalties and operation advances", has: row => row.debit },
  { key: "challan", label: "Challan debit", amount: t => hrMoney(t.challan_debit || 0), note: () => "Challans of this debit month", has: row => row.challan_debit },
  { key: "check", label: "Drivers to check", amount: t => fmtNum(t.to_check), note: () => "The reason is in the last column", bad: t => t.to_check, has: row => row.notes.length },
  { key: "missed", label: "Missed punch-outs", amount: (t, sheet) => (sheet.missed_punches_read ? fmtNum(t.missed_punches) : "–"),
    note: (t, sheet) => (sheet.missed_punches_read ? "An In with no Out counts as absent" : "Not read from Truein just now"), bad: t => t.missed_punches, has: row => row.missed_punches.length },
  { key: "net", label: "Net pay", amount: t => hrMoney(t.net_pay), note: () => "What goes to the drivers", lead: true },

  { key: "drivers", group: "What is earned", label: "Drivers", amount: t => fmtNum(t.drivers), has: row => row.total != null },
  { key: "pay", group: "What is earned", label: "Pay for hours", amount: t => hrMoney(t.attendance_pay), has: row => row.attendance_pay },
  { key: "ot", group: "What is earned", label: "Overtime (OT)", amount: t => hrMoney(t.ot_pay), has: row => row.ot_pay },
  { key: "share", group: "What is earned", label: "Share of Trip Fare", amount: t => hrMoney(t.revenue_share), has: row => row.revenue_share },
  { key: "incentive", group: "What is earned", label: "Attendance incentive", whole: true, amount: t => hrMoney(t.incentive), has: row => row.incentive },
  { key: "quality", group: "What is earned", label: "Quality incentive", whole: true, amount: t => hrMoney(t.quality), has: row => row.quality },
  { key: "senior", group: "What is earned", label: "Senior driver incentive", whole: true, amount: t => hrMoney(t.senior), has: row => row.senior },
  { key: "top", group: "What is earned", label: "Top revenue incentive", whole: true, amount: t => hrMoney(t.top), has: row => row.top },

  // The debits other than HR's advance are the Debit card; these have lines of their own (the user, 7 Dec 2026).
  { key: "maintenance", group: "What comes off", label: "Maintenance debit", amount: t => hrMoney(t.maintenance_debit || 0), has: row => row.maintenance_debit },
  { key: "uniform", group: "What comes off", label: "Uniform and kit debit", amount: t => hrMoney(t.uniform_debit || 0), has: row => row.uniform_debit },
  { key: "advance", group: "What comes off", label: "Salary advance (HR)", amount: t => hrMoney(t.salary_advance || 0), has: row => row.salary_advance },
  { key: "room", group: "What comes off", label: "Driver room charge", amount: t => hrMoney(t.room_charge || 0), has: row => row.room_charge },
  { key: "mmt", group: "What comes off", label: "MMT cash pending", amount: t => hrMoney(t.cash_mmt || 0), has: row => row.cash_mmt },
  { key: "uber", group: "What comes off", label: "Uber cash pending", amount: t => hrMoney(t.cash_uber || 0), has: row => row.cash_uber },
  { key: "rapido", group: "What comes off", label: "Rapido cash pending", amount: t => hrMoney(t.cash_rapido || 0), has: row => row.cash_rapido },

  // Credit is every credit of Driver Debit Credit; the arrears among them in small type (the user, 9 Dec 2026).
  { key: "credit", group: "Added after that", label: "Credit", amount: t => hrMoney((t.credit || 0) + (t.arrear || 0)),
    line: t => `of which Arrear ${hrMoney(t.arrear || 0)}`, has: row => row.credit || row.arrear },
  // Grant and adjustment: HR's changes after the system's salary (the user, 9 Dec 2026).
  { key: "grants", group: "Added after that", label: "HR grants", amount: t => hrMoney(t.hr_grant || 0),
    line: t => (t.hr_grant_drivers ? `${t.hr_grant_drivers} drivers, inside the incentives` : "Inside the incentives"), has: row => row.incentive_grant },
  { key: "adjustment", group: "Added after that", label: "Adjustment", amount: t => hrMoney(t.adjustment || 0),
    line: t => (t.adjustment_drivers ? `${t.adjustment_drivers} drivers` : "Plus or minus, with a remark"), has: row => row.adjustment },
];

function hrFigurePick(key) {
  _hr.figure = _hr.figure === key ? "" : key;
  hrRender();
}

function hrFigures(sheet) {
  const t = sheet.totals;
  pgCards("#hrCards", HR_FIGURES.filter(f => !f.group).map(f => ({
    key: f.key, label: f.label, value: f.amount(t, sheet), note: f.note(t, sheet), on: _hr.figure === f.key,
    tone: f.lead ? "lead" : f.bad && f.bad(t) ? "bad" : "", onClick: f.has ? hrFigurePick : null })));
  $("#hrLines").innerHTML = [...new Set(HR_FIGURES.map(f => f.group).filter(Boolean))].map(group => `<section><h4>${group}</h4>`
    + HR_FIGURES.filter(f => f.group === group).map(f => `<button type="button" class="pg-line${_hr.figure === f.key ? " on" : ""}" aria-pressed="${_hr.figure === f.key}" ${onAttr("hrFigurePick", f.key)}>`
      + `<span>${f.label}${f.whole && !sheet.full_month ? " <small>whole month only</small>" : ""}${f.line ? ` <small>${f.line(t)}</small>` : ""}</span><b>${f.amount(t, sheet)}</b></button>`).join("") + "</section>").join("");
  const more = $("#hrMore");
  if (more.hidden) {   // opened or closed, it stays as this user left it
    more.hidden = false;
    more.open = pgStore("hrMore") !== "closed";
    more.addEventListener("toggle", () => pgStore("hrMore", more.open ? "open" : "closed"));
  }
}

function hrRender() {
  if (!_hr.sheet) return;
  const sheet = _hr.sheet, totals = sheet.totals;
  const range = sheet.from === sheet.to ? hrDayText(sheet.from) : `${hrDayText(sheet.from)} to ${hrDayText(sheet.to)}`;
  $("#hrSub").textContent = sheet.submission
    ? `${range}, as submitted by ${sheet.submission.submitted_by} on ${hrStampText(sheet.submission.submitted_at)}. Locked: a change in Truein since then does not move it`
    : `${range}, ${sheet.full_month ? "the whole month" : "part of the month: pay is for these days only"} · read from Truein just now`;
  // What the sheet could not know, or what somebody has to put right. The rules themselves are behind the i.
  const said = sheet.submission ? [] : [
    sheet.running_today && "Today is still running, so today's attendance can still change.",
    !sheet.full_month && "The incentives are decided on the whole month.",
    !sheet.missed_punches_read ? "Missed punch-outs could not be read from Truein just now: press Get data again to see them."
      : totals.missed_punches && "A missed punch-out counts as absent until it is corrected in Truein. Correct it there, then press Get data again.",
    !sheet.challans_read ? "The challan register could not be read just now, so the quality incentive is not decided: press Get data again."
      : sheet.challans_without_driver && `${sheet.challans_without_driver} ${sheet.challans_without_driver === 1 ? "challan" : "challans"} in these dates name no driver from the master, so they count against nobody: name the driver on the Challans page.`,
  ].filter(Boolean);
  $("#hrAbout").textContent = said.join(" ");
  $("#hrAbout").hidden = !said.length;
  hrSubmitBar(sheet);
  hrFigures(sheet);
  pgRender({ name: "hr", body: "#hrBody", table: "#hrRows", foot: "#hrFoot", count: "#hrCount", noun: "people",
    key: row => row.truein_id, rows: hrSearched, total: () => sheet.rows.length, rowClass: row => (row.notes.length ? "hr-flag" : ""),
    empty: "Nobody matches. Press Clear filters to see everyone." });
  $("#hrClear").hidden = $("#hrClear").hidden && !_hr.figure;   // a card pressed is a filter too
  hrTopScroll();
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

function hrStampText(iso) { return whenText(iso + "Z", { year: true }); }   // a UTC time from the server

function hrMonthText(month) { return monthText(month); }

function hrSubmitBar(sheet) {
  const bar = $("#hrSubmitBar"), done = sheet.submission, month = sheet.from.slice(0, 7);
  if (done) {
    bar.className = "hr-submit hr-submitted";
    bar.innerHTML = `<b>${hrMonthText(month)} salary submitted</b>
      <span>by ${hrEsc(done.submitted_by)} on ${hrEsc(hrStampText(done.submitted_at))} · net pay ${hrMoney(done.net_pay)} · challans debited ${hrMoney(done.challan_debit)} · debits ${hrMoney(sheet.totals.debit || 0)} · salary advances ${hrMoney(sheet.totals.salary_advance || 0)} · maintenance debits ${hrMoney(sheet.totals.maintenance_debit || 0)} · credits ${hrMoney(sheet.totals.credit || 0)}</span>
      <button type="button" class="btn secondary xs" ${onAttr("hrOpenSalaryProof", done.id)} data-el>Open payment proof</button>
      ${isAdmin() ? `<button type="button" class="btn secondary xs" ${onAttr("hrReopen", month)}>Reopen</button>` : ""}`;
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
  const sheet = _hr.sheet, picked = $("#hrSubmitFile").files[0], say = text => { $("#hrSubmitMessage").textContent = text || ""; };
  if (!sheet) return;
  if (!picked) { say("Attach the proof of payment: a PDF or a photo."); return; }
  const file = await dcFit(picked);
  if (file.size > DC_MAX_BYTES) { say("The proof of payment must be 4 MB or smaller."); return; }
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
  const reason = await askText(`Reopen the ${hrMonthText(month)} salary? Its challans go back to not debited and HR must submit it again. Why is it reopened?`,
    { title: "Reopen the salary", okText: "Reopen", label: "Reason", minLength: 3 });
  if (reason === null) return;
  try {
    const done = await api("/api/eee-taxi/hr/salary/reopen", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ month, reason }) });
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
  const top = $("#hrTopScroll"), wrap = $("#hrBody .ed-table-wrap");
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
