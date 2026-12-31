// EEE-Taxi -> Operations -> Uniform & Kit: the driver asset inventory (decided with the user, 9 Dec 2026).
// Tabs: Stock (each item's quantity, value at the average cost, low-stock flag, movements; the opening count and
// the item master), Bills (stock in, with the bill's photo or PDF), Issue (kit given to a driver, never more than
// the stock, costed at the average cost) and Debit (the Uniform & Kit debits of eee_ops.js, with a driver's kit).
// AppSheet's past bills and issues are history: shown, not counted in stock. The prefix is ak.
// Uses $, $$, api, authHeaders, isAdmin from index.html, hrEsc, hrMoney from the salary script and
// dcShrink, dcDayText, dcToday, dcCard, dcDriverText, dcOpen, DC_MAX_BYTES, _dc from eee_ops.js.

const AK_API = "/api/eee-taxi/assets";
// kind: the form open ("bill" or "issue"). file: the bill copy chosen. item: the item in its own form (null = new).
const _ak = { started: false, tab: "stock", body: null, kind: "", file: null, item: null, picked: "", filter: "", primary: null };
const _akStock = { filters: {}, sort: null }, _akBill = { filters: {}, sort: null }, _akIssue = { filters: {}, sort: null };

const AK_STOCK_COLUMNS = [
  { key: "name", name: "Item", card: "main", values: i => [i.name], cell: i => `<b>${hrEsc(i.name)}</b>`, cardCell: i => hrEsc(i.name) },
  { key: "category", name: "Category", card: "meta", values: i => [i.category] },
  { key: "quantity", name: "In stock", number: true, card: "side", values: i => [i.quantity], cell: i => `<b>${akNum(i.quantity)}</b>`, cardCell: i => akNum(i.quantity) },
  { key: "average", name: "Average cost", number: true, card: "meta", values: i => [i.average_cost], cell: i => akRupees(i.average_cost), cardCell: i => `avg ${akRupees(i.average_cost)}` },
  { key: "value", name: "Value", number: true, card: "note", values: i => [i.value], cell: i => akRupees(i.value), foot: rows => `<b>${akRupees(akSum(rows, i => i.value))}</b>` },
  { key: "low", name: "Low level", number: true, values: i => [i.low_stock || null], cell: i => (i.low_stock ? akNum(i.low_stock) : '<span class="ch-no">–</span>') },
  { key: "status", name: "Status", values: i => [!i.active ? "Switched off" : i.quantity < 0 ? "Below 0" : i.low ? "Low" : "OK"], cell: i => akStatus(i) },
];
const AK_DOC = {
  date: { key: "date", name: "Date", dates: true, text: dayText, cls: "ch-when", card: "meta", values: d => [d.date] },
  items: { key: "items", name: "Items", cls: "dc-remarks", card: "meta", values: d => [...new Set(d.lines.map(line => line.item))], cell: d => hrEsc(akItemsText(d)) },
  quantity: { key: "quantity", name: "Qty", number: true, foot: "sum", card: "note", values: d => [d.quantity], cell: d => akNum(d.quantity),
    cardCell: d => `${akNum(d.quantity)} pieces${d.history ? " · AppSheet" : ""}` },
  by: { key: "by", name: "Entered by", values: d => [d.entered_by], cell: d => akByCell(d) },
};
function akAmount(name) {
  return { key: "amount", name, number: true, card: "side", values: d => [d.amount], cell: d => akRupees(d.amount), foot: rows => `<b>${akRupees(akSum(rows, d => d.amount))}</b>` };
}
const AK_BILL_COLUMNS = [AK_DOC.date,
  { key: "bill_no", name: "Bill no", values: d => [d.bill_no] }, { key: "vendor", name: "Vendor", values: d => [d.vendor] },
  AK_DOC.items, AK_DOC.quantity,
  { ...akAmount("Amount"), cell: d => akRupees(d.amount) + (d.gst ? `<span class="hr-sub">incl. GST ${akRupees(d.gst)}</span>` : "") },
  { key: "payment", name: "Payment", card: "meta", values: d => [akPayWord(d)], cell: d => akPayCell(d), cardCell: d => hrEsc(akPayText(d)) },
  { key: "copy", name: "Bill copy", values: d => [d.has_proof ? "Attached" : d.in_appsheet ? "In AppSheet" : "No copy"], cell: d => akCopy(d) }, AK_DOC.by];
