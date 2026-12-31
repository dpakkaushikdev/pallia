// EEE-Taxi -> Accounts -> Khata book: the cash in hand (app/services/eee_taxi_khata.py; the user, 15 Dec 2026).
// An opening balance and lines by hand of the super admin, then every rupee in and out with a running balance. A
// security deposit saved on the Driver master comes in by itself and its refund goes out; money is asked for here and
// the accounts manager sends it with the proof (28 Dec 2026). Those lines are locked.
// Uses $, $$, api, authHeaders, isSuper, eeeCan, bxApproves, bxMine, bxPayDialog, hrEsc, hrMoney, dcToday, dcDayText, dcShrink, DC_MAX_BYTES,
// driverPick, driverPicked, driverPickSync (eee_driver_pick.js).
const KH_API = "/api/eee-taxi/khata";
const _kh = { body: null, started: false, editing: null, kind: "in", file: null, filters: {}, sort: null, wallet: "" };
// Two wallets (30 Dec 2026): the cash in hand and the maintenance manager's card. A press on one reads its lines.
function khWallet(key) { if (key === _kh.wallet) return; _kh.wallet = key; khLoad(); }
function khWalletsDraw() {
  const wallets = (_kh.body && _kh.body.wallets) || [];
  $("#khWallets").innerHTML = wallets.map(w => `<button type="button" class="seg-btn${w.key === _kh.wallet ? " active" : ""}" ${onAttr("khWallet", w.key)}>${hrEsc(w.name)} · ${hrMoney(w.balance)}</button>`).join("");
}
function khWalletName() { const w = ((_kh.body && _kh.body.wallets) || []).find(x => x.key === _kh.wallet); return w ? w.name : "Cash in hand"; }

const KH_COLUMNS = [
  { key: "date", name: "Date", dates: true, text: dayText, cls: "ch-when", card: "meta", values: row => [row.entry_date] },
  { key: "kind", name: "In / out", values: row => [row.kind === "in" ? "In" : "Out"],
    cell: row => `<span class="hr-pill ${row.kind === "in" ? "earned" : "missed"}">${row.kind === "in" ? "In" : "Out"}</span>` },
  { key: "category", name: "What for", card: "main", values: row => [row.category], cardCell: row => hrEsc(row.category),
    cell: row => `<b>${hrEsc(row.category)}</b>${row.locked ? '<span class="hr-sub">Posted by the app</span>' : ""}` },
  { key: "in", name: "Cash in", number: true, money: true, foot: "sum", cls: "dc-credit", values: row => [row.kind === "in" ? row.amount : null] },
  { key: "out", name: "Cash out", number: true, money: true, foot: "sum", cls: "dc-debit", values: row => [row.kind === "out" ? row.amount : null] },
  { key: "balance", name: "Balance", number: true, money: true, values: row => [row.balance], cell: row => `<b>${hrMoney(row.balance)}</b>` },
  { key: "branch", name: "Branch", card: "meta", values: row => [row.branch] },
  { key: "driver", name: "Driver", card: "meta", values: row => [row.driver_name], cardCell: row => hrEsc(row.driver_name || ""),
    cell: row => (row.driver_name ? `<b>${hrEsc(row.driver_name)}</b><span class="hr-sub">${hrEsc(row.driver_id)}</span>` : "") },
  { key: "cab", name: "Cab", values: row => [row.vehicle_no] },
  { key: "remarks", name: "Remarks", cls: "dc-remarks", values: row => [row.remarks] },
  { key: "bill", name: "Bill", values: row => [row.has_proof ? "Attached" : "None"], cell: khBill },
  { key: "by", name: "By", values: row => [row.entered_by], cell: row => `<span class="hr-sub">${hrEsc(row.entered_by || "")}</span>` },
];
function khBill(row) {
  return row.has_proof ? `<button type="button" class="ch-quick" ${onAttr("khProof", row.id)} data-el>Open</button>` : '<span class="ch-no">–</span>';
}

function khSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

function khInit() {
  if (!_kh.started) {
    _kh.started = true;
    pgBand("#khBand", { boxes: ["#khMonth"], quick: [["all", "All months", PG_QUICK.all[1]], "month", "last"], all: "All months", load: khLoad,
      shown: () => _kh.asked && _kh.asked.month, also: () => (_kh.asked && _kh.asked.branch) || "",
      waiting: () => (_kh.asked.branch !== $("#khBranch").value ? "the branch" : "") });
    filterTable({ name: "kh", state: _kh, columns: KH_COLUMNS, searched: khShown, render: khRender, head: "#khHead",
      clear: "#khClear", search: "#khSearch", ready: () => !!_kh.body });
    filterListen();
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && (!$("#khModal").classList.contains("hidden") || !$("#khOpeningModal").classList.contains("hidden"))) khClose();
    });
  }
  khLoad();
}

