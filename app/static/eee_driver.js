// A driver's own pages (the user, 15 Dec 2026): what a driver signed in with his own login sees, read only.
// Notifications (a cash collection recorded for him, a debit or credit, kit issued, a salary slip ready), his
// cash collections, his debits and credits with the document, his salary slips of submitted months only, the
// uniform and kit issued to him, his cash pending. Everything comes from /api/eee-taxi/me, his own rows only.
// Uses $, api, authHeaders, hrEsc, hrMoney, pageAddress, switchTab from the page; the shell lists the pages.
const DV_API = "/api/eee-taxi/me";
const DV_VIEWS = { home: "Notifications", cash: "My cash collections", entries: "My debits and credits", salary: "My salary slips",
  kit: "My uniform and kit", pending: "My cash pending" };
const _dv = { view: "home", month: "", slip: "", unseen: 0 };

function dvDay(iso) { return iso ? new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : ""; }
function dvWhen(iso) { return iso ? new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : ""; }
function dvMoney(value) { return hrMoney(Number(value) || 0); }

// switchTab ends here for the driver's pane: the view _dv.view is drawn.
function dvInit() {
  if (!DV_VIEWS[_dv.view]) _dv.view = "home";
  $("#contentTitle").textContent = `EEE-Taxi — ${DV_VIEWS[_dv.view]}`;
  pageAddress(`eee-me/${_dv.view}`);
  const pane = $("#dvPane");
  pane.innerHTML = `<div class="dv-nav">${Object.entries(DV_VIEWS).map(([key, label]) =>
    `<button type="button" class="mis-chip${key === _dv.view ? " on" : ""}" onclick="dvGo('${key}')">${hrEsc(label)}</button>`).join("")}</div>
    <div id="dvBody"><p class="meta">Getting your details…</p></div>`;
  ({ home: dvHome, cash: dvCash, entries: dvEntries, salary: dvSalary, kit: dvKit, pending: dvPending })[_dv.view]();
}
function dvGo(view) { _dv.view = view; _dv.slip = ""; dvInit(); }
function dvSay(text) { $("#dvBody").innerHTML = `<div class="dv-empty">${hrEsc(text)}</div>`; }

// The count of unseen notifications on the home screen's tile.
async function dvHomeBadge() {
  const tile = document.querySelector('a.home-tile[data-page="me.home"] span');
  if (!tile) return;
  try {
    const home = await api(`${DV_API}/home`);
    _dv.unseen = home.unseen;
    tile.innerHTML = `Notifications${home.unseen ? ` <b class="dv-badge">${home.unseen} new</b>` : ""}`;
  } catch (error) { /* the tile keeps its plain name */ }
}

// ---- notifications and the driver's card ----
async function dvHome() {
  let home;
  try { home = await api(`${DV_API}/home`); } catch (error) { dvSay(error.message); return; }
  const d = home.driver;
  const notes = home.notifications;
  $("#dvBody").innerHTML = `<div class="dv-card dv-me">
      <span class="drv-face lg none" id="dvFace">${hrEsc((d.name || "?").split(/\s+/).slice(0, 2).map(w => w[0]).join("").toUpperCase())}</span>
      <div><b>${hrEsc(d.name)}</b><span class="hr-sub">${hrEsc(d.truein_id)} · ${hrEsc(d.department || "")}${d.branch ? " · " + hrEsc(d.branch) : ""}</span>
      ${d.cab ? `<span class="hr-sub">Cab ${hrEsc(d.cab)}${d.deposit_held ? ` · deposit held ${dvMoney(d.deposit_held)}` : ""}</span>` : ""}</div></div>
    <h3 class="dv-h">Notifications ${home.unseen ? `<span class="dv-badge">${home.unseen} new</span>` : ""}</h3>
    ${notes.length ? notes.map(n => `<div class="dv-card dv-note${n.seen ? "" : " unread"}">
        <div class="dv-top"><span class="hr-pill ${n.kind === "debit" ? "missed" : n.kind === "credit" || n.kind === "salary" ? "earned" : "on-track"}">${hrEsc(n.what)}</span><span class="meta">${hrEsc(dvWhen(n.at))}</span></div>
        <b>${hrEsc(n.title)}</b>${n.text ? `<div class="meta">${hrEsc(n.text)}</div>` : ""}
        ${n.kind === "debit" || n.kind === "credit" ? '<button type="button" class="ch-quick" onclick="dvGo(\'entries\')">See the entry</button>' : n.kind === "cash_collection" ? '<button type="button" class="ch-quick" onclick="dvGo(\'cash\')">See the collection</button>' : n.kind === "salary" ? '<button type="button" class="ch-quick" onclick="dvGo(\'salary\')">See the slip</button>' : n.kind === "asset" ? '<button type="button" class="ch-quick" onclick="dvGo(\'kit\')">See the kit</button>' : ""}
      </div>`).join("") : '<div class="dv-empty">Nothing yet. You will see here every cash collection recorded for you, every debit or credit against you, kit issued to you and your salary slips.</div>'}`;
  dvFace(d.photo);
  if (home.unseen) {
    try { await api(`${DV_API}/notifications/seen`, { method: "POST" }); _dv.unseen = 0; } catch (error) { /* seen next time */ }
  }
}
async function dvFace(photo) {
  if (!photo) return;
  try {
    const response = await fetch(`${DV_API}/photo`, { headers: authHeaders() });
    if (!response.ok) return;
    const face = $("#dvFace");
    if (!face) return;
    face.style.backgroundImage = `url("${URL.createObjectURL(await response.blob())}")`;
    face.classList.add("has");
    face.classList.remove("none");
  } catch (error) { /* the initials stay */ }
}

