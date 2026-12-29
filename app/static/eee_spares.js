// Maintenance: the spares stock (EEE-Taxi -> Maintenance -> Spares; the user, 21 Dec 2026: "A spares inventory
// too"). The driver-kit page's shape, with the one difference that decides the rest: a part goes out **against a
// job card**, so its cost lands on that repair and on the cab. Stock, Bills (stock in), Issues (to a card).
// On the page standard (pg.js). Uses $, api, authHeaders, rcEsc, rcModal, eeeCan, isAdmin, hrMoney, hrDayText,
// hrToday, dcShrink, pgCards, pgTabs, pgTab, pgNum from the other scripts.
const SP_API = "/api/eee-taxi/spares";
const SP_RIGHT = "maint.spares";
const _sp = { page: null, chip: "all", file: null, lines: [], wired: false, item: null };
const _spStock = { filters: {}, sort: null }, _spBill = { filters: {}, sort: null }, _spIssue = { filters: {}, sort: null };

const SP_STOCK_COLUMNS = [
  { key: "name", name: "Item", card: "main", values: i => [i.name], cell: i => `<b>${spEsc(i.name)}</b>${i.part_no ? `<div class="meta">${spEsc(i.part_no)}</div>` : ""}`, cardCell: i => spEsc(i.name) },
  { key: "category", name: "Kind", values: i => [i.category] },
  { key: "quantity", name: "In stock", number: true, values: i => [i.quantity],
    cell: i => `<b>${pgNum(i.quantity)}</b> <span class="meta">${spEsc(i.unit)}</span>${i.low ? '<div class="sp-low">low</div>' : ""}` },
  { key: "value", name: "Value", number: true, money: true, foot: "sum", values: i => [i.value] },
  { key: "average", name: "Average cost", number: true, money: true, values: i => [i.average_cost] },
  { key: "low", name: "Tell me under", number: true, values: i => [i.low_stock || null], cell: i => i.low_stock || "–" },
];
const SP_DOC = {
  date: { key: "date", name: "Date", dates: true, text: spDay, card: "meta", values: d => [d.date] },
  items: { key: "items", name: "Items", card: "line", values: d => [...new Set(d.lines.map(l => l.item))], cell: d => spLinesText(d) },
  quantity: { key: "quantity", name: "Pieces", number: true, foot: "sum", card: "note", values: d => [d.quantity], cell: d => pgNum(d.quantity), cardCell: d => `${pgNum(d.quantity)} pieces` },
  amount: { key: "amount", name: "Amount", number: true, money: true, foot: "sum", card: "side", values: d => [d.amount], cell: d => `<b>${hrMoney(d.amount)}</b>`, cardCell: d => hrMoney(d.amount) },
  remarks: { key: "remarks", name: "Remarks", values: d => [d.remarks] },
  by: { key: "by", name: "Entered by", card: "meta", values: d => [d.entered_by] },
};
const SP_BILL_COLUMNS = [SP_DOC.date, { key: "bill_no", name: "Bill no.", values: d => [d.bill_no], cell: d => `<b>${spEsc(d.bill_no)}</b>` },
  { key: "vendor", name: "Vendor", values: d => [d.vendor] }, SP_DOC.items, SP_DOC.quantity, SP_DOC.amount, SP_DOC.remarks, SP_DOC.by];
const SP_ISSUE_COLUMNS = [SP_DOC.date, { key: "job", name: "Job card", values: d => [d.job_number], cell: d => `<b>${spEsc(d.job_number)}</b>` },
  { key: "cab", name: "Cab", values: d => [d.vehicle_no] }, SP_DOC.items, SP_DOC.quantity, SP_DOC.amount, SP_DOC.remarks, SP_DOC.by];

function spEsc(text) { return esc(text); }
function spSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function spCan(act) { return eeeCan(SP_RIGHT, act); }
function spDay(iso) { return iso ? hrDayText(iso) : "–"; }