const AK_ISSUE_COLUMNS = [AK_DOC.date,
  { key: "driver", name: "Driver", card: "main", values: d => [d.driver_name], cardCell: d => hrEsc(d.driver_name),
    cell: d => `<b>${hrEsc(d.driver_name)}</b><span class="hr-sub">${hrEsc(d.driver_id || "not in the driver master")}</span>` },
  { key: "vehicle", name: "Cab", card: "meta", values: d => [d.vehicle_no] },
  AK_DOC.items, AK_DOC.quantity, akAmount("Cost"), { key: "remarks", name: "Remarks", cls: "dc-remarks", values: d => [d.remarks] }, AK_DOC.by];
function akSum(rows, pick) { return rows.reduce((total, row) => total + pick(row), 0); }

const AK_ABOUT = {
  stock: "Stock starts from the opening count: bills add to it and issues take from it, at the average cost. AppSheet's past bills and issues are kept as history and do not change the stock. Tap an item for its movements. Only an admin sets the opening count and changes the item master, from the Manage menu.",
  bills: "Purchase bills: what was bought, from whom, with a photo or PDF of the bill. Each bill adds to the stock.",
  issue: "Uniform and kit given to a driver of the driver master. No more than the stock can go, and each item is costed at its average cost. There are no returns.",
  debit: "A driver who leaves within six months is debited for his uniform and kit. Pick him to see what he was given, then Debit this kit; a new debit needs its evidence, a photo or a PDF. It is taken from the salary of its debit month, as a challan is, and is marked Debited when HR submits that salary. If the driver has no pay on that salary, or has left, it is Recoverable.",
};
// The primary action of each tab, on the right of the header.
const AK_PRIMARY = { stock: ["Issue kit", () => akDocOpen("issue")], bills: ["Add bill", () => akDocOpen("bill")],
  issue: ["Issue kit", () => akDocOpen("issue")], debit: ["New debit", () => dcOpen()] };
const AK_STOCK_CHIPS = [["", "All"], ["Uniform", "Uniform"], ["Car kit", "Car kit"], ["low", "Low stock"], ["off", "Switched off"]];

function akInit() {
  if (!_ak.started) {
    _ak.started = true;
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && ["#akDocModal", "#akOpeningModal", "#akItemModal"].some(id => !$(id).classList.contains("hidden"))) akClose();
    });
    $("#akDocModal").addEventListener("input", event => { $("#akFormMessage").textContent = ""; akLineTyped(event.target); akLinesTotal(); });
    const list = (name, state, columns, searched) => filterTable({ name, state, columns, searched, render: akRender, head: `#${name}Head`,
      clear: `#${name}Clear`, search: `#${name}Search`, ready: () => !!_ak.body });
    list("akStock", _akStock, AK_STOCK_COLUMNS, akStockItems);
    list("akBill", _akBill, AK_BILL_COLUMNS, () => akList("bill", "#akBillSearch"));
    list("akIssue", _akIssue, AK_ISSUE_COLUMNS, () => akList("issue", "#akIssueSearch"));
    filterListen();
    akLoad();
  }
  const who = pgWanted("driver");
  akTab(who ? "debit" : _ak.tab);
  if (who || _ak.kitFor) { _ak.kitFor = who ? who.driver : ""; akKitFor(); }
}
// Opened on one driver: the kit given to them, over the debits for it. Taken off again when it is next opened plainly.
function akKitFor() {
  if (!_ak.body) return;   // akShow does it when the issues are in
  driverPickSet($("#akKitDriver"), _ak.kitDrivers.find(driver => idKey(driver.id) === idKey(_ak.kitFor)) || null);
  akKitRender();
}

function akSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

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
  $("#akKitBox").classList.toggle("hidden", tab !== "debit");   // a leaving driver's kit, where it is debited
  $("#dcPane").classList.toggle("hidden", tab !== "debit");     // the Uniform & Kit debits (eee_ops.js)
  $("#akHelp").textContent = AK_ABOUT[tab];
  $("#akMasterBtn").classList.toggle("hidden", tab !== "debit");   // the Uniform & Kit line of the debit credit master
  $("#akDebitExportBtn").classList.toggle("hidden", tab !== "debit");   // the Excel of the debits shown (eee_ops.js, dcExport)
  const [label, act] = AK_PRIMARY[tab];
  $("#akPrimary").textContent = label;
  $("#akPrimary").classList.toggle("hidden", !eeeCan("ops.uniform_kit", "a"));
  _ak.primary = act;
  if (_ak.body) akRender();
}

