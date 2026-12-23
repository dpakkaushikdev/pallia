// EEE-Taxi -> Challans: the register of traffic challans on our vehicles (its own tab, not part of HR).
// A challan's vehicle is picked from the vehicle master and its driver from the driver master; the old Excel
// list can be uploaded, checked first and added on confirming. Paid is set by hand only, with a proof of
// payment attached. Debited from the driver is set only when HR submits the salary of the challan's debit
// month. Each column heading filters and sorts as in Excel (eee_hr_filter.js).
// Uses $, $$, api, authHeaders from index.html and hrEsc, hrMoney from the salary script.

const CH_API = "/api/eee-taxi/challans";
const CH_PAGE_SIZE = 50;
const CH_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// editing: the row in the form (null for a new challan). paying: the row being marked paid.
// file: the Excel list checked and waiting to be added. existing: its challans already in the register.
// choices: register key -> "remove" | "replace" for those. page: the page of the list shown.
// filters, sort: the Excel-like column filters and sort (none: the last changed first).
// from, to: the offence dates last asked for with Get data (the boxes can hold dates not asked for yet).
const _ch = { rows: [], lookups: null, started: false, editing: null, paying: null, file: null, existing: [],
  choices: {}, report: null, page: 1, filters: {}, sort: null, from: "", to: "" };

const CH_NOT_NAMED = "Not named";
// values: what a column is filtered by; dates are kept as 2026-12-04 so they sort, and shown by text.
const CH_COLUMNS = [
  { key: "updated", name: "Updated", dates: true, values: row => [row.updated_at.slice(0, 10)], text: chDayText, order: row => row.updated_at },
  { key: "offence_at", name: "Offence date", dates: true, values: row => [row.offence_at.slice(0, 10)], text: chDayText, order: row => row.offence_at },
  { key: "challan_no", name: "Challan no", values: row => [row.challan_no] },
  { key: "vehicle", name: "Vehicle", values: row => [row.vehicle_no] },
  { key: "driver", name: "Driver", values: row => [row.driver_name || row.driver_id || CH_NOT_NAMED] },
  { key: "offence", name: "Offence", values: row => [row.offence] },
  { key: "amount", name: "Penalty", number: true, money: true, values: row => [row.amount] },
  { key: "status", name: "Status", values: row => [row.status] },
  { key: "payment", name: "Payment", values: row => [row.paid ? (row.proof ? "Paid" : "Paid, no proof") : "Not paid"] },
  { key: "debit_month", name: "Debit month", head: "Debit<br>month", dates: true, values: row => [row.debit_month], text: chMonthText },
  { key: "debit", name: "Driver debit", head: "Driver<br>debit", values: row => [row.driver_debit ? "Debited" : "No"] },
  { key: "fix", name: "To fix", values: row => (row.issues.length ? row.issues : ["Nothing to fix"]) },
];

function chInit() {
  if (_ch.started) return;
  _ch.started = true;
  filterTable({ name: "ch", state: _ch, columns: CH_COLUMNS, searched: chSearched, render: chFilterRender, head: "#chHead",
    clear: "#chClear", search: "#chSearch", ready: () => !!_ch.lookups, tail: '<th><span class="ch-hide">Edit</span></th>' });
  hrHead(FILTER_TABLES.ch);
  filterListen();
  chListen();
  // The page opens on the month so far; From, To and Get data ask for any other dates (the user, 23 Dec 2026: the
  // register loaded whole was 554 KB an open and grows). The search and the column filters work on what is in.
  const today = dcToday();
  $("#chFrom").value = today.slice(0, 8) + "01";
  $("#chTo").value = today;
  chLoad();
}

// Get data: the one thing that asks the server for other dates. A changed box only lights it.
function chGetData() {
  const from = $("#chFrom").value, to = $("#chTo").value;
  if (from && to && to < from) { chSay("The To date is before the From date."); return; }
  _ch.page = 1;
  return chLoad();
}
function chDatesPending() { return $("#chFrom").value !== _ch.from || $("#chTo").value !== _ch.to; }
function chShowDates() {
  const pending = chDatesPending();
  $("#chGet").classList.toggle("secondary", !pending);
  $("#chGet").title = pending ? "The dates were changed. Press to get the challans of the new dates." : "Get the latest challans of these dates";
}
function chPeriodText() {
  const from = _ch.from, to = _ch.to;
  if (!from && !to) return "Every date";
  if (from && to) return from === to ? dcDayText(from) : `${dcDayText(from)} to ${dcDayText(to)}`;
  return from ? `${dcDayText(from)} onward` : `up to ${dcDayText(to)}`;
}