function spInit() {
  $("#spBillBtn").classList.toggle("hidden", !spCan("a"));
  $("#spIssueBtn").classList.toggle("hidden", !spCan("a"));
  $("#spItemBtn").classList.toggle("hidden", !spCan("a"));
  $("#spOpeningBtn").classList.toggle("hidden", !isAdmin());
  if (!_sp.wired) {
    _sp.wired = true;
    const list = (name, state, columns, searched) => filterTable({ name, state, columns, searched, render: spRender, head: `#${name}Head`,
      clear: `#${name}Clear`, search: `#${name}Search`, ready: () => !!_sp.page });
    list("spStock", _spStock, SP_STOCK_COLUMNS, spItems);
    list("spBill", _spBill, SP_BILL_COLUMNS, () => spDocsShown("bill"));
    list("spIssue", _spIssue, SP_ISSUE_COLUMNS, () => spDocsShown("issue"));
    filterListen();
    pgTabs({ key: "sp", nav: "#spTabs", views: { stock: "#spStock", bills: "#spBills", issues: "#spIssues" },
      labels: { stock: "Stock", bills: "Bills (stock in)", issues: "Issues to job cards" }, start: "stock" });
  }
  spLoad();
}
async function spLoad() {
  try {
    _sp.page = await api(SP_API);
    spRender();
    spSay("");
  } catch (error) { spSay("Could not load the spares: " + error.message, false, () => spLoad()); }
}
function spChip(chip) { _sp.chip = chip; pgTab("sp", "stock"); spRender(); }
function spItems() {
  const q = $("#spStockSearch").value.trim().toLowerCase();
  return (_sp.page ? _sp.page.items : []).filter(i => (_sp.chip === "all" || (_sp.chip === "low" ? i.low : _sp.chip === "off" ? !i.active : i.category === _sp.chip))
    && (!q || [i.name, i.category, i.part_no].some(v => (v || "").toLowerCase().includes(q))));
}
function spDocs(kind) {
  return (_sp.page ? _sp.page.docs : []).filter(d => d.kind === kind);
}
function spDocsShown(kind) {
  const q = $(kind === "bill" ? "#spBillSearch" : "#spIssueSearch").value.trim().toLowerCase();
  return spDocs(kind).filter(d => !q || [d.bill_no, d.vendor, d.job_number, d.vehicle_no, d.remarks, d.entered_by, ...d.lines.map(l => l.item)].some(v => (v || "").toLowerCase().includes(q)));
}
function spColumns() { hrColumnsOpen({ stock: "spStock", bills: "spBill", issues: "spIssue" }[_pgTabs.sp.now]); }
function spRender() {
  const p = _sp.page;
  if (!p) return;
  const items = p.items, value = items.reduce((sum, i) => sum + i.value, 0);
  const low = items.filter(i => i.low && i.active).length, out = items.filter(i => i.active && i.quantity <= 0).length;
  const issues = spDocs("issue"), bills = spDocs("bill");
  const month = (p.today || "").slice(0, 7);
  const usedThisMonth = issues.filter(d => d.date.slice(0, 7) === month).reduce((sum, d) => sum + d.amount, 0);
  const boughtThisMonth = bills.filter(d => d.date.slice(0, 7) === month).reduce((sum, d) => sum + d.amount, 0);
  $("#spSub").textContent = p.opening
    ? `${items.length} items · counted ${spDay(p.opening.date)} · ${hrMoney(value)} in stock`
    : "No opening count yet";
  pgCards("#spCards", [
    { key: "value", label: "Stock value", value: hrMoney(value), tone: "lead", note: `${pgNum(items.filter(i => i.active).length)} items` },
    { key: "low", label: "Running low", value: pgNum(low), tone: low ? "bad" : "", on: _sp.chip === "low", onClick: () => spChip("low") },
    { key: "out", label: "Out of stock", value: pgNum(out) },
    { key: "used", label: "Used this month", value: hrMoney(usedThisMonth), note: `${pgNum(issues.filter(d => d.date.slice(0, 7) === month).length)} issues` },
    { key: "bought", label: "Bought this month", value: hrMoney(boughtThisMonth), note: `${pgNum(bills.filter(d => d.date.slice(0, 7) === month).length)} bills` },
  ]);
  const kinds = p.lookups.categories.filter(c => items.some(i => i.category === c));
  pgChips("#spChips", [["all", "All"], ...kinds.map(c => [c, c]), ["low", "Running low"], ["off", "Switched off"]].map(([key, label]) => ({ key, label })), _sp.chip, spChip);
  pgRender({ name: "spStock", body: "#spStockBody", table: "#spRows", list: "#spList", count: "#spCount", foot: "#spStockFoot", noun: "items",
    rows: spItems, total: () => items.length, key: i => i.id, empty: "No item matches.", rowClass: i => (i.active ? "" : "sp-off"), click: i => spMovements(i.id),
    acts: spCan("e") ? i => pgAct("Edit", onAttr("spItemForm", i.id)) : null,
    meta: i => `${spEsc(i.category)}${i.part_no ? " · " + spEsc(i.part_no) : ""}`, side: i => `${pgNum(i.quantity)} ${spEsc(i.unit)}`,
    note: i => `${hrMoney(i.value)}${i.low ? " · low" : ""}` });
  spDocTable("spBill", bills, "bill");
  spDocTable("spIssue", issues, "issue");
}
function spLinesText(d) { return d.lines.map(l => `${spEsc(l.item)} × ${l.quantity}`).join(" · "); }
function spDocActs(d) {
  const acts = [];
  if (d.kind === "bill" && d.has_proof) acts.push(pgAct("Bill", onAttr("spBillOpen", d.id)));
  if (spCan("d")) acts.push(pgAct("Delete", onAttr("spRemove", d.id), "del"));
  return acts.join(" ");
}
function spDocTable(name, docs, kind) {
  pgRender({ name, body: `#${name}Body`, table: `#${name}Rows`, list: `#${name}List`, count: `#${name}Count`, foot: `#${name}Foot`, noun: kind === "bill" ? "bills" : "issues", size: 100,
    rows: () => spDocsShown(kind), total: () => docs.length, key: d => d.id, acts: spDocActs,
    empty: docs.length ? "Nothing matches." : kind === "bill" ? "No bill yet." : "No parts issued yet.",
    main: d => (kind === "bill" ? spEsc(d.bill_no + " · " + d.vendor) : spEsc(d.job_number + " · " + d.vehicle_no)) });
}

