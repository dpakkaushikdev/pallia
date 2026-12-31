// Accounts: the Expense Book (the user, 18 and 28 Dec 2026). What was spent is entered with its bill, under a
// sub-category of the Expense master, and is paid in Cash or from the account; it waits as Pending, the accounts manager
// ("Approve and pay" on User Rights) is told and approves or rejects it. Approved cash goes out of the khata; an approved Account
// Pay stands under To pay until it is marked paid. On the page standard (pg-*). Also the office user's bell on the home
// (bxBell). Uses $, $$, api, authHeaders, rcModal, eeeCan, hrMoney, dcDayText, shellSvg, shellOpen, emForm.
const BX_API = "/api/eee-taxi/expenses";
const BX_NOTES = "/api/eee-taxi/notifications";
// wallet: whose cash is shown: "" the cash in hand, "maint" the maintenance cash, "all" both; null until the page says whose the viewer's is.
const _bx = { page: null, chip: "all", wallet: null, file: null, filters: {}, sort: null, wired: false };
const BX_STATUS = { pending: "Pending", topay: "To pay", approved: "Approved", paid: "Paid", rejected: "Rejected" };
// The page opens on All, so an expense stays where it was when it is approved (the user, 28 Dec 2026: "my main screen gets emptied").
// The last two are the lines another page posted (the user, 31 Dec 2026: "atleast show debit credit so that i know these
// entries are picked from debit credit. also there will be bills related to uniform how i am gonna filter"): one press each.
const BX_CHIPS = { all: "All", pending: "Pending", topay: "To pay", approved: "Approved", rejected: "Rejected",
  "from:advance": "From Debit Credit", "from:kit_bill": "From Uniform & Kit" };
const BX_COLUMNS = [
  { key: "date", name: "Date", dates: true, text: dayText, card: "meta", values: e => [e.expense_date], cardCell: e => bxEsc(dcDayText(e.expense_date)),
    cell: e => bxEsc(dcDayText(e.expense_date)) + (e.bill_date && e.bill_date !== e.expense_date ? `<span class="bx-note">bill ${bxEsc(dcDayText(e.bill_date))}</span>` : "") },
  { key: "heading", name: "Category", card: "meta", values: e => [bxHeading(e)] },
  { key: "type", name: "Sub-category", values: e => [e.expense_type],
    cell: e => `<b>${bxEsc(e.expense_type)}</b>${e.maintenance_type ? `<span class="bx-note">${bxEsc(e.maintenance_type)}</span>` : ""}${e.bill_type ? `<span class="bx-note">${bxEsc(e.bill_type)}</span>` : ""}` },
  // Where the line was entered: here, or on the page that posted it, which is named in colour.
  { key: "from", name: "From", values: e => [bxFrom(e)], cell: e => e.origin ? `<span class="bx-pill from">${bxEsc(bxFrom(e))}</span>` : `<span class="meta">${bxEsc(bxFrom(e))}</span>` },
  { key: "branch", name: "Branch", values: e => [e.branch] },
  { key: "amount", name: "Amount", number: true, money: true, foot: "sum", card: "side", values: e => [e.amount], cell: e => `<b>${hrMoney(e.amount)}</b>`, cardCell: e => hrMoney(e.amount) },
  { key: "pay", name: "Paid by", card: "line", values: e => [bxMode(e)], cell: bxPay, cardCell: e => bxEsc(bxMode(e) + (e.pay_to ? ` to ${e.pay_to}` : "")) },
  { key: "bill", name: "Bill", values: e => [e.has_bill ? "Attached" : e.appsheet_bill ? "In AppSheet" : "No bill"], cell: bxBill },
  { key: "by", name: "Entered by", card: "meta", values: e => [e.entered_by] },
  { key: "status", name: "Status", values: e => [BX_STATUS[bxState(e)]], cell: e => bxPill(e) + bxDecision(e) },
  { key: "remarks", name: "Remarks", cls: "cut", card: "line", values: e => [e.remarks], title: e => e.remarks || "" },
];

