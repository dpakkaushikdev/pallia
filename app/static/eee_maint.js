// Maintenance: issues and job cards (EEE-Taxi -> Maintenance -> Job cards; the user, 21 Dec 2026: "A driver or
// dispatcher can file an issue, Maintenance Manager Chandra Mandal is the incharge of maintenance he will approve
// or decline the request"). An issue waits for whoever has Edit on this page; approving it opens a job card,
// declining it needs a reason, and whoever filed it is told. A card moves Open -> At workshop -> Ready -> Closed,
// with its lines (parts, labour, other), the vendor's bill and its photos. On the page standard (pg.js).
// Uses $, $$, api, authHeaders, rcEsc, rcModal, eeeCan, hrMoney, hrDayText, hrToday, driverPick, driverPicked,
// facesWatch, driverFace, dcShrink, filterTable, hrHead, hrSorted, pgCards, pgTabs, pgRender from the other scripts.
const MJ_API = "/api/eee-taxi/maint";
const MJ_RIGHT = "maint.jobs";
const MJ_JOB_CHIPS = [["active", "Not closed"], ["open", "Open"], ["workshop", "At workshop"], ["ready", "Ready"], ["closed", "Closed"], ["all", "All"]];
const MJ_ISSUE_CHIPS = [["pending", "To decide"], ["approved", "Approved"], ["declined", "Declined"], ["all", "All"]];
// The two tables keep their own column filters and sort (eee_hr_filter.js reads state.filters / state.sort),
// so narrowing the job cards never narrows the issues beside them.
const MJ_BILL_CHIPS = [["to_pay", "To pay"], ["paid", "Paid"], ["draft", "Not sent"], ["warranty", "Under warranty"], ["all", "All"]];
const MJ_BILL_WORDS = { paid: "Paid", to_pay: "To pay", warranty: "Under warranty", draft: "Not sent", "": "No bill" };
const _mj = { page: null, lookups: null, chip: "active", ichip: "pending", bchip: "all", pictures: new Map(), files: [], wired: false, whose: "" };
const _mjJobs = { filters: {}, sort: null };
const _mjIssues = { filters: {}, sort: null };
const _mjBills = { filters: {}, sort: null };
// Who pays an Outside bill (30 Dec 2026): the maintenance manager from his wallet, or the accounts manager (the tick
// "Approve and pay"), who sees the Bills tab of this page even without the Job cards page itself.
function mjPays() { return !!currentUser && (isSuper() || (!isAdmin() && eeeCan("accounts.approve", "e"))); }
function mjBillsOnly() { return !mjCan("s") && mjPays(); }
function mjBillWords(r) { return MJ_BILL_WORDS[r.bill_state || ""] || "No bill"; }

function mjEsc(text) { return esc(text); }
function mjSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function mjCan(act) { return eeeCan(MJ_RIGHT, act); }
function mjWhen(iso) { return iso ? whenText(iso) : "–"; }
function mjDay(iso) { return iso ? hrDayText(iso.slice(0, 10)) : "–"; }
function mjDriverText(d) { return `${d.name} (${d.truein_id})`; }
// A stamp the server keeps (UTC, "...Z") as a box of India's time reads it, and now as one.
function mjIstBox(iso) { const t = iso ? Date.parse(iso) : Date.now(); return new Date(t + 330 * 60000).toISOString().slice(0, 16); }
// How long a repair took or has taken: "45 min", "5.5 h", "2 d 4 h".
function mjSpan(hours) {
  if (hours == null) return "–";
  if (hours < 1) return `${Math.round(hours * 60)} min`;
  if (hours < 24) return `${Math.round(hours * 10) / 10} h`;
  const days = Math.floor(hours / 24), rest = Math.round(hours - days * 24);
  return `${days} d${rest ? ` ${rest} h` : ""}`;
}
function mjWhere(j) {
  if (j.type === "Outside") return j.workshop_name ? `Outside · ${j.workshop_name}` : "Outside, workshop not named";
  return j.mechanic_name ? `In-House · ${j.mechanic_name}` : "In-House, no mechanic yet";
}
function mjPill(status, label) { return `<span class="mj-pill ${mjEsc(status)}">${mjEsc(label)}</span>`; }
function mjStatusLabel(key) { const found = (_mj.page ? _mj.page.statuses : []).find(([k]) => k === key); return found ? found[1] : key; }

// ---- the columns: one array a table draws the heading, the filter popup, the row and the phone card ----
const MJ_JOB_COLUMNS = [
  { key: "number", name: "Card", values: r => [r.number], cell: r => `<b>${mjEsc(r.number)}</b>`, card: "main" },
  { key: "vehicle_no", name: "Cab", values: r => [r.vehicle_no], cell: r => `<b>${mjEsc(r.vehicle_no)}</b>`, card: "main" },
  { key: "opened_at", name: "Opened", values: r => [mjDay(r.opened_at)], order: r => r.opened_at || "", cell: r => mjWhen(r.opened_at), card: "meta" },
  { key: "driver_name", name: "Driver", values: r => [r.driver_name || "(Blank)"], cell: r => mjEsc(r.driver_name || "–"), card: "meta" },
  { key: "category", name: "Category", values: r => [r.category || "(Blank)"], cell: r => mjEsc(r.category || "–"), card: "meta" },
  { key: "complaint", name: "Complaint", values: r => [r.complaint], cell: r => `<span class="cut" title="${mjEsc(r.complaint)}">${mjEsc(r.complaint)}</span>`,
    cardCell: r => mjEsc(r.complaint.length > 90 ? r.complaint.slice(0, 88) + "…" : r.complaint), card: "note" },
  { key: "where", name: "Where", values: r => [r.type === "Outside" ? r.workshop_name || "Outside" : r.mechanic_name || "In-House"],
    cell: r => mjEsc(mjWhere(r)), card: "meta" },
  { key: "status", name: "Status", values: r => [mjStatusLabel(r.status)], cell: r => mjPill(r.status, r.status_label), card: "side" },
  { key: "cost_total", name: "Cost", number: true, money: true, values: r => [r.total_cost == null ? r.cost_total : r.total_cost],
    order: r => (r.total_cost == null ? r.cost_total : r.total_cost) || 0, foot: "sum", card: "",
    cell: r => { const total = r.total_cost == null ? r.cost_total : r.total_cost;
      return total ? `${hrMoney(total)}${r.spares_total ? `<div class="meta">${hrMoney(r.spares_total)} spares</div>` : ""}` : "–"; } },
  { key: "bill", name: "Bill", values: r => [mjBillWords(r)],
    cell: r => r.bill_state ? `${mjEsc(r.bill_no || "no number")} · ${hrMoney(r.bill_amount)}<div class="meta">${mjBillWords(r)}${r.has_bill_copy ? " · copy" : ""}</div>` : "–", card: "" },
  { key: "repair_hours", name: "Repair time", number: true, values: r => [mjSpan(r.repair_hours)], order: r => r.repair_hours || 0,
    cell: r => `${mjSpan(r.repair_hours)}${r.status === "closed" ? "" : '<div class="meta">so far</div>'}`, card: "side" },
  { key: "photos", name: "Photos", number: true, values: r => [r.photos.length], cell: r => r.photos.length ? String(r.photos.length) : "–", card: "" },
];
const MJ_ISSUE_COLUMNS = [
  { key: "created_at", name: "Filed", values: r => [mjDay(r.created_at)], order: r => r.created_at || "", cell: r => mjWhen(r.created_at), card: "meta" },
  { key: "vehicle_no", name: "Cab", values: r => [r.vehicle_no], cell: r => `<b>${mjEsc(r.vehicle_no)}</b>`, card: "main" },
  { key: "driver_name", name: "Driver", values: r => [r.driver_name || "(Blank)"], cell: r => mjEsc(r.driver_name || "–"), card: "meta" },
  { key: "category", name: "Category", values: r => [r.category || "(Blank)"], cell: r => mjEsc(r.category || "–"), card: "meta" },
  { key: "complaint", name: "Complaint", values: r => [r.complaint], cell: r => `<span class="cut" title="${mjEsc(r.complaint)}">${mjEsc(r.complaint)}</span>`,
    cardCell: r => mjEsc(r.complaint.length > 90 ? r.complaint.slice(0, 88) + "…" : r.complaint), card: "note" },
  { key: "odometer", name: "Odometer", number: true, values: r => [r.odometer == null ? "(Blank)" : r.odometer], cell: r => r.odometer == null ? "–" : `${pgNum(r.odometer)} km`, card: "" },
  { key: "raised_by", name: "Filed by", values: r => [r.raised_by], cell: r => mjEsc(r.raised_by), card: "meta" },
  { key: "status", name: "Status", values: r => [r.status === "pending" ? "To decide" : r.status === "approved" ? "Approved" : "Declined"], card: "side",
    cell: r => mjPill(r.status, r.status === "pending" ? "To decide" : r.status === "approved" ? "Approved" : "Declined")
      + (r.status === "pending" ? "" : `<div class="meta">${mjEsc(r.decided_by || "")}${r.decision_note ? ": " + mjEsc(r.decision_note) : ""}</div>`) },
  { key: "photos", name: "Photos", number: true, values: r => [r.photos.length], cell: r => r.photos.length ? String(r.photos.length) : "–", card: "" },
];

