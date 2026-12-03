// EEE-Taxi -> Challans: the register of traffic challans on our vehicles (its own tab, not part of HR).
// A challan's vehicle is picked from the vehicle master and its driver from the driver master; the old Excel
// list can be uploaded, checked first and added on confirming. Uses $, $$, api from index.html and hrEsc,
// hrMoney from the salary script.

const CH_API = "/api/eee-taxi/challans";
// editing: the row in the form (null for a new challan). file: the Excel list checked and waiting to be added.
const _ch = { rows: [], lookups: null, started: false, editing: null, file: null };

function chInit() {
  if (_ch.started) return;
  _ch.started = true;
  chListen();
  chLoad();
}

function chSay(text) { $("#chMessage").textContent = text || ""; }

async function chLoad() {
  $("#chPane").classList.add("mis-loading");
  $("#chLoaderText").textContent = "Getting the challans…";
  try {
    const body = await api(CH_API);
    _ch.rows = body.rows;
    _ch.lookups = body.lookups;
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
  $("#chDrivers").innerHTML = options(_ch.lookups.drivers.map(driver => chDriverText(driver.id, driver.name)));
  const years = [...new Set(_ch.rows.map(row => row.offence_at.slice(0, 4)).filter(Boolean))].sort().reverse();
  const picked = $("#chYear").value;
  $("#chYear").innerHTML = '<option value="">All years</option>' + years.map(year => `<option>${year}</option>`).join("");
  if (years.includes(picked)) $("#chYear").value = picked;
}

function chWhenText(iso) {   // "2026-11-05T14:30" -> "5 Nov 2026, 14:30"
  if (!iso) return "";
  const [day, clock] = iso.split("T"), [year, month, date] = day.split("-").map(Number);
  const text = new Date(Date.UTC(year, month - 1, date)).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  return clock && clock !== "00:00" ? `${text}, ${clock}` : text;
}

function chShown() {
  const q = $("#chSearch").value.trim().toLowerCase(), show = $("#chShow").value, year = $("#chYear").value;
  return _ch.rows.filter(row => {
    if (year && !row.offence_at.startsWith(year)) return false;
    if (q && ![row.challan_no, row.vehicle_no, row.driver_name, row.driver_id, row.offence, row.location].some(text => text.toLowerCase().includes(q))) return false;
    if (show === "unpaid") return !row.paid;
    if (show === "paid") return row.paid;
    if (show === "undebited") return !row.driver_debit;
    if (show === "fix") return row.issues.length > 0;
    return true;
  });
}

function chTick(on, yes, no) { return on ? `<span class="ch-yes">${yes}</span>` : `<span class="ch-no">${no}</span>`; }

function chRow(row) {
  const driver = row.driver_name || row.driver_id
    ? `<b>${hrEsc(row.driver_name || row.driver_id)}</b><span class="hr-sub">${hrEsc(row.driver_id || "not in the driver master")}</span>` : '<span class="ch-no">Not named</span>';
  return `<tr class="${row.issues.length ? "hr-flag" : ""}">
    <td class="ch-when">${hrEsc(chWhenText(row.offence_at)) || '<span class="ch-no">No date</span>'}</td>
    <td>${hrEsc(row.challan_no)}</td>
    <td><b>${hrEsc(row.vehicle_no)}</b></td>
    <td>${driver}</td>
    <td>${hrEsc(row.offence)}<span class="hr-sub">${hrEsc(row.location)}</span></td>
    <td class="num"><b>${hrMoney(row.amount)}</b></td>
    <td>${hrEsc(row.status)}</td>
    <td>${chTick(row.paid, "Paid", "Not paid")}<span class="hr-sub">${hrEsc(row.payment_note)}</span>${chQuick(row, "paid", "Mark paid", "Mark not paid")}</td>
    <td>${chTick(row.driver_debit, "Debited", "No")}${chQuick(row, "driver_debit", "Mark debited", "Mark not debited")}</td>
    <td>${row.issues.map(issue => `<span class="hr-note">${hrEsc(issue)}</span>`).join("")}<span class="hr-sub">${hrEsc(row.remarks)}</span></td>
    <td><button type="button" class="btn secondary xs" onclick="chOpen(this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Edit challan ${hrEsc(row.challan_no)}">Edit</button></td>
  </tr>`;
}

// One click on a row changes whether the challan is paid, or debited from the driver; Edit changes the rest.
function chQuick(row, field, turnOn, turnOff) {
  return `<button type="button" class="ch-quick" data-id="${hrEsc(row.id)}" data-field="${field}" onclick="chToggle(this)">${row[field] ? turnOff : turnOn}</button>`;
}

function chBody(row) {   // a row as the server takes it back
  const { id, issues, source, ...body } = row;
  return body;
}

async function chToggle(button) {
  const row = _ch.rows.find(found => found.id === button.dataset.id), field = button.dataset.field;
  if (!row) return;
  button.disabled = true;
  try {
    const saved = await api(`${CH_API}/${row.id}`, { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...chBody(row), [field]: !row[field] }) });
    _ch.rows = _ch.rows.map(found => (found.id === saved.id ? saved : found));
    chRender();
    chSay("");
  } catch (error) { chSay(error.message); button.disabled = false; }
}