async function khLoad() {
  const month = $("#khMonth").value, branch = $("#khBranch").value, turn = pgBandStart("#khBand");
  try {
    const body = await api(`${KH_API}?month=${encodeURIComponent(month)}&branch=${encodeURIComponent(branch)}&wallet=${encodeURIComponent(_kh.wallet)}`);
    if (!pgBandLast("#khBand", turn)) return;
    Object.assign(_kh, { body, asked: { month, branch } });
    khFillLists();
    khRender();
    khSay("");
  } catch (error) { khSay("Could not load the khata book: " + error.message, false, () => khLoad()); }
  finally { pgBandEnd("#khBand", turn); }
}

function khFillLists() {
  const body = _kh.body;
  const month = $("#khMonth"), picked = month.value;
  const months = [...new Set([body.month, ...body.months])].sort().reverse();
  month.innerHTML = '<option value="">All months</option>' + months.map(m => `<option value="${m}">${hrEsc(khMonthText(m))}</option>`).join("");
  month.value = months.includes(picked) ? picked : (picked === "" && _kh.body.rows.length ? "" : body.month);
  const branch = $("#khBranch"), chosen = branch.value;
  branch.innerHTML = '<option value="">All branches</option>' + body.lookups.branches.map(b => `<option>${hrEsc(b)}</option>`).join("");
  branch.value = body.lookups.branches.includes(chosen) ? chosen : "";
  $("#khBranchIn").innerHTML = '<option value="">Not for a branch</option>' + body.lookups.branches.map(b => `<option>${hrEsc(b)}</option>`).join("");
  driverPick($("#khDriver"), { drivers: () => _kh.body.lookups.drivers, label: dcDriverText });
  // Nothing can come or go before the opening balance, so until then its button stands in the place of asking for money.
  // The maintenance wallet needs no opening to start: what the accounts load on it is its first line.
  const cash = _kh.wallet === "", started = !!body.opening || !cash;
  $("#khOpeningBtn").classList.toggle("hidden", !isSuper() || !started);
  $("#khAddBtn").classList.toggle("hidden", !isSuper() || !started);
  $("#khStartBtn").classList.toggle("hidden", !isSuper() || started);
  $("#khAskBtn").classList.toggle("hidden", !eeeCan("accounts.khata", "a") || !started || !cash);
  khWalletsDraw();
}

function khMonthText(month) { return monthText(month); }

// The lines before the column filters.
function khShown() {
  const kind = $("#khKind").value, q = $("#khSearch").value.trim().toLowerCase();
  return _kh.body.rows.filter(row => (!kind || row.kind === kind)
    && (!q || [row.category, row.driver_name, row.driver_id, row.vehicle_no, row.remarks, row.branch, row.entered_by].some(text => (text || "").toLowerCase().includes(q))));
}

function khRender() {
  const body = _kh.body;
  if (!body) return;
  const edit = row => (row.locked ? "" : pgAct("Edit", onAttr("khOpen", row.kind, row.id)));
  khAsksRender();
  pgRender({ name: "kh", body: "#khBody", table: "#khRows", list: "#khList", count: "#khCount", foot: "#khFoot", noun: "lines",
    rows: khShown, total: () => body.rows.length, key: row => row.id, size: 100, scope: `${_kh.asked.month}|${_kh.asked.branch}|${$("#khKind").value}`,
    empty: body.opening || _kh.wallet ? "No line matches." : "The super admin sets the opening balance to start the khata.",
    acts: isSuper() ? edit : null,
    // A phone reads the book as cards: the day and what for, the amount, and the running balance under it.
    side: row => `<span class="${row.kind === "in" ? "dc-credit" : "dc-debit"}">${row.kind === "in" ? "+" : "−"}${hrMoney(row.amount)}</span>`,
    note: row => `Balance ${hrMoney(row.balance)}`,
    cardActs: row => (row.has_proof ? khBill(row) : "") + (isSuper() ? edit(row) : "") });
  const t = body.totals, top = t.by_category.slice(0, 3).map(([name, amount]) => `${name} ${hrMoney(amount)}`).join(" · ");
  pgCards("#khCards", [
    { key: "balance", tone: "lead", label: `${khWalletName()} now`, value: hrMoney(body.balance),
      note: body.opening ? `Started ${dcDayText(body.opening.entry_date)} with ${hrMoney(body.opening.amount)}` : _kh.wallet ? "Loaded by the accounts" : "No opening balance yet" },
    { key: "in", label: `In, ${khMonthText(body.month)}`, value: hrMoney(t.in) },
    { key: "out", label: `Out, ${khMonthText(body.month)}`, value: hrMoney(t.out), note: top || "No expense this month" },
    { key: "lines", label: "Lines this month", value: String(t.entries) },
  ]);
  $("#khSub").textContent = body.opening || _kh.wallet
    ? `${khWalletName()}: ${hrMoney(body.balance)} · ${t.entries} line${t.entries === 1 ? "" : "s"} in ${khMonthText(body.month)}`
    : "No opening balance yet";
}

