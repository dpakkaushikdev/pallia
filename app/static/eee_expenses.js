// Accounts: branch expenses, cleared by the accounts side (the user, 18 Dec 2026: "build branch expense link with
// accounts, account manager will clear the expense bills accounts manager will get notification for the expenses
// and will allow"). A branch enters what it paid with the bill; it waits as Pending; whoever has Edit on the Khata
// book is told, and approves (the cash goes out of the khata) or rejects with a reason; the one who entered it is
// told back. On the page standard (pg-*). Also the office user's bell on the home (bxBell). Uses $, $$, api,
// authHeaders, rcEsc, rcModal, eeeCan, isAdmin, hrMoney, dcDayText, shellSvg, shellOpen from the other scripts.
const BX_API = "/api/eee-taxi/expenses";
const BX_NOTES = "/api/eee-taxi/notifications";
const _bx = { page: null, chip: "pending", file: null, filters: {}, sort: null, wired: false };
const BX_STATUS = { pending: "Pending", approved: "Approved", rejected: "Rejected" };
const BX_COLUMNS = [
  { key: "date", name: "Date", dates: true, text: dayText, card: "meta", values: e => [e.expense_date], cardCell: e => bxEsc(dcDayText(e.expense_date)),
    cell: e => bxEsc(dcDayText(e.expense_date)) + (e.bill_date && e.bill_date !== e.expense_date ? `<span class="bx-note">bill ${bxEsc(dcDayText(e.bill_date))}</span>` : "") },
  { key: "branch", name: "Branch", values: e => [e.branch] },
  { key: "type", name: "For", values: e => [e.expense_type],
    cell: e => `<b>${bxEsc(e.expense_type)}</b>${e.maintenance_type ? `<span class="bx-note">${bxEsc(e.maintenance_type)}</span>` : ""}${e.bill_type ? `<span class="bx-note">${bxEsc(e.bill_type)}</span>` : ""}` },
  { key: "amount", name: "Amount", number: true, money: true, foot: "sum", card: "side", values: e => [e.amount], cell: e => `<b>${hrMoney(e.amount)}</b>`, cardCell: e => hrMoney(e.amount) },
  { key: "bill", name: "Bill", values: e => [e.has_bill ? "Attached" : e.appsheet_bill ? "In AppSheet" : "None"], cell: bxBill },
  { key: "by", name: "Entered by", card: "meta", values: e => [e.entered_by] },
  { key: "status", name: "Status", values: e => [BX_STATUS[e.status]], cell: e => bxPill(e) + bxDecision(e) },
  { key: "remarks", name: "Remarks", cls: "cut", card: "line", values: e => [e.remarks], title: e => e.remarks || "" },
];

function bxEsc(text) { return esc(text); }
function bxSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function bxClears() { return eeeCan("accounts.khata", "e"); }
function bxMonthText(month) { return monthText(month); }