const MJ_BILL_COLUMNS = [
  { key: "number", name: "Card", values: r => [r.number], cell: r => `<b>${mjEsc(r.number)}</b>`, card: "main" },
  { key: "vehicle_no", name: "Cab", values: r => [r.vehicle_no], cell: r => `<b>${mjEsc(r.vehicle_no)}</b>`, card: "main" },
  { key: "workshop_name", name: "Workshop", values: r => [r.workshop_name || "(Blank)"], cell: r => mjEsc(r.workshop_name || "–"), card: "meta" },
  { key: "bill_no", name: "Bill no.", values: r => [r.bill_no || "(Blank)"], cell: r => mjEsc(r.bill_no || "–"), card: "meta" },
  { key: "bill_date", name: "Bill date", values: r => [r.bill_date ? hrDayText(r.bill_date) : "(Blank)"], order: r => r.bill_date || "",
    cell: r => r.bill_date ? hrDayText(r.bill_date) : "–", card: "meta" },
  { key: "bill_amount", name: "Amount", number: true, money: true, values: r => [r.bill_amount], order: r => r.bill_amount || 0, foot: "sum",
    cell: r => `${hrMoney(r.bill_amount)}${r.bill_gst ? '<div class="meta">GST</div>' : ""}`, card: "side" },
  { key: "pay_mode_label", name: "Who pays", values: r => [r.bill_pay_mode ? r.pay_mode_label : "(Blank)"], cell: r => mjEsc(r.bill_pay_mode ? r.pay_mode_label : "–"), card: "meta" },
  { key: "bill_state", name: "Standing", values: r => [mjBillWords(r)], card: "side",
    cell: r => mjPill(r.bill_state === "paid" ? "closed" : r.bill_state === "to_pay" ? "pending" : "open", mjBillWords(r)) },
  { key: "bill_paid_on", name: "Paid", values: r => [r.bill_paid_on ? hrDayText(r.bill_paid_on) : "(Blank)"], order: r => r.bill_paid_on || "", card: "note",
    cell: r => r.bill_paid_on ? `${hrDayText(r.bill_paid_on)}<div class="meta">${mjEsc(r.bill_paid_by)}${r.bill_pay_ref ? " · " + mjEsc(r.bill_pay_ref) : ""}</div>` : "–" },
];