// ---- a line ----

// kind: "in", "out", or "" to let the form ask. A line being edited keeps the side it was saved on.
function khOpen(kind, id) {
  const row = id ? _kh.body.rows.find(found => found.id === id) : null;
  _kh.editing = row || null;
  _kh.kind = row ? row.kind : (kind || "out");
  _kh.file = null;
  // The choice shows for a new line and is locked on one being edited.
  $("#khKindPick").classList.toggle("hidden", !!row);
  khKindShow();
  $("#khCategory").value = row ? row.category : "";
  $("#khDate").value = row ? row.entry_date : _kh.body.today;
  $("#khDate").max = _kh.body.today;
  $("#khDate").min = _kh.body.opening ? _kh.body.opening.entry_date : "";
  $("#khAmount").value = row ? row.amount : "";
  $("#khBranchIn").value = row ? row.branch : "";
  const driver = row && row.driver_id ? _kh.body.lookups.drivers.find(found => found.id === row.driver_id) : null;
  driverPickSet($("#khDriver"), driver, row && row.driver_name ? row.driver_name : "");
  $("#khVehicle").value = row ? row.vehicle_no : "";
  $("#khRemarks").value = row ? row.remarks : "";
  ["#khCamera", "#khUpload"].forEach(id => { $(id).value = ""; });
  $("#khFileText").textContent = row && row.has_proof ? `Attached: ${row.proof_name}. Choose another to replace it.` : "Nothing chosen yet.";
  $("#khDelete").classList.toggle("hidden", !row);
  $("#khFormMessage").textContent = "";
  $("#khModal").classList.remove("hidden");
  $("#khAmount").focus();
}

// The side of a new line: it sets the title, the words and the categories offered.
function khKindPick(kind) {
  if (_kh.editing) return;
  _kh.kind = kind;
  khKindShow();
}

function khKindShow() {
  const row = _kh.editing, into = _kh.kind === "in";
  $$("#khKindPick button").forEach(button => button.classList.toggle("on", button.dataset.kind === _kh.kind));
  $("#khModalTitle").textContent = row ? `${into ? "Cash in" : "Expense"}: ${row.category}` : (into ? "Cash in" : "Expense");
  $("#khModalSub").textContent = into ? "Cash that came into the khata." : "Cash paid out of the khata.";
  const was = $("#khCategory").value;
  $("#khCategory").innerHTML = '<option value="">What for</option>'
    + _kh.body.lookups.categories[_kh.kind].map(name => `<option>${hrEsc(name)}</option>`).join("");
  $("#khCategory").value = _kh.body.lookups.categories[_kh.kind].includes(was) ? was : "";
}

function khClose() {
  ["#khModal", "#khOpeningModal"].forEach(id => $(id).classList.add("hidden"));
  _kh.editing = null;
  _kh.file = null;
}

async function khPicked(input) {
  const picked = input.files[0];
  if (!picked) return;
  const file = picked.type.startsWith("image/") ? await dcShrink(picked) : picked;
  if (file.size > DC_MAX_BYTES) { $("#khFormMessage").textContent = "The bill must be 4 MB or smaller."; input.value = ""; return; }
  _kh.file = file;
  $("#khFileText").textContent = `${file.name || picked.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`;
}

