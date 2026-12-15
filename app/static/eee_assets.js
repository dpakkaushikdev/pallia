// EEE-Taxi -> Operations -> Uniform & Kit: the driver asset inventory (decided with the user, 9 Dec 2026).
// Tabs: Stock (each item's quantity, value at the average cost, low-stock flag, movements; the opening count and
// the item master), Bills (stock in, with the bill's photo or PDF), Issue (kit given to a driver, never more than
// the stock, costed at the average cost) and Debit (the Uniform & Kit debits of eee_ops.js, with a driver's kit).
// AppSheet's past bills and issues are history: shown, not counted in stock. The prefix is ak.
// Uses $, $$, api, authHeaders, isAdmin from index.html, hrEsc, hrMoney from the salary script and
// dcShrink, dcDayText, dcToday, dcCard, dcDriverText, dcOpen, DC_MAX_BYTES, _dc from eee_ops.js.

const AK_API = "/api/eee-taxi/assets";
const AK_LIST_MAX = 300;   // rows drawn at once in a list; the search narrows them
// kind: the form open ("bill" or "issue"). file: the bill copy chosen. item: the item in its own form (null = new).
const _ak = { started: false, tab: "stock", body: null, kind: "", file: null, item: null, picked: "" };

const AK_ABOUT = {
  stock: "Stock starts from the opening count: bills add to it and issues take from it, at the average cost. AppSheet's past bills and issues are kept as history and do not change the stock.",
  bills: "Purchase bills: what was bought, from whom, with a photo or PDF of the bill. Each bill adds to the stock.",
  issue: "Uniform and kit given to a driver of the driver master. No more than the stock can go, and each item is costed at its average cost. There are no returns.",
  debit: "A driver who leaves within six months is debited for his uniform and kit. Pick him to see what he was given, then Debit this kit.",
};

function akInit() {
  if (!_ak.started) {
    _ak.started = true;
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && ["#akDocModal", "#akOpeningModal", "#akItemModal"].some(id => !$(id).classList.contains("hidden"))) akClose();
    });
    $("#akDocModal").addEventListener("input", () => { $("#akFormMessage").textContent = ""; akLinesTotal(); });
    akLoad();
  }
  akTab(_ak.tab);
}

function akSay(text, ok = false) {
  $("#akMessage").textContent = text || "";
  $("#akMessage").classList.toggle("ok", !!ok);
}

function akTab(tab) {
  _ak.tab = tab;
  $$(".ak-tabs .seg-btn").forEach(button => {
    const on = button.dataset.ak === tab;
    button.classList.toggle("active", on);
    button.setAttribute("aria-selected", String(on));
  });
  $("#akStock").classList.toggle("hidden", tab !== "stock");
  $("#akBills").classList.toggle("hidden", tab !== "bills");
  $("#akIssues").classList.toggle("hidden", tab !== "issue");
  $("#akKitBox").classList.toggle("hidden", tab !== "debit" && tab !== "stock");
  $("#dcPane").classList.toggle("hidden", tab !== "debit");   // the Uniform & Kit debits
  $("#akAbout").textContent = AK_ABOUT[tab];
  if (_ak.body) akRender();
}

async function akLoad() {
  try {
    akShow(await api(AK_API));
    akSay("");
  } catch (error) { akSay(error.message); }
}

function akShow(body) {
  _ak.body = body;
  // The shared driver list with photos (eee_driver_pick.js); the box keeps "NAME (TRUEIN ID)" as before.
  driverPick($("#akDriver"), { drivers: () => _ak.body.lookups.drivers, label: dcDriverText });
  // A driver's kit: every driver who was ever given kit, those who have left included.
  const photos = new Map(body.lookups.drivers.map(driver => [driver.id, driver.photo]));
  const seen = new Map();
  body.docs.filter(doc => doc.kind === "issue").forEach(doc => {
    const id = doc.driver_id || doc.driver_name;
    if (!seen.has(id)) seen.set(id, { id, name: doc.driver_name, photo: photos.get(doc.driver_id) || "" });
  });
  _ak.kitDrivers = [...seen.values()].sort((a, b) => a.name.localeCompare(b.name));
  driverPick($("#akKitDriver"), { drivers: () => _ak.kitDrivers, label: dcDriverText, activeOnly: false });   // a leaving driver's kit is looked up here
  $("#akOpeningBtn").classList.toggle("hidden", !isAdmin());
  $("#akItemBtn").classList.toggle("hidden", !isAdmin());
  akRender();
}