function akPrimary() { if (_ak.primary) _ak.primary(); }
function akColumns() { hrColumnsOpen({ stock: "akStock", bills: "akBill", issue: "akIssue", debit: "dc" }[_ak.tab]); }

// Refresh in the Manage menu: the stock, and on the Debit tab the entries list too (eee_ops.js).
function akRefresh() {
  akLoad();
  if (_ak.tab === "debit" && typeof dcLoad === "function") dcLoad();
}

async function akLoad() {
  try {
    akShow(await api(AK_API));
    akSay("");
  } catch (error) { akSay("Could not load the uniform and kit stock: " + error.message, false, () => akLoad()); }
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
  if (_ak.kitFor && !$("#akKitDriver").value) akKitFor();
  $("#akOpeningBtn").classList.toggle("hidden", !isAdmin());
  $("#akItemBtn").classList.toggle("hidden", !isAdmin());
  $("#akSub").textContent = body.opening ? `Stock counted ${dcDayText(body.opening.date)}` : "No opening count yet: an admin enters it from the Manage menu before any bill or issue";
  akRender();
}

function akRender() {
  const body = _ak.body;
  if (!body) return;
  akCards();
  akStockList();
  akMoves();
  akBillRows();
  akIssueRows();
  akKitRender();
}

function akNum(value) { return fmtNum(value); }
function akRupees(value) { return fmtMoney(value, { places: 2 }); }

// ---- Stock: the stat strip (each card a filter), the chips, the list, an item's movements ----

function akStockPick(key) {
  _ak.filter = _ak.filter === key && key !== "" ? "" : key;
  akRender();
}

function akCards() {
  const body = _ak.body, items = body.items.filter(item => item.active), sum = pick => items.reduce((total, item) => total + pick(item), 0);
  const low = items.filter(item => item.low), fresh = body.docs.filter(doc => !doc.history);
  const inCategory = name => sum(item => item.category === name ? item.value : 0);
  const piecesIn = name => sum(item => item.category === name ? Math.max(item.quantity, 0) : 0);
  pgCards("#akCards", [
    { key: "", label: "Stock value", value: hrMoney(Math.round(sum(item => item.value))), tone: "lead",
      note: `${akNum(sum(item => Math.max(item.quantity, 0)))} pieces in ${items.length} items`, onClick: akStockPick },
    { key: "Uniform", label: "Uniform", value: hrMoney(Math.round(inCategory("Uniform"))),
      note: `${akNum(piecesIn("Uniform"))} pieces`, onClick: akStockPick },
    { key: "Car kit", label: "Car kit", value: hrMoney(Math.round(inCategory("Car kit"))),
      note: `${akNum(piecesIn("Car kit"))} pieces`, onClick: akStockPick },
    { key: "low", label: "Low stock", value: akNum(low.length), tone: low.length ? "bad" : "ok",
      onClick: akStockPick },
    // Not a filter: it says how much of the book is ours rather than AppSheet's history.
    { key: "fresh", label: "Since the count", value: akNum(fresh.length),
      note: `bill${fresh.filter(d => d.kind === "bill").length === 1 ? "" : "s"} and issues · ${akNum(body.docs.length - fresh.length)} from AppSheet as history` },
  ].map(card => ({ ...card, on: card.onClick ? _ak.filter === card.key : false })));
  pgChips("#akStockChips", AK_STOCK_CHIPS.map(([key, label]) => ({ key, label,
    count: key === "" ? items.length : key === "low" ? low.length : key === "off" ? body.items.length - items.length : items.filter(item => item.category === key).length })), _ak.filter, akStockPick);
}

function akStockItems() {
  const q = $("#akStockSearch").value.trim().toLowerCase(), key = _ak.filter;
  return _ak.body.items.filter(item => (key === "off" ? !item.active : item.active && (key === "" || (key === "low" ? item.low : item.category === key)))
    && (!q || item.name.toLowerCase().includes(q) || item.category.toLowerCase().includes(q)));
}