// ---- the forms ----
function spModal(html, cls = "") {
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form mj-form ${cls}" role="dialog" aria-modal="true" novalidate>${html}</form>`;
  document.body.appendChild(wrap);
  const form = wrap.querySelector("form"), err = wrap.querySelector("[data-err]");
  const close = () => wrap.remove();
  form.querySelectorAll("[data-cancel]").forEach(b => { b.onclick = close; });
  wrap.addEventListener("keydown", event => { if (event.key === "Escape" && document.body.lastElementChild === wrap) close(); });
  return { wrap, form, err, close };
}
// One line of a bill or an issue. A bill's line carries what it cost; an issue's does not -- the stock prices it.
// Each item says what is in stock (the user, 29 Dec 2026: "when adding a inventory bill item we should see the
// available list and also a option to add new item").
function spItemOptions(chosen = "") {
  const items = (_sp.page ? _sp.page.items : []).filter(i => i.active);
  return `<option value="">Pick an item</option>` + items.map(i => `<option value="${spEsc(i.id)}"${i.id === chosen ? " selected" : ""}>`
    + `${spEsc(i.name)} · ${pgNum(i.quantity)} ${spEsc(i.unit)} in stock</option>`).join("");
}
function spLineRow(withAmount = true) {
  return `<tr><td><select data-i aria-label="Item">${spItemOptions()}</select></td>
    <td><input type="number" data-q min="0" step="1" inputmode="numeric"></td>
    ${withAmount ? '<td><input type="number" data-a min="0" step="0.01" inputmode="decimal"></td>' : ""}
    <td><button type="button" class="ch-quick danger" onclick="this.closest('tr').remove()">x</button></td></tr>`;
}
function spAddLine(button, withAmount) {
  button.closest("form").querySelector("[data-lines]").insertAdjacentHTML("beforeend", spLineRow(withAmount));
}
// A new item from inside a bill: once saved it is in every line's list and picked on the last empty line.
function spNewItemLine(button) {
  const form = button.closest("form");
  spItemForm(null, item => {
    form.querySelectorAll("[data-lines] [data-i]").forEach(select => { const was = select.value; select.innerHTML = spItemOptions(was); });
    const empty = [...form.querySelectorAll("[data-lines] [data-i]")].reverse().find(select => !select.value);
    if (empty) empty.value = item.id;
    else { spAddLine(button, true); form.querySelector("[data-lines] tr:last-child [data-i]").value = item.id; }
  });
}
// The stores read from another page (a job card's Issue parts): the page's own data, read once when it is missing.
async function spEnsure(cardId = "") {
  if (!_sp.page || (cardId && !_sp.page.lookups.cards.some(c => c.id === cardId))) _sp.page = await api(SP_API);
  return _sp.page;
}
function spReadLines(form) {
  return Array.from(form.querySelectorAll("[data-lines] tr")).map(tr => ({
    item_id: tr.querySelector("[data-i]").value,
    quantity: Number(tr.querySelector("[data-q]").value || 0),
    amount: Number((tr.querySelector("[data-a]") || { value: 0 }).value || 0),
  })).filter(l => l.item_id && (l.quantity || l.amount));
}
function spItemForm(id, done) {
  const item = id ? _sp.page.items.find(i => i.id === id) : null;
  const kinds = _sp.page.lookups.categories;
  rcModal({
    title: item ? `Edit ${item.name}` : "Add an item", okText: item ? "Save" : "Add item",
    sub: item ? `${pgNum(item.quantity)} ${item.unit} in stock, ${hrMoney(item.value)}. An item that has moved is switched off, never deleted.`
      : "A part or a consumable the stores hold. Its stock starts at 0 until the opening count or a bill.",
    bodyHtml: `<div class="mis-grid" style="margin-top:8px">
        <label class="field">Name *<input type="text" data-sp="name" maxlength="80" value="${spEsc(item ? item.name : "")}"></label>
        <label class="field">Kind<select data-sp="category">${kinds.map(c => `<option${item && item.category === c ? " selected" : ""}>${spEsc(c)}</option>`).join("")}</select></label>
        <label class="field">Unit<input type="text" data-sp="unit" maxlength="20" value="${spEsc(item ? item.unit : "piece")}"></label>
        <label class="field">Part number<input type="text" data-sp="part_no" maxlength="60" value="${spEsc(item ? item.part_no : "")}"></label>
        <label class="field">Tell me under<input type="number" data-sp="low_stock" min="0" step="1" value="${item ? item.low_stock : 2}"></label>
        <label class="field mj-check"><input type="checkbox" data-sp="active"${!item || item.active ? " checked" : ""}> In use</label>
      </div>`,
    onOk: async () => {
      const wrap = document.body.lastElementChild;
      const get = key => wrap.querySelector(`[data-sp="${key}"]`);
      const body = { name: get("name").value.trim(), category: get("category").value, unit: get("unit").value.trim() || "piece",
        part_no: get("part_no").value.trim(), low_stock: Number(get("low_stock").value || 0), active: get("active").checked };
      if (!body.name) throw new Error("The item needs a name.");
      const before = new Set(_sp.page.items.map(i => i.id));
      _sp.page = await api(item ? `${SP_API}/items/${encodeURIComponent(item.id)}` : `${SP_API}/items`,
        { method: item ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      spRender();
      spSay(item ? "Item saved." : "Item added.", true);
      if (done) done(_sp.page.items.find(i => !before.has(i.id)) || _sp.page.items.find(i => i.name === body.name));
    },
  });
}
function spOpeningForm() {
  const opening = _sp.page.opening, held = {};
  (opening ? opening.lines : []).forEach(l => { held[l.item_id] = l; });
  const items = _sp.page.items;
  const { form, err, close } = spModal(`
    <h3>Opening count</h3>
    <p class="modal-sub">The physical count the stock starts from: how many of each part are on the shelf and what they are worth. Nothing can be billed or issued before its date.</p>
    <label class="field">Counted on<input type="date" data-sp="doc_date" value="${spEsc(opening ? opening.date : _sp.page.today)}" max="${spEsc(_sp.page.today)}"></label>
    <table class="data-table mj-lines-edit"><thead><tr><th>Item</th><th>Quantity</th><th>Value (Rs)</th></tr></thead><tbody>
      ${items.map(i => `<tr data-id="${spEsc(i.id)}"><td>${spEsc(i.name)} <span class="meta">${spEsc(i.unit)}</span></td>
        <td><input type="number" data-q min="0" step="1" inputmode="numeric" value="${held[i.id] ? held[i.id].quantity : ""}"></td>
        <td><input type="number" data-a min="0" step="0.01" inputmode="decimal" value="${held[i.id] ? held[i.id].amount : ""}"></td></tr>`).join("")}
    </tbody></table>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save the count</button></div>`, "mj-wide");
  form.onsubmit = async event => {
    event.preventDefault();
    const lines = Array.from(form.querySelectorAll("tbody tr")).map(tr => ({ item_id: tr.dataset.id,
      quantity: Number(tr.querySelector("[data-q]").value || 0), amount: Number(tr.querySelector("[data-a]").value || 0) }))
      .filter(l => l.quantity || l.amount);
    try {
      _sp.page = await api(`${SP_API}/opening`, { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ doc_date: form.querySelector("[data-sp='doc_date']").value, lines }) });
      close();
      spRender();
      spSay("Opening count saved.", true);
    } catch (error) { err.textContent = error.message; }
  };
}
function spBillForm() {
  _sp.file = null;
  const { form, err, close } = spModal(`
    <h3>Bill: parts bought</h3>
    <p class="modal-sub">Stock in. The bill's photo or PDF is needed, as on the kit's bills. The amount of a line is what those pieces cost in all.</p>
    <div class="mis-grid">
      <label class="field">Bill date *<input type="date" data-sp="doc_date" value="${spEsc(_sp.page.today)}" max="${spEsc(_sp.page.today)}"></label>
      <label class="field">Bill no. *<input type="text" data-sp="bill_no" maxlength="60"></label>
      <label class="field">Vendor *<input type="text" data-sp="vendor" maxlength="120"></label>
      <label class="field">Bill copy *<input type="file" accept="image/*,application/pdf" onchange="spPick(this)"><span class="meta" data-files>Nothing chosen yet.</span></label>
    </div>
    <table class="data-table mj-lines-edit"><thead><tr><th>Item</th><th>Quantity</th><th>Amount (Rs)</th><th></th></tr></thead><tbody data-lines>${spLineRow(true)}</tbody></table>
    <button type="button" class="ch-quick" onclick="spAddLine(this, true)">+ Add line</button>
    ${spCan("a") ? '<button type="button" class="ch-quick" onclick="spNewItemLine(this)">+ New item</button>' : ""}
    <label class="field">Remarks<input type="text" data-sp="remarks" maxlength="300"></label>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save bill</button></div>`, "mj-wide");
  form.onsubmit = async event => {
    event.preventDefault();
    const get = key => form.querySelector(`[data-sp="${key}"]`).value.trim();
    const body = { doc_date: get("doc_date"), bill_no: get("bill_no"), vendor: get("vendor"), remarks: get("remarks"), lines: spReadLines(form) };
    if (!body.bill_no || !body.vendor || !body.lines.length) { err.textContent = "The bill number, the vendor and at least one item are needed."; return; }
    if (!_sp.file) { err.textContent = "Attach the bill: a photo or a PDF of it."; return; }
    const data = new FormData();
    data.append("data", JSON.stringify(body));
    data.append("bill_copy", _sp.file, _sp.file.name);
    try {
      _sp.page = await api(`${SP_API}/bills`, { method: "POST", body: data });
      close();
      pgTab("sp", "bills");
      spRender();
      spSay("Bill saved, the stock is in.", true);
    } catch (error) { err.textContent = error.message; }
  };
}
async function spPick(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  _sp.file = file.type.startsWith("image/") && typeof dcShrink === "function" ? await dcShrink(file) : file;
  input.closest("label").querySelector("[data-files]").textContent = `Chosen: ${file.name}`;
}
async function spIssueForm(cardId, done) {
  try { await spEnsure(cardId); } catch (error) { spSay("Could not read the stores: " + error.message); return; }
  const cards = _sp.page.lookups.cards;
  if (!cards.length) { spSay("No job card is open: open one on the Job cards page, then issue the parts to it."); return; }
  const { form, err, close } = spModal(`
    <h3>Issue parts to a job card</h3>
    <p class="modal-sub">Stock out. Each part is costed at its average cost as it goes, and the cost lands on that card and its cab. Never more than the stock.</p>
    <div class="mis-grid">
      <label class="field">Date *<input type="date" data-sp="doc_date" value="${spEsc(_sp.page.today)}" max="${spEsc(_sp.page.today)}"></label>
      <label class="field wide">Job card *<select data-sp="job_card_id">${cards.map(c => `<option value="${spEsc(c.id)}"${cardId === c.id ? " selected" : ""}>${spEsc(c.number)} · ${spEsc(c.vehicle_no)} · ${spEsc(c.complaint)}</option>`).join("")}</select></label>
    </div>
    <table class="data-table mj-lines-edit"><thead><tr><th>Item</th><th>Quantity</th><th></th></tr></thead><tbody data-lines>${spLineRow(false)}</tbody></table>
    <button type="button" class="ch-quick" onclick="spAddLine(this, false)">+ Add line</button>
    <label class="field">Remarks<input type="text" data-sp="remarks" maxlength="300"></label>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Issue the parts</button></div>`, "mj-wide");
  form.onsubmit = async event => {
    event.preventDefault();
    const get = key => form.querySelector(`[data-sp="${key}"]`).value.trim();
    const body = { doc_date: get("doc_date"), job_card_id: get("job_card_id"), remarks: get("remarks"), lines: spReadLines(form) };
    if (!body.job_card_id || !body.lines.length) { err.textContent = "Pick the card and at least one part."; return; }
    try {
      const data = new FormData();
      data.append("data", JSON.stringify(body));
      _sp.page = await api(`${SP_API}/issues`, { method: "POST", body: data });
      close();
      spSay("Parts issued and taken out of the stock.", true);
      if (done) { done(); return; }
      pgTab("sp", "issues");
      spRender();
    } catch (error) { err.textContent = error.message; }
  };
}
function spRemove(id) {
  const d = (_sp.page.docs || []).find(x => x.id === id);
  rcModal({ title: d.kind === "bill" ? `Delete bill ${d.bill_no}?` : `Take back the parts of ${d.job_number}?`,
    sub: d.kind === "bill" ? "The stock it brought in goes with it; a bill whose parts are already used cannot go." : "The parts go back into the stock.",
    okText: "Delete",
    onOk: async () => { _sp.page = await api(`${SP_API}/docs/${encodeURIComponent(id)}`, { method: "DELETE" }); spRender(); spSay("Deleted.", true); } });
}
async function spBillOpen(id) {
  try {
    const response = await waitFetch("Opening the file…", `${SP_API}/docs/${encodeURIComponent(id)}/bill?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("The bill could not be opened.");
    window.open(URL.createObjectURL(await response.blob()), "_blank");
  } catch (error) { spSay(error.message); }
}
async function spMovements(itemId) {
  const item = _sp.page.items.find(i => i.id === itemId);
  let moves = [];
  try { moves = (await api(`${SP_API}/items/${encodeURIComponent(itemId)}/movements`)).movements; }
  catch (error) { spSay(error.message); return; }
  spModal(`
    <h3>${spEsc(item.name)}</h3>
    <p class="modal-sub">${pgNum(item.quantity)} ${spEsc(item.unit)} in stock, ${hrMoney(item.value)}, ${hrMoney(item.average_cost)} each on average.</p>
    <table class="data-table mj-lines"><thead><tr><th>Date</th><th>What</th><th class="num">In</th><th class="num">Out</th><th class="num">Amount</th></tr></thead><tbody>
      ${moves.map(m => `<tr><td>${spDay(m.date)}</td>
        <td>${m.kind === "opening" ? "Opening count" : m.kind === "bill" ? `Bill ${spEsc(m.bill_no)} · ${spEsc(m.vendor)}` : `${spEsc(m.job_number)} · ${spEsc(m.vehicle_no)}`}</td>
        <td class="num">${m.kind === "issue" ? "" : pgNum(m.quantity)}</td><td class="num">${m.kind === "issue" ? pgNum(m.quantity) : ""}</td>
        <td class="num">${hrMoney(m.amount)}</td></tr>`).join("") || '<tr><td colspan="5" class="hr-empty">Nothing yet.</td></tr>'}
    </tbody></table>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Close</button></div>`, "mj-wide");
}