function akRender() {
  const body = _ak.body;
  if (!body) return;
  akCards();
  $("#akItems").innerHTML = body.items.map(akItemRow).join("") || '<tr><td colspan="8" class="hr-empty">No items in the master.</td></tr>';
  akMoves();
  akBillRows();
  akIssueRows();
  akKitRender();
}

function akNum(value) { return Number(value).toLocaleString("en-IN"); }
function akRupees(value) { return `Rs ${Number(value).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`; }

function akCards() {
  const body = _ak.body, items = body.items, sum = pick => items.reduce((total, item) => total + pick(item), 0);
  const low = items.filter(item => item.active && item.low);
  const fresh = body.docs.filter(doc => !doc.history);
  const opening = body.opening ? `Counted ${dcDayText(body.opening.date)}` : "Not entered yet: no bill or issue can be saved";
  $("#akCards").innerHTML = [
    ["lead", "Stock value", hrMoney(Math.round(sum(item => item.value))), `${akNum(sum(item => Math.max(item.quantity, 0)))} pieces`, opening],
    ["fare", "Uniform", hrMoney(Math.round(sum(item => item.category === "Uniform" ? item.value : 0))), "", "Shirts, pants, jackets"],
    ["avg", "Car kit", hrMoney(Math.round(sum(item => item.category === "Car kit" ? item.value : 0))), "", "Kit kept in the cab"],
    ["rate", "Low stock", akNum(low.length), "", low.length ? low.map(item => item.name).join(", ") : "None at or below its level"],
    ["km", "Bills and issues", akNum(fresh.length), "", `Since the opening count; ${akNum(body.docs.length - fresh.length)} from AppSheet as history`],
  ].map(dcCard).join("");
}

function akItemRow(item) {
  const flag = !item.active ? '<span class="ch-no">Switched off</span>' : item.quantity < 0 ? '<span class="ak-low">Below 0</span>'
    : item.low ? '<span class="ak-low">Low</span>' : "OK";
  const edit = isAdmin() ? `<button type="button" class="btn secondary xs" onclick="event.stopPropagation(); akItemOpen(this.dataset.id)" data-id="${hrEsc(item.id)}" aria-label="Edit ${hrEsc(item.name)}">Edit</button>` : "";
  return `<tr class="${_ak.picked === item.id ? "ak-picked" : ""}" onclick="akPick(this.dataset.id)" data-id="${hrEsc(item.id)}" tabindex="0"
      onkeydown="if (event.key === 'Enter') akPick(this.dataset.id)">
    <td><b>${hrEsc(item.name)}</b></td><td>${hrEsc(item.category)}</td>
    <td class="num">${akNum(item.quantity)}</td><td class="num">${akRupees(item.average_cost)}</td><td class="num">${akRupees(item.value)}</td>
    <td class="num">${item.low_stock ? akNum(item.low_stock) : '<span class="ch-no">–</span>'}</td><td>${flag}</td><td>${edit}</td>
  </tr>`;
}