function akStatus(item) {
  return !item.active ? '<span class="pg-pill off">Switched off</span>' : item.quantity < 0 ? '<span class="pg-pill bad">Below 0</span>'
    : item.low ? '<span class="pg-pill bad">Low</span>' : '<span class="pg-pill ok">OK</span>';
}

function akStockList() {
  pgRender({ name: "akStock", body: "#akStockBody", table: "#akItems", list: "#akItemCards", count: "#akStockCount", foot: "#akStockFoot", noun: "items",
    rows: akStockItems, total: () => _ak.body.items.length, key: item => item.id, empty: "No item matches.",
    on: item => _ak.picked === item.id, click: item => akPick(item.id),
    acts: isAdmin() ? item => pgAct("Edit", onAttr("akItemOpen", item.id)) : null,
    cardActs: item => akStatus(item) + (isAdmin() ? ` <button type="button" class="btn secondary xs" ${onAttr("akItemOpen", item.id)}>Edit</button>` : "") });
}

function akPick(id) {
  _ak.picked = _ak.picked === id ? "" : id;
  akRender();
  if (_ak.picked) $("#akMoves").scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// An item's movements since the opening count, newest first, with the stock after each.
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
  box.innerHTML = `<div class="dv-top"><div class="dv-kicker"><b>${hrEsc(item.name)}</b> · ${akNum(item.quantity)} in stock, ${akRupees(item.value)}</div>
      <button type="button" class="ch-quick" ${onAttr("akPick", item.id)} aria-label="Close">×</button></div>
    <div class="ed-table-wrap" style="margin-top:8px"><table class="data-table"><thead><tr><th>Date</th><th>What</th><th class="num">In</th><th class="num">Out</th><th class="num">Value</th><th class="num">Stock after</th></tr></thead>
    <tbody>${rows.join("") || '<tr><td colspan="6" class="hr-empty">No movement yet.</td></tr>'}</tbody></table></div>`;
}

// ---- Bills and Issues: a stat strip, a search, the list ----

function akItemsText(doc) { return doc.lines.map(line => `${line.item} ${akNum(line.quantity)}`).join(", "); }

function akRemoveCell(doc) {
  return eeeCan("ops.uniform_kit", "d") ? `<button type="button" class="btn secondary xs dc-del" onclick="akRemove(this.dataset.id)" data-id="${hrEsc(doc.id)}">Delete</button>` : "";
}

// A bill's payment: Paid went out of the cash in hand and stands in the Expense Book; Not paid moved nothing.
// AppSheet's old bills are history and say nothing of it.
function akPayWord(doc) { return doc.history ? "History" : doc.paid ? "Paid" : "Not paid"; }
function akPayText(doc) { return doc.history ? "" : doc.paid ? `Paid ${dcDayText(doc.paid_on)}` : "Not paid"; }
function akPayCell(doc) {
  if (doc.history) return '<span class="ch-no">–</span>';
  if (!doc.paid) return '<span class="pg-pill bad">Not paid</span>';
  return `<span class="pg-pill ok">Paid</span><span class="hr-sub">${hrEsc(dcDayText(doc.paid_on))}${doc.in_khata ? "" : " · before the khata began"}</span>`
    + (doc.pay_proof ? ` <button type="button" class="ch-quick" ${onAttr("akPayProof", doc.id)}>Payment proof</button>` : "");
}
function akBillActs(doc) {
  const acts = [];
  if (!doc.history && !doc.paid && eeeCan("ops.uniform_kit", "a")) acts.push(pgAct("Mark paid", onAttr("akPaid", doc.id), "go", `bill ${doc.bill_no}`));
  if (!doc.history && doc.paid && eeeCan("ops.uniform_kit", "a")) acts.push(pgAct("Correct payment", onAttr("akPaid", doc.id), "", `bill ${doc.bill_no}`));
  if (!doc.history && doc.paid && eeeCan("ops.uniform_kit", "d")) acts.push(pgAct("Mark not paid", onAttr("akUnpaid", doc.id), "", `bill ${doc.bill_no}`));
  return acts.join(" ") + " " + akRemoveCell(doc);
}