// ---- the page ----
function mjInit() {
  $("#mjAddBtn").classList.toggle("hidden", !mjCan("a"));
  $("#mjWorkshopsBtn").classList.toggle("hidden", !mjCan("e"));
  $("#mjCategoriesBtn").classList.toggle("hidden", !mjCan("e"));
  $("#mjMechanicsBtn").classList.toggle("hidden", !mjCan("e"));
  $("#mjWalletBtn").classList.toggle("hidden", !mjCan("s"));
  if (!_mj.wired) {
    _mj.wired = true;
    pgBand("#mjBand", { boxes: ["#mjFrom", "#mjTo"], quick: ["month", "last"], load: mjLoad, shown: () => _mj.page && [_mj.page.from, _mj.page.to],
      only: { cab: true, clear: ["#mjJobSearch", "#mjIssueSearch"], reset: () => [[_mj, { chip: "all", ichip: "all" }], [_mjJobs, { filters: {} }], [_mjIssues, { filters: {} }]],
        drivers: () => (_mj.page ? [..._mj.page.jobs, ..._mj.page.requests] : []).map(one => ({ id: one.driver_id, name: one.driver_name })) } });
    pgBandSet("#mjBand", PG_QUICK.month[1](hrToday()));
    filterTable({ name: "mjJobs", state: _mjJobs, columns: MJ_JOB_COLUMNS, searched: mjJobsShown, render: mjRender, head: "#mjJobHead",
      clear: "#mjJobClear", search: "#mjJobSearch", ready: () => !!_mj.page });
    filterTable({ name: "mjIssues", state: _mjIssues, columns: MJ_ISSUE_COLUMNS, searched: mjIssuesShown, render: mjRender, head: "#mjIssueHead",
      clear: "#mjIssueClear", search: "#mjIssueSearch", ready: () => !!_mj.page });
    filterTable({ name: "mjBills", state: _mjBills, columns: MJ_BILL_COLUMNS, searched: mjBillsShown, render: mjRender, head: "#mjBillHead",
      clear: "#mjBillClear", search: "#mjBillSearch", ready: () => !!_mj.page });
    filterListen();
    if (mjBillsOnly()) {
      _mj.bchip = "to_pay";
      $("#mjJobs").classList.add("hidden");   // the accounts see the bills alone: the job cards' own block is not a tab of theirs
      pgTabs({ key: "mj", nav: "#mjTabs", views: { bills: "#mjBills" }, labels: { bills: "Bills" }, start: "bills" });
    } else {
      pgTabs({ key: "mj", nav: "#mjTabs", views: { jobs: "#mjJobs", issues: "#mjIssues", bills: "#mjBills" }, labels: { jobs: "Job cards", issues: "Issues", bills: "Bills" }, start: "jobs" });
    }
  }
  pgBandFor("#mjBand");
  mjLoad();
}
async function mjLoad() {
  const turn = pgBandStart("#mjBand");
  try {
    const query = pgBandAsk("#mjBand", new URLSearchParams({ date_from: $("#mjFrom").value, date_to: $("#mjTo").value }));
    // The accounts manager without the page itself reads the bills alone.
    const page = mjBillsOnly()
      ? { ...(await api(`${MJ_API}/bills?${query}`)), jobs: [], requests: [], from: $("#mjFrom").value, to: $("#mjTo").value, statuses: [] }
      : await api(`${MJ_API}?${query}`);
    if (!pgBandLast("#mjBand", turn)) return;
    _mj.page = page;
    // Just opened on one driver or cab: on the tab that has something of theirs.
    const who = pgBandWho("#mjBand"), whose = pgWhoKey(who);
    if (who && whose !== _mj.whose) pgTab("mj", page.jobs.length || !page.requests.length ? "jobs" : "issues");
    _mj.whose = whose;
    mjRender();
    mjSay("");
  } catch (error) { mjSay("Could not load the job cards: " + error.message, false, () => mjLoad()); }
  finally { pgBandEnd("#mjBand", turn); }
}
async function mjLookups() {
  if (!_mj.lookups) _mj.lookups = await api(`${MJ_API}/lookups`);
  return _mj.lookups;
}
function mjColumns() { hrColumnsOpen({ issues: "mjIssues", bills: "mjBills" }[_pgTabs.mj.now] || "mjJobs"); }
function mjBillChip(chip) { _mj.bchip = chip; pgTab("mj", "bills"); mjRender(); }
function mjBillsShown() {
  const q = $("#mjBillSearch").value.trim().toLowerCase();
  return (_mj.page ? _mj.page.bills || [] : []).filter(b => (_mj.bchip === "all" || b.bill_state === _mj.bchip)
    && (!q || [b.number, b.vehicle_no, b.workshop_name, b.bill_no, b.bill_pay_ref, b.bill_paid_by, b.bill_by].some(v => (v || "").toLowerCase().includes(q))));
}
function mjBillFind(id) { return (_mj.page.jobs || []).find(x => x.id === id) || (_mj.page.bills || []).find(x => x.id === id); }
function mjBillActs(b) {
  const acts = [];
  if (b.has_bill_copy) acts.push(pgAct("Bill copy", onAttr("mjBillOpen", b.id) + " data-stop"));
  if (b.has_pay_proof) acts.push(pgAct("Proof", onAttr("mjProofOpen", b.id) + " data-stop"));
  if (b.bill_state === "to_pay" && mjPays()) acts.push(pgAct("Pay", onAttr("mjPayBill", b.id) + " data-stop", "go", b.number));
  if (mjCan("e") && (b.bill_state !== "paid" || isSuper())) acts.push(pgAct("Bill", onAttr("mjBillForm", b.id) + " data-stop"));
  return acts.join(" ");
}
function mjChip(chip) { _mj.chip = chip; pgTab("mj", "jobs"); mjRender(); }
function mjIssueChip(chip) { _mj.ichip = chip; pgTab("mj", "issues"); mjRender(); }
function mjJobsShown() {
  const q = $("#mjJobSearch").value.trim().toLowerCase();
  return (_mj.page ? _mj.page.jobs : []).filter(j => (_mj.chip === "all" || (_mj.chip === "active" ? j.status !== "closed" : j.status === _mj.chip))
    && (!q || [j.number, j.vehicle_no, j.driver_name, j.category, j.complaint, j.workshop_name, j.bill_no, j.remarks].some(v => (v || "").toLowerCase().includes(q))));
}
function mjIssuesShown() {
  const q = $("#mjIssueSearch").value.trim().toLowerCase();
  return (_mj.page ? _mj.page.requests : []).filter(r => (_mj.ichip === "all" || r.status === _mj.ichip)
    && (!q || [r.vehicle_no, r.driver_name, r.category, r.complaint, r.raised_by].some(v => (v || "").toLowerCase().includes(q))));
}
// The work's next paper on the row (the user, 29 Dec 2026: "add bill against the job card or issue stock against a
// Inside jobcard from inventory"): Outside, the workshop's bill; In-House and open, parts from the stores.
function mjCanIssue(j) { return j.type !== "Outside" && j.status !== "closed" && eeeCan("maint.spares", "a"); }
function mjIssueParts(id) { spIssueForm(id, () => mjLoad()); }
function mjJobActs(j, inDetails = false) {
  const acts = [pgAct("View", onAttr("mjDetails", j.id) + " data-stop")];
  if (inDetails) { /* the card's own view has both in its fieldsets */ } else if (j.type === "Outside" && mjCan("e")) acts.push(pgAct(j.bill_no || j.bill_amount ? "Bill" : "Add bill", onAttr("mjBillForm", j.id) + " data-stop"));
  if (!inDetails && mjCanIssue(j)) acts.push(pgAct("Issue parts", onAttr("mjIssueParts", j.id) + " data-stop"));
  if (mjCan("e")) {
    if (j.status === "open" && j.type === "Outside") acts.push(pgAct("To workshop", onAttr("mjStatus", j.id, "workshop") + " data-stop"));
    if (j.status === "open" || j.status === "workshop") acts.push(pgAct("Ready", onAttr("mjStatus", j.id, "ready") + " data-stop"));
    if (j.status !== "closed") acts.push(pgAct("Close card", onAttr("mjStatus", j.id, "closed") + " data-stop"));
    else acts.push(pgAct("Reopen", onAttr("mjStatus", j.id, "open") + " data-stop"));
  }
  if (mjCan("d")) acts.push(pgAct("Delete", onAttr("mjRemoveJob", j.id) + " data-stop", "del"));
  return acts.join(" ");
}
function mjIssueActs(r) {
  const acts = [];
  if (r.photos.length) acts.push(pgAct("Photos", onAttr("mjGallery", r.id, "request")));
  if (r.status === "pending" && mjCan("e")) {
    acts.push(pgAct("Approve", onAttr("mjApprove", r.id), "go"));
    acts.push(pgAct("Decline", onAttr("mjDecline", r.id)));
  }
  if (r.status === "approved" && r.job_card_id) acts.push(pgAct("Job card", onAttr("mjDetails", r.job_card_id)));
  if (r.status !== "approved" && mjCan("d")) acts.push(pgAct("Delete", onAttr("mjRemoveIssue", r.id), "del"));
  return acts.join(" ");
}
function mjRender() {
  const p = _mj.page;
  if (!p) return;
  const jobs = p.jobs, pending = p.requests.filter(r => r.status === "pending").length;
  const by = status => jobs.filter(j => j.status === status).length;
  const inPeriod = jobs.filter(j => j.opened_at && (!p.from || j.opened_at.slice(0, 10) >= p.from) && (!p.to || j.opened_at.slice(0, 10) <= p.to));
  const cost = inPeriod.reduce((sum, j) => sum + (j.total_cost == null ? (j.cost_total || 0) : j.total_cost), 0);
  const closed = inPeriod.filter(j => j.status === "closed");
  const offRoad = closed.length ? closed.reduce((sum, j) => sum + j.days_off_road, 0) / closed.length : null;
  const live = jobs.filter(j => j.status !== "closed").length;
  $("#mjSub").textContent = `${pending} issue${pending === 1 ? "" : "s"} to decide · ${live} card${live === 1 ? "" : "s"} not closed`;
  const bills = p.bills || [], toPay = bills.filter(b => b.bill_state === "to_pay");
  const owed = toPay.reduce((sum, b) => sum + (b.bill_amount || 0), 0);
  if (mjBillsOnly()) {
    $("#mjSub").textContent = `${toPay.length} bill${toPay.length === 1 ? "" : "s"} to pay`;
    pgCards("#mjCards", [
      { key: "topay", label: "Bills to pay", value: hrMoney(owed), tone: toPay.length ? "lead" : "", note: `${pgNum(toPay.length)} bill${toPay.length === 1 ? "" : "s"}`,
        on: _mj.bchip === "to_pay", onClick: () => mjBillChip("to_pay") },
      { key: "paid", label: "Paid", value: pgNum(bills.filter(b => b.bill_state === "paid").length), on: _mj.bchip === "paid", onClick: () => mjBillChip("paid") },
    ]);
  } else pgCards("#mjCards", [
    { key: "issues", label: "Issues to decide", value: pgNum(pending), tone: pending ? "lead" : "", on: _mj.ichip === "pending" && _pgTabs.mj.now === "issues",
      onClick: () => mjIssueChip("pending") },
    { key: "open", label: "Open", value: pgNum(by("open")), on: _mj.chip === "open" && _pgTabs.mj.now === "jobs", onClick: () => mjChip("open") },
    { key: "workshop", label: "At workshop", value: pgNum(by("workshop")), on: _mj.chip === "workshop" && _pgTabs.mj.now === "jobs", onClick: () => mjChip("workshop") },
    { key: "ready", label: "Ready", value: pgNum(by("ready")), on: _mj.chip === "ready" && _pgTabs.mj.now === "jobs", onClick: () => mjChip("ready") },
    { key: "closed", label: "Closed", value: pgNum(closed.length), on: _mj.chip === "closed" && _pgTabs.mj.now === "jobs",
      note: offRoad == null ? "" : `${offRoad.toFixed(1)} days off road on average`, onClick: () => mjChip("closed") },
    { key: "cost", label: "Cost", value: hrMoney(cost), note: `${pgNum(inPeriod.length)} card${inPeriod.length === 1 ? "" : "s"}` },
    { key: "topay", label: "Bills to pay", value: hrMoney(owed), note: `${pgNum(toPay.length)} with the accounts`, on: _mj.bchip === "to_pay" && _pgTabs.mj.now === "bills",
      onClick: () => mjBillChip("to_pay") },
    p.wallet_balance != null && { key: "wallet", label: "Maintenance wallet", value: hrMoney(p.wallet_balance), note: "What it holds now", onClick: () => mjWalletOpen() },
  ].filter(Boolean));
  pgChips("#mjJobChips", MJ_JOB_CHIPS.map(([key, label]) => ({ key, label })), _mj.chip, mjChip);
  pgChips("#mjIssueChips", MJ_ISSUE_CHIPS.map(([key, label]) => ({ key, label })), _mj.ichip, mjIssueChip);
  pgChips("#mjBillChips", MJ_BILL_CHIPS.map(([key, label]) => ({ key, label })), _mj.bchip, mjBillChip);
  pgRender({ name: "mjBills", body: "#mjBillBody", table: "#mjBillRows", list: "#mjBillList", count: "#mjBillCount", foot: "#mjBillFoot", noun: "bills",
    rows: mjBillsShown, total: () => bills.length, empty: "No bill matches.", key: b => b.id, acts: mjBillActs });
  pgRender({ name: "mjJobs", body: "#mjJobBody", table: "#mjJobRows", list: "#mjJobList", count: "#mjJobCount", foot: "#mjJobFoot", noun: "job cards",
    rows: mjJobsShown, total: () => jobs.length, empty: "No job card matches.", key: j => j.id,
    click: j => mjDetails(j.id), acts: mjJobActs });
  pgRender({ name: "mjIssues", body: "#mjIssueBody", table: "#mjIssueRows", list: "#mjIssueList", count: "#mjIssueCount", noun: "issues",
    rows: mjIssuesShown, total: () => p.requests.length, empty: "No issue matches.", key: r => r.id, acts: mjIssueActs });
}