// The document of an entry or the photo of a collection: fetched with the sign-in token, shown in a new tab.
async function dvOpen(url, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await fetch(url, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open it. Try again.");
    const address = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = address; else window.location.assign(address);
    setTimeout(() => URL.revokeObjectURL(address), 60000);
  } catch (error) { if (tab) tab.close(); alert(error.message); }
  finally { button.disabled = false; }
}

// ---- cash collections ----
async function dvCash() {
  let body;
  try { body = await api(`${DV_API}/cash-collections?month=${encodeURIComponent(_dv.month)}`); } catch (error) { dvSay(error.message); return; }
  const months = body.months.map(m => `<option value="${m}"${m === _dv.month ? " selected" : ""}>${hrEsc(dvMonthText(m))}</option>`).join("");
  $("#dvBody").innerHTML = `<div class="dv-tools"><select onchange="_dv.month = this.value; dvCash()"><option value="">All months</option>${months}</select>
      <span class="meta">${body.totals.rows} collection${body.totals.rows === 1 ? "" : "s"} · cash ${dvMoney(body.totals.cash)} · online ${dvMoney(body.totals.online)}</span></div>
    ${body.rows.length ? body.rows.map(r => `<div class="dv-card">
        <div class="dv-top"><b>${hrEsc(r.client || "Several clients")}</b><b class="dv-amt">${dvMoney(r.cash + r.online)}</b></div>
        <div class="meta">${hrEsc(dvWhen(r.collected_at))} · ${hrEsc(r.branch)}${r.vehicle_no ? " · " + hrEsc(r.vehicle_no) : ""}</div>
        <div class="meta">Cash ${dvMoney(r.cash)} · Online ${dvMoney(r.online)}${r.order_ids ? " · Order " + hrEsc(r.order_ids) : ""}${r.parking_toll + r.misc_expense ? " · Expenses " + dvMoney(r.parking_toll + r.misc_expense) : ""}</div>
        ${r.remarks ? `<div class="meta">${hrEsc(r.remarks)}</div>` : ""}
        <div class="dv-acts">${r.files.map(f => `<button type="button" class="btn secondary xs" onclick="dvOpen('${DV_API}/cash-collections/${r.id}/files/${f.id}', this)">${f.kind === "online" ? "Payment photo" : "Expense photo"}</button>`).join("")}${!r.files.length && r.in_appsheet ? '<span class="meta">Photos in AppSheet</span>' : ""}</div>
      </div>`).join("") : '<div class="dv-empty">No cash collection recorded for you yet.</div>'}`;
}
function dvMonthText(month) {
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1, 1)).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
}

// ---- debits and credits ----
function dvState(r) {
  if (r.status === "recoverable") return "To be recovered";
  if (r.status === "settled") return r.amount_type === "Debit" ? "Taken from the salary" : "Paid with the salary";
  return r.amount_type === "Debit" ? "Not taken from the salary yet" : "Not paid yet";
}
async function dvEntries() {
  let body;
  try { body = await api(`${DV_API}/entries`); } catch (error) { dvSay(error.message); return; }
  const t = body.totals;
  $("#dvBody").innerHTML = `<div class="dv-sums">
      <div class="dv-sum"><span>Debits not taken yet</span><b class="dc-debit">${dvMoney(t.open_debit)}</b></div>
      <div class="dv-sum"><span>Credits not paid yet</span><b class="dc-credit">${dvMoney(t.open_credit)}</b></div>
      ${t.recoverable ? `<div class="dv-sum"><span>To be recovered</span><b class="dc-debit">${dvMoney(t.recoverable)}</b></div>` : ""}</div>
    ${body.rows.length ? body.rows.map(r => `<div class="dv-card">
        <div class="dv-top"><span class="hr-pill ${r.amount_type === "Debit" ? "missed" : "earned"}">${hrEsc(r.amount_type)}</span><b class="dv-amt ${r.amount_type === "Debit" ? "dc-debit" : "dc-credit"}">${dvMoney(r.amount)}</b></div>
        <b>${hrEsc(r.reason)}</b>
        <div class="meta">${hrEsc(dvDay(r.entry_at))} · ${hrEsc(r.branch || "")}${r.debit_month ? " · from the salary of " + hrEsc(dvMonthText(r.debit_month)) : ""} · ${hrEsc(dvState(r))}</div>
        ${r.remarks ? `<div class="meta">${hrEsc(r.remarks)}</div>` : ""}
        <div class="dv-acts">${r.evidence ? `<button type="button" class="btn secondary xs" onclick="dvOpen('${DV_API}/entries/${r.id}/evidence', this)">Document</button>` : r.in_appsheet ? '<span class="meta">Document in AppSheet</span>' : ""}</div>
      </div>`).join("") : '<div class="dv-empty">No debit or credit against you.</div>'}`;
}