function akByCell(doc) {
  return `${hrEsc(doc.entered_by)}${doc.history ? '<span class="hr-sub">AppSheet, history</span>' : ""}`;
}

function akList(kind, searchId) {
  const q = $(searchId).value.trim().toLowerCase();
  return _ak.body.docs.filter(doc => doc.kind === kind && (!q || [doc.bill_no, doc.vendor, doc.driver_name, doc.driver_id, doc.vehicle_no, doc.remarks, akItemsText(doc)]
    .some(text => (text || "").toLowerCase().includes(q))));
}

function akDocStats(kind, docs) {
  const month = dcToday().slice(0, 7), fresh = docs.filter(doc => !doc.history), thisMonth = docs.filter(doc => doc.date.slice(0, 7) === month);
  const amount = rows => rows.reduce((sum, doc) => sum + doc.amount, 0), pieces = rows => rows.reduce((sum, doc) => sum + doc.quantity, 0);
  const word = kind === "bill" ? "bill" : "issue";
  return [
    { key: "month", label: `${kind === "bill" ? "Bought" : "Issued"} this month`, tone: "lead",
      value: hrMoney(Math.round(amount(thisMonth))),
      note: `${thisMonth.length} ${word}${thisMonth.length === 1 ? "" : "s"} · ${akNum(pieces(thisMonth))} pieces` },
    { key: "fresh", label: "Since the count", value: hrMoney(Math.round(amount(fresh))),
      note: `${fresh.length} ${word}${fresh.length === 1 ? "" : "s"}` },
    { key: "all", label: "All time", value: hrMoney(Math.round(amount(docs))),
      note: `${docs.length} ${word}${docs.length === 1 ? "" : "s"} · ${akNum(docs.length - fresh.length)} from AppSheet` },
  ];
}

function akCopy(doc) {
  return doc.has_proof ? `<button type="button" class="ch-quick" onclick="akBillCopy(this)" data-id="${hrEsc(doc.id)}">Open bill</button>` : `<span class="ch-no">${doc.in_appsheet ? "Bill in AppSheet" : "No copy"}</span>`;
}

function akBillRows() {
  const all = _ak.body.docs.filter(doc => doc.kind === "bill");
  pgCards("#akBillCards", akDocStats("bill", all));
  pgRender({ name: "akBill", body: "#akBillBody", table: "#akBillRows", list: "#akBillList", count: "#akBillCount", foot: "#akBillFoot", noun: "bills", size: 100,
    rows: () => akList("bill", "#akBillSearch"), total: () => all.length, key: doc => doc.id, empty: "No bill matches. Add bill is at the top.",
    acts: akBillActs, main: doc => `${hrEsc(doc.vendor)} · bill ${hrEsc(doc.bill_no)}`, line: akByCell,
    cardActs: doc => akCopy(doc) + " " + akBillActs(doc) });
}

function akIssueRows() {
  const all = _ak.body.docs.filter(doc => doc.kind === "issue");
  const photos = new Map(_ak.body.lookups.drivers.map(driver => [driver.id, driver.photo]));
  pgCards("#akIssueCards", akDocStats("issue", all));
  pgRender({ name: "akIssue", body: "#akIssueBody", table: "#akIssueRows", list: "#akIssueList", count: "#akIssueCount", foot: "#akIssueFoot", noun: "issues", size: 100,
    rows: () => akList("issue", "#akIssueSearch"), total: () => all.length, key: doc => doc.id, empty: "No issue matches. Issue kit is at the top.",
    rowClass: doc => (doc.in_master ? "" : "hr-flag"), acts: eeeCan("ops.uniform_kit", "d") ? akRemoveCell : null,
    face: doc => driverFace(doc.driver_name, photos.get(doc.driver_id), "sm") });
}

// ---- a driver's kit: everything he was given, AppSheet's history included ----

