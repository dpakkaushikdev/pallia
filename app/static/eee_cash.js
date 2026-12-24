// EEE-Taxi -> Operations -> Cash Collection: what a driver hands in at the branch for a client's rides.
// It takes over the AppSheet "Cash Collection Form": branch, driver, client; the client decides the fields below
// (its cash, its online payment with the order ID and a photo, and for Daily Rental the cab); then the parking
// or toll and other expenses with their photo, and remarks. Rows loaded from AppSheet keep their photos there.
// Each column heading filters and sorts as in Excel (eee_hr_filter.js). The prefix is cx: cc is Cost centres.
// Uses $, $$, api, authHeaders, isAdmin from index.html, hrEsc, hrMoney from the salary script and
// dcShrink, dcDayText, dcToday, dcCard, dcDriverText, DC_MONTHS, DC_MAX_BYTES from eee_ops.js.

const CX_API = "/api/eee-taxi/cash-collections";
const CX_PAGE_SIZE = 50;
const CX_SEVERAL = "Several";
const CX_STEP = 10;   // the - and + beside an amount, as in AppSheet
// editing: the row in the form (null for a new one). files: the photos chosen in the form, by kind.
const _cx = { rows: [], lookups: null, started: false, editing: null, files: {}, page: 1, filters: {}, sort: null,
  branch: "", client: "", firstYear: 0 };

const CX_COLUMNS = [
  { key: "date", name: "Date", dates: true, values: row => [row.collected_at.slice(0, 10)], text: dcDayText, order: row => row.collected_at },
  { key: "driver", name: "Driver", values: row => [row.driver_name || row.driver_id] },
  { key: "branch", name: "Branch", values: row => [row.branch] },
  { key: "client", name: "Client", values: row => [row.client] },
  { key: "cash", name: "Cash", number: true, money: true, values: row => [row.cash] },
  { key: "online", name: "Online", number: true, money: true, values: row => [row.online] },
  { key: "order", name: "Order ID", head: "Order<br>ID", values: row => [row.order_ids] },
  { key: "parking", name: "Parking/Toll", head: "Parking<br>/Toll", number: true, money: true, values: row => [row.parking_toll] },
  { key: "misc", name: "Miscellaneous expense", head: "Misc.<br>expense", number: true, money: true, values: row => [row.misc_expense] },
  { key: "photos", name: "Photos", values: row => [row.files.length ? "Kept here" : row.in_appsheet ? "In AppSheet" : "None"] },
  { key: "remarks", name: "Remarks", values: row => [row.remarks] },
  { key: "by", name: "Entered by", head: "Entered<br>by", values: row => [row.entered_by] },
];

function cxInit() {
  if (_cx.started) return;
  _cx.started = true;
  filterTable({ name: "cx", state: _cx, columns: CX_COLUMNS, searched: cxSearched, render: cxFilterRender, head: "#cxHead",
    clear: "#cxClear", search: "#cxSearch", ready: () => !!_cx.lookups, tail: '<th><span class="ch-hide">Edit</span></th>' });
  hrHead(FILTER_TABLES.cx);
  filterListen();
  $("#cxMonth").innerHTML = '<option value="">Whole year</option>' +
    DC_MONTHS.map((name, i) => `<option value="${String(i + 1).padStart(2, "0")}">${name}</option>`).join("");
  const today = dcToday();
  cxYears(Number(today.slice(0, 4)));
  $("#cxYear").value = today.slice(0, 4);
  $("#cxMonth").value = today.slice(5, 7);
  cxExportDates();
  $("#cxModal").addEventListener("input", () => { $("#cxFormMessage").textContent = ""; cxRequired(); });
  $("#cxDriver").addEventListener("change", cxRentalVehicle);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !$("#cxModal").classList.contains("hidden")) cxClose();
  });
  cxLoad();
}