function chRender() {
  const rows = chShown(), sum = list => list.reduce((total, row) => total + row.amount, 0);
  const unpaid = rows.filter(row => !row.paid), debited = rows.filter(row => row.driver_debit);
  $("#chSums").innerHTML = [
    ["", "Challans", rows.length],
    ["", "Penalties", hrMoney(sum(rows))],
    [unpaid.length ? "check" : "", `Not paid (${unpaid.length})`, hrMoney(sum(unpaid))],
    ["", `Debited from drivers (${debited.length})`, hrMoney(sum(debited))],
    ["", "To fix", rows.filter(row => row.issues.length).length],
  ].map(([cls, label, value]) => `<div class="hr-sum ${cls}"><span>${label}</span><b>${value}</b></div>`).join("");
  $("#chCount").textContent = rows.length === _ch.rows.length ? `${rows.length} challans` : `${rows.length} of ${_ch.rows.length} challans`;
  $("#chRows").innerHTML = rows.map(chRow).join("") || `<tr><td colspan="11" class="hr-empty">${_ch.rows.length
    ? "No challan matches." : "No challans yet. Add one, or upload the Excel list."}</td></tr>`;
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
  $("#chDriver").value = row ? chDriverText(row.driver_id, row.driver_name) : "";
  $("#chStatus").value = row ? row.status : "Pending for Payment";
  $("#chPayNote").value = row ? row.payment_note : "";
  $("#chPaid").checked = !!row && row.paid;
  $("#chDebit").checked = !!row && row.driver_debit;
  $("#chRemarks").value = row ? row.remarks : "";
  $("#chDelete").classList.toggle("hidden", !row);
  $("#chFormMessage").textContent = "";
  $("#chModal").classList.remove("hidden");
  $("#chNo").focus();
}

function chClose() {
  $("#chModal").classList.add("hidden");
  $("#chUploadModal").classList.add("hidden");
  _ch.editing = null;
  _ch.file = null;
}

// The driver typed in the form: one from the master's list, nobody, or the name an old challan came with.
function chDriverPicked() {
  const typed = $("#chDriver").value.trim(), row = _ch.editing;
  if (!typed) return { driver_id: "", driver_name: "" };
  const found = _ch.lookups.drivers.find(driver => chDriverText(driver.id, driver.name) === typed || driver.id.toLowerCase() === typed.toLowerCase());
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
      status: $("#chStatus").value, payment_note: $("#chPayNote").value, paid: $("#chPaid").checked,
      driver_debit: $("#chDebit").checked, remarks: $("#chRemarks").value, ...chDriverPicked() };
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

// ---- the old Excel list: checked first, added on confirming ----

async function chSend(file, dryRun) {
  const form = new FormData();
  form.append("file", file);
  form.append("dry_run", dryRun ? "true" : "false");
  return api(`${CH_API}/upload`, { method: "POST", body: form });
}

async function chPicked(input) {
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  chSay("Reading the Excel list…");
  try {
    chReport(await chSend(file, true), file);
    chSay("");
  } catch (error) { chSay(error.message); }
}

function chReport(report, file) {
  _ch.file = report.dry_run ? file : null;
  const lines = [
    ["Challans in the file", report.read],
    [report.dry_run ? "New, to be added" : "Added", `${report.added} (${hrMoney(report.amount)})`],
    [report.dry_run ? "Already in the register, to be updated from the file" : "Updated from the file", report.updated],
    ["Already in the register and the same", report.already_registered],
    ["Repeated in the file", report.repeated_in_file],
    ["Rows that could not be read", report.refused],
    ["Driver found in the driver master", report.drivers_matched],
    ["Driver named, but not in the driver master", report.drivers_not_in_master],
    ["No driver named", report.drivers_not_named],
    ["Vehicles not in the vehicle master", report.vehicles_not_in_master.length],
  ];
  const vehicles = report.vehicles_not_in_master.map(found => `${found.vehicle_no} (${found.challans})`).join(", ");
  $("#chUploadTitle").textContent = report.dry_run ? "Check before adding" : "Challans added";
  $("#chUploadBody").innerHTML = `<ul class="ch-report">${lines.map(([label, value]) => `<li><span>${label}</span><b>${hrEsc(value)}</b></li>`).join("")}</ul>`
    + (vehicles ? `<p class="meta">Not in the vehicle master: ${hrEsc(vehicles)}. Their challans are still added and marked to fix.</p>` : "")
    + (report.refused_rows.length ? `<p class="meta">Could not be read: ${hrEsc(report.refused_rows.join("; "))}</p>` : "");
  $("#chUploadAdd").classList.toggle("hidden", !report.dry_run || !(report.added + report.updated));
  $("#chUploadAdd").textContent = report.added ? `Add ${report.added} challans${report.updated ? " and update " + report.updated : ""}` : `Update ${report.updated} challans`;
  $("#chUploadModal").classList.remove("hidden");
  $("#chUploadClose").focus();
}

async function chAddFile() {
  if (!_ch.file) return;
  $("#chUploadAdd").disabled = true;
  try {
    const report = await chSend(_ch.file, false);
    await chLoad();
    chReport(report, null);
  } catch (error) { $("#chUploadBody").insertAdjacentHTML("beforeend", `<p class="ch-error" role="alert">${hrEsc(error.message)}</p>`); }
  finally { $("#chUploadAdd").disabled = false; }
}

// Wired up from chInit, not as the script loads: $ is defined by the page's own script, which comes after this file.
function chListen() {
  // A message about what was wrong goes as soon as the form is being corrected.
  $("#chModal").addEventListener("input", () => { $("#chFormMessage").textContent = ""; });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && (!$("#chModal").classList.contains("hidden") || !$("#chUploadModal").classList.contains("hidden"))) chClose();
  });
}