function akKitDriver() {
  if (!$("#akKitDriver").value.trim() || !_ak.body) return null;
  const picked = driverPicked($("#akKitDriver"));
  if (!picked) return null;
  const issues = _ak.body.docs.filter(doc => doc.kind === "issue");
  const first = issues.find(doc => (doc.driver_id || doc.driver_name) === picked.id);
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
  driverPickSet($("#dcDriver"), known, driver.name);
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
  // A bill's line: quantity, then the rate or the amount (each fills the other), and a GST per cent when the bill adds
  // one; left empty, the amount is the whole of it.
  return `<tr><td class="ak-c-item"><select class="ak-item" aria-label="Item"><option value="">Pick the item</option>${options}</select></td>
    <td class="ak-c-qty"><input type="number" class="ak-qty" min="1" step="1" inputmode="numeric" aria-label="Quantity" placeholder="Qty" /></td>
    <td class="ak-bill-cell"><input type="number" class="ak-rate" min="0" step="0.01" inputmode="decimal" aria-label="Rate of one" placeholder="Rate" /></td>
    <td class="ak-bill-cell"><input type="number" class="ak-amount" min="0" step="0.01" inputmode="decimal" aria-label="Amount before GST" placeholder="Amount" /></td>
    <td class="ak-bill-cell"><input type="number" class="ak-gst" min="0" max="100" step="0.01" inputmode="decimal" aria-label="GST per cent" placeholder="GST %" /></td>
    <td class="ak-bill-cell num ak-total">–</td>
    <td class="ak-c-del"><button type="button" class="btn secondary xs" onclick="this.closest('tr').remove(); akLinesTotal()" aria-label="Delete this item">×</button></td></tr>`;
}

function akLineAdd() {
  $("#akLines").insertAdjacentHTML("beforeend", akLineRow());
  $$("#akLines .ak-bill-cell").forEach(cell => cell.classList.toggle("hidden", _ak.kind !== "bill"));
}

function akRound(value) { return Math.round((Number(value) || 0) * 100) / 100; }
// What a line of a bill comes to: the amount typed, the GST on it, and the two together.
function akLineSums(row) {
  const amount = akRound(row.querySelector(".ak-amount").value), percent = Number(row.querySelector(".ak-gst").value || 0);
  const gst = akRound(amount * percent / 100);
  return { amount, percent, gst, total: akRound(amount + gst) };
}
// The rate and the amount fill each other: quantity x rate is the amount, and an amount typed gives the rate.
function akLineTyped(box) {
  const row = box && box.closest ? box.closest("#akLines tr") : null;
  if (!row || _ak.kind !== "bill") return;
  const qty = Number(row.querySelector(".ak-qty").value || 0), rate = row.querySelector(".ak-rate"), amount = row.querySelector(".ak-amount");
  if (box === amount) rate.value = qty > 0 && amount.value !== "" ? akRound(Number(amount.value) / qty) : rate.value;
  else if ((box === rate || box === row.querySelector(".ak-qty")) && rate.value !== "") amount.value = qty > 0 ? akRound(qty * Number(rate.value)) : "";
}

function akLinesTotal() {
  if (_ak.kind !== "bill") { $("#akLinesTotal").textContent = "Each item is costed at its average cost when saved."; return; }
  let amount = 0, gst = 0;
  $$("#akLines tr").forEach(row => {
    const sums = akLineSums(row);
    amount += sums.amount; gst += sums.gst;
    row.querySelector(".ak-total").textContent = sums.amount ? akRupees(sums.total) : "–";
  });
  $("#akLinesTotal").textContent = gst ? `Amount ${akRupees(amount)} + GST ${akRupees(gst)} = Bill total ${akRupees(amount + gst)}` : `Bill total: ${akRupees(amount)}`;
  akPayShow();
}

// Paid or Not paid: nothing is picked until the user picks. Paid shows the day and the proof, which is not required.
function akPayChoice() { const picked = document.querySelector('#akDocModal input[name="akPaid"]:checked'); return picked ? picked.value : ""; }
function akPayShow() {
  const paid = akPayChoice() === "yes";
  $$("#akDocModal .ak-paid-more").forEach(el => el.classList.toggle("hidden", !paid));
  if (paid && !$("#akPaidOn").value) $("#akPaidOn").value = $("#akDate").value;
}
async function akPayPicked(input) {
  const picked = input.files[0];
  if (!picked) return;
  const file = await dcShrink(picked);
  if (file.size > DC_MAX_BYTES) { $("#akFormMessage").textContent = "The proof of the payment must be 4 MB or smaller."; input.value = ""; return; }
  _ak.payFile = file;
  $("#akPayFileText").textContent = `${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`;
}