function khData() {
  const amount = Number($("#khAmount").value || 0);
  if (!$("#khDate").value) throw new Error("Enter the date.");
  if (!$("#khCategory").value) throw new Error("Pick what the cash was for.");
  if (!Number.isInteger(amount) || amount < 1) throw new Error("The amount is a whole number of rupees, 1 or more.");
  const typed = $("#khDriver").value.trim(), driver = typed ? driverPicked($("#khDriver")) : null;
  if (typed && !driver) throw new Error("Pick the driver from the list, or leave the driver empty.");
  return { entry_date: $("#khDate").value, kind: _kh.kind, category: $("#khCategory").value, amount, branch: $("#khBranchIn").value,
    driver_id: driver ? driver.id : "", vehicle_no: $("#khVehicle").value, remarks: $("#khRemarks").value, wallet: _kh.wallet };
}

async function khSave() {
  const button = $("#khSaveBtn");
  try {
    const data = khData();
    button.disabled = true;
    const row = _kh.editing;
    const saved = await api(row ? `${KH_API}/${row.id}` : KH_API, { method: row ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    _kh.editing = saved;   // the line is kept: should its proof fail to go, Save again changes this line and adds no second
    if (_kh.file) {
      const form = new FormData();
      form.append("proof", _kh.file, _kh.file.name);
      await api(`${KH_API}/${saved.id}/proof`, { method: "POST", body: form });
    }
    khClose();
    await khLoad();
    khSay(row ? "Line changed." : "Line added.", true);
  } catch (error) { $("#khFormMessage").textContent = error.message; }
  finally { button.disabled = false; }
}

async function khRemove() {
  const row = _kh.editing;
  if (!row || !(await ask(`Delete this line of ${hrMoney(row.amount)} (${row.category})? This cannot be undone.`, { okText: "Delete", danger: true }))) return;
  try {
    await api(`${KH_API}/${row.id}`, { method: "DELETE" });
    khClose();
    await khLoad();
    khSay("Line deleted.", true);
  } catch (error) { $("#khFormMessage").textContent = error.message; }
}

// ---- money asked for the cash in hand, and sent from the account ----
const KH_ASK_STATUS = { pending: ["pending", "Waiting"], paid: ["paid", "Sent"], rejected: ["rejected", "Rejected"] };
const KH_ASK_COLUMNS = [
  { key: "at", name: "Asked", card: "meta", cell: r => esc(whenText(r.asked_at)) },
  { key: "by", name: "By", card: "meta", cell: r => esc(r.asked_by) },
  { key: "amount", name: "Amount", number: true, card: "side", cell: r => `<b>${hrMoney(r.amount)}</b>`, cardCell: r => hrMoney(r.amount) },
  { key: "reason", name: "For", card: "main", cell: r => esc(r.reason) + (r.wallet ? `<span class="bx-note">For the ${esc((r.wallet_name || "").toLowerCase())}</span>` : "") },
  { key: "status", name: "Status", card: "note", cell: r => `<span class="bx-pill ${KH_ASK_STATUS[r.status][0]}">${KH_ASK_STATUS[r.status][1]}</span>`
    + (r.decided_by ? `<span class="bx-note">by ${esc(r.decided_by)}${r.decision_note ? ": " + esc(r.decision_note) : ""}</span>` : "") },
];
function khAsksRender() {
  const rows = _kh.body.requests || [];
  $("#khAsks").hidden = !rows.length;
  pgRender({ columns: KH_ASK_COLUMNS, head: "#khAskHead", body: "#khAskBody", table: "#khAskRows", list: "#khAskList", rows: () => rows, key: r => r.id, empty: "Nothing asked for.", acts: khAskActs });
}
function khAskActs(r) {
  const waits = r.status === "pending", mine = r.asked_by.toLowerCase() === currentUser.email.toLowerCase();
  return [waits && bxApproves() && !mine && pgAct("Approve and pay", onAttr("khAskPay", r.id), "go", r.reason), waits && bxApproves() && !mine && pgAct("Reject", onAttr("khAskReject", r.id), "", r.reason),
    (isSuper() || (mine && r.status !== "paid")) && pgAct("Delete", onAttr("khAskDelete", r.id), "del", r.reason)].filter(Boolean).join(" ");
}
function khAskFind(id) { return _kh.body.requests.find(r => r.id === id); }
function khAsk() {
  rcModal({ title: "Ask for money", sub: `Cash in hand is ${hrMoney(_kh.body.balance)}. The accounts manager is told, and sends it.`, okText: "Ask",
    fields: [{ id: "amount", label: "Amount (Rs)", type: "number" }, { id: "reason", label: "What it is needed for", type: "text" }],
    onOk: async ({ amount, reason }) => {
      if (!Number.isInteger(Number(amount)) || Number(amount) < 1) throw new Error("The amount is a whole number of rupees, 1 or more.");
      if (reason.trim().length < 3) throw new Error("Say what it is needed for.");
      const asked = await api(`${KH_API}/requests`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ amount: Number(amount), reason: reason.trim() }) });
      await khLoad();
      khSay(asked.told ? "Asked. The accounts manager has been told." : "Asked. Nobody can approve it yet: give someone Approve and pay on User Rights.", true);
    } });
}
function khAskPay(id) {
  const r = khAskFind(id);
  // The wallet it fills: the cash in hand, or the maintenance wallet (30 Dec 2026), whichever wallet the page shows.
  const wallet = (_kh.body.wallets || []).find(w => w.key === (r.wallet || "")) || { name: "Cash in hand", balance: _kh.body.balance };
  bxPayDialog({ title: `Approve and pay ${hrMoney(r.amount)}`, okText: "Approve and pay",
    sub: `${r.asked_by}: ${r.reason}. Send it from the account first, then attach the proof. ${wallet.name} goes from ${hrMoney(wallet.balance)} to ${hrMoney(wallet.balance + r.amount)}.`,
    send: async ({ paid_on, paid_ref, file }) => {
      const form = new FormData();
      Object.entries({ paid_on, paid_ref }).forEach(([key, value]) => form.append(key, value));
      form.append("proof", file, file.name);
      await api(`${KH_API}/requests/${encodeURIComponent(id)}/pay`, { method: "POST", body: form });
      await khLoad();
      khSay(`${hrMoney(r.amount)} is in the ${wallet.name.toLowerCase()}.`, true);
    } });
}
function khAskReject(id) {
  const r = khAskFind(id);
  rcModal({ title: `Reject ${hrMoney(r.amount)}?`, sub: `${r.asked_by}: ${r.reason}`, okText: "Reject", fields: [{ id: "note", label: "Reason", type: "text" }],
    onOk: async ({ note }) => {
      if (!note.trim()) throw new Error("Say why it is rejected.");
      const form = new FormData();
      form.append("note", note.trim());
      await api(`${KH_API}/requests/${encodeURIComponent(id)}/reject`, { method: "POST", body: form });
      await khLoad();
      khSay("Rejected.", true);
    } });
}
function khAskDelete(id) {
  const r = khAskFind(id);
  rcModal({ title: `Delete the request of ${hrMoney(r.amount)}?`, sub: r.status === "paid" ? "Its line in the khata goes with it, and the cash in hand comes down." : "", okText: "Delete", danger: true,
    onOk: async () => { await api(`${KH_API}/requests/${encodeURIComponent(id)}`, { method: "DELETE" }); await khLoad(); khSay("Deleted.", true); } });
}