function bxEsc(text) { return esc(text); }
function bxSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
// The accounts manager, or the super admin; not any admin (app/services/eee_taxi_approvals.py).
function bxApproves() { return isSuper() || (!isAdmin() && eeeCan("accounts.approve", "e")); }
function bxMine(e) { return !!currentUser && e.entered_by.toLowerCase() === currentUser.email.toLowerCase(); }
function bxFind(id) { return _bx.page.expenses.find(e => e.id === id); }
function bxFrom(e) { return e.origin ? e.origin.replace(/^Driver /, "") : e.source === "appsheet" ? "AppSheet" : "Expense Book"; }
function bxHeading(e) { return (_bx.page && _bx.page.lookups.headings[e.heading]) || "No category yet"; }
// Cash names whose cash it was when it was the maintenance manager's.
function bxMode(e) { return e.pay_mode === "cash" && e.wallet === "maint" ? _bx.page.wallets.maint : (_bx.page && _bx.page.lookups.pay_modes[e.pay_mode]) || ""; }
// The book opens on the viewer's own cash (the user, 31 Dec 2026): the maintenance manager on his, whoever approves on both, everybody else on the cash in hand.
function bxWallet() { return _bx.wallet != null ? _bx.wallet : _bx.page && _bx.page.mine === "maint" ? "maint" : bxApproves() ? "all" : ""; }
function bxInWallet(e) { const wallet = bxWallet(); return wallet === "all" || (e.wallet || "") === wallet; }
function bxWalletPick(wallet) { _bx.wallet = wallet; bxRender(); }
function bxInBook() { return _bx.page ? _bx.page.expenses.filter(bxInWallet) : []; }
// Approved from the account is To pay until it is marked paid; approved cash is done.
function bxState(e) { return e.status !== "approved" || e.pay_mode !== "account" ? e.status : e.paid_on ? "paid" : "topay"; }