// ---- modals ----
function mjModal(html, cls = "") {
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form mj-form ${cls}" role="dialog" aria-modal="true" novalidate>${html}</form>`;
  document.body.appendChild(wrap);
  const form = wrap.querySelector("form"), err = wrap.querySelector("[data-err]");
  const close = () => wrap.remove();
  form.querySelectorAll("[data-cancel]").forEach(b => { b.onclick = close; });
  wrap.addEventListener("keydown", event => { if (event.key === "Escape" && document.body.lastElementChild === wrap) close(); });
  mjOneAtATime(form);
  return { wrap, form, err, close };
}
// A form's save goes once: while it is on its way the submit button is greyed and says so, and a second press or
// Enter does nothing. On a slow line a press that seemed to do nothing was pressed again, and every press opened
// another job card (30 Dec 2026: nine of one entry). Whatever the page sets as onsubmit is wrapped here.
function mjOneAtATime(form) {
  let handler = null, busy = false;
  const run = async event => {
    event.preventDefault();
    if (busy || !handler) return;
    const button = form.querySelector('button[type="submit"]');
    const words = button ? button.textContent : "";
    busy = true;
    if (button) { button.disabled = true; button.textContent = "Saving…"; }
    try { await handler(event); }
    finally {
      busy = false;
      if (button && button.isConnected) { button.disabled = false; button.textContent = words; }
    }
  };
  Object.defineProperty(form, "onsubmit", { configurable: true, get: () => handler, set: fn => { handler = fn; } });
  form.addEventListener("submit", run);
}
function mjOptions(list, chosen, blank = "") {
  return (blank ? `<option value="">${mjEsc(blank)}</option>` : "") + list.map(([value, label]) => `<option value="${mjEsc(value)}"${value === chosen ? " selected" : ""}>${mjEsc(label)}</option>`).join("");
}
// One driver box for the forms (only one modal is open at a time), the shared picker with photos (eee_driver_pick.js).
function mjDriverBox(chosen) {
  return `<div class="drv-pick"><input type="text" id="mjDriver" placeholder="Type a name, then pick from the list" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="mjDriverList" value="${mjEsc(chosen ? chosen.name : "")}"${chosen ? ` data-driver-id="${mjEsc(chosen.truein_id)}"` : ""} /><ul class="drv-list hidden" id="mjDriverList" role="listbox" aria-label="Drivers"></ul></div>`;
}
function mjWireDriver(drivers) {
  const box = $("#mjDriver");
  driverPick(box, { drivers: () => drivers, label: mjDriverText });
  return box;
}
async function mjPickFiles(input) {
  const picked = Array.from(input.files || []);
  _mj.files = [];
  for (const file of picked) _mj.files.push(file.type.startsWith("image/") && typeof dcShrink === "function" ? await dcShrink(file) : file);
  const text = input.closest("label").querySelector("[data-files]");
  if (text) text.textContent = picked.length ? `${picked.length} photo${picked.length === 1 ? "" : "s"} chosen` : "Nothing chosen yet.";
}

// Anyone of the office reports an issue with a cab; the maintenance manager decides.
async function mjIssueForm() {
  let look;
  try { look = await mjLookups(); } catch (error) { mjSay("Could not get the cabs: " + error.message, false, () => mjIssueForm()); return; }
  _mj.files = [];
  const { form, err, close } = mjModal(`
    <h3>Report an issue with a cab</h3>
    <p class="modal-sub">It waits for the maintenance manager, who approves it into a job card or declines it with a reason. You are told either way.</p>
    <div class="mis-grid">
      <label class="field">Cab *${cabPickMarkup('<input type="text" data-mj="vehicle_no" placeholder="Type the number, e.g. 3509" />', "mjIssueCabList")}</label>
      <label class="field">Model<input type="text" data-model readonly tabindex="-1" placeholder="Comes with the cab"></label>
      <label class="field">Category<select data-mj="category">${mjOptions(look.categories.map(c => [c, c]), "", "–")}</select></label>
      <label class="field wide">Driver${mjDriverBox(null)}</label>
      <label class="field">Odometer (km)<input type="number" data-mj="odometer" min="0" step="1" inputmode="numeric" placeholder="from the tracker when blank"></label>
      <label class="field wide">What is wrong *<textarea data-mj="complaint" rows="3" maxlength="1000" placeholder="As the driver describes it"></textarea></label>
      <label class="field wide">Photos<input type="file" accept="image/*" multiple onchange="mjPickFiles(this)"><span class="meta" data-files>Nothing chosen yet.</span></label>
    </div>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">File the issue</button></div>`);
  mjWireDriver(look.drivers);
  const issueCab = form.querySelector('[data-mj="vehicle_no"]');
  cabPick(issueCab, { cabs: () => look.cabs, model: form.querySelector("[data-model]") });
  form.onsubmit = async event => {
    event.preventDefault();
    const get = key => form.querySelector(`[data-mj="${key}"]`).value.trim();
    const driver = driverPicked($("#mjDriver"));
    const picked = cabPicked(issueCab);
    if (issueCab.value.trim() && !picked) { err.textContent = "Choose the cab from the list."; return; }
    const body = { vehicle_no: picked ? picked.vehicle_no : "", category: get("category"), complaint: get("complaint"), driver_id: driver ? driver.truein_id : "",
      odometer: get("odometer") === "" ? null : Number(get("odometer")) };
    if (!body.vehicle_no || !body.complaint) { err.textContent = "Pick the cab and say what is wrong."; return; }
    const data = new FormData();
    data.append("data", JSON.stringify(body));
    _mj.files.forEach(file => data.append("photos", file, file.name));
    try {
      const saved = await api(`${MJ_API}/requests`, { method: "POST", body: data });
      close();
      if (_mj.page) await mjLoad();
      mjSay(`Issue filed.${saved.told ? ` The maintenance side has been told (${saved.told}).` : " Nobody to tell yet: give the maintenance manager Edit on Job cards."}`, true);
    } catch (error) { err.textContent = error.message; }
  };
}
function mjApprove(id) {
  const r = _mj.page.requests.find(x => x.id === id);
  rcModal({ title: `Approve the issue on ${r.vehicle_no}?`, sub: `${r.category || "Issue"}: ${r.complaint}. A job card opens with it; whoever filed it is told.`, okText: "Approve",
    fields: [{ id: "note", label: "A word for the filer (optional)", type: "text" }],
    onOk: async ({ note }) => {
      const got = await api(`${MJ_API}/requests/${encodeURIComponent(id)}/approve`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ note: note || "" }) });
      await mjLoad();
      mjSay(`Job card ${got.job.number} opened.`, true);
    } });
}
function mjDecline(id) {
  const r = _mj.page.requests.find(x => x.id === id);
  rcModal({ title: `Decline the issue on ${r.vehicle_no}?`, sub: "Say why: whoever filed it reads this.", okText: "Decline",
    fields: [{ id: "note", label: "Reason", type: "text" }],
    onOk: async ({ note }) => {
      if (!(note || "").trim()) throw new Error("Say why it is declined.");
      await api(`${MJ_API}/requests/${encodeURIComponent(id)}/decline`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ note }) });
      await mjLoad();
      mjSay("Declined.", true);
    } });
}
function mjRemoveIssue(id) {
  const r = _mj.page.requests.find(x => x.id === id);
  rcModal({ title: `Delete the issue on ${r.vehicle_no}?`, sub: "It goes with its photos.", okText: "Delete",
    onOk: async () => { await api(`${MJ_API}/requests/${encodeURIComponent(id)}`, { method: "DELETE" }); await mjLoad(); mjSay("Deleted.", true); } });
}