// ---- the opening balance (the super admin) ----

function khOpeningOpen() {
  const opening = _kh.body && _kh.body.opening;
  $("#khOpeningAmount").value = opening ? opening.amount : "";
  $("#khOpeningDate").value = opening ? opening.entry_date : _kh.body.today;
  $("#khOpeningDate").max = _kh.body.today;
  $("#khOpeningMessage").textContent = "";
  $("#khOpeningModal").classList.remove("hidden");
  $("#khOpeningAmount").focus();
}

async function khOpeningSave() {
  const amount = Number($("#khOpeningAmount").value || 0), on = $("#khOpeningDate").value;
  if (!on) { $("#khOpeningMessage").textContent = "Enter the date."; return; }
  if (!Number.isInteger(amount) || amount < 0) { $("#khOpeningMessage").textContent = "The cash in hand is a whole number of rupees, 0 or more."; return; }
  $("#khOpeningSaveBtn").disabled = true;
  try {
    await api(`${KH_API}/opening`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ amount, on, wallet: _kh.wallet }) });
    khClose();
    await khLoad();
    khSay("Opening balance saved.", true);
  } catch (error) { $("#khOpeningMessage").textContent = error.message; }
  finally { $("#khOpeningSaveBtn").disabled = false; }
}

// The bill is fetched with the sign-in token, then shown in a new tab (opened first, so no pop-up blocker stops it).
async function khProof(id, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await waitFetch("Opening the file…", `${KH_API}/${id}/proof?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the bill. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); khSay(error.message); }
  finally { button.disabled = false; }
}