function bxInit() {
  if (!_bx.wired) {
    _bx.wired = true;
    pgBand("#bxBand", { boxes: ["#bxMonth"], months: 24, quick: ["month", "last"], load: bxLoad, shown: () => _bx.page && _bx.page.month });
    filterTable({ name: "bx", state: _bx, columns: BX_COLUMNS, searched: bxShown, render: bxRender, head: "#bxHead",
      clear: "#bxClear", search: "#bxSearch", ready: () => !!_bx.page });
    filterListen();
  }
  $("#bxAddBtn").classList.toggle("hidden", !eeeCan("accounts.expenses", "a"));
  $("#bxMasterBtn").classList.toggle("hidden", !eeeCan("masters.expenses"));
  bxLoad();
}
// The branch box and the search narrow the month already loaded, in the browser, so they apply at once.
async function bxLoad() {
  const turn = pgBandStart("#bxBand");
  try {
    const page = await api(`${BX_API}?month=${encodeURIComponent($("#bxMonth").value)}`);
    if (!pgBandLast("#bxBand", turn)) return;
    _bx.page = page;
    const branch = $("#bxBranch"), kept = branch.value;
    branch.innerHTML = '<option value="">All branches</option>' + _bx.page.lookups.branches.map(b => `<option value="${bxEsc(b)}">${bxEsc(b)}</option>`).join("");
    branch.value = kept;
    $("#bxWallet").innerHTML = `<option value="all">Both cash books</option>` + Object.entries(page.wallets).map(([key, name]) => `<option value="${bxEsc(key)}">${bxEsc(name)}</option>`).join("");
    bxRender();
    bxSay("");
  } catch (error) { bxSay("Could not load the expenses: " + error.message, false, () => bxLoad()); }
  finally { pgBandEnd("#bxBand", turn); }
}
function bxChip(chip) { _bx.chip = chip; bxRender(); }
function bxInChip(e, chip = _bx.chip) {
  if (chip === "all") return true;
  if (chip === "topay") return bxState(e) === "topay";
  if (chip.startsWith("from:")) return e.source === chip.slice(5);
  // A category's card: what was approved in the month under it ("head:" alone for an old one with no category).
  if (chip.startsWith("head:")) return e.status === "approved" && e.heading === chip.slice(5) && e.expense_date.startsWith(_bx.page.month);
  return e.status === chip;
}
function bxShown() {
  const q = $("#bxSearch").value.trim().toLowerCase(), branch = $("#bxBranch").value;
  return bxInBook().filter(e => bxInChip(e) && (!branch || e.branch === branch)
    && (!q || [e.expense_type, e.remarks, e.entered_by, e.decision_note, e.pay_to, e.paid_ref].some(v => (v || "").toLowerCase().includes(q))));
}
function bxPill(e) { const state = bxState(e); return `<span class="bx-pill ${state}">${BX_STATUS[state]}</span>`; }
function bxPay(e) { return bxEsc(bxMode(e)) + (e.pay_to ? `<span class="bx-note">to ${bxEsc(e.pay_to)}</span>` : ""); }
function bxBill(e) {
  if (e.has_bill) return `<button type="button" class="ch-quick" ${onAttr("bxBillOpen", e.id, "bill")}>Open</button>`;
  return e.appsheet_bill ? '<span class="meta">In AppSheet</span>' : '<span class="meta">No bill</span>';
}
function bxDecision(e) {
  if (e.status === "pending") return "";
  const maint = e.wallet === "maint", from = maint ? _bx.page.maint_from : _bx.page.khata_from, line = text => `<span class="bx-note">${bxEsc(text)}</span>`;
  // Posted by another page (an advance of Driver Debit Credit, a paid Uniform & Kit bill): it changes only there.
  const said = e.origin ? `From ${e.origin}, entered by ${e.entered_by}` : `${e.status === "approved" ? "Approved" : "Rejected"} by ${e.decided_by || "AppSheet"}${e.decision_note ? ": " + e.decision_note : ""}`;
  return line(said)
    + (e.paid_on ? line(`Paid ${dcDayText(e.paid_on)}${e.paid_ref ? `, ref ${e.paid_ref}` : ""}`) : "")
    + (e.pay_proof ? `<button type="button" class="ch-quick" ${onAttr("bxBillOpen", e.id, "payment")}>Payment proof</button>` : "")
    + (e.status === "approved" && e.pay_mode === "cash" && !e.khata_id && (maint ? !from || e.expense_date < from : from && e.expense_date < from)
      ? line(maint ? "Spent before the maintenance cash began" : "Spent before the khata began") : "");
}
function bxActs(e) {
  const acts = [], state = bxState(e);
  if (state === "pending" && bxApproves() && !bxMine(e)) {
    acts.push(pgAct("Approve", onAttr("bxApprove", e.id), "go"));
    acts.push(pgAct("Reject", onAttr("bxReject", e.id)));
  }
  if (state === "topay" && bxApproves()) acts.push(pgAct("Mark paid", onAttr("bxPaid", e.id), "go"));
  if (state === "paid" && bxApproves()) acts.push(pgAct("Correct payment", onAttr("bxPaid", e.id)));
  if (state === "pending" && (isSuper() || bxMine(e))) acts.push(pgAct("Edit", onAttr("bxOpen", e.id)));
  if (isSuper() && e.status !== "approved") acts.push(pgAct("Delete", onAttr("bxRemove", e.id), "del"));   // approved: the record of money spent
  // A line another page posted is looked at, changed and deleted there (the user, 31 Dec 2026: "user can redirect to debit credit to see who made that entry").
  if (e.origin_at && eeeCan("ops.debit_credit")) acts.push(pgAct("Open in Debit Credit", onAttr("bxToOrigin", e.id), "", `the advance to ${e.origin_at.name}`));
  if (e.source === "kit_bill" && eeeCan("ops.uniform_kit")) acts.push(pgAct("Open in Uniform & Kit", onAttr("bxToOrigin", e.id)));
  return acts.join(" ");
}
// Driver Debit Credit on that driver's entries of the month the advance is entered in; Uniform & Kit on its bills.
function bxToOrigin(id) {
  const e = bxFind(id);
  if (e.origin_at) abGo("ops.debit_credit", { driver: e.origin_at.driver, name: e.origin_at.name, month: e.origin_at.month });
  else { shellOpen("ops.uniform_kit"); akTab("bills"); }
}
function bxCount(n) { return `${pgNum(n)} expense${n === 1 ? "" : "s"}`; }
function bxCards(p) {
  const wallet = bxWallet(), c = wallet === "all" ? p.cards : p.cards_by_wallet[wallet], seesCash = "cash_in_hand" in p;
  const held = (key, label, amount, lead) => ({ key, label, tone: lead ? "lead" : "", value: amount == null ? (key === "cash" ? "Not set yet" : "Not begun yet") : hrMoney(amount),
    ...(eeeCan("accounts.khata") ? { title: "Open the Khata book", onClick: () => shellOpen("accounts.khata") } : {}) });
  const split = card => (card.entries ? `cash ${hrMoney(card.cash)} · account ${hrMoney(card.account)}` : "nothing approved yet");
  const filter = (key, card) => ({ key, on: _bx.chip === key, onClick: bxChip, ...card });
  return [
    ...(seesCash && wallet !== "maint" ? [{ ...held("cash", "Cash in hand", p.cash_in_hand, true),
      note: p.cards_by_wallet[""].pending.cash ? `${hrMoney(p.cards_by_wallet[""].pending.cash)} of cash waits for approval` : "" }] : []),
    ...("maint_cash" in p && wallet !== "" ? [{ ...held("maint", p.wallets.maint, p.maint_cash, wallet === "maint"),
      note: p.cards_by_wallet.maint.pending.cash ? `${hrMoney(p.cards_by_wallet.maint.pending.cash)} of cash waits for approval` : "" }] : []),
    filter("pending", { label: "Waiting for approval", value: hrMoney(c.pending.total), note: bxCount(c.pending.entries), tone: seesCash || "maint_cash" in p ? "" : "lead" }),
    filter("topay", { label: "To pay from the account", value: hrMoney(c.to_pay.total), note: bxCount(c.to_pay.entries), tone: c.to_pay.entries ? "bad" : "" }),
    ...Object.entries(p.lookups.headings).map(([key, name]) => filter(`head:${key}`, { label: name, value: hrMoney(c[key].total), note: split(c[key]) })),
    ...(c[""].entries ? [filter("head:", { label: "No category", value: hrMoney(c[""].total), note: bxCount(c[""].entries) })] : []),
  ];
}
function bxRender() {
  const p = _bx.page;
  if (!p) return;
  const wallet = bxWallet(), book = bxInBook();
  $("#bxWallet").value = wallet;
  $("#bxSub").textContent = `${(wallet === "all" ? p.cards : p.cards_by_wallet[wallet]).pending.entries} waiting for approval`
    + ("cash_in_hand" in p && !p.khata_from && wallet !== "maint" ? " · the khata has no opening balance yet" : "");
  pgCards("#bxCards", bxCards(p));
  pgChips("#bxChips", Object.entries(BX_CHIPS).map(([key, label]) => ({ key, label, count: book.filter(e => bxInChip(e, key)).length })), _bx.chip, bxChip);
  pgRender({ name: "bx", body: "#bxBody", table: "#bxRows", list: "#bxList", count: "#bxCount", foot: "#bxFoot", noun: "expenses",
    rows: bxShown, total: () => book.length, key: e => e.id, empty: "No expense matches.", size: 100, scope: `${_bx.chip}|${wallet}|${$("#bxBranch").value}|${p.month}`,
    acts: bxActs, main: e => [e.expense_type, e.branch].filter(Boolean).map(bxEsc).join(" · "), line: e => [bxPay(e), bxEsc(e.remarks || ""), bxDecision(e)], note: bxPill,
    cardActs: e => `${bxBill(e)} ${bxActs(e)}` });
}