function akPick(id) {
  _ak.picked = _ak.picked === id ? "" : id;
  akRender();
  if (_ak.picked) $("#akMoves").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// An item's movements since the opening count, oldest first, with the stock after each.
function akMoves() {
  const box = $("#akMoves"), body = _ak.body, item = body.items.find(found => found.id === _ak.picked);
  box.classList.toggle("hidden", !item);
  if (!item) return;
  const moves = [];
  if (body.opening) body.opening.lines.filter(line => line.item_id === item.id).forEach(line => moves.push({ doc: body.opening, line, sign: 1 }));
  [...body.docs].reverse().forEach(doc => doc.lines.filter(line => line.item_id === item.id)
    .forEach(line => moves.push({ doc, line, sign: doc.history ? 0 : doc.kind === "issue" ? -1 : 1 })));
  let held = 0;
  const rows = moves.map(({ doc, line, sign }) => {
    held += sign * line.quantity;
    const what = doc.kind === "opening" ? "Opening count" : doc.kind === "bill" ? `Bill ${hrEsc(doc.bill_no)}, ${hrEsc(doc.vendor)}` : `Issued to ${hrEsc(doc.driver_name)}`;
    return `<tr><td>${hrEsc(dcDayText(doc.date))}</td><td>${what}${doc.history ? '<span class="hr-sub">AppSheet, history</span>' : ""}</td>
      <td class="num">${doc.kind === "issue" ? "" : akNum(line.quantity)}</td><td class="num">${doc.kind === "issue" ? akNum(line.quantity) : ""}</td>
      <td class="num">${akRupees(line.amount)}</td><td class="num">${doc.history ? '<span class="ch-no">–</span>' : akNum(held)}</td></tr>`;
  }).reverse();
  box.innerHTML = `<div class="card-title">${hrEsc(item.name)}: movements</div>
    <div class="ed-table-wrap"><table class="data-table"><thead><tr><th>Date</th><th>What</th><th class="num">In</th><th class="num">Out</th><th class="num">Value</th><th class="num">Stock after</th></tr></thead>
    <tbody>${rows.join("") || '<tr><td colspan="6" class="hr-empty">No movement yet.</td></tr>'}</tbody></table></div>`;
}

function akItemsText(doc) { return doc.lines.map(line => `${line.item} ${akNum(line.quantity)}`).join(", "); }

function akRemoveCell(doc) {
  return eeeCan("ops.uniform_kit", "d") ? `<button type="button" class="btn secondary xs" onclick="akRemove(this.dataset.id)" data-id="${hrEsc(doc.id)}">Remove</button>` : "";
}

function akByCell(doc) {
  return `${hrEsc(doc.entered_by)}${doc.history ? '<span class="hr-sub">AppSheet, history</span>' : ""}`;
}

function akList(kind, searchId) {
  const q = $(searchId).value.trim().toLowerCase();
  return _ak.body.docs.filter(doc => doc.kind === kind && (!q || [doc.bill_no, doc.vendor, doc.driver_name, doc.driver_id, doc.vehicle_no, doc.remarks, akItemsText(doc)]
    .some(text => (text || "").toLowerCase().includes(q))));
}

function akCount(id, rows, what) {
  $(id).textContent = rows.length > AK_LIST_MAX ? `${AK_LIST_MAX} of ${akNum(rows.length)} ${what} shown: search to narrow them` : `${akNum(rows.length)} ${what}`;
}

function akBillRows() {
  const rows = akList("bill", "#akBillSearch");
  akCount("#akBillCount", rows, "bills");
  $("#akBillRows").innerHTML = rows.slice(0, AK_LIST_MAX).map(doc => `<tr>
    <td class="ch-when">${hrEsc(dcDayText(doc.date))}</td><td>${hrEsc(doc.bill_no)}</td><td>${hrEsc(doc.vendor)}</td>
    <td class="dc-remarks">${hrEsc(akItemsText(doc))}</td><td class="num">${akNum(doc.quantity)}</td><td class="num">${akRupees(doc.amount)}</td>
    <td>${doc.has_proof ? `<button type="button" class="ch-quick" onclick="akBillCopy(this)" data-id="${hrEsc(doc.id)}">Open</button>` : `<span class="ch-no">${doc.in_appsheet ? "In AppSheet" : "None"}</span>`}</td>
    <td>${akByCell(doc)}</td><td>${akRemoveCell(doc)}</td></tr>`).join("") || '<tr><td colspan="9" class="hr-empty">No bills. Press Add bill.</td></tr>';
}

function akIssueRows() {
  const rows = akList("issue", "#akIssueSearch");
  akCount("#akIssueCount", rows, "issues");
  $("#akIssueRows").innerHTML = rows.slice(0, AK_LIST_MAX).map(doc => `<tr class="${doc.in_master ? "" : "hr-flag"}">
    <td class="ch-when">${hrEsc(dcDayText(doc.date))}</td>
    <td><b>${hrEsc(doc.driver_name)}</b><span class="hr-sub">${hrEsc(doc.driver_id || "not in the driver master")}</span></td>
    <td>${hrEsc(doc.vehicle_no)}</td><td class="dc-remarks">${hrEsc(akItemsText(doc))}</td><td class="num">${akNum(doc.quantity)}</td>
    <td class="num">${akRupees(doc.amount)}</td><td class="dc-remarks">${hrEsc(doc.remarks)}</td><td>${akByCell(doc)}</td><td>${akRemoveCell(doc)}</td></tr>`).join("")
    || '<tr><td colspan="9" class="hr-empty">Nothing issued. Press Issue kit.</td></tr>';
}

// ---- a driver's kit: everything he was given, AppSheet's history included ----

function akKitDriver() {
  const typed = $("#akKitDriver").value.trim().toLowerCase();
  if (!typed || !_ak.body) return null;
  const issues = _ak.body.docs.filter(doc => doc.kind === "issue");
  const match = doc => dcDriverText({ id: doc.driver_id || doc.driver_name, name: doc.driver_name }).toLowerCase() === typed
    || (doc.driver_id && doc.driver_id.toLowerCase() === typed);
  const first = issues.find(match);
  return first ? { id: first.driver_id, name: first.driver_name, issues: issues.filter(doc => (first.driver_id ? doc.driver_id === first.driver_id : doc.driver_name === first.driver_name)) } : null;
}

function akKitRender() {
  const driver = akKitDriver(), box = $("#akKit");
  $("#akKitDebit").classList.toggle("hidden", !driver || _ak.tab !== "debit");
  if (!driver) {
    box.innerHTML = `<p class="meta">${$("#akKitDriver").value.trim() ? "No kit was issued to this driver. Pick him from the list." : "Pick a driver to see every piece of uniform and kit he was given."}</p>`;
    return;
  }
  const total = driver.issues.reduce((sum, doc) => sum + doc.amount, 0);
  box.innerHTML = `<div class="ed-table-wrap"><table class="data-table"><thead><tr><th>Date</th><th>Items</th><th class="num">Qty</th><th class="num">Cost</th><th>Cab</th></tr></thead>
    <tbody>${driver.issues.map(doc => `<tr><td>${hrEsc(dcDayText(doc.date))}${doc.history ? '<span class="hr-sub">AppSheet</span>' : ""}</td>
      <td>${hrEsc(akItemsText(doc))}</td><td class="num">${akNum(doc.quantity)}</td><td class="num">${akRupees(doc.amount)}</td><td>${hrEsc(doc.vehicle_no)}</td></tr>`).join("")}</tbody>
    <tfoot><tr><th colspan="3">Total: ${akNum(driver.issues.length)} issues</th><th class="num">${akRupees(total)}</th><th></th></tr></tfoot></table></div>`;
}

// Opens the Uniform & Kit debit form with the driver, the kit's cost and its items in the remarks: to be checked.
function akKitDebit() {
  const driver = akKitDriver();
  if (!driver || !_dc.lookups) return;
  dcOpen();
  const known = _dc.lookups.drivers.find(found => found.id === driver.id);
  $("#dcDriver").value = known ? dcDriverText(known) : driver.name;
  const line = [...$("#dcReason").options].find(option => /uniform/i.test(option.textContent));
  if (line) { $("#dcReason").value = line.value; dcReasonPicked(); }
  $("#dcAmount").value = Math.round(driver.issues.reduce((sum, doc) => sum + doc.amount, 0));
  const items = {};
  driver.issues.forEach(doc => doc.lines.forEach(line => { items[line.item] = (items[line.item] || 0) + line.quantity; }));
  $("#dcRemarks").value = Object.entries(items).map(([name, count]) => `${name} ${count}`).join(", ").slice(0, 500);
}

// ---- the bill and issue form ----

function akActiveItems() { return _ak.body.items.filter(item => item.active); }

function akLineRow() {
  const options = akActiveItems().map(item => `<option value="${hrEsc(item.id)}">${hrEsc(item.name)}${_ak.kind === "issue" ? ` (${akNum(item.quantity)} in stock)` : ""}</option>`).join("");
  return `<tr><td><select class="ak-item" aria-label="Item"><option value="">Pick the item</option>${options}</select></td>
    <td><input type="number" class="ak-qty" min="1" step="1" inputmode="numeric" aria-label="Quantity" /></td>
    <td class="ak-bill-cell"><input type="number" class="ak-amount" min="0" step="0.01" inputmode="decimal" aria-label="Amount" /></td>
    <td><button type="button" class="btn secondary xs" onclick="this.closest('tr').remove(); akLinesTotal()" aria-label="Remove this item">×</button></td></tr>`;
}

function akLineAdd() {
  $("#akLines").insertAdjacentHTML("beforeend", akLineRow());
  $$("#akLines .ak-bill-cell").forEach(cell => cell.classList.toggle("hidden", _ak.kind !== "bill"));
}

function akLinesTotal() {
  const amounts = [...$$("#akLines .ak-amount")].map(input => Number(input.value || 0));
  $("#akLinesTotal").textContent = _ak.kind === "bill" ? `Bill total: ${akRupees(amounts.reduce((a, b) => a + b, 0))}` : "Each item is costed at its average cost when saved.";
}

function akDocOpen(kind) {
  if (!_ak.body) return;
  if (!_ak.body.opening) { akSay("Enter the opening count first: an admin counts the stock, and bills and issues start from it."); return; }
  _ak.kind = kind;
  _ak.file = null;
  const bill = kind === "bill";
  $("#akDocTitle").textContent = bill ? "New bill" : "Issue kit";
  $("#akDocLegend").textContent = bill ? "Bill" : "Driver";
  $("#akDocSub").textContent = bill ? "A purchase: its items add to the stock. The bill's photo or PDF is required."
    : "Uniform and kit given to a driver. No more than the stock can go.";
  $$("#akDocModal .ak-bill").forEach(el => el.classList.toggle("hidden", !bill));
  $$("#akDocModal .ak-issue").forEach(el => el.classList.toggle("hidden", bill));
  $("#akAmountHead").classList.toggle("hidden", !bill);
  $("#akDate").value = _ak.body.today;
  $("#akDate").max = _ak.body.today;
  $("#akDate").min = _ak.body.opening.date;
  ["#akBillNo", "#akVendor", "#akDriver", "#akVehicle", "#akRemarks", "#akCamera", "#akUpload"].forEach(id => { $(id).value = ""; });
  driverPickSync($("#akDriver"));
  $("#akFileText").textContent = "Nothing chosen yet.";
  $("#akLines").innerHTML = "";
  akLineAdd();
  akLinesTotal();
  $("#akFormMessage").textContent = "";
  $("#akDocModal").classList.remove("hidden");
  (bill ? $("#akBillNo") : $("#akDriver")).focus();
}

async function akPicked(input) {
  const picked = input.files[0];
  if (!picked) return;
  const file = await dcShrink(picked);
  if (file.size > DC_MAX_BYTES) { $("#akFormMessage").textContent = "The bill copy must be 4 MB or smaller."; input.value = ""; return; }
  _ak.file = file;
  $("#akFileText").textContent = `${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`;
}

function akLines() {
  const lines = [...$$("#akLines tr")].map(row => ({ item_id: row.querySelector(".ak-item").value, quantity: Number(row.querySelector(".ak-qty").value || 0),
    amount: _ak.kind === "bill" ? Number(row.querySelector(".ak-amount").value || 0) : 0 }))
    .filter(line => line.item_id || line.quantity || line.amount);
  if (!lines.length) throw new Error("Enter at least one item with its quantity.");
  lines.forEach(line => {
    if (!line.item_id) throw new Error("Pick the item on each line.");
    if (!Number.isInteger(line.quantity) || line.quantity < 1) throw new Error("Each quantity must be a whole number, 1 or more.");
    if (line.amount < 0) throw new Error("An amount cannot be below 0.");
  });
  return lines;
}

function akDocData() {
  if (!$("#akDate").value) throw new Error("Enter the date.");
  const base = { doc_date: $("#akDate").value, remarks: $("#akRemarks").value, lines: akLines() };
  if (_ak.kind === "bill") {
    if (!$("#akBillNo").value.trim()) throw new Error("Enter the bill number.");
    if (!$("#akVendor").value.trim()) throw new Error("Enter the vendor's name.");
    if (!_ak.file) throw new Error("Attach the bill: a photo or PDF of it.");
    return { ...base, bill_no: $("#akBillNo").value, vendor: $("#akVendor").value };
  }
  const typed = $("#akDriver").value.trim().toLowerCase();
  const driver = _ak.body.lookups.drivers.find(d => dcDriverText(d).toLowerCase() === typed || d.id.toLowerCase() === typed);
  if (!driver) throw new Error("Pick the driver from the list: drivers come from the driver master.");
  return { ...base, driver_id: driver.id, vehicle_no: $("#akVehicle").value };
}

async function akDocSave() {
  const say = text => { $("#akFormMessage").textContent = text || ""; }, form = new FormData();
  try { form.append("data", JSON.stringify(akDocData())); } catch (error) { say(error.message); return; }
  if (_ak.kind === "bill") form.append("bill_copy", _ak.file, _ak.file.name);
  $("#akSaveBtn").disabled = true;
  $("#akSaveBtn").textContent = "Saving…";
  try {
    const bill = _ak.kind === "bill";
    akShow(await api(`${AK_API}/${bill ? "bills" : "issues"}`, { method: "POST", body: form }));
    akClose();
    akSay(bill ? "Bill saved: its items are in the stock." : "Kit issued: the stock is down by it.", true);
  } catch (error) { say(error.message); }
  finally { $("#akSaveBtn").disabled = false; $("#akSaveBtn").textContent = "Save"; }
}

async function akRemove(id) {
  const doc = _ak.body.docs.find(found => found.id === id);
  if (!doc) return;
  const what = doc.kind === "bill" ? `bill ${doc.bill_no} of ${doc.vendor}` : `the kit issued to ${doc.driver_name} on ${dcDayText(doc.date)}`;
  if (!window.confirm(`Remove ${what}? ${doc.history ? "" : doc.kind === "bill" ? "Its items come off the stock. " : "Its items go back into the stock. "}This cannot be undone.`)) return;
  try {
    akShow(await api(`${AK_API}/docs/${id}`, { method: "DELETE" }));
    akSay("Removed.", true);
  } catch (error) { akSay(error.message); }
}

async function akBillCopy(button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await fetch(`${AK_API}/docs/${button.dataset.id}/bill?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the bill. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); akSay(error.message); }
  finally { button.disabled = false; }
}

// ---- the opening count and the item master (an admin) ----

function akOpeningOpen() {
  const body = _ak.body;
  if (!body) return;
  const counted = {};
  (body.opening ? body.opening.lines : []).forEach(line => { counted[line.item_id] = line; });
  $("#akOpeningDate").value = body.opening ? body.opening.date : body.today;
  $("#akOpeningDate").max = body.today;
  $("#akOpeningRows").innerHTML = body.items.map(item => `<tr data-id="${hrEsc(item.id)}"><td>${hrEsc(item.name)}<span class="hr-sub">${hrEsc(item.category)}</span></td>
    <td><input type="number" class="ak-qty" min="0" step="1" inputmode="numeric" value="${counted[item.id] ? counted[item.id].quantity : 0}" aria-label="Quantity of ${hrEsc(item.name)}" /></td>
    <td><input type="number" class="ak-amount" min="0" step="0.01" inputmode="decimal" value="${counted[item.id] ? counted[item.id].amount : 0}" aria-label="Value of ${hrEsc(item.name)}" /></td></tr>`).join("");
  $("#akOpeningMessage").textContent = "";
  $("#akOpeningModal").classList.remove("hidden");
  $("#akOpeningDate").focus();
}

async function akOpeningSave() {
  const say = text => { $("#akOpeningMessage").textContent = text || ""; };
  const lines = [...$$("#akOpeningRows tr")].map(row => ({ item_id: row.dataset.id, quantity: Number(row.querySelector(".ak-qty").value || 0),
    amount: Number(row.querySelector(".ak-amount").value || 0) }));
  if (!$("#akOpeningDate").value) { say("Enter the date of the count."); return; }
  const bad = lines.find(line => !Number.isInteger(line.quantity) || line.quantity < 0 || line.amount < 0);
  if (bad) { say("Quantities are whole numbers, 0 or more; values 0 or more."); return; }
  $("#akOpeningSave").disabled = true;
  try {
    akShow(await api(`${AK_API}/opening`, { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ doc_date: $("#akOpeningDate").value, lines: lines.filter(line => line.quantity || line.amount) }) }));
    akClose();
    akSay("Opening count saved.", true);
  } catch (error) { say(error.message); }
  finally { $("#akOpeningSave").disabled = false; }
}

function akItemOpen(id) {
  const item = id ? _ak.body.items.find(found => found.id === id) : null;
  _ak.item = item;
  $("#akItemTitle").textContent = item ? `Item: ${item.name}` : "New item";
  $("#akItemCategory").innerHTML = _ak.body.lookups.categories.map(name => `<option>${hrEsc(name)}</option>`).join("");
  $("#akItemName").value = item ? item.name : "";
  $("#akItemCategory").value = item ? item.category : _ak.body.lookups.categories[0];
  $("#akItemLow").value = item ? item.low_stock : 5;
  $("#akItemActive").value = !item || item.active ? "1" : "0";
  $("#akItemMessage").textContent = "";
  $("#akItemModal").classList.remove("hidden");
  $("#akItemName").focus();
}

async function akItemSave() {
  const item = _ak.item, low = Number($("#akItemLow").value || 0);
  if (!$("#akItemName").value.trim()) { $("#akItemMessage").textContent = "Enter the item's name."; return; }
  if (!Number.isInteger(low) || low < 0) { $("#akItemMessage").textContent = "The low-stock level is a whole number, 0 or more."; return; }
  $("#akItemSave").disabled = true;
  try {
    akShow(await api(item ? `${AK_API}/items/${item.id}` : `${AK_API}/items`, { method: item ? "PUT" : "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("#akItemName").value, category: $("#akItemCategory").value, low_stock: low, active: $("#akItemActive").value === "1" }) }));
    akClose();
  } catch (error) { $("#akItemMessage").textContent = error.message; }
  finally { $("#akItemSave").disabled = false; }
}

function akClose() {
  ["#akDocModal", "#akOpeningModal", "#akItemModal"].forEach(id => $(id).classList.add("hidden"));
  _ak.file = null;
  _ak.item = null;
}