function chDayText(iso) { return chWhenText(iso, false); }

function chMonthText(month) {   // "2026-11" -> "Nov 2026"
  if (!month) return "";
  const [year, number] = month.split("-").map(Number);
  return `${CH_MONTHS[number - 1]} ${year}`;
}

function chSay(text) { $("#chMessage").textContent = text || ""; }

// The challans whose offence date is in the From and To boxes (a challan with no date rides along: it is one to fix).
async function chLoad() {
  $("#chPane").classList.add("mis-loading");
  $("#chLoaderText").textContent = "Getting the challans…";
  const from = $("#chFrom").value, to = $("#chTo").value, params = new URLSearchParams();
  if (from) params.set("date_from", from);
  if (to) params.set("date_to", to);
  try {
    const body = await api(`${CH_API}?${params}`);
    if (from !== $("#chFrom").value || to !== $("#chTo").value) return;   // other dates were picked meanwhile: their own load fills the list
    _ch.rows = body.rows;
    _ch.lookups = body.lookups;
    _ch.from = from;
    _ch.to = to;
    chShowDates();
    chFillLists();
    chRender();
    chSay("");
  } catch (error) { chSay(error.message); }
  finally { $("#chPane").classList.remove("mis-loading"); }
}

function chDriverText(id, name) { return id ? `${name} (${id})` : name || ""; }

function chFillLists() {
  const options = values => values.map(value => `<option value="${hrEsc(value)}"></option>`).join("");
  $("#chVehicles").innerHTML = options(_ch.lookups.vehicles);
  $("#chOffences").innerHTML = options(_ch.lookups.offences);
  $("#chStatuses").innerHTML = options(_ch.lookups.statuses);
  driverPick($("#chDriver"), { drivers: () => _ch.lookups.drivers, label: driver => chDriverText(driver.id, driver.name) });   // the shared list with photos
}

function chWhenText(iso, withClock = true) {   // "2026-11-05T14:30" -> "5 Nov 2026, 14:30"
  if (!iso) return "";
  const [day, clock] = iso.split("T"), [year, month, date] = day.split("-").map(Number);
  const text = `${date} ${CH_MONTHS[month - 1]} ${year}`;
  return withClock && clock && clock !== "00:00" ? `${text}, ${clock}` : text;
}