// ---- the form ----
// What it was for: the category first, then a sub-category of its own ("Others" is in both). Used by the form and by Approve.
// One the expense already has stays on offer when it is switched off since.
function bxHeadOptions(heading, chosen, kept = null) {
  if (!heading) return '<option value="">Choose the category first</option>';
  const names = _bx.page.lookups.heads.filter(h => h.heading === heading).map(h => h.name);
  if (kept && kept.heading === heading && !names.includes(kept.expense_type)) names.push(kept.expense_type);
  return `<option value="">Choose the sub-category</option>` + names.map(name => `<option${name === chosen ? " selected" : ""}>${bxEsc(name)}</option>`).join("");
}
function bxForFields(row) {
  const heading = row ? row.heading : "", type = row ? row.expense_type : "";
  return `<label class="field">Category *<select data-bx="heading" onchange="bxForPick()"><option value="">Choose the category</option>${Object.entries(_bx.page.lookups.headings).map(([key, name]) =>
      `<option value="${bxEsc(key)}"${key === heading ? " selected" : ""}>${bxEsc(name)}</option>`).join("")}</select></label>
    <div class="bx-for"><label class="field">Sub-category *<select data-bx="expense_type" data-was="${bxEsc(type)}" data-kept="${bxEsc(row ? row.id : "")}"${heading ? "" : " disabled"}>${bxHeadOptions(heading, type, row)}</select></label>
      ${eeeCan("masters.expenses", "a") ? '<button type="button" class="bx-new" onclick="bxNewHead()">+ New sub-category</button>' : ""}</div>`;
}
// Another category brings its own list; the name it stood under stays picked when the new one has it too.
function bxForPick(name = "") {
  const heading = $('#bxForm [data-bx="heading"]').value, sub = $('#bxForm [data-bx="expense_type"]');
  sub.innerHTML = bxHeadOptions(heading, name || sub.value || sub.dataset.was, sub.dataset.kept ? bxFind(sub.dataset.kept) : null);
  sub.disabled = !heading;
}
function bxForRead() {
  const heading = $('#bxForm [data-bx="heading"]').value, expense_type = $('#bxForm [data-bx="expense_type"]').value;
  if (!heading) throw new Error(`Choose the category: ${Object.values(_bx.page.lookups.headings).join(" or ")}.`);
  if (!expense_type) throw new Error("Choose the sub-category.");
  return { heading, expense_type };
}
function bxOpen(id) {
  const look = _bx.page.lookups, row = id ? bxFind(id) : null;
  const iso = istToday();
  const options = (list, chosen) => list.map(v => `<option value="${bxEsc(v)}"${v === chosen ? " selected" : ""}>${bxEsc(v)}</option>`).join("");
  _bx.file = null;
  rcModal({
    title: row ? "Edit expense" : "Add expense", okText: row ? "Save" : "Add expense",
    sub: row && !row.heading ? `Entered as "${row.expense_type}" with no category.` : "",
    bodyHtml: `<div id="bxForm"><div class="mis-grid" style="margin-top:8px">
        <label class="field">Date *<input type="date" data-bx="expense_date" value="${bxEsc(row ? row.expense_date : iso)}" max="${iso}"></label>
        <label class="field">Branch *<select data-bx="branch">${options(look.branches, row ? row.branch : look.branches[0])}</select></label>
        ${bxForFields(row)}
        <label class="field">Amount (Rs) *<input type="number" data-bx="amount" min="1" step="1" inputmode="numeric" value="${row ? bxEsc(row.amount) : ""}"></label>
        <label class="field">Paid by *<select data-bx="pay_mode" onchange="bxPayPick()"><option value="">Choose Cash or Account Pay</option>${Object.entries(look.pay_modes).map(([key, name]) =>
          `<option value="${bxEsc(key)}"${row && row.pay_mode === key ? " selected" : ""}>${bxEsc(name)}</option>`).join("")}</select></label>
        <label class="field" id="bxPayTo">Pay to *<input type="text" data-bx="pay_to" maxlength="160" value="${bxEsc(row ? row.pay_to : "")}" placeholder="Name, account no. and IFSC, or UPI"></label>
        <label class="field">Bill date<input type="date" data-bx="bill_date" value="${bxEsc(row && row.bill_date ? row.bill_date : iso)}" max="${iso}"></label>
        <label class="field">Bill type<select data-bx="bill_type"><option value="">–</option>${options(look.bill_types, row ? row.bill_type : "NON-GST")}</select></label>
        <label class="field">Maintenance type<input type="text" data-bx="maintenance_type" maxlength="60" value="${bxEsc(row ? row.maintenance_type : "")}" placeholder="only for a workshop expense"></label>
        <label class="field">Bill (photo or PDF) *<input type="file" accept="image/*,application/pdf" onchange="bxPick(this)"><span class="meta" id="bxFileText">${row && row.has_bill ? `Attached: ${bxEsc(row.bill_name)}. Choose another to replace it.` : ""}</span></label>
      </div>
      <label class="field" style="margin-top:10px">Remarks<input type="text" data-bx="remarks" maxlength="300" value="${bxEsc(row ? row.remarks : "")}"></label></div>`,
    onOk: async () => {
      const get = key => $(`#bxForm [data-bx="${key}"]`).value.trim();
      const body = Object.fromEntries(["expense_date", "branch", "maintenance_type", "bill_type", "remarks", "pay_mode", "pay_to"].map(key => [key, get(key)]));
      Object.assign(body, { amount: Number(get("amount")), bill_date: get("bill_date") || null });
      if (!body.expense_date || !body.amount) throw new Error("The date and the amount are needed.");
      Object.assign(body, bxForRead());
      if (!body.pay_mode) throw new Error("Choose how it is paid: Cash or Account Pay.");
      if (body.pay_mode === "account" && !body.pay_to) throw new Error("Type who is to be paid, with their account or UPI.");
      if (!_bx.file && !(row && row.has_bill)) throw new Error("Attach the bill: a photo or a PDF.");
      const form = new FormData();
      form.append("data", JSON.stringify(body));
      if (_bx.file) form.append("bill", _bx.file, _bx.file.name);
      const saved = await api(row ? `${BX_API}/${encodeURIComponent(row.id)}` : BX_API, { method: row ? "PUT" : "POST", body: form });
      await bxLoad();
      bxSay(row ? "Expense saved." : saved.told ? "Expense added. The accounts manager has been told." : "Expense added. Nobody can approve it yet: give someone Approve and pay on User Rights.", true);
    },
  });
  bxPayPick();
}
function bxPayPick() { $("#bxPayTo").classList.toggle("hidden", $('#bxForm [data-bx="pay_mode"]').value !== "account"); }
// A sub-category the master does not have yet, added from the form under the category picked, and picked in it.
function bxNewHead() {
  emForm("", (heading, name) => {
    _bx.page.lookups.heads.push({ heading, name });
    $('#bxForm [data-bx="heading"]').value = heading;
    bxForPick(name);
  }, $('#bxForm [data-bx="heading"]').value);
}
async function bxPick(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  _bx.file = file.type.startsWith("image/") && typeof dcShrink === "function" ? await dcShrink(file) : file;
  const note = $("#bxFileText"), dialog = input.closest(".modal");
  if (note) note.textContent = "";                                  // the box itself shows the file's name
  if (dialog && dialog.querySelector("[data-err]")) dialog.querySelector("[data-err]").textContent = "";
}
async function bxSend(id, what, body) {
  await api(`${BX_API}/${encodeURIComponent(id)}/${what}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  await bxLoad();
}
// What approving does to the money, said before it is pressed.
function bxEffect(e) {
  const p = _bx.page;
  if (e.pay_mode === "account") return `To be paid from the account to ${e.pay_to}. It stands under To pay until it is marked paid.`;
  if (e.wallet === "maint") {   // the maintenance manager's own cash
    if (!p.maint_from) return "The maintenance cash has not begun: set its opening balance or load it on the Khata book first.";
    if (e.expense_date < p.maint_from) return `Spent before the maintenance cash began on ${dcDayText(p.maint_from)}: it does not move.`;
    return p.maint_cash == null ? "It comes off the maintenance cash." : `Maintenance cash goes from ${hrMoney(p.maint_cash)} to ${hrMoney(p.maint_cash - e.amount)}.`;
  }
  if (!p.khata_from) return "The khata has no opening balance yet: set it on the Khata book first.";
  if (e.expense_date < p.khata_from) return `Spent before the khata began on ${dcDayText(p.khata_from)}: the cash in hand ${"cash_in_hand" in p ? `stays at ${hrMoney(p.cash_in_hand)}` : "does not move"}.`;
  if (!("cash_in_hand" in p)) return "It comes off the cash in hand.";   // an approver without See on the Khata book is not sent the figure
  return `Cash in hand goes from ${hrMoney(p.cash_in_hand)} to ${hrMoney(p.cash_in_hand - e.amount)}.`;
}
function bxApprove(id) {
  const e = bxFind(id), about = `${bxMode(e)}, ${e.branch}, ${dcDayText(e.expense_date)}, entered by ${e.entered_by}. ${bxEffect(e)}`;
  const send = async body => { await bxSend(id, "approve", body); bxSay(e.pay_mode === "account" ? "Approved. It is under To pay." : "Approved.", true); };
  if (e.heading) { rcModal({ title: `Approve ${hrMoney(e.amount)} ${e.expense_type}?`, sub: about, okText: "Approve", onOk: () => send({}) }); return; }
  // Entered before there were categories: what it was for is picked here, and no Edit is needed first.
  rcModal({ title: `Approve ${hrMoney(e.amount)}: what was it for?`, sub: `Entered as "${e.expense_type}" with no category. ${about}`, okText: "Approve",
    bodyHtml: `<div id="bxForm" style="margin-top:10px">${bxForFields(e)}</div>`, onOk: () => send(bxForRead()) });
}
function bxReject(id) {
  const e = bxFind(id);
  rcModal({ title: `Reject ${hrMoney(e.amount)} ${e.expense_type}?`, sub: "Say why: the one who entered it is told.", okText: "Reject",
    fields: [{ id: "note", label: "Reason", type: "text" }],
    onOk: async ({ note }) => { if (!note.trim()) throw new Error("Say why it is rejected."); await bxSend(id, "reject", { note }); bxSay("Rejected.", true); } });
}
// A payment from the account: the day, a reference and its proof. Used by an Account Pay and by the money the khata asks
// for (eee_khata.js). kept: the proof already there, which stays when no other is chosen.
function bxPayDialog({ title, sub, okText, paid_on = "", paid_ref = "", kept = "", send }) {
  _bx.file = null;
  rcModal({ title, sub, okText,
    bodyHtml: `<label class="field" for="bxPaidOn" style="margin-top:10px">Paid on *</label><input type="date" id="bxPaidOn" value="${bxEsc(paid_on)}" max="${istToday()}">
      <label class="field" for="bxPaidRef" style="margin-top:10px">Reference (UTR, UPI or cheque number)</label><input type="text" id="bxPaidRef" maxlength="80" value="${bxEsc(paid_ref)}" autocomplete="off">
      <label class="field" for="bxPaidProof" style="margin-top:10px">Proof of the payment (photo or PDF) *</label><input type="file" id="bxPaidProof" accept="image/*,application/pdf" onchange="bxPick(this)">
      <span class="meta" id="bxFileText">${kept ? `Attached: ${bxEsc(kept)}. Choose another to replace it.` : ""}</span>`,
    onOk: async () => {
      const day = $("#bxPaidOn").value;
      if (!day) throw new Error("Choose the day it was paid.");
      if (!_bx.file && !kept) throw new Error("Attach the proof of the payment: a photo or a PDF.");
      await send({ paid_on: day, paid_ref: $("#bxPaidRef").value.trim(), file: _bx.file });
    } });
}
function bxPaid(id) {
  const e = bxFind(id);
  bxPayDialog({ title: `${e.paid_on ? "Correct the payment of" : "Mark paid:"} ${hrMoney(e.amount)} ${e.expense_type}`, sub: `From the account to ${e.pay_to}.`,
    okText: e.paid_on ? "Save" : "Mark paid", paid_on: e.paid_on || "", paid_ref: e.paid_ref, kept: e.pay_proof || "",
    send: async ({ paid_on, paid_ref, file }) => {
      const form = new FormData();
      form.append("data", JSON.stringify({ paid_on, paid_ref }));
      if (file) form.append("proof", file, file.name);
      await api(`${BX_API}/${encodeURIComponent(id)}/paid`, { method: "POST", body: form });
      await bxLoad();
      bxSay(e.paid_on ? "Payment corrected." : "Marked paid.", true);
    } });
}
function bxRemove(id) {
  const e = bxFind(id);
  rcModal({ title: `Delete ${hrMoney(e.amount)} ${e.expense_type}?`, okText: "Delete", danger: true,
    sub: "It goes with its bill.",
    onOk: async () => { await api(`${BX_API}/${encodeURIComponent(id)}`, { method: "DELETE" }); await bxLoad(); bxSay("Deleted.", true); } });
}
async function bxBillOpen(id, which) {
  try {
    const response = await waitFetch("Opening the file…", `${BX_API}/${encodeURIComponent(id)}/${which}?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("The file could not be opened.");
    window.open(URL.createObjectURL(await response.blob()), "_blank");
  } catch (error) { bxSay(error.message); }
}