function akDocOpen(kind) {
  if (!_ak.body) return;
  if (!_ak.body.opening) { akSay("Enter the opening count first: an admin counts the stock, and bills and issues start from it."); return; }
  _ak.kind = kind;
  _ak.file = null;
  const bill = kind === "bill";
  $("#akDocTitle").textContent = bill ? "New bill" : "Issue kit";
  $("#akDocLegend").textContent = bill ? "Bill" : "Driver";
  $("#akDocSub").textContent = bill ? "A purchase: its items add to the stock. The bill's photo or PDF is required. Paid, it goes out of the cash in hand and into the Expense Book."
    : "Uniform and kit given to a driver. No more than the stock can go.";
  $$("#akDocModal .ak-bill").forEach(el => el.classList.toggle("hidden", !bill));
  $$("#akDocModal .ak-issue").forEach(el => el.classList.toggle("hidden", bill));
  $$("#akDocModal .ak-lines thead .ak-bill-cell").forEach(cell => cell.classList.toggle("hidden", !bill));
  $("#akDocModal .ak-lines").classList.toggle("bill", bill);
  $$('#akDocModal input[name="akPaid"]').forEach(radio => { radio.checked = false; });
  _ak.payFile = null;
  $("#akPaidOn").value = "";
  $("#akPaidOn").max = _ak.body.today;
  $("#akPayFileText").textContent = "";
  $("#akDate").value = _ak.body.today;
  $("#akDate").max = _ak.body.today;
  $("#akDate").min = _ak.body.opening.date;
  ["#akBillNo", "#akVendor", "#akDriver", "#akVehicle", "#akRemarks", "#akCamera", "#akUpload", "#akPayCamera", "#akPayUpload"].forEach(id => { $(id).value = ""; });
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
  const bill = _ak.kind === "bill";
  const lines = [...$$("#akLines tr")].map(row => ({ item_id: row.querySelector(".ak-item").value, quantity: Number(row.querySelector(".ak-qty").value || 0),
    amount: bill ? akLineSums(row).amount : 0, ...(bill ? { gst_percent: akLineSums(row).percent } : {}) }))
    .filter(line => line.item_id || line.quantity || line.amount);
  if (!lines.length) throw new Error("Enter at least one item with its quantity.");
  lines.forEach(line => {
    if (!line.item_id) throw new Error("Pick the item on each line.");
    if (!Number.isInteger(line.quantity) || line.quantity < 1) throw new Error("Each quantity must be a whole number, 1 or more.");
    if (line.amount < 0) throw new Error("An amount cannot be below 0.");
    if (bill && !(line.amount > 0)) throw new Error("Enter the rate or the amount on each line.");
    if (bill && !(line.gst_percent >= 0 && line.gst_percent <= 100)) throw new Error("GST is a per cent, from 0 to 100.");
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
    const paid = akPayChoice();
    if (!paid) throw new Error("Say whether the bill is paid or not paid.");
    if (paid === "yes" && !$("#akPaidOn").value) throw new Error("Enter the day it was paid.");
    return { ...base, bill_no: $("#akBillNo").value, vendor: $("#akVendor").value, paid: paid === "yes",
      ...(paid === "yes" ? { paid_on: $("#akPaidOn").value } : {}) };
  }
  const driver = driverPicked($("#akDriver"));
  if (!driver) throw new Error("Pick the driver from the list: drivers come from the driver master.");
  return { ...base, driver_id: driver.id, vehicle_no: $("#akVehicle").value };
}

async function akDocSave() {
  const say = text => { $("#akFormMessage").textContent = text || ""; }, form = new FormData();
  try { form.append("data", JSON.stringify(akDocData())); } catch (error) { say(error.message); return; }
  if (_ak.kind === "bill") form.append("bill_copy", _ak.file, _ak.file.name);
  const paid = _ak.kind === "bill" && akPayChoice() === "yes";
  if (paid && _ak.payFile) form.append("pay_proof", _ak.payFile, _ak.payFile.name);
  $("#akSaveBtn").disabled = true;
  $("#akSaveBtn").textContent = "Saving…";
  try {
    const bill = _ak.kind === "bill";
    akShow(await api(`${AK_API}/${bill ? "bills" : "issues"}`, { method: "POST", body: form }));
    akClose();
    akSay(!bill ? "Kit issued: the stock is down by it." : paid ? "Bill saved: its items are in the stock, and it is out of the cash in hand, in the Expense Book."
      : "Bill saved: its items are in the stock. It is not paid yet.", true);
  } catch (error) { say(error.message); }
  finally { $("#akSaveBtn").disabled = false; $("#akSaveBtn").textContent = "Save"; }
}

async function akRemove(id) {
  const doc = _ak.body.docs.find(found => found.id === id);
  if (!doc) return;
  const what = doc.kind === "bill" ? `bill ${doc.bill_no} of ${doc.vendor}` : `the kit issued to ${doc.driver_name} on ${dcDayText(doc.date)}`;
  const paid = doc.kind === "bill" && doc.paid ? "Its payment leaves the Expense Book and the cash in hand has it back. " : "";
  if (!(await ask(`Delete ${what}? ${doc.history ? "" : doc.kind === "bill" ? "Its items come off the stock. " : "Its items go back into the stock. "}${paid}This cannot be undone.`, { okText: "Delete", danger: true }))) return;
  try {
    akShow(await api(`${AK_API}/docs/${id}`, { method: "DELETE" }));
    akSay("Deleted.", true);
  } catch (error) { akSay(error.message); }
}

// Mark a bill paid, or correct the day and the proof of one that is: the day is needed, the proof is not.
function akPaid(id) {
  const doc = _ak.body.docs.find(found => found.id === id);
  if (!doc) return;
  _ak.payFile = null;
  rcModal({ title: `${doc.paid ? "Correct the payment of" : "Mark paid:"} bill ${doc.bill_no}, ${akRupees(doc.amount)}`, okText: doc.paid ? "Save" : "Mark paid",
    sub: `${doc.vendor}. It goes out of the cash in hand on the day it was paid, and stands in the Expense Book.`,
    bodyHtml: `<label class="field" for="akPaidDay" style="margin-top:10px">Paid on *</label><input type="date" id="akPaidDay" value="${hrEsc(doc.paid_on || doc.date)}" max="${hrEsc(_ak.body.today)}">
      <label class="field" for="akPaidFile" style="margin-top:10px">Proof of the payment (photo or PDF), if there is one</label><input type="file" id="akPaidFile" accept="image/*,application/pdf">
      <span class="meta">${doc.pay_proof ? "A proof is attached. Choose another to replace it." : ""}</span>`,
    onOk: async () => {
      const day = $("#akPaidDay").value, picked = $("#akPaidFile").files[0];
      if (!day) throw new Error("Choose the day it was paid.");
      const form = new FormData();
      form.append("data", JSON.stringify({ paid_on: day }));
      if (picked) {
        const file = await dcShrink(picked);
        if (file.size > DC_MAX_BYTES) throw new Error("The proof of the payment must be 4 MB or smaller.");
        form.append("pay_proof", file, file.name);
      }
      akShow(await api(`${AK_API}/docs/${encodeURIComponent(id)}/paid`, { method: "POST", body: form }));
      akSay(doc.paid ? "Payment corrected." : "Marked paid: it is out of the cash in hand, in the Expense Book.", true);
    } });
}
async function akUnpaid(id) {
  const doc = _ak.body.docs.find(found => found.id === id);
  if (!doc) return;
  if (!(await ask(`Mark bill ${doc.bill_no} of ${doc.vendor} not paid? Its ${akRupees(doc.amount)} leaves the Expense Book and the cash in hand has it back.`, { okText: "Mark not paid" }))) return;
  try {
    akShow(await api(`${AK_API}/docs/${encodeURIComponent(id)}/unpaid`, { method: "POST" }));
    akSay("Marked not paid.", true);
  } catch (error) { akSay(error.message); }
}
async function akPayProof(id) {
  try {
    const response = await waitFetch("Opening the file…", `${AK_API}/docs/${encodeURIComponent(id)}/payment?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the proof of the payment. Refresh and try again.");
    window.open(URL.createObjectURL(await response.blob()), "_blank");
  } catch (error) { akSay(error.message); }
}

async function akBillCopy(button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await waitFetch("Opening the file…", `${AK_API}/docs/${button.dataset.id}/bill?inline=true`, { headers: authHeaders() });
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
  _ak.payFile = null;
  _ak.item = null;
}