function bxInit() {
  if (!_bx.wired) {
    _bx.wired = true;
    $("#bxMonth").value = istToday().slice(0, 7);
    filterTable({ name: "bx", state: _bx, columns: BX_COLUMNS, searched: bxShown, render: bxRender, head: "#bxHead",
      clear: "#bxClear", search: "#bxSearch", ready: () => !!_bx.page });
    filterListen();
  }
  $("#bxAddBtn").classList.toggle("hidden", !eeeCan("accounts.expenses", "a"));
  $("#bxTypesBtn").classList.toggle("hidden", !isAdmin());
  bxLoad();
}
// A changed Month only lights Get data; nothing is read until it is pressed (the user, 23 Dec 2026). The branch
// box and the search narrow the month already loaded, in the browser, so they apply at once.
function bxMonthChanged() {
  const pending = !_bx.page || $("#bxMonth").value !== _bx.page.month;
  $("#bxGet").classList.toggle("secondary", !pending);
  $("#bxGet").title = pending ? "The month was changed. Press to get its expenses." : "Get the latest expenses of this month";
}
function bxGetData() { return bxLoad(); }
async function bxLoad() {
  $("#bxPane").classList.add("mis-loading");
  try {
    _bx.page = await api(`${BX_API}?month=${encodeURIComponent($("#bxMonth").value)}`);
    const branch = $("#bxBranch"), kept = branch.value;
    branch.innerHTML = '<option value="">All branches</option>' + _bx.page.lookups.branches.map(b => `<option value="${bxEsc(b)}">${bxEsc(b)}</option>`).join("");
    branch.value = kept;
    bxMonthChanged();
    bxRender();
    bxSay("");
  } catch (error) { bxSay("Could not load the expenses: " + error.message, false, () => bxLoad()); }
  finally { $("#bxPane").classList.remove("mis-loading"); }
}
function bxChip(chip) { _bx.chip = chip; bxRender(); }
function bxShown() {
  const q = $("#bxSearch").value.trim().toLowerCase(), branch = $("#bxBranch").value;
  return (_bx.page ? _bx.page.expenses : []).filter(e => (_bx.chip === "all" || e.status === _bx.chip)
    && (!branch || e.branch === branch)
    && (!q || [e.expense_type, e.remarks, e.entered_by, e.decision_note].some(v => (v || "").toLowerCase().includes(q))));
}
function bxPill(e) { return `<span class="bx-pill ${e.status}">${BX_STATUS[e.status]}</span>`; }
function bxBill(e) {
  if (e.has_bill) return `<button type="button" class="ch-quick" ${onAttr("bxBillOpen", e.id)}>Open</button>`;
  return e.appsheet_bill ? '<span class="meta">In AppSheet</span>' : '<span class="meta">None</span>';
}
function bxDecision(e) {
  if (e.status === "pending") return "";
  return `<span class="bx-note">${e.status === "approved" ? "Approved" : "Rejected"} by ${bxEsc(e.decided_by || "")}${e.decision_note ? ": " + bxEsc(e.decision_note) : ""}</span>`;
}
function bxActs(e) {
  const acts = [];
  if (e.status === "pending" && bxClears()) {
    acts.push(pgAct("Approve", onAttr("bxApprove", e.id), "go"));
    acts.push(pgAct("Reject", onAttr("bxReject", e.id)));
  }
  if (e.status === "pending" && (eeeCan("accounts.expenses", "e") || e.entered_by === (currentUser && currentUser.email))) acts.push(pgAct("Edit", onAttr("bxOpen", e.id)));
  if (e.status !== "approved" && eeeCan("accounts.expenses", "d")) acts.push(pgAct("Delete", onAttr("bxRemove", e.id), "del"));
  return acts.join(" ");
}
function bxRender() {
  const p = _bx.page;
  if (!p) return;
  const c = p.cards;
  $("#bxSub").textContent = `${bxMonthText(p.month)} · ${c.pending} pending · ${hrMoney(c.amount)} this month${p.khata_open ? "" : " · the khata has no opening balance yet"}`;
  const top = c.by_type.length ? c.by_type.map(([kind, amount]) => `${kind} ${hrMoney(amount)}`).join(" · ") : "nothing approved yet";
  pgCards("#bxCards", [
    { key: "pending", label: "Pending", value: c.pending, tone: "lead",
      note: `${hrMoney(c.pending_amount)} waiting for Accounts` },
    { key: "approved", label: "Approved", value: c.approved, note: `${hrMoney(c.approved_amount)} this month` },
    { key: "rejected", label: "Rejected", value: c.rejected, note: "this month" },
    { key: "all", label: "This month", value: c.entries, note: top },
  ].map(card => ({ ...card, on: _bx.chip === card.key, onClick: bxChip })));
  pgChips("#bxChips", [...Object.entries(BX_STATUS), ["all", "All"]].map(([key, label]) => ({ key, label })), _bx.chip, bxChip);
  pgRender({ name: "bx", body: "#bxBody", table: "#bxRows", list: "#bxList", count: "#bxCount", foot: "#bxFoot", noun: "expenses",
    rows: bxShown, total: () => p.expenses.length, key: e => e.id, empty: "No expense matches.", size: 100, scope: `${_bx.chip}|${$("#bxBranch").value}|${p.month}`,
    acts: bxActs, main: e => `${bxEsc(e.expense_type)} · ${bxEsc(e.branch)}`, line: e => [bxEsc(e.remarks || ""), bxDecision(e)], note: bxPill,
    cardActs: e => `${bxBill(e)} ${bxActs(e)}` });
}