// ---- the job card ----
// The details' Edit button: close the details pop-up this button sits in, then open the form.
function mjIssuePartsFrom(id, el) { el.closest(".modal-backdrop").remove(); mjIssueParts(id); }
function mjJobFormFrom(id, el) { el.closest(".modal-backdrop").remove(); mjJobForm(id); }
// Where the work is done comes first (the user, 30 Dec 2026): In-House work is given to a mechanic of the master and takes
// its parts from the stores; Outside work goes to a workshop. Each has its own categories (Outside: Scheduled Service (AMC)).
async function mjJobForm(id) {
  let look;
  try { look = await mjLookups(); } catch (error) { mjSay("Could not get the cabs: " + error.message, false, () => mjJobForm(id)); return; }
  const j = id ? _mj.page.jobs.find(x => x.id === id) : null;
  const chosen = j && j.driver_id ? look.drivers.find(d => d.truein_id === j.driver_id) || { name: j.driver_name, truein_id: j.driver_id } : null;
  const lists = look.category_lists || { "In-House": look.categories, Outside: look.categories };
  const type0 = j ? j.type : "";
  const { form, err, close } = mjModal(`
    <h3>${j ? `Edit ${mjEsc(j.number)}` : "Open a job card"}</h3>
    <p class="modal-sub">${j ? "The lines, the bill and the photos are on the card itself." : "Where is the work done? The odometer comes from the tracker when it is left blank."}</p>
    <div class="seg mj-type" role="radiogroup" aria-label="Work type">${look.types.map(t =>
      `<button type="button" class="seg-btn${t === type0 ? " active" : ""}" role="radio" aria-checked="${t === type0}" data-type="${mjEsc(t)}">${mjEsc(t)}</button>`).join("")}</div>
    <div class="mis-grid${type0 ? "" : " hidden"}" data-rest>
      <label class="field">Cab *${cabPickMarkup(`<input type="text" data-mj="vehicle_no" value="${mjEsc(j ? j.vehicle_no : "")}" placeholder="Type the number, e.g. 3509" />`, "mjJobCabList")}</label>
      <label class="field">Model<input type="text" data-model readonly tabindex="-1" placeholder="Comes with the cab"></label>
      <label class="field">Category<select data-mj="category"></select></label>
      <label class="field" data-for="In-House">Mechanic<select data-mj="mechanic_id">${mjOptions((look.mechanics || []).map(m => [m.id, m.name]), j ? j.mechanic_id || "" : "", (look.mechanics || []).length ? "Not given yet" : "No mechanic in the master yet")}</select></label>
      <label class="field" data-for="Outside">Workshop<select data-mj="workshop_id">${mjOptions(look.workshops.map(w => [w.id, w.name]), j ? j.workshop_id || "" : "", "Not named yet")}</select></label>
      <label class="field">Work started<input type="datetime-local" data-mj="started_at" value="${mjIstBox(j ? j.opened_at : null)}" max="${mjIstBox(null)}"></label>
      <label class="field">Odometer (km)<input type="number" data-mj="odometer" min="0" step="1" inputmode="numeric" value="${j && j.odometer != null ? j.odometer : ""}"></label>
      <label class="field wide">Driver${mjDriverBox(chosen)}</label>
      <label class="field wide">What the card is for *<textarea data-mj="complaint" rows="3" maxlength="1000">${mjEsc(j ? j.complaint : "")}</textarea></label>
      <label class="field wide">Remarks<textarea data-mj="remarks" rows="2" maxlength="1000">${mjEsc(j ? j.remarks : "")}</textarea></label>
    </div>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">${j ? "Save" : "Open the card"}</button></div>`);
  mjWireDriver(look.drivers);
  const jobCab = form.querySelector('[data-mj="vehicle_no"]');
  cabPick(jobCab, { cabs: () => look.cabs, model: form.querySelector("[data-model]") });
  let type = type0;
  const category = form.querySelector('[data-mj="category"]');
  const show = () => {
    form.querySelectorAll(".mj-type [data-type]").forEach(b => { const on = b.dataset.type === type; b.classList.toggle("active", on); b.setAttribute("aria-checked", String(on)); });
    form.querySelector("[data-rest]").classList.toggle("hidden", !type);
    form.querySelectorAll("[data-for]").forEach(el => el.classList.toggle("hidden", el.dataset.for !== type));
    const keep = category.value || (j ? j.category : "");
    const names = lists[type] || [];
    category.innerHTML = mjOptions(names.map(c => [c, c]), names.includes(keep) ? keep : "", "–");
  };
  form.querySelectorAll(".mj-type [data-type]").forEach(b => b.addEventListener("click", () => { type = b.dataset.type; show(); }));
  if (type) show();
  form.onsubmit = async event => {
    event.preventDefault();
    if (!type) { err.textContent = "Pick In-House or Outside first."; return; }
    const get = key => form.querySelector(`[data-mj="${key}"]`).value.trim();
    const driver = driverPicked($("#mjDriver"));
    const pickedCab = cabPicked(jobCab);
    if (jobCab.value.trim() && !pickedCab) { err.textContent = "Choose the cab from the list."; return; }
    const body = { vehicle_no: pickedCab ? pickedCab.vehicle_no : "", category: get("category"), complaint: get("complaint"), driver_id: driver ? driver.truein_id : "",
      odometer: get("odometer") === "" ? null : Number(get("odometer")), type, workshop_id: type === "Outside" ? get("workshop_id") : "",
      mechanic_id: type === "In-House" ? get("mechanic_id") : "", started_at: get("started_at"), remarks: get("remarks") };
    if (!body.vehicle_no || !body.complaint) { err.textContent = "Pick the cab and say what the card is for."; return; }
    try {
      const saved = await api(j ? `${MJ_API}/jobs/${encodeURIComponent(j.id)}` : `${MJ_API}/jobs`, { method: j ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      close();
      await mjLoad();
      mjSay(j ? `${saved.number} saved.` : `${saved.number} opened.`, true);
      if (!j) mjDetails(saved.id);
    } catch (error) { err.textContent = error.message; }
  };
}
function mjStatus(id, status) {
  const j = _mj.page.jobs.find(x => x.id === id);
  if (!j) return;
  const label = mjStatusLabel(status);
  if (status === "closed") {
    rcModal({ title: `Close ${j.number}?`, sub: `${j.vehicle_no}: ${j.complaint}. Work started ${mjWhen(j.opened_at)}; the repair time runs to when it ended.`,
      okText: "Close the card",
      fields: [{ id: "at", label: "When the work ended", type: "datetime-local", value: mjIstBox(null) },
        { id: "verdict", label: "Verdict: good or bad", type: "text", value: "good" }, { id: "note", label: "A closing note (optional)", type: "text" }],
      onOk: async ({ verdict, note, at }) => { await mjSendStatus(id, status, (verdict || "").trim().toLowerCase(), note || "", at || ""); } });
    return;
  }
  rcModal({ title: `${j.number}: ${label}?`, sub: j.vehicle_no + (status === "workshop" ? ` to ${j.workshop_name || "the workshop"}.` : status === "open" ? ". The card opens again and can be changed." : "."),
    okText: label, fields: [{ id: "note", label: "A note (optional)", type: "text" }],
    onOk: async ({ note }) => { await mjSendStatus(id, status, "", note || ""); } });
}
async function mjSendStatus(id, status, verdict, note, at = "") {
  await api(`${MJ_API}/jobs/${encodeURIComponent(id)}/status`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status, verdict, note, at }) });
  await mjLoad();
  mjSay(`Now ${mjStatusLabel(status).toLowerCase()}.`, true);
  if (document.querySelector(".mj-detail")) { document.querySelector(".mj-detail").closest(".modal-backdrop").remove(); mjDetails(id); }
}
function mjRemoveJob(id) {
  const j = _mj.page.jobs.find(x => x.id === id);
  rcModal({ title: `Delete ${j.number}?`, sub: "The lines, the bill copy and the card's own photos go with it; an issue it came from waits again.", okText: "Delete",
    onOk: async () => {
      await api(`${MJ_API}/jobs/${encodeURIComponent(id)}`, { method: "DELETE" });
      const open = document.querySelector(".mj-detail");   // deleted from its own details: they close with it
      if (open) open.closest(".modal-backdrop").remove();
      await mjLoad();
      mjSay("Deleted.", true);
    } });
}
function mjLinesHtml(j) {
  if (!j.lines.length) return '<p class="meta">No lines yet.</p>';
  return `<table class="data-table mj-lines"><thead><tr><th>Kind</th><th>Description</th><th class="num">Qty</th><th class="num">Amount</th></tr></thead><tbody>${j.lines.map(l =>
    `<tr><td>${mjEsc(l.kind === "part" ? "Part" : l.kind === "labour" ? "Labour" : "Other")}</td><td>${mjEsc(l.description)}</td><td class="num">${pgNum(l.quantity, 2)}</td><td class="num">${hrMoney(l.amount)}</td></tr>`).join("")}
    <tr class="mj-total"><td colspan="3">Total</td><td class="num"><b>${hrMoney(j.cost_total)}</b></td></tr></tbody></table>`;
}
function mjDetails(id) {
  const j = _mj.page.jobs.find(x => x.id === id);
  if (!j) return;
  const row = (label, value) => `<div class="mj-field"><span>${label}</span><b>${value}</b></div>`;
  const bill = j.bill_no || j.bill_amount ? `${mjEsc(j.bill_no || "no number")} · ${hrMoney(j.bill_amount)}${j.bill_gst ? " · GST" : ""} · ${mjBillWords(j)}${j.bill_pay_mode ? ` (${mjEsc(j.pay_mode_label)})` : ""}${j.bill_date ? ` · ${hrDayText(j.bill_date)}` : ""}${j.bill_paid_on ? ` · paid ${hrDayText(j.bill_paid_on)}` : ""}` : "None yet";
  const gallery = j.photos.map(ph => `<figure><img alt="photo" data-pic="${MJ_API}/photos/${ph.id}/thumb" ${onAttr("mjPhotoFull", ph.id)}><figcaption>${mjEsc(mjDay(ph.at))}${mjCan("d") ? ` <button type="button" class="ch-quick danger" ${onAttr("mjPhotoRemove", ph.id, j.id)}>Delete</button>` : ""}</figcaption></figure>`).join("");
  const { form } = mjModal(`
    <div class="mj-detail">
    <h3>${mjEsc(j.number)} · ${mjEsc(j.vehicle_no)} ${mjPill(j.status, j.status_label)}</h3>
    <p class="modal-sub">${mjEsc(j.category || "Job card")} · ${hrMoney(j.total_cost == null ? j.cost_total : j.total_cost)}${j.spares_total ? ` (${hrMoney(j.spares_total)} from the stores)` : ""} · opened ${mjWhen(j.opened_at)} by ${mjEsc(j.created_by)} · ${j.closed_at ? `ended ${mjWhen(j.closed_at)} (${mjEsc(j.verdict || "no verdict")}) · repair took ${mjSpan(j.repair_hours)}` : `${mjSpan(j.repair_hours)} so far`}</p>
    <div class="mj-fields">
      ${row("Complaint", mjEsc(j.complaint))}
      ${row("Driver", mjEsc(j.driver_name || "–"))}
      ${row("Work", mjEsc(mjWhere(j)))}
      ${row("Work started", mjWhen(j.opened_at))}
      ${row("Odometer", j.odometer == null ? "–" : `${pgNum(j.odometer)} km`)}
      ${j.at_workshop_at ? row("At workshop", mjWhen(j.at_workshop_at)) : ""}
      ${j.ready_at ? row("Ready", mjWhen(j.ready_at)) : ""}
      ${j.remarks ? row("Remarks", mjEsc(j.remarks).replace(/\n/g, "<br>")) : ""}
    </div>
    <fieldset><legend>Parts and labour</legend>${mjLinesHtml(j)}
      ${mjCan("e") && j.status !== "closed" ? `<button type="button" class="ch-quick" ${onAttr("mjLinesOpen", j.id)}>Edit lines</button>` : ""}</fieldset>
    ${(j.spares && j.spares.length) || mjCanIssue(j) ? `<fieldset><legend>Parts from the stores</legend>
      ${j.spares && j.spares.length ? `<table class="data-table mj-lines"><tbody>${j.spares.map(s => `<tr><td>${mjEsc(s.item)}</td><td class="num">${pgNum(s.quantity)} ${mjEsc(s.unit)}</td><td class="num">${hrMoney(s.amount)}</td></tr>`).join("")}
        <tr class="mj-total"><td colspan="2">Spares</td><td class="num"><b>${hrMoney(j.spares_total)}</b></td></tr></tbody></table>` : '<p class="meta">None issued yet.</p>'}
      ${mjCanIssue(j) ? `<button type="button" class="ch-quick" ${onAttr("mjIssuePartsFrom", j.id)} data-el>Issue parts from the stores</button>` : ""}</fieldset>` : ""}
    <fieldset><legend>Vendor bill</legend><p class="meta">${bill}</p>
      ${j.has_bill_copy ? `<button type="button" class="ch-quick" ${onAttr("mjBillOpen", j.id)}>Open the copy</button> ` : ""}
      ${mjCan("e") ? `<button type="button" class="ch-quick" ${onAttr("mjBillForm", j.id)}>${j.bill_no || j.bill_amount ? "Edit bill" : "Add bill"}</button>` : ""}</fieldset>
    <fieldset><legend>Photos</legend><div class="gt-gallery">${gallery || '<p class="meta">No photos.</p>'}</div>
      ${mjCan("a") ? `<label class="ch-quick mj-upload">Add photos<input type="file" accept="image/*" multiple hidden ${onAttr("mjPhotosAdd", j.id)} data-on="change" data-el></label>` : ""}</fieldset>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions">
      <button type="button" class="btn secondary" data-cancel>Back</button>
      ${mjCan("e") && j.status !== "closed" ? `<button type="button" class="btn secondary" ${onAttr("mjJobFormFrom", j.id)} data-el>Edit</button>` : ""}
      ${mjJobActs(j, true).replace(/^<button.*?<\/button>/, "").replaceAll(" xs", "")}
    </div></div>`, "mj-wide");
  form.querySelectorAll("img[data-pic]").forEach(img => mjPictureUrl(img.dataset.pic).then(url => { img.src = url; }).catch(() => { img.alt = "Could not load"; }));
}
function mjLinesOpen(id) {
  const j = _mj.page.jobs.find(x => x.id === id);
  const kinds = [["part", "Part"], ["labour", "Labour"], ["other", "Other"]];
  const line = l => `<tr><td><select data-k>${mjOptions(kinds, l ? l.kind : "part")}</select></td><td><input type="text" data-d maxlength="200" value="${mjEsc(l ? l.description : "")}" placeholder="Brake pads, labour, towing…"></td>
    <td><input type="number" data-q min="0" step="0.01" inputmode="decimal" value="${l ? l.quantity : 1}"></td><td><input type="number" data-a min="0" step="0.01" inputmode="decimal" value="${l ? l.amount : ""}"></td>
    <td><button type="button" class="ch-quick danger" onclick="this.closest('tr').remove()">x</button></td></tr>`;
  const { form, err, close } = mjModal(`
    <h3>${mjEsc(j.number)}: parts and labour</h3>
    <p class="modal-sub">One line a part, a labour charge or anything else; the amount is the line's total. The card's cost is their sum.</p>
    <table class="data-table mj-lines-edit"><thead><tr><th>Kind</th><th>Description</th><th>Qty</th><th>Amount (Rs)</th><th></th></tr></thead><tbody data-lines>${j.lines.map(line).join("") || line(null)}</tbody></table>
    <button type="button" class="ch-quick" onclick="this.previousElementSibling.querySelector('[data-lines]').insertAdjacentHTML('beforeend', mjLineRow())">+ Add line</button>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save lines</button></div>`, "mj-wide");
  window.mjLineRow = () => line(null);
  form.onsubmit = async event => {
    event.preventDefault();
    const lines = Array.from(form.querySelectorAll("[data-lines] tr")).map(tr => ({ kind: tr.querySelector("[data-k]").value, description: tr.querySelector("[data-d]").value.trim(),
      quantity: Number(tr.querySelector("[data-q]").value || 0), amount: Number(tr.querySelector("[data-a]").value || 0) })).filter(l => l.description);
    try {
      await api(`${MJ_API}/jobs/${encodeURIComponent(id)}/lines`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lines }) });
      close();
      await mjLoad();
      document.querySelectorAll(".mj-detail").forEach(d => d.closest(".modal-backdrop").remove());
      mjDetails(id);
    } catch (error) { err.textContent = error.message; }
  };
}
// The bill of an Outside card, at any time, closed or not (30 Dec 2026), and who pays it: the maintenance manager from his
// wallet with the proof, the accounts by Account pay, or nobody under warranty. A paid bill is kept as it is.
function mjBillForm(id) {
  const j = mjBillFind(id);
  if (!j) return;
  _mj.files = [];
  const paid = j.bill_state === "paid";
  if (paid && !isSuper()) { mjSay("This bill is paid: it is kept as it is."); return; }
  const who = j.bill_standing === "warranty" ? "warranty" : j.bill_pay_mode || "";
  const choices = [["", "Not decided yet"], ["self", "Paid by me from the maintenance wallet"], ["account", "Account pay: the accounts pay it"], ["warranty", "Under warranty: nothing to pay"]];
  const { form, err, close } = mjModal(`
    <h3>${mjEsc(j.number)}: vendor bill</h3>
    <p class="modal-sub">${paid ? "This bill is paid. Saving it again takes the payment off (and its wallet line) and enters it afresh." : "The workshop's bill and its copy, and who pays it."}</p>
    <div class="mis-grid">
      <label class="field">Bill no.<input type="text" data-mj="bill_no" maxlength="60" value="${mjEsc(j.bill_no)}"></label>
      <label class="field">Bill date<input type="date" data-mj="bill_date" value="${mjEsc(j.bill_date || "")}" max="${hrToday()}"></label>
      <label class="field">Amount (Rs)<input type="number" data-mj="bill_amount" min="0" step="0.01" inputmode="decimal" value="${j.bill_amount || ""}"></label>
      <label class="field mj-check"><input type="checkbox" data-mj="gst"${j.bill_gst ? " checked" : ""}> GST bill</label>
      <label class="field wide">Copy of the bill (photo or PDF)<input type="file" accept="image/*,application/pdf" onchange="mjPickFiles(this)"><span class="meta" data-files>${j.has_bill_copy ? "A copy is attached. Choose another to replace it." : "Nothing chosen yet."}</span></label>
      <label class="field wide">Who pays<select data-mj="who">${mjOptions(choices, who)}</select></label>
      <label class="field" data-self>Paid on<input type="date" data-mj="paid_on" value="${hrToday()}" max="${hrToday()}"></label>
      <label class="field" data-self>Reference<input type="text" data-mj="pay_ref" maxlength="80" placeholder="Happay or UPI reference"></label>
      <label class="field wide" data-self>Proof of the payment (photo or PDF)<input type="file" data-mj="pay_proof" accept="image/*,application/pdf"><span class="meta">Required: the wallet goes down by the bill at once.</span></label>
      <p class="field wide meta" data-account>The accounts manager is told and pays it with the proof under <b>Bills</b>.</p>
    </div>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save bill</button></div>`);
  const pick = form.querySelector('[data-mj="who"]');
  const show = () => {
    form.querySelectorAll("[data-self]").forEach(el => el.classList.toggle("hidden", pick.value !== "self"));
    form.querySelectorAll("[data-account]").forEach(el => el.classList.toggle("hidden", pick.value !== "account"));
  };
  pick.addEventListener("change", show);
  show();
  form.onsubmit = async event => {
    event.preventDefault();
    const get = key => form.querySelector(`[data-mj="${key}"]`);
    const mode = pick.value === "warranty" ? "" : pick.value;
    const body = { bill_no: get("bill_no").value.trim(), bill_date: get("bill_date").value || null, bill_amount: Number(get("bill_amount").value || 0),
      gst: get("gst").checked, standing: pick.value === "warranty" ? "warranty" : "", pay_mode: mode,
      paid_on: mode === "self" ? get("paid_on").value || null : null, pay_ref: mode === "self" ? get("pay_ref").value.trim() : "" };
    if (mode && !body.bill_amount) { err.textContent = "Type the bill's amount."; return; }
    if (mode && !_mj.files[0] && !j.has_bill_copy) { err.textContent = "Attach the bill's copy: the accounts check the bill against it."; return; }
    const proof = get("pay_proof").files[0];
    if (mode === "self" && !proof) { err.textContent = "Attach the proof of the payment from the wallet."; return; }
    const data = new FormData();
    data.append("data", JSON.stringify(body));
    if (_mj.files[0]) data.append("bill_copy", _mj.files[0], _mj.files[0].name);
    if (mode === "self" && proof) {
      const shrunk = proof.type.startsWith("image/") && typeof dcShrink === "function" ? await dcShrink(proof) : proof;
      data.append("pay_proof", shrunk, shrunk.name || proof.name);
    }
    try {
      const saved = await api(`${MJ_API}/jobs/${encodeURIComponent(id)}/bill`, { method: "PUT", body: data });
      close();
      await mjLoad();
      mjSay(mode === "self" ? `${saved.number}: paid from the maintenance wallet.` : mode === "account" ? `${saved.number}: sent to the accounts to pay.` : `${saved.number}: bill saved.`, true);
      if (document.querySelector(".mj-detail")) { document.querySelectorAll(".mj-detail").forEach(d => d.closest(".modal-backdrop").remove()); mjDetails(id); }
    } catch (error) { err.textContent = error.message; }
  };
}
// The accounts manager pays a bill sent to Account pay, with the day, the reference and the proof.
function mjPayBill(id) {
  const b = mjBillFind(id);
  if (!b) return;
  const { form, err, close } = mjModal(`
    <h3>Pay ${mjEsc(b.number)}: ${hrMoney(b.bill_amount)}</h3>
    <p class="modal-sub">${mjEsc(b.workshop_name || "Workshop")}, bill ${mjEsc(b.bill_no || "with no number")}${b.bill_date ? " of " + hrDayText(b.bill_date) : ""}, for ${mjEsc(b.vehicle_no)}.
      ${b.has_bill_copy ? `<button type="button" class="ch-quick" ${onAttr("mjBillOpen", b.id)}>Open the bill</button>` : ""}</p>
    <div class="mis-grid">
      <label class="field">Paid on<input type="date" data-mj="paid_on" value="${hrToday()}" max="${hrToday()}"></label>
      <label class="field">Reference<input type="text" data-mj="pay_ref" maxlength="80" placeholder="NEFT, UPI or cheque no."></label>
      <label class="field wide">Proof of the payment (photo or PDF)<input type="file" data-mj="proof" accept="image/*,application/pdf"></label>
    </div>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Paid</button></div>`);
  form.onsubmit = async event => {
    event.preventDefault();
    const get = key => form.querySelector(`[data-mj="${key}"]`);
    const file = get("proof").files[0];
    if (!get("paid_on").value) { err.textContent = "Say the day it was paid."; return; }
    if (!file) { err.textContent = "Attach the proof of the payment."; return; }
    const data = new FormData();
    data.append("paid_on", get("paid_on").value);
    data.append("pay_ref", get("pay_ref").value.trim());
    const shrunk = file.type.startsWith("image/") && typeof dcShrink === "function" ? await dcShrink(file) : file;
    data.append("proof", shrunk, shrunk.name || file.name);
    try {
      await api(`${MJ_API}/jobs/${encodeURIComponent(id)}/bill/pay`, { method: "POST", body: data });
      close();
      await mjLoad();
      mjSay(`${b.number}: paid.`, true);
    } catch (error) { err.textContent = error.message; }
  };
}
async function mjProofOpen(id) {
  try { window.open(await mjPictureUrl(`${MJ_API}/jobs/${encodeURIComponent(id)}/bill/payment?inline=true`), "_blank"); }
  catch (error) { mjSay(error.message); }
}
// The maintenance wallet: what it holds, its lines, and the money asked for it; the manager asks the accounts to load it.
async function mjWalletOpen() {
  let w;
  try { w = await api(`${MJ_API}/wallet`); } catch (error) { mjSay("Could not read the wallet: " + error.message, false, () => mjWalletOpen()); return; }
  const line = l => `<tr><td>${hrDayText(l.entry_date)}</td><td>${mjEsc(l.category)}<div class="meta">${mjEsc(l.remarks)}</div></td>
    <td class="num">${l.kind === "in" ? hrMoney(l.amount) : ""}</td><td class="num">${l.kind === "out" ? hrMoney(l.amount) : ""}</td></tr>`;
  const asked = r => `<tr><td>${mjEsc(whenText(r.asked_at))}</td><td>${mjEsc(r.reason)}<div class="meta">${mjEsc(r.asked_by)}</div></td>
    <td class="num">${hrMoney(r.amount)}</td><td>${mjPill(r.status === "paid" ? "closed" : r.status === "pending" ? "pending" : "declined", r.status === "paid" ? "Loaded" : r.status === "pending" ? "Waiting" : "Refused")}</td></tr>`;
  const { form, err, close } = mjModal(`
    <h3>Maintenance wallet: ${hrMoney(w.balance)}</h3>
    <p class="modal-sub">The maintenance manager's card. A bill he pays from it goes out at once; the accounts load it when he asks.</p>
    ${mjCan("e") ? `<div class="mis-grid">
      <label class="field">Amount to ask for (Rs)<input type="number" data-mj="amount" min="1" step="1" inputmode="numeric"></label>
      <label class="field wide">What it is for<input type="text" data-mj="reason" maxlength="200" placeholder="Workshop bills this week"></label>
    </div>` : ""}
    <h4>Money asked for</h4>
    ${w.requests.length ? `<table class="data-table"><thead><tr><th>Asked</th><th>For</th><th class="num">Amount</th><th>Standing</th></tr></thead><tbody>${w.requests.map(asked).join("")}</tbody></table>` : '<p class="meta">Nothing asked for yet.</p>'}
    <h4>Latest lines</h4>
    ${w.lines.length ? `<table class="data-table"><thead><tr><th>Date</th><th>For</th><th class="num">In</th><th class="num">Out</th></tr></thead><tbody>${w.lines.map(line).join("")}</tbody></table>` : '<p class="meta">No line yet.</p>'}
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Close</button>${mjCan("e") ? '<button type="submit" class="btn">Ask the accounts</button>' : ""}</div>`, "mj-wide");
  form.onsubmit = async event => {
    event.preventDefault();
    const amount = Number(form.querySelector('[data-mj="amount"]').value || 0), reason = form.querySelector('[data-mj="reason"]').value.trim();
    if (!amount) { err.textContent = "Type the amount to ask for."; return; }
    if (reason.length < 3) { err.textContent = "Say what it is for."; return; }
    try {
      await api(`${MJ_API}/wallet/ask`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ amount, reason }) });
      close();
      mjSay("Asked: the accounts manager is told.", true);
    } catch (error) { err.textContent = error.message; }
  };
}
async function mjBillOpen(id) {
  try { window.open(await mjPictureUrl(`${MJ_API}/jobs/${encodeURIComponent(id)}/bill?inline=true`), "_blank"); }
  catch (error) { mjSay(error.message); }
}
async function mjPhotosAdd(id, input) {
  await mjPickFiles(input);
  if (!_mj.files.length) return;
  const data = new FormData();
  _mj.files.forEach(file => data.append("photos", file, file.name));
  try {
    await api(`${MJ_API}/jobs/${encodeURIComponent(id)}/photos`, { method: "POST", body: data });
    await mjLoad();
    document.querySelectorAll(".mj-detail").forEach(d => d.closest(".modal-backdrop").remove());
    mjDetails(id);
  } catch (error) { mjSay(error.message); }
}
function mjPhotoRemove(fileId, jobId) {
  rcModal({ title: "Delete this photo?", okText: "Delete", onOk: async () => {
    await api(`${MJ_API}/photos/${fileId}`, { method: "DELETE" });
    await mjLoad();
    document.querySelectorAll(".mj-detail").forEach(d => d.closest(".modal-backdrop").remove());
    if (jobId) mjDetails(jobId);
  } });
}
function mjGallery(id, kind) {
  const r = kind === "request" ? _mj.page.requests.find(x => x.id === id) : _mj.page.jobs.find(x => x.id === id);
  if (!r) return;
  const { form } = mjModal(`
    <h3>${mjEsc(r.vehicle_no)} · photos</h3>
    <p class="modal-sub">${mjEsc(r.complaint)}. Tap a photo for the full picture.</p>
    <div class="gt-gallery">${r.photos.map(ph => `<figure><img alt="photo" data-pic="${MJ_API}/photos/${ph.id}/thumb" ${onAttr("mjPhotoFull", ph.id)}><figcaption>${mjEsc(mjDay(ph.at))}</figcaption></figure>`).join("")}</div>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Close</button></div>`);
  form.querySelectorAll("img[data-pic]").forEach(img => mjPictureUrl(img.dataset.pic).then(url => { img.src = url; }).catch(() => { img.alt = "Could not load"; }));
}
function mjPictureUrl(address) {
  if (_mj.pictures.has(address)) return _mj.pictures.get(address);
  const promise = fetch(address, { headers: authHeaders() }).then(response => {
    if (!response.ok) throw new Error("The file could not be opened.");
    return response.blob();
  }).then(blob => URL.createObjectURL(blob));
  _mj.pictures.set(address, promise);
  promise.catch(() => _mj.pictures.delete(address));
  return promise;
}
async function mjPhotoFull(fileId) {
  try { window.open(await mjPictureUrl(`${MJ_API}/photos/${fileId}?inline=true`), "_blank"); }
  catch (error) { mjSay(error.message); }
}