// ---- salary slips: submitted months only ----
async function dvSalary() {
  if (_dv.slip) { dvSlip(_dv.slip); return; }
  let body;
  try { body = await api(`${DV_API}/salary`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = body.months.length ? `<p class="meta">A slip shows once HR has submitted the month's salary.</p>` + body.months.map(m => `<button type="button" class="dv-card dv-click" onclick="_dv.slip = '${m.month}'; dvSalary()">
      <div class="dv-top"><b>${hrEsc(m.month_text)}</b><b class="dv-amt">${dvMoney(m.net_pay)}</b></div>
      <div class="meta">Net pay · ${m.days_present != null ? m.days_present + " days present · " : ""}submitted ${hrEsc(dvWhen(m.submitted_at))}</div></button>`).join("")
    : '<div class="dv-empty">No salary slip yet. A slip shows here once HR has submitted the month\'s salary.</div>';
}
async function dvSlip(month) {
  let slip;
  try { slip = await api(`${DV_API}/salary/${encodeURIComponent(month)}`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = `<button type="button" class="mis-chip" onclick="_dv.slip = ''; dvSalary()">‹ All months</button>
    <div class="dv-card"><div class="dv-top"><b>Salary slip, ${hrEsc(slip.month_text)}</b><b class="dv-amt">${dvMoney(slip.net_pay)}</b></div>
      <div class="meta">Submitted ${hrEsc(dvWhen(slip.submitted_at))}</div>
      <dl class="dm-facts dv-slip">${slip.lines.map(l => `<div><dt>${hrEsc(l.label)}</dt><dd>${hrEsc(typeof l.value === "number" ? l.value.toLocaleString("en-IN") : String(l.value))}</dd></div>`).join("")}</dl></div>`;
}

// ---- uniform and kit ----
async function dvKit() {
  let body;
  try { body = await api(`${DV_API}/assets`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = (body.pieces.length ? `<div class="dv-card"><b>With you</b><div class="meta">${body.pieces.map(([item, n]) => `${hrEsc(item)} ${n}`).join(" · ")}</div></div>` : "")
    + (body.rows.length ? body.rows.map(r => `<div class="dv-card">
        <div class="dv-top"><b>${hrEsc(dvDay(r.date))}</b><span class="meta">${r.quantity} piece${r.quantity === 1 ? "" : "s"}${r.history ? " · AppSheet" : ""}</span></div>
        <div class="meta">${r.lines.map(l => `${hrEsc(l.item)} × ${l.quantity}`).join(" · ")}</div>${r.remarks ? `<div class="meta">${hrEsc(r.remarks)}</div>` : ""}
      </div>`).join("") : '<div class="dv-empty">No uniform or kit issued to you yet.</div>');
}

// ---- cash pending ----
async function dvPending() {
  let body;
  try { body = await api(`${DV_API}/cash-pending`); } catch (error) { dvSay(error.message); return; }
  $("#dvBody").innerHTML = `<div class="dv-sums">${Object.entries(body.pending).map(([name, amount]) => `<div class="dv-sum"><span>${hrEsc(name.replace(" Cash Pending", ""))}</span><b class="${amount > 0 ? "dc-debit" : ""}">${dvMoney(amount)}</b></div>`).join("")}
      <div class="dv-sum"><span>Total pending</span><b class="${body.total > 0 ? "dc-debit" : ""}">${dvMoney(body.total)}</b></div></div>
    <p class="meta">Cash collected on MMT, Uber or Rapido and not handed in yet; a minus is cash handed in beyond what was collected.</p>
    ${body.rows.length ? body.rows.map(r => `<div class="dv-card"><div class="dv-top"><b>${hrEsc(r.reason)}</b><b class="dv-amt ${r.amount_type === "Debit" ? "dc-debit" : "dc-credit"}">${r.amount_type === "Credit" ? "-" : ""}${dvMoney(r.amount)}</b></div>
        <div class="meta">${hrEsc(dvDay(r.entry_at))} · ${hrEsc(dvState(r))}${r.remarks ? " · " + hrEsc(r.remarks) : ""}</div></div>`).join("") : '<div class="dv-empty">No cash pending.</div>'}`;
}