// ---- the form ----
function bxOpen(id) {
  const look = _bx.page.lookups, row = id ? _bx.page.expenses.find(e => e.id === id) : null;
  const iso = istToday();
  const options = (list, chosen) => list.map(v => `<option value="${bxEsc(v)}"${v === chosen ? " selected" : ""}>${bxEsc(v)}</option>`).join("");
  _bx.file = null;
  rcModal({
    title: row ? "Edit expense" : "Add expense", okText: row ? "Save" : "Add expense",
    sub: row ? `Entered by ${row.entered_by}. It stays pending until Accounts clears it.` : "The bill is a photo or a PDF. Accounts is told as soon as it is added.",
    bodyHtml: `<div class="mis-grid" style="margin-top:8px">
        <label class="field">Date *<input type="date" data-bx="expense_date" value="${bxEsc(row ? row.expense_date : iso)}" max="${iso}"></label>
        <label class="field">Branch *<select data-bx="branch">${options(look.branches, row ? row.branch : look.branches[0])}</select></label>
        <label class="field">For *<select data-bx="expense_type">${options(look.types, row ? row.expense_type : look.types[0])}</select></label>
        <label class="field">Amount (Rs) *<input type="number" data-bx="amount" min="1" step="1" inputmode="numeric" value="${row ? bxEsc(row.amount) : ""}"></label>
        <label class="field">Bill date<input type="date" data-bx="bill_date" value="${bxEsc(row && row.bill_date ? row.bill_date : iso)}" max="${iso}"></label>
        <label class="field">Bill type<select data-bx="bill_type"><option value="">–</option>${options(look.bill_types, row ? row.bill_type : "NON-GST")}</select></label>
        <label class="field">Maintenance type<input type="text" data-bx="maintenance_type" maxlength="60" value="${bxEsc(row ? row.maintenance_type : "")}" placeholder="only for a workshop expense"></label>
        <label class="field">Bill (photo or PDF)<input type="file" accept="image/*,application/pdf" onchange="bxPick(this)"><span class="meta" id="bxFileText">${row && row.has_bill ? `Attached: ${bxEsc(row.bill_name)}. Choose another to replace it.` : "Nothing chosen yet."}</span></label>
      </div>
      <label class="field" style="margin-top:10px">Remarks<input type="text" data-bx="remarks" maxlength="300" value="${bxEsc(row ? row.remarks : "")}"></label>`,
    onOk: async () => {
      const wrap = document.body.lastElementChild;
      const get = key => wrap.querySelector(`[data-bx="${key}"]`).value.trim();
      const body = { expense_date: get("expense_date"), branch: get("branch"), expense_type: get("expense_type"),
        maintenance_type: get("maintenance_type"), amount: Number(get("amount")), bill_date: get("bill_date") || null,
        bill_type: get("bill_type"), remarks: get("remarks") };
      if (!body.expense_date || !body.amount) throw new Error("The date and the amount are needed.");
      const form = new FormData();
      form.append("data", JSON.stringify(body));
      if (_bx.file) form.append("bill", _bx.file, _bx.file.name);
      const saved = await api(row ? `${BX_API}/${encodeURIComponent(row.id)}` : BX_API, { method: row ? "PUT" : "POST", body: form });
      await bxLoad();
      bxSay(row ? "Expense saved." : `Expense added.${saved.told ? ` Accounts has been told (${saved.told}).` : " Nobody on the accounts side to tell yet: give someone Edit on the Khata book."}`, true);
    },
  });
}
async function bxPick(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  _bx.file = file.type.startsWith("image/") && typeof dcShrink === "function" ? await dcShrink(file) : file;
  $("#bxFileText").textContent = `Chosen: ${file.name}`;
}
function bxApprove(id) {
  const e = _bx.page.expenses.find(x => x.id === id);
  rcModal({ title: `Approve ${hrMoney(e.amount)} ${e.expense_type}?`, sub: `${e.branch}, ${dcDayText(e.expense_date)}, entered by ${e.entered_by}. The cash goes out of the khata book on that date.`, okText: "Approve",
    onOk: async () => { await api(`${BX_API}/${encodeURIComponent(id)}/approve`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }); await bxLoad(); bxSay("Approved and taken out of the khata book.", true); } });
}
function bxReject(id) {
  const e = _bx.page.expenses.find(x => x.id === id);
  rcModal({ title: `Reject ${hrMoney(e.amount)} ${e.expense_type}?`, sub: "Say why: the one who entered it is told.", okText: "Reject",
    fields: [{ id: "note", label: "Reason", type: "text" }],
    onOk: async ({ note }) => { if (!note.trim()) throw new Error("Say why it is rejected."); await api(`${BX_API}/${encodeURIComponent(id)}/reject`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ note }) }); await bxLoad(); bxSay("Rejected.", true); } });
}
function bxRemove(id) {
  const e = _bx.page.expenses.find(x => x.id === id);
  rcModal({ title: `Delete ${hrMoney(e.amount)} ${e.expense_type}?`, sub: "It goes with its bill.", okText: "Delete",
    onOk: async () => { await api(`${BX_API}/${encodeURIComponent(id)}`, { method: "DELETE" }); await bxLoad(); bxSay("Deleted.", true); } });
}
async function bxBillOpen(id) {
  try {
    const response = await fetch(`${BX_API}/${encodeURIComponent(id)}/bill?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("The bill could not be opened.");
    window.open(URL.createObjectURL(await response.blob()), "_blank");
  } catch (error) { bxSay(error.message); }
}
function bxTypesOpen() {
  const names = _bx.page ? _bx.page.lookups.types : [];
  rcModal({ title: "Expense types", sub: "One a line, as they are offered on the form. Blanks and repeats are dropped.", okText: "Save",
    bodyHtml: `<textarea id="bxTypes" rows="10" style="width:100%;margin-top:8px">${bxEsc(names.join("\n"))}</textarea>`,
    onOk: async () => {
      const list = $("#bxTypes").value.split("\n").map(line => line.trim()).filter(Boolean);
      await api(`${BX_API}/types`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ names: list }) });
      await bxLoad();
      bxSay("Expense types saved.", true);
    } });
}

// ---- the office user's bell on the home: the notes to this account ----
async function bxBell() {
  const acts = document.querySelector("#homePane .home-acts");
  if (!acts || !currentUser || !(canAccessEee() || canAccessHr())) return;
  let mine;
  try { mine = await api(BX_NOTES); } catch (error) { console.warn("The expense notifications could not be read", error); return; }
  let bell = acts.querySelector(".bx-bell");
  if (!bell) { bell = document.createElement("button"); bell.type = "button"; bell.className = "home-act bx-bell"; bell.title = "Notifications"; acts.prepend(bell); }
  bell.innerHTML = `${shellSvg("bell")}${mine.unseen ? `<b class="bx-bell-n">${mine.unseen > 99 ? "99+" : mine.unseen}</b>` : ""}`;
  bell.onclick = () => bxNotesOpen(mine);
}
// A note in the bell's list: close the list (the last pop-up on the body) and open the page it points at.
function bxNoteGo(page) { document.body.lastElementChild.remove(); shellOpen(page); }
function bxNotesOpen(mine) {
  rcModal({ title: "Notifications", sub: mine.notes.length ? `${mine.unseen} new` : "Nothing yet.", okText: "Close",
    bodyHtml: `<div class="bx-notes" style="margin-top:8px">${mine.notes.map(n => `<div class="bx-item${n.seen ? "" : " unseen"}" ${onAttr("bxNoteGo", n.kind === "health" ? "health" : "accounts.expenses")}><b>${bxEsc(n.title)}</b><span class="bx-note">${bxEsc(n.text)}</span><span class="bx-note">${bxEsc(whenText(n.at))}</span></div>`).join("")}</div>`,
    onOk: async () => { if (mine.unseen) { await api(`${BX_NOTES}/seen`, { method: "POST" }); bxBell(); } } });
}