// ---- the two masters, kept on the page by Edit ----
// The workshops and the in-house mechanics are two masters of one shape: a name, a phone, where, active.
const MJ_MASTERS = {
  workshops: { title: "Workshops", one: "Workshop", add: "+ Add workshop", where: "Address",
    sub: "The workshops an Outside card can name. One on a card cannot be deleted: untick Active instead and the forms stop offering it." },
  mechanics: { title: "Mechanics", one: "Mechanic", add: "+ Add mechanic", where: "Note",
    sub: "The in-house mechanics an In-House card is given to. One on a card cannot be deleted: untick Active instead." },
};
function mjWorkshopsOpen() { mjMasterOpen("workshops"); }
function mjMechanicsOpen() { mjMasterOpen("mechanics"); }
function mjMasterOpen(kind) {
  const spec = MJ_MASTERS[kind], items = _mj.page ? _mj.page[kind] || [] : [];
  const line = w => `<tr data-id="${mjEsc(w ? w.id : "")}"><td><input type="text" data-n maxlength="80" value="${mjEsc(w ? w.name : "")}" placeholder="Name" aria-label="Name"></td><td><input type="text" data-p maxlength="20" value="${mjEsc(w ? w.phone : "")}" placeholder="Phone" aria-label="Phone"></td>
    <td><input type="text" data-ad maxlength="200" value="${mjEsc(w ? w.address : "")}" placeholder="${spec.where}" aria-label="${spec.where}"></td><td><input type="checkbox" data-ac aria-label="Active"${!w || w.active ? " checked" : ""}></td>
    <td><button type="button" class="ch-quick danger" data-drop aria-label="Delete this line">x</button></td></tr>`;
  const { form, err, close } = mjModal(`
    <h3>${spec.title}</h3>
    <p class="modal-sub">${spec.sub}</p>
    <table class="data-table mj-lines-edit"><thead><tr><th>${spec.one}</th><th>Phone</th><th>${spec.where}</th><th>Active</th><th></th></tr></thead><tbody data-lines>${items.map(line).join("")}</tbody></table>
    <button type="button" class="ch-quick" data-add>${spec.add}</button>
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save ${spec.title.toLowerCase()}</button></div>`, "mj-wide");
  const body = form.querySelector("[data-lines]");
  form.querySelector("[data-add]").onclick = () => { body.insertAdjacentHTML("beforeend", line(null)); body.lastElementChild.querySelector("[data-n]").focus(); };
  body.addEventListener("click", event => { const drop = event.target.closest("[data-drop]"); if (drop) drop.closest("tr").remove(); });
  if (!items.length) form.querySelector("[data-add]").click();
  form.onsubmit = async event => {
    event.preventDefault();
    const rows = Array.from(body.querySelectorAll("tr")).map(tr => ({ id: tr.dataset.id, name: tr.querySelector("[data-n]").value.trim(), phone: tr.querySelector("[data-p]").value.trim(),
      address: tr.querySelector("[data-ad]").value.trim(), active: tr.querySelector("[data-ac]").checked })).filter(w => w.name || w.id);
    try {
      await api(`${MJ_API}/${kind}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ items: rows }) });
      _mj.lookups = null;
      close();
      await mjLoad();
      mjSay(`${spec.title} saved.`, true);
    } catch (error) { err.textContent = error.message; }
  };
}
function mjCategoriesOpen() {
  const lists = (_mj.page && _mj.page.category_lists) || { "In-House": [], Outside: [] };
  const box = (kind, id) => `<label class="field">${mjEsc(kind)} work<textarea id="${id}" rows="8" style="width:100%">${mjEsc((lists[kind] || []).join("\n"))}</textarea></label>`;
  rcModal({ title: "Categories of work", sub: "One a line, a list for each work type. Blanks and repeats are dropped.", okText: "Save",
    bodyHtml: `<div class="mis-grid" style="margin-top:8px">${box("In-House", "mjCatIn")}${box("Outside", "mjCatOut")}</div>`,
    onOk: async () => {
      const read = sel => $(sel).value.split("\n").map(line => line.trim()).filter(Boolean);
      await api(`${MJ_API}/categories`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ lists: { "In-House": read("#mjCatIn"), Outside: read("#mjCatOut") } }) });
      _mj.lookups = null;
      await mjLoad();
      mjSay("Categories saved.", true);
    } });
}