// The phone picks a period as a year and a month (its chips and its filter sheet); this puts the same period in
// the From and To boxes, which are what the page actually asks for.
function cxExportDates() {
  const year = $("#cxYear").value, month = $("#cxMonth").value;
  if (!year) { $("#cxFrom").value = ""; $("#cxTo").value = ""; return; }
  const first = month ? `${year}-${month}-01` : `${year}-01-01`;
  const last = month ? new Date(Number(year), Number(month), 0) : new Date(Number(year), 11, 31);
  const today = dcToday();
  $("#cxFrom").value = first;
  $("#cxTo").value = [last.getFullYear(), String(last.getMonth() + 1).padStart(2, "0"), String(last.getDate()).padStart(2, "0")].join("-");
  if ($("#cxTo").value > today && first <= today) $("#cxTo").value = today;
}
// Get data: the only thing that asks the server for a new period (the user, 17 Dec 2026: "unless get data is
// pressed app should [not] start filtering, it will help us control unwanted egress or computation").
function cxGetData() {
  const from = $("#cxFrom").value, to = $("#cxTo").value;
  if (from && to && to < from) { cxSay("The To date is before the From date."); return; }
  _cx.page = 1;
  return cxLoad();
}
// The phone's year and month boxes: the dates follow them and the list is asked for at once (a chip is itself
// the press). On a computer the dates are typed and Get data asks.
function cxPeriodChanged() { cxExportDates(); return cxLoad(); }
async function cxExport() {
  const from = $("#cxFrom").value, to = $("#cxTo").value;
  if (from && to && to < from) { cxSay("The To date is before the From date."); return; }
  const params = new URLSearchParams();
  if (from) params.set("date_from", from);
  if (to) params.set("date_to", to);
  const button = $("#cxExport");
  button.disabled = true;
  try {
    const resp = await fetch(`${CX_API}/export?${params}`, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    const url = URL.createObjectURL(await resp.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = ((resp.headers.get("content-disposition") || "").match(/filename="([^"]+)"/) || [])[1] || "Cash_Collection.xlsx";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) { cxSay("Download failed: " + error.message); }
  finally { button.disabled = false; }
}

function cxYears(first) {
  const now = Number(dcToday().slice(0, 4)), picked = $("#cxYear").value;
  const years = [];
  for (let year = now; year >= Math.min(first || now, now); year -= 1) years.push(String(year));
  $("#cxYear").innerHTML = years.map(year => `<option>${year}</option>`).join("") + '<option value="">Every year</option>';
  if (picked === "" || years.includes(picked)) $("#cxYear").value = picked;
}

function cxSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

// The dates in the From and To boxes are the one period of this page: the list, the cards and the download all
// follow them (the user, 17 Dec 2026). Nothing is asked of the server until Get data is pressed.
function cxPeriod() { return `${$("#cxFrom").value}|${$("#cxTo").value}`; }

function cxPeriodText() {
  const from = $("#cxFrom").value, to = $("#cxTo").value;
  if (!from && !to) return "Every date";
  if (from && to) return from === to ? dcDayText(from) : `${dcDayText(from)} to ${dcDayText(to)}`;
  return from ? `${dcDayText(from)} onward` : `up to ${dcDayText(to)}`;
}

// The days chosen, at a time: the list is not sent whole, so the page stays quick and little is read.
async function cxLoad() {
  $("#cxPane").classList.add("mis-loading");
  $("#cxLoaderText").textContent = "Getting the cash collections…";
  $("#cxMonth").disabled = !$("#cxYear").value;
  const period = cxPeriod(), params = new URLSearchParams();
  if ($("#cxFrom").value) params.set("date_from", $("#cxFrom").value);
  if ($("#cxTo").value) params.set("date_to", $("#cxTo").value);
  try {
    const body = await api(`${CX_API}?${params}`);
    if (period !== cxPeriod()) return;   // other dates were picked meanwhile: their own load fills the list
    _cx.rows = body.rows;
    _cx.lookups = body.lookups;
    if (body.first_year !== _cx.firstYear) { _cx.firstYear = body.first_year; cxYears(body.first_year); }
    driverPick($("#cxDriver"), { drivers: () => _cx.lookups.drivers, label: dcDriverText });   // the shared list with photos (eee_driver_pick.js)
    _cx.page = 1;
    cxRender();
    cxSay("");
  } catch (error) { cxSay("Could not load the cash collections: " + error.message, false, () => cxLoad()); }
  finally { $("#cxPane").classList.remove("mis-loading"); }
}

function cxSearched() {
  const q = $("#cxSearch").value.trim().toLowerCase();
  return _cx.rows.filter(row => !q || [row.driver_name, row.driver_id, row.client, row.order_ids, row.vehicle_no, row.remarks, row.entered_by]
    .some(text => (text || "").toLowerCase().includes(q)));
}

function cxShown() {
  const rows = cxSearched().filter(row => hrPassesColumns(row, "", FILTER_TABLES.cx));
  return _cx.sort ? hrSorted(rows, FILTER_TABLES.cx) : rows;
}

function cxFilter() { _cx.page = 1; cxRender(); }
function cxFilterRender() { _cx.page = 1; cxRender(); }

// The client a collection's expenses belong to: its own, and for an older AppSheet row with money on several
// clients the one it has the most money on, as Cash Pending reads such a row.
function cxExpenseClient(row) {
  if (row.client && row.client !== CX_SEVERAL) return row.client;
  let best = "", most = -1;
  Object.entries(row.money).forEach(([name, one]) => {
    const held = (one.cash || 0) + (one.online || 0);
    if (held > most) { most = held; best = name; }
  });
  return best;
}

// The cards, over the rows every filter lets through: one a client with everything collected on it (the user,
// 17 Dec 2026: "i want a overall number lets say 4000 for uber that is the cash collection, on same uber card
// Cash 1000, Online 1000, Toll 500, Parking 500, Misc 1000 in smaller fonts"), so the expenses are no longer one
// lump for all four. Parking and toll are one figure in the form, so they are one here too.
function cxCards(rows) {
  const filtered = Object.keys(_cx.filters).length || $("#cxSearch").value.trim() ? ", filtered" : "";
  const add = pick => rows.reduce((sum, row) => sum + pick(row), 0);
  const tones = ["fare", "avg", "rate", "km"];
  const clients = _cx.lookups.clients.map((client, i) => {
    const mine = row => cxExpenseClient(row) === client;
    const cash = add(row => row.money[client].cash), online = add(row => row.money[client].online);
    const parking = add(row => (mine(row) ? row.parking_toll : 0)), misc = add(row => (mine(row) ? row.misc_expense : 0));
    const on = rows.filter(row => row.money[client].cash || row.money[client].online || (mine(row) && (row.parking_toll || row.misc_expense)));
    const note = [["Cash", cash], ["Online", online], ["Parking/toll", parking], ["Misc", misc]]
      .filter(([, value]) => value).map(([name, value]) => `${name} ${hrMoney(value)}`).join(" · ") || "Nothing collected";
    return [tones[i % tones.length], client, hrMoney(cash + online + parking + misc),
            `${on.length.toLocaleString("en-IN")} entr${on.length === 1 ? "y" : "ies"}`, note];
  });
  const cash = add(row => row.cash), online = add(row => row.online);
  const parking = add(row => row.parking_toll), misc = add(row => row.misc_expense);
  return [
    ["lead", "Collected", hrMoney(cash + online + parking + misc), `${rows.length.toLocaleString("en-IN")} entries`,
     `Cash ${hrMoney(cash)} · Online ${hrMoney(online)} · Parking/toll ${hrMoney(parking)} · Misc ${hrMoney(misc)}. ${cxPeriodText()}${filtered}`],
    ...clients,
  ].map(dcCard).join("");
}

function cxMoneyCell(value) { return `<td class="num">${value ? hrMoney(value) : '<span class="ch-no">–</span>'}</td>`; }

function cxPhotoCell(row) {
  if (row.files.length) {
    return row.files.map(file => `<button type="button" class="ch-quick" onclick="cxPhoto(this)" data-row="${hrEsc(row.id)}" data-file="${hrEsc(file.id)}"
      title="${hrEsc(file.name)}">${file.kind === "online" ? "Payment" : "Expense"}</button>`).join(" ");
  }
  return `<span class="ch-no">${row.in_appsheet ? "In AppSheet" : "None"}</span>`;
}

function cxRow(row) {
  const several = row.client === CX_SEVERAL
    ? `<span class="hr-sub">${hrEsc(Object.entries(row.money).filter(([, m]) => m.cash || m.online).map(([name]) => name).join(", "))}</span>` : "";
  const cab = row.vehicle_no ? `<span class="hr-sub">${hrEsc(row.vehicle_no)}</span>` : "";
  return `<tr class="${row.issues.length ? "hr-flag" : ""}">
    <td class="ch-when">${hrEsc(dcDayText(row.collected_at))}<span class="hr-sub">${hrEsc(row.collected_at.slice(11, 16))}</span></td>
    <td><b>${hrEsc(row.driver_name || row.driver_id)}</b><span class="hr-sub">${hrEsc(row.driver_id || "not in the driver master")}</span></td>
    <td>${hrEsc(row.branch)}</td>
    <td>${hrEsc(row.client || "–")}${several}${cab}</td>
    ${cxMoneyCell(row.cash)}${cxMoneyCell(row.online)}
    <td>${hrEsc(row.order_ids)}</td>
    ${cxMoneyCell(row.parking_toll)}${cxMoneyCell(row.misc_expense)}
    <td>${cxPhotoCell(row)}</td>
    <td class="dc-remarks">${hrEsc(row.remarks)}</td>
    <td>${hrEsc(row.entered_by)}${row.source === "appsheet" ? '<span class="hr-sub">from AppSheet</span>' : ""}</td>
    <td class="dc-acts">${row.editable || isAdmin() ? `<button type="button" class="btn secondary xs" onclick="cxOpen(this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Edit the collection of ${hrEsc(row.driver_name)}">Edit</button>`
      : '<span class="hr-sub" title="An AppSheet row with money on several clients: the form takes one client. Only an admin can change it.">Several clients</span>'}${
      eeeCan("ops.cash_collection", "d") ? ` <button type="button" class="btn secondary xs dc-del" onclick="cxRemoveRow(this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Delete the collection of ${hrEsc(row.driver_name)}">Delete</button>` : ""
      }${!row.editable && isAdmin() ? '<span class="hr-sub">Several clients: admin only</span>' : ""}</td>
  </tr>`;
}

function cxPager(pages) {
  const page = _cx.page;
  const go = (to, text, label, off) => `<button type="button" class="btn secondary sm" ${onAttr("cxGoPage", to)} aria-label="${label}"${off ? " disabled" : ""}>${text}</button>`;
  const html = go(1, "« First", "First page", page <= 1) + go(page - 1, "‹ Previous", "Previous page", page <= 1) +
    `<span>Page <b>${page}</b> of <b>${pages}</b></span>` + go(page + 1, "Next ›", "Next page", page >= pages) + go(pages, "Last »", "Last page", page >= pages);
  $$(".cx-pager").forEach(pager => { pager.innerHTML = html; });
}

function cxRender() {
  const rows = cxShown();
  $("#cxCards").innerHTML = cxCards(rows);
  const pages = Math.max(1, Math.ceil(rows.length / CX_PAGE_SIZE));
  _cx.page = Math.min(Math.max(1, _cx.page), pages);
  const first = (_cx.page - 1) * CX_PAGE_SIZE, shown = rows.slice(first, first + CX_PAGE_SIZE);
  $("#cxCount").textContent = rows.length
    ? `${first + 1}–${first + shown.length} of ${rows.length} collections${rows.length === _cx.rows.length ? "" : ` (${_cx.rows.length} in ${cxPeriodText()})`}` : "";
  $("#cxRows").innerHTML = shown.map(cxRow).join("") || `<tr><td colspan="13" class="hr-empty">${_cx.rows.length
    ? "No collection matches. Press Clear filters to see them all." : `No cash collections in ${cxPeriodText()}. Press Add cash collection.`}</td></tr>`;
  cxPager(pages);
  hrFilterMarks(FILTER_TABLES.cx);
  mCards("cx", rows);   // on a phone the collections are cards (eee_mobile.js)
}

function cxGoPage(page) {
  _cx.page = page;
  cxRender();
  $("#cxPane .ed-table-wrap").scrollTop = 0;
}

async function cxPhoto(button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await fetch(`${CX_API}/${button.dataset.row}/files/${button.dataset.file}?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the photo. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); cxSay(error.message); }
  finally { button.disabled = false; }
}

// ---- the form: as AppSheet's, the client picked decides the fields shown ----

function cxButtons(box, values, picked, onPick) {
  $(box).innerHTML = values.map(value => `<button type="button" class="seg-btn${value === picked ? " active" : ""}" aria-pressed="${value === picked}"
    ${onAttr(onPick, value)}>${hrEsc(value)}</button>`).join("");
}

function cxPickBranch(branch) {
  _cx.branch = branch;
  cxButtons("#cxBranchBtns", _cx.lookups.branches, branch, "cxPickBranch");
}

// The client is a drop-down that opens blank and must be selected (the user, 24 Dec 2026); the one selected opens its
// cash, online, order ID and evidence below.
function cxPickClient(client) {
  _cx.client = client;
  $("#cxClient").value = client;
  $("#cxClient").classList.remove("invalid");
  $("#cxClientHint").classList.toggle("hidden", !!client);
  $("#cxClientBox").classList.toggle("hidden", !client);
  $("#cxClientLegend").textContent = client;
  $("#cxCashLabel").textContent = `${client} cash (Rs)`;
  $("#cxOnlineLabel").textContent = `${client} online (Rs)`;
  $("#cxOrderLabel").textContent = `Order ID ${client}`;
  $("#cxOnlineEvidenceLegend").textContent = `Evidence ${client}`;
  $("#cxVehicleBox").classList.toggle("hidden", client !== "Daily Rental");
  cxRentalVehicle();
  if ($("#cxOnline").value !== undefined) cxRequired();
}

function cxFileText(kind) {
  const file = _cx.files[kind], row = _cx.editing, kept = row && row.files.find(f => f.kind === kind);
  $(`#cx${kind === "online" ? "Online" : "Expense"}Text`).textContent = file ? `${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`
    : kept ? `Kept: ${kept.name}. Choose another to replace it.` : row && row.in_appsheet ? "This collection's photos are still in AppSheet." : "Nothing chosen yet.";
}

// Two photos can go in one save: each is kept to half the server's limit.
async function cxPicked(input, kind) {
  const picked = input.files[0];
  if (!picked) return;
  const file = await dcShrink(picked);
  if (file.size > DC_MAX_BYTES / 2) { $("#cxFormMessage").textContent = "Each photo must be 2 MB or smaller."; input.value = ""; return; }
  _cx.files[kind] = file;
  $("#cxFormMessage").textContent = "";
  cxFileText(kind);
}

function cxOpen(id) {
  if (!_cx.lookups) return;
  const row = id ? _cx.rows.find(found => found.id === id) : null;
  _cx.editing = row || null;
  _cx.files = {};
  $("#cxModalTitle").textContent = row ? `Cash collection: ${row.driver_name}` : "New cash collection";
  $("#cxDate").value = row ? row.collected_at.slice(0, 10) : dcToday();
  $("#cxDate").max = dcToday();
  cxPickBranch(row && _cx.lookups.branches.includes(row.branch) ? row.branch : _cx.lookups.branches[0]);
  const driver = row ? _cx.lookups.drivers.find(found => found.id === row.driver_id) : null;
  driverPickSet($("#cxDriver"), driver, row ? row.driver_name : "");
  const client = row && row.client && row.client !== CX_SEVERAL ? row.client : "";
  $("#cxClient").innerHTML = ["", ..._cx.lookups.clients].map(name => `<option value="${hrEsc(name)}">${hrEsc(name || "Select the client")}</option>`).join("");
  cxPickClient(client);
  const money = client ? row.money[client] : { cash: 0, online: 0, order: "" };
  $("#cxCash").value = money.cash || 0;
  $("#cxOnline").value = money.online || 0;
  $("#cxOrder").value = money.order || "";
  $("#cxVehicle").value = row ? row.vehicle_no : "";
  $("#cxParking").value = row ? row.parking_toll : 0;
  $("#cxMisc").value = row ? row.misc_expense : 0;
  $("#cxRemarks").value = row ? row.remarks : "";
  $$("#cxModal input[type=file]").forEach(input => { input.value = ""; });
  cxFileText("online");
  cxFileText("expense");
  cxRequired();
  // No Remove in the form (the user, 16 Dec 2026): Delete is on the row and the card. Cancel keeps the collection as it was.
  // An AppSheet row with money on several clients opens for an admin only (the user, 16 Dec 2026): saving keeps one client.
  const several = row && !row.editable ? Object.entries(row.money).filter(([, m]) => m.cash || m.online).map(([name, m]) => `${name} ${hrMoney(m.cash + m.online)}`).join(", ") : "";
  $("#cxFormMessage").textContent = several ? `This AppSheet row has money on several clients (${several}). Saving keeps only the client chosen here and clears the others; delete it instead if it should go.` : "";
  $("#cxModal").classList.remove("hidden");
  $("#cxDriver").focus();
}

function cxClose() {
  $("#cxModal").classList.add("hidden");
  _cx.editing = null;
  _cx.files = {};
}

function cxStep(id, by) {
  const input = $(id);
  input.value = Math.max(0, Number(input.value || 0) + by * CX_STEP);
  cxRequired();
}

// As in AppSheet, a photo is required only when its amount is filled.
// A Daily Rental driver's cab (Masters, Driver master: deposit and cab) fills the vehicle number when it is empty.
function cxRentalVehicle() {
  if (_cx.client !== "Daily Rental" || !_cx.lookups) return;
  const driver = driverPicked($("#cxDriver"));
  if (driver && driver.rental_vehicle && !$("#cxVehicle").value.trim()) $("#cxVehicle").value = driver.rental_vehicle;
}

function cxRequired() {
  const online = Number($("#cxOnline").value || 0) > 0, expense = Number($("#cxParking").value || 0) + Number($("#cxMisc").value || 0) > 0;
  // An online payment needs its order ID and its photo (the user, 15 Dec 2026): both are marked the moment an amount is typed.
  $("#cxOrderLabel").textContent = `Order ID ${_cx.client}${online ? " (required)" : ""}`;
  $("#cxOrder").required = online;
  $("#cxOrder").classList.toggle("invalid", online && !$("#cxOrder").value.trim());
  $("#cxOnlineEvidenceLegend").textContent = `Evidence ${_cx.client}${online ? " (required)" : ""}`;
  $("#cxExpenseEvidenceLegend").textContent = `Expense Evidence${expense ? " (required)" : ""}`;
}

function cxWhole(id, label) {
  const value = Number($(id).value || 0);
  if (!Number.isInteger(value) || value < 0) throw new Error(`${label}: a whole number of rupees, 0 or more.`);
  return value;
}

function cxFormData() {
  const row = _cx.editing, driver = driverPicked($("#cxDriver"));
  const sameDriver = row && !driver && $("#cxDriver").value.trim() === row.driver_name;
  if (!$("#cxDate").value) throw new Error("Enter the date.");
  if (!driver && !sameDriver) throw new Error("Pick the driver from the list: drivers come from the driver master.");
  if (!_cx.client) {
    $("#cxClient").classList.add("invalid");
    $("#cxClient").focus();
    throw new Error(`Select the client: ${_cx.lookups.clients.join(", ")}.`);
  }
  const data = { collected_date: $("#cxDate").value, branch: _cx.branch, driver_id: driver ? driver.id : row.driver_id, client: _cx.client,
    cash: cxWhole("#cxCash", `${_cx.client} cash`), online: cxWhole("#cxOnline", `${_cx.client} online`), order_id: $("#cxOrder").value,
    vehicle_no: $("#cxVehicle").value, parking_toll: cxWhole("#cxParking", "Parking/Toll"), misc_expense: cxWhole("#cxMisc", "Miscellaneous expense"),
    remarks: $("#cxRemarks").value };
  if (data.client === "Daily Rental" && !data.vehicle_no.trim()) throw new Error("Enter the vehicle number of the cab rented.");
  if (data.online && !data.order_id.trim()) throw new Error(`Enter the order ID of the ${data.client} online payment.`);
  const keptOnline = row && (row.files.some(file => file.kind === "online") || row.appsheet_photos.online);
  if (data.online && !_cx.files.online && !keptOnline) throw new Error(`Attach the photo of the ${data.client} online payment.`);
  const keptExpense = row && (row.files.some(file => file.kind === "expense") || row.appsheet_photos.expense);
  if ((data.parking_toll || data.misc_expense) && !_cx.files.expense && !keptExpense) throw new Error("Attach the expense evidence: a photo of the parking, toll or other expense.");
  if (!(data.cash || data.online || data.parking_toll || data.misc_expense)) throw new Error("Enter the cash, the online amount or the expenses: all of them are 0.");
  return data;
}

async function cxSave() {
  const say = text => { $("#cxFormMessage").textContent = text || ""; }, row = _cx.editing;
  const form = new FormData();
  try { form.append("data", JSON.stringify(cxFormData())); } catch (error) { say(error.message); return; }
  if (_cx.files.online) form.append("online_evidence", _cx.files.online, _cx.files.online.name);
  if (_cx.files.expense) form.append("expense_evidence", _cx.files.expense, _cx.files.expense.name);
  $("#cxSaveBtn").disabled = true;
  $("#cxSaveBtn").textContent = "Saving…";
  try {
    const saved = await api(row ? `${CX_API}/${row.id}` : CX_API, { method: row ? "PUT" : "POST", body: form });
    cxClose();
    await cxLoad();
    if (!row) cxSay(`Saved: ${saved.client} collection of ${hrMoney(saved.cash + saved.online)} from ${saved.driver_name}.`, true);
  } catch (error) { say(error.message); }
  finally { $("#cxSaveBtn").disabled = false; $("#cxSaveBtn").textContent = "Save"; }
}

async function cxRemove() {
  const row = _cx.editing;
  if (!row || !(await ask(`Remove this collection of ${hrMoney(row.cash + row.online)} from ${row.driver_name}? This cannot be undone.`, { okText: "Remove", danger: true }))) return;
  try {
    await api(`${CX_API}/${row.id}`, { method: "DELETE" });
    cxClose();
    await cxLoad();
  } catch (error) { $("#cxFormMessage").textContent = error.message; }
}

// Delete from the row itself, as the phone's bin does (the user, 16 Dec 2026: the web view had no Delete outside the form).
async function cxRemoveRow(id) {
  const row = _cx.rows.find(found => found.id === id);
  if (!row || !(await ask(`Remove this collection of ${hrMoney(row.cash + row.online + row.parking_toll + row.misc_expense)} from ${row.driver_name}? This cannot be undone.`, { okText: "Remove", danger: true }))) return;
  try {
    await api(`${CX_API}/${id}`, { method: "DELETE" });
    await cxLoad();
  } catch (error) { appSay(error.message, { tone: "err" }); }
}