// ---- the office user's bell on the home: the notes to this account ----
async function bxBell() {
  const acts = document.querySelector("#homePane .home-acts");
  if (!acts || !currentUser || !(canAccessEee() || canAccessHr())) return;
  let mine;
  try { mine = await api(BX_NOTES, { wait: false }); } catch (error) { console.warn("The expense notifications could not be read", error); return; }
  let bell = acts.querySelector(".bx-bell");
  if (!bell) { bell = document.createElement("button"); bell.type = "button"; bell.className = "home-act bx-bell"; bell.title = "Notifications"; acts.prepend(bell); }
  bell.innerHTML = `${shellSvg("bell")}${mine.unseen ? `<b class="bx-bell-n">${mine.unseen > 99 ? "99+" : mine.unseen}</b>` : ""}`;
  bell.onclick = () => bxNotesOpen(mine);
}
// A note in the bell's list: close the list (the last pop-up on the body) and open the page it points at.
const BX_NOTE_PAGES = { health: "health", money_request: "accounts.khata", money_decision: "accounts.khata", maint_request: "maint.jobs", maint_decision: "maint.jobs", maint_bill: "maint.jobs" };
function bxNoteGo(page) { document.body.lastElementChild.remove(); shellOpen(page); }
function bxNotesOpen(mine) {
  rcModal({ title: "Notifications", sub: mine.notes.length ? `${mine.unseen} new` : "Nothing yet.", okText: "Close",
    bodyHtml: `<div class="bx-notes" style="margin-top:8px">${mine.notes.map(n => `<div class="bx-item${n.seen ? "" : " unseen"}" ${onAttr("bxNoteGo", BX_NOTE_PAGES[n.kind] || "accounts.expenses")}><b>${bxEsc(n.title)}</b><span class="bx-note">${bxEsc(n.text)}</span><span class="bx-note">${bxEsc(whenText(n.at))}</span></div>`).join("")}</div>`,
    onOk: async () => {} });
  // Shown is seen, however the list is left: by Close, by Escape or by pressing a note to go to its page.
  if (mine.unseen) api(`${BX_NOTES}/seen`, { method: "POST" }).then(bxBell).catch(error => console.warn("The notes were not marked seen", error));
}