// The update date is kept in UTC; shown in the browser's own time.
function chUpdatedText(iso) {
  if (!iso) return "";
  const when = new Date(iso + "Z");
  return when.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

// The rows the search box lets through, before the column filters. The dates were the server's: the list holds
// the offence dates asked for and nothing else.
function chSearched() {
  const q = $("#chSearch").value.trim().toLowerCase();
  return _ch.rows.filter(row => !q || [row.challan_no, row.vehicle_no, row.driver_name, row.driver_id, row.offence, row.location].some(text => text.toLowerCase().includes(q)));
}

// Every filter on: the cards add these up. With no column sorted, the last changed come first.
function chShown() {
  const rows = chSearched().filter(row => hrPassesColumns(row, "", FILTER_TABLES.ch));
  return _ch.sort ? hrSorted(rows, FILTER_TABLES.ch) : [...rows].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
}

function chTick(on, yes, no) { return on ? `<span class="ch-yes">${yes}</span>` : `<span class="ch-no">${no}</span>`; }

function chPayCell(row) {
  if (!row.paid) {
    return `<span class="ch-no">Not paid</span><span class="hr-sub">${hrEsc(row.payment_note)}</span>
      <button type="button" class="ch-quick" onclick="chPayOpen(this.dataset.id)" data-id="${hrEsc(row.id)}">Mark paid</button>`;
  }
  const proof = row.proof
    ? `<button type="button" class="ch-quick" onclick="chProof(this.dataset.id, this)" data-id="${hrEsc(row.id)}" title="${hrEsc(row.proof.name)}">Open proof</button>`
    : '<span class="hr-sub ch-noproof">No proof attached</span>';
  const when = row.paid_at ? `<span class="hr-sub">${hrEsc(chUpdatedText(row.paid_at))}</span>` : "";
  return `<span class="ch-yes">Paid</span>${when}<span class="hr-sub">${hrEsc(row.payment_note)}</span>${proof}
    <button type="button" class="ch-quick ch-undo" onclick="chUnpay(this)" data-id="${hrEsc(row.id)}">Mark not paid</button>`;
}

function chRow(row) {
  const driver = row.driver_name || row.driver_id
    ? `<b>${hrEsc(row.driver_name || row.driver_id)}</b><span class="hr-sub">${hrEsc(row.driver_id || "not in the driver master")}</span>` : '<span class="ch-no">Not named</span>';
  return `<tr class="${row.issues.length ? "hr-flag" : ""}">
    <td class="ch-when">${hrEsc(chUpdatedText(row.updated_at))}<span class="hr-sub">${hrEsc(row.updated_by)}</span></td>
    <td class="ch-when">${hrEsc(chWhenText(row.offence_at)) || '<span class="ch-no">No date</span>'}</td>
    <td>${hrEsc(row.challan_no)}</td>
    <td><b>${hrEsc(row.vehicle_no)}</b></td>
    <td>${driver}</td>
    <td>${hrEsc(row.offence)}<span class="hr-sub">${hrEsc(row.location)}</span></td>
    <td class="num"><b>${hrMoney(row.amount)}</b></td>
    <td>${hrEsc(row.status)}</td>
    <td>${chPayCell(row)}</td>
    <td class="ch-when">${row.debit_month ? `<b>${chMonthText(row.debit_month)}</b>` : '<span class="ch-no">Not set</span>'}</td>
    <td>${chTick(row.driver_debit, "Debited", "No")}${row.driver_debit && !row.debit_locked ? '<span class="hr-sub">Before salary submission</span>' : ""}</td>
    <td>${row.issues.map(issue => `<span class="hr-note">${hrEsc(issue)}</span>`).join("")}<span class="hr-sub">${hrEsc(row.remarks)}</span></td>
    <td><button type="button" class="btn secondary xs" onclick="chOpen(this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Edit challan ${hrEsc(row.challan_no)}">Edit</button></td>
  </tr>`;
}

const CH_FIELDS = ["challan_no", "vehicle_no", "offence_at", "location", "offence", "amount", "status", "payment_note",
  "driver_id", "driver_name", "debit_month", "remarks"];
function chBody(row) { return Object.fromEntries(CH_FIELDS.map(field => [field, row[field]])); }   // a row as the server takes it back

function chReplaceRow(saved) {
  _ch.rows = _ch.rows.map(found => (found.id === saved.id ? saved : found));
  chRender();
}

// The cards add up the challans every filter lets through, as the MIS cards do.
function chCards(rows) {
  const sum = list => list.reduce((total, row) => total + row.amount, 0), count = n => n.toLocaleString("en-IN");
  const unpaid = rows.filter(row => !row.paid), paid = rows.filter(row => row.paid), debited = rows.filter(row => row.driver_debit);
  const noDriver = rows.filter(row => !row.driver_id && !row.driver_name), notInMaster = rows.filter(row => !row.driver_id && row.driver_name);
  const noProof = paid.filter(row => !row.proof).length;
  const period = chPeriodText();
  return [
    ["lead", "Challans", count(rows.length), "", `${period}, by offence date${Object.keys(_ch.filters).length || $("#chSearch").value.trim() ? ", filtered" : ""}`],
    ["fare", "Penalty", hrMoney(sum(rows)), "", "All the challans together"],
    ["avg", "Not paid", hrMoney(sum(unpaid)), `${count(unpaid.length)} challans`, "Waiting for payment"],
    ["km", "Paid", hrMoney(sum(paid)), `${count(paid.length)} challans`, noProof ? `${count(noProof)} with no proof attached` : "Each with its proof"],
    ["rate", "Debited from drivers", hrMoney(sum(debited)), `${count(debited.length)} challans`, "Taken from a submitted salary"],
    ["billed", "No driver named", count(noDriver.length), "", notInMaster.length ? `${count(notInMaster.length)} more named but not in the driver master` : "Count against nobody"],
  ].map(([tone, label, value, line, note]) => ({ key: label, tone, label, value, line, note }));
}

function chFilter() { _ch.page = 1; chRender(); }
function chFilterRender() { _ch.page = 1; chRender(); }

function chRender() {
  const rows = chShown();
  pgCards("#chCards", chCards(rows));
  const pages = Math.max(1, Math.ceil(rows.length / CH_PAGE_SIZE));
  _ch.page = Math.min(Math.max(1, _ch.page), pages);
  const first = (_ch.page - 1) * CH_PAGE_SIZE, shown = rows.slice(first, first + CH_PAGE_SIZE);
  $("#chCount").textContent = rows.length
    ? `${first + 1}–${first + shown.length} of ${rows.length} challans${rows.length === _ch.rows.length ? "" : ` (${_ch.rows.length} in the register)`}`
    : "";
  $("#chRows").innerHTML = shown.map(chRow).join("") || `<tr><td colspan="13" class="hr-empty">${_ch.rows.length
    ? "No challan matches. Press Clear filters to see them all." : "No challans yet. Add one, or upload the Excel list."}</td></tr>`;
  // A phone reads the register as cards: the challan and its cab, the penalty, and where it stands.
  $("#chList").innerHTML = shown.map(row => pgRow({
    key: row.id,
    main: hrEsc(row.challan_no || "(no number)"),
    meta: `${hrEsc(row.vehicle_no || "")}${row.offence ? " · " + hrEsc(row.offence) : ""}${row.driver_name ? " · " + hrEsc(row.driver_name) : ""}`,
    side: hrMoney(row.amount),
    sideNote: row.paid ? "Paid" : "Not paid",
    acts: `<button type="button" class="btn secondary xs" onclick="chOpen('${row.id}')">Edit</button>`,
  })).join("") || `<div class="hr-empty">${_ch.rows.length ? "No challan matches." : "No challans yet."}</div>`;
  const unpaid = rows.filter(row => !row.paid);
  $("#chSub").textContent = `${rows.length.toLocaleString("en-IN")} challan${rows.length === 1 ? "" : "s"} · `
    + `${hrMoney(unpaid.reduce((total, row) => total + row.amount, 0))} not paid`;
  chPager(pages);
  hrFilterMarks(FILTER_TABLES.ch);
}

function chPager(pages) {
  const page = _ch.page;
  const go = (to, text, label, off) => `<button type="button" class="btn secondary sm" onclick="chGoPage(${to})" aria-label="${label}"${off ? " disabled" : ""}>${text}</button>`;
  const html = go(1, "« First", "First page", page <= 1) + go(page - 1, "‹ Previous", "Previous page", page <= 1) +
    `<span>Page <b>${page}</b> of <b>${pages}</b></span>` + go(page + 1, "Next ›", "Next page", page >= pages) + go(pages, "Last »", "Last page", page >= pages);
  $$(".ch-pager").forEach(pager => { pager.innerHTML = html; });
}

function chGoPage(page) {
  _ch.page = page;
  chRender();
  $("#chPane .ed-table-wrap").scrollTop = 0;
}

// ---- adding and changing a challan ----

function chOpen(id) {
  const row = id ? _ch.rows.find(found => found.id === id) : null;
  _ch.editing = row || null;
  $("#chModalTitle").textContent = row ? `Challan ${row.challan_no}` : "New challan";
  $("#chNo").value = row ? row.challan_no : "";
  $("#chVehicle").value = row ? row.vehicle_no : "";
  const [day, clock] = (row ? row.offence_at : "").split("T");
  $("#chDate").value = day || "";
  $("#chTime").value = clock || "";
  $("#chAmount").value = row ? row.amount : "";
  $("#chOffence").value = row ? row.offence : "";
  $("#chLocation").value = row ? row.location : "";
  const chDriver = row && row.driver_id ? _ch.lookups.drivers.find(found => found.id === row.driver_id) : null;
  driverPickSet($("#chDriver"), chDriver, row ? row.driver_name : "");
  $("#chStatus").value = row ? row.status : "Pending for Payment";
  $("#chPayNote").value = row ? row.payment_note : "";
  $("#chPaidText").textContent = row && row.paid ? `Paid${row.paid_at ? " on " + chUpdatedText(row.paid_at) : ""}${row.paid_by ? " by " + row.paid_by : ""}.`
    : "Not paid. Mark it paid from the list, with the proof of payment attached.";
  $("#chDebitMonth").value = row ? row.debit_month : "";
  $("#chDebitMonth").disabled = !!row && row.debit_locked;
  $("#chDebitText").textContent = row && row.debit_locked ? `Debited from the driver's ${chMonthText(row.debit_month)} salary: driver, penalty and debit month are locked.`
    : row && row.driver_debit ? "Marked debited before salary submission." : "Marked debited when that month's salary is submitted.";
  $("#chRemarks").value = row ? row.remarks : "";
  $("#chDelete").classList.toggle("hidden", !row);
  $("#chFormMessage").textContent = "";
  $("#chModal").classList.remove("hidden");
  $("#chNo").focus();
}

function chClose() {
  ["#chModal", "#chUploadModal", "#chPayModal"].forEach(id => $(id).classList.add("hidden"));
  _ch.editing = null;
  _ch.paying = null;
  _ch.file = null;
}

// The driver typed in the form: one from the master's list, nobody, or the name an old challan came with.
function chDriverPicked() {
  const typed = $("#chDriver").value.trim(), row = _ch.editing;
  if (!typed) return { driver_id: "", driver_name: "" };
  const found = driverPicked($("#chDriver"));
  if (found) return { driver_id: found.id, driver_name: found.name };
  if (row && !row.driver_id && row.driver_name === typed) return { driver_id: "", driver_name: typed };
  throw new Error("Pick the driver from the list: drivers come from the driver master.");
}

async function chSave() {
  const say = text => { $("#chFormMessage").textContent = text || ""; };
  let body;
  try {
    const day = $("#chDate").value, clock = $("#chTime").value;
    if (clock && !day) throw new Error("Enter the offence date as well as the time.");
    body = { challan_no: $("#chNo").value, vehicle_no: $("#chVehicle").value, offence_at: day ? `${day}T${clock || "00:00"}` : "",
      amount: Number($("#chAmount").value || 0), offence: $("#chOffence").value, location: $("#chLocation").value,
      status: $("#chStatus").value, payment_note: $("#chPayNote").value,
      debit_month: $("#chDebitMonth").value, remarks: $("#chRemarks").value, ...chDriverPicked() };
    if (!body.challan_no.trim() || !body.vehicle_no.trim()) throw new Error("Enter the challan number and the vehicle number.");
    if (!Number.isInteger(body.amount) || body.amount < 0) throw new Error("The penalty amount is a whole number of rupees.");
  } catch (error) { say(error.message); return; }
  $("#chSaveBtn").disabled = true;
  try {
    const row = _ch.editing;
    await api(row ? `${CH_API}/${row.id}` : CH_API, { method: row ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    chClose();
    await chLoad();
  } catch (error) { say(error.message); }
  finally { $("#chSaveBtn").disabled = false; }
}

async function chRemove() {
  const row = _ch.editing;
  if (!row || !window.confirm(`Remove challan ${row.challan_no} from the register? This cannot be undone.`)) return;
  try {
    await api(`${CH_API}/${row.id}`, { method: "DELETE" });
    chClose();
    await chLoad();
  } catch (error) { $("#chFormMessage").textContent = error.message; }
}

// ---- paid: by hand, with the proof of payment ----

function chPayOpen(id) {
  const row = _ch.rows.find(found => found.id === id);
  if (!row) return;
  _ch.paying = row;
  $("#chPayTitle").textContent = `Mark challan ${row.challan_no} paid`;
  $("#chPayWhat").textContent = `${row.vehicle_no} · ${row.offence || "offence not given"} · ${hrMoney(row.amount)}`;
  $("#chPayFile").value = "";
  $("#chPayNote2").value = row.payment_note || "";
  $("#chPayMessage").textContent = "";
  $("#chPayModal").classList.remove("hidden");
  $("#chPayFile").focus();
}

async function chPaySave() {
  const row = _ch.paying, file = $("#chPayFile").files[0], say = text => { $("#chPayMessage").textContent = text || ""; };
  if (!row) return;
  if (!file) { say("Attach the proof of payment: a PDF or a photo."); return; }
  if (file.size > 5 * 1024 * 1024) { say("The proof of payment must be 5 MB or smaller."); return; }
  const form = new FormData();
  form.append("proof", file);
  form.append("note", $("#chPayNote2").value);
  $("#chPaySaveBtn").disabled = true;
  try {
    const saved = await api(`${CH_API}/${row.id}/payment`, { method: "POST", body: form });
    chClose();
    chReplaceRow(saved);
    chSay("");
  } catch (error) { say(error.message); }
  finally { $("#chPaySaveBtn").disabled = false; }
}

async function chUnpay(button) {
  const row = _ch.rows.find(found => found.id === button.dataset.id);
  if (!row || !window.confirm(`Mark challan ${row.challan_no} not paid? Its proof of payment is removed too.`)) return;
  button.disabled = true;
  try { chReplaceRow(await api(`${CH_API}/${row.id}/payment`, { method: "DELETE" })); chSay(""); }
  catch (error) { chSay(error.message); button.disabled = false; }
}

// The proof is fetched with the sign-in token, then shown in a new tab (opened first, so no pop-up blocker stops it).
async function chProof(id, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await fetch(`${CH_API}/${id}/proof?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the proof of payment. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); chSay(error.message); }
  finally { button.disabled = false; }
}

// ---- the Excel list: checked first; challans already in the register are each left out or replaced ----

async function chSend(file, dryRun, replace) {
  const form = new FormData();
  form.append("file", file);
  form.append("dry_run", dryRun ? "true" : "false");
  if (replace) form.append("replace", JSON.stringify(replace));
  return api(`${CH_API}/upload`, { method: "POST", body: form });
}

async function chPicked(input) {
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  chSay("Reading the Excel list…");
  try {
    const report = await chSend(file, true);
    _ch.file = file;
    _ch.existing = report.existing;
    _ch.choices = {};
    _ch.report = report;
    chCheckView();
    chSay("");
  } catch (error) { chSay(error.message); }
}

function chAmountCell(register, file) {
  return register === file || !file ? `<td class="num">${hrMoney(register)}</td><td class="num ch-same">${file ? hrMoney(file) : "empty"}</td>`
    : `<td class="num">${hrMoney(register)}</td><td class="num ch-diff">${hrMoney(file)}</td>`;
}

function chExistingRow(found) {
  const choice = _ch.choices[found.key] || "";
  const pick = (value, text) => `<button type="button" class="btn ${choice === value ? "" : "secondary "}xs" aria-pressed="${choice === value}"
    data-key="${hrEsc(found.key)}" data-choice="${value}" onclick="chChoose(this)">${text}</button>`;
  return `<tr class="${choice === "remove" ? "ch-left-out" : choice === "replace" ? "ch-replacing" : ""}">
    <td>${hrEsc(found.challan_no)}<span class="hr-sub">${hrEsc(found.vehicle_no)}</span></td>
    <td>${hrEsc(found.offence)}${found.paid ? '<span class="hr-sub">Paid in the register</span>' : ""}</td>
    ${chAmountCell(found.amount, found.file_amount)}
    <td class="ch-picks">${pick("remove", "Remove")}${pick("replace", "Replace")}</td>
  </tr>`;
}

function chChoose(button) {
  _ch.choices = { ..._ch.choices, [button.dataset.key]: button.dataset.choice };
  chCheckView();
}

function chChooseAll(choice) {
  _ch.choices = Object.fromEntries(_ch.existing.map(found => [found.key, choice]));
  chCheckView();
}

function chCheckView() {
  const report = _ch.report, existing = _ch.existing;
  const replace = existing.filter(found => _ch.choices[found.key] === "replace").length;
  const undecided = existing.filter(found => !_ch.choices[found.key]).length;
  const lines = [
    ["Challans in the file", report.read],
    ["New, to be added", `${report.added} (${hrMoney(report.amount)})`],
    ["Already in the register", existing.length],
    ["Repeated in the file (first kept)", report.repeated_in_file],
    ["Rows that could not be read", report.refused],
    ["New: driver found in the driver master", report.drivers_matched],
    ["New: driver named, but not in the driver master", report.drivers_not_in_master],
    ["New: no driver named", report.drivers_not_named],
  ];
  const vehicles = report.vehicles_not_in_master.map(found => `${found.vehicle_no} (${found.challans})`).join(", ");
  const table = existing.length ? `<h4 class="ch-sub">Already in the register (${existing.length})</h4>
    <p class="meta">Matched by challan number and offence. <b>Remove</b> leaves the challan out of this upload. <b>Replace</b> overwrites the register with the file; an empty cell in the file keeps what the register has. Paid is never changed by an upload.</p>
    <div class="ch-picks-all"><button type="button" class="btn secondary xs" onclick="chChooseAll('remove')">Remove all</button><button type="button" class="btn secondary xs" onclick="chChooseAll('replace')">Replace all</button></div>
    <div class="ch-existing"><table class="data-table"><thead><tr><th>Challan no</th><th>Offence</th><th class="num">Amount, register</th><th class="num">Amount, file</th><th><span class="ch-hide">Choice</span></th></tr></thead>
    <tbody>${existing.map(chExistingRow).join("")}</tbody></table></div>` : "";
  $("#chUploadTitle").textContent = "Check before adding";
  $("#chUploadBody").innerHTML = `<ul class="ch-report">${lines.map(([label, value]) => `<li><span>${label}</span><b>${hrEsc(value)}</b></li>`).join("")}</ul>`
    + (vehicles ? `<p class="meta">Not in the vehicle master: ${hrEsc(vehicles)}. Their challans are still added and marked to fix.</p>` : "")
    + (report.refused_rows.length ? `<p class="meta">Could not be read: ${hrEsc(report.refused_rows.join("; "))}</p>` : "")
    + table;
  const total = report.added + replace, add = $("#chUploadAdd");
  add.classList.remove("hidden");
  add.disabled = undecided > 0 || total === 0;
  add.textContent = undecided ? `Choose Remove or Replace for ${undecided} more`
    : total === 0 ? "Nothing to add" : [report.added ? `Add ${report.added}` : "", replace ? `replace ${replace}` : ""].filter(Boolean).join(" and ") + (total === 1 ? " challan" : " challans");
  $("#chUploadModal").classList.remove("hidden");
}

async function chAddFile() {
  if (!_ch.file) return;
  const replace = _ch.existing.filter(found => _ch.choices[found.key] === "replace").map(found => found.key);
  $("#chUploadAdd").disabled = true;
  try {
    const report = await chSend(_ch.file, false, replace);
    _ch.file = null;
    await chLoad();
    $("#chUploadTitle").textContent = "Challans added";
    $("#chUploadBody").innerHTML = `<ul class="ch-report">${[
      ["Added", `${report.added} (${hrMoney(report.amount)})`],
      ["Replaced from the file", report.replaced],
      ["Replaced, but the file had nothing new", report.replaced_same],
      ["Left out", report.left_out],
    ].map(([label, value]) => `<li><span>${label}</span><b>${hrEsc(value)}</b></li>`).join("")}</ul>`;
    $("#chUploadAdd").classList.add("hidden");
    $("#chUploadClose").focus();
  } catch (error) {
    $("#chUploadBody").insertAdjacentHTML("beforeend", `<p class="ch-error" role="alert">${hrEsc(error.message)}</p>`);
    $("#chUploadAdd").disabled = false;
  }
}

// Wired up from chInit, not as the script loads: $ is defined by the page's own script, which comes after this file.
function chListen() {
  // A message about what was wrong goes as soon as the form is being corrected.
  $("#chModal").addEventListener("input", () => { $("#chFormMessage").textContent = ""; });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && ["#chModal", "#chUploadModal", "#chPayModal"].some(id => !$(id).classList.contains("hidden"))) chClose();
  });
}
