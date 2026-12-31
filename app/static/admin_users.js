// The Users page and User Rights (Admin): the list, its dashboard and filters, the user pop-up, the rights grid,
// the user types and the driver logins. Moved out of index.html on 24 Dec 2026 (Q-4).
// Declares only: $ and $$ are declared in index.html after every <script src>, so nothing here may run at load.

// ── User Management: the dashboard, the search and the Excel-like filter and sort on every column (eee_hr_filter.js) ──
const _um = { users: [], plan: null, filters: {}, sort: null, show: "all", started: false };
function umAt(iso) { return iso ? new Date(/(Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : iso + "Z") : null; }   // the server's times are UTC
function umDay(iso) { return iso ? istDate(umAt(iso)) : ""; }
function umDayText(iso) { return dmyText(iso); }
function umTypeText(u) { return u.role === "admin" ? (u.is_super ? "Super admin" : "Admin") : u.group_name || "No type"; }
// One array drives the heading, the filter popup, the row and the phone card (pg.js).
const UM_COLUMNS = [
  { key: "user", name: "User", card: "main", values: u => [u.full_name || u.email.split("@")[0]],
    cell: u => `<div style="font-weight:600;">${rcEsc(u.full_name || u.email.split("@")[0])}</div>`
      + (u.driver_id ? `<div class="meta">Driver ${rcEsc(u.driver_id)} · password <code>${rcEsc(u.driver_password || "(not kept)")}</code></div>` : ""),
    cardCell: u => rcEsc(u.full_name || u.email.split("@")[0]) },
  { key: "email", name: "E-mail", card: "meta", values: u => [u.email], cell: u => `<span class="meta">${rcEsc(u.email)}</span>`,
    cardCell: u => rcEsc(u.email) },
  { key: "type", name: "User type", head: "User<br>type", card: "side", values: u => [umTypeText(u)],
    cell: u => (u.role === "admin" ? `<span class="badge admin">${umTypeText(u)}</span>`
      : `<span class="badge perm plain">${rcEsc(umTypeText(u))}</span>`),
    cardCell: u => rcEsc(umTypeText(u)) },
  { key: "status", name: "Status", card: "note", values: u => [u.is_active ? "Active" : "Switched off"],
    cell: u => `<span class="badge ${u.is_active ? "active" : "inactive"}">${u.is_active ? "Active" : "Switched off"}</span>`,
    cardCell: u => (u.is_active ? "" : "Switched off") },
  { key: "last", name: "Last sign-in", head: "Last<br>sign-in", dates: true, values: u => [umDay(u.last_login)], text: umDayText, order: u => u.last_login || null,
    cell: u => `<span class="meta" title="${u.last_login ? whenText(umAt(u.last_login).toISOString(), { year: true }) : ""}">${u.last_login ? umDayText(umDay(u.last_login)) : "Never"}</span>` },
  { key: "created", name: "Created", dates: true, values: u => [umDay(u.created_at)], text: umDayText, order: u => u.created_at || null,
    cell: u => `<span class="meta">${u.created_at ? umDayText(umDay(u.created_at)) : "–"}</span>` },
  // Drawn, never filtered: it is a summary of the ticks, not a value to pick from a list.
  { key: "rights", name: "Rights", plain: true, cell: u => `<div class="user-perms">${umRightsCell(u)}</div>` },
];

function umRightsCell(u) {
  if (u.role === "admin") return '<span class="badge admin">All (Admin)</span>';
  return umRightsSummary(u);
}
// The cards: each is a filter of one click (click it again for everyone).
const UM_SHOWS = {
  all: () => true, off: u => !u.is_active, admins: u => u.role === "admin",
  staff: u => u.role !== "admin" && !u.driver_id,
  drivers: u => !!u.driver_id, never: u => !u.last_login,
};
function umStart() {
  if (_um.started) return;
  _um.started = true;
  filterTable({ name: "um", state: _um, columns: UM_COLUMNS, searched: umShown, render: umRender, head: "#umHead",
    clear: "#umClear", search: "#umFind", ready: () => _um.users.length > 0 });
  filterListen();
  $("#umFind").oninput = umRender;
}
function umPick(show) { _um.show = show === "all" || _um.show === show ? "all" : show; umRender(); }
function umClearAll() { _um.show = "all"; hrFilterClear("um"); }
function umShown() {   // the rows before the column filters: the card picked and the search box
  const find = $("#umFind").value.trim().toLowerCase();
  return _um.users.filter(u => UM_SHOWS[_um.show](u)
    && (!find || [u.full_name, u.email, u.driver_id, umTypeText(u)].some(v => (v || "").toLowerCase().includes(find))));
}
function umRender() {
  const all = _um.users, n = key => all.filter(UM_SHOWS[key]).length, plan = _um.plan;
  const week = Date.now() - 7 * 86400000, recent = all.filter(u => u.last_login && umAt(u.last_login) >= week).length;
  const types = new Set(all.filter(u => UM_SHOWS.staff(u) && u.group_name).map(umTypeText)).size;
  const without = plan ? plan.make.length + plan.skipped.length : null;
  const cards = [
    ["all", "lead", "Users", all.length, `${n("off")} switched off`, ""],
    ["admins", "rate", "Admins", n("admins"), "", ""],
    ["staff", "fare", "Office staff", n("staff"), `${types} user type${types === 1 ? "" : "s"}`, ""],
    ["drivers", "uber", "Drivers with login", n("drivers"), without == null ? "" : without ? `${without} active driver${without === 1 ? "" : "s"} without one` : "Every active driver has one", ""],
    ["never", "avg", "Never signed in", n("never"), `${recent} signed in this week`, ""],
  ];
  // Each card a filter of one click; the same card again goes back to everyone (pg.js wires them).
  pgCards("#umCards", cards.map(([show, tone, label, value, line, note]) => ({
    key: show, tone, label, value, line, note, on: _um.show === show,
    title: show === "all" ? "Show every user" : "Show only these users",
    onClick: umPick,
  })));
  $("#umSub").textContent = `${all.length} account${all.length === 1 ? "" : "s"} · ${n("off")} switched off · ${n("admins")} admin${n("admins") === 1 ? "" : "s"}`;
  const rows = pgRender({
    name: "um", body: "#umBody", table: "#usersTable tbody", list: "#umList",
    rows: umShown, key: u => u.id, empty: all.length ? "No user fits." : "No users found.",
    rowClass: u => (u.is_active ? "" : "um-off"),
    acts: u => pgAct("Edit", onAttr("umEdit", u.id)) + pgAct(u.is_active ? "Deactivate" : "Activate", onAttr("toggleUserActive", u.id, !u.is_active))
      + (u.id !== currentUser.id ? pgAct("Delete", onAttr("deleteUser", u.id, u.email), "del") : ""),
  });
  $("#umCount").textContent = `${rows.length} of ${all.length} users`;
  if (_um.show !== "all") $("#umClear").hidden = false;
}
function umEdit(id) {
  const user = _um.users.find(u => u.id === id);
  if (user) openEditUserModal(user);
}

// Driver logins for every Active driver at once: the plan first (who gets what, who is skipped and why), then Create.
function umLoginsClose() { $("#umLoginsModal").classList.add("hidden"); }
async function umLoginsOpen() {
  $("#umLoginsModal").classList.remove("hidden");
  $("#umLoginsBody").innerHTML = '<p class="meta">Reading the driver master…</p>';
  $("#umLoginsError").textContent = "";
  $("#umLoginsMake").disabled = true;
  $("#umLoginsMake").textContent = "Create logins";
  let plan;
  try { plan = await api("/api/eee-taxi/drivers/logins/plan"); } catch (e) { $("#umLoginsError").textContent = e.message; return; }
  _um.plan = plan;
  const table = (rows, heads) => `<div class="ed-table-wrap"><table class="data-table"><thead><tr>${heads.map(h => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>`;
  const who = d => `<td><b>${rcEsc(d.name)}</b><span class="hr-sub">${rcEsc(d.truein_id)}</span></td>`;
  $("#umLoginsBody").innerHTML = `<p style="margin:0 0 10px;"><b>${plan.existing}</b> active driver${plan.existing === 1 ? " has" : "s have"} a login already.
      <b>${plan.make.length}</b> will get one now${plan.skipped.length ? `; <b>${plan.skipped.length}</b> cannot yet` : ""}.</p>`
    + (plan.make.length ? table(plan.make.map(d => `<tr>${who(d)}<td>${rcEsc(d.email)}</td><td><code>${rcEsc(d.password)}</code></td></tr>`).join(""), ["Driver", "E-mail", "Password"]) : "")
    + (plan.skipped.length ? `<p class="meta" style="margin:12px 0 6px;">Skipped. Put the missing detail right in Truein and come back, or make the login by hand with + Add User.</p>`
      + table(plan.skipped.map(d => `<tr>${who(d)}<td>${rcEsc(d.email || "–")}</td><td>${rcEsc(d.reason)}</td></tr>`).join(""), ["Driver", "E-mail", "Why not"]) : "");
  $("#umLoginsMake").disabled = !plan.make.length;
  $("#umLoginsMake").textContent = plan.make.length ? `Create ${plan.make.length} login${plan.make.length === 1 ? "" : "s"}` : "Nothing to create";
}
async function umLoginsMake() {
  const plan = _um.plan;
  if (!plan || !plan.make.length) return;
  if (!await ask(`Create ${plan.make.length} driver login${plan.make.length === 1 ? "" : "s"} now? Each driver can then sign in with his e-mail and the password shown.`,
      { title: "Create driver logins", okText: "Create", danger: false })) return;
  $("#umLoginsMake").disabled = true;
  try {
    const result = await api("/api/eee-taxi/drivers/logins", { method: "POST" });
    umLoginsClose();
    usersSay(`${result.made.length} driver login${result.made.length === 1 ? "" : "s"} created.${result.skipped.length ? ` ${result.skipped.length} skipped: open Driver logins… to see why.` : ""}`);
    refreshUsers();
    urRefresh();
  } catch (e) { $("#umLoginsError").textContent = e.message; $("#umLoginsMake").disabled = false; }
}

// ── Rights by page (app/services/eee_rights.py: keep the two lists the same) ─────
// One list for every module, Signing and API among them (the user, 28 Dec 2026: "all module are same no need of bifurcation").
const EEE_PAGES = [
  ["mis.trips", "Operations", "Trip MIS"],   // the Reports have no tick: every office account reads them
  ["ops.debit_credit", "Operations", "Driver Debit Credit"], ["ops.uniform_kit", "Operations", "Uniform & Kit"],
  ["ops.cash_collection", "Operations", "Cash Collection"], ["ops.cash_pending", "Operations", "Cash Pending"],
  ["ops.in_out", "Operations", "IN/OUT"], ["ops.fleet", "Operations", "Fleet"], ["ops.rental", "Operations", "Rental"],
  ["billing.invoices", "Billing", "Invoices"], ["billing.history", "Billing", "Invoice History"],
  ["billing.tally", "Billing", "Tally Export"], ["billing.documents", "Billing", "Documents"],
  ["maint.master", "Maintenance", "Master"], ["maint.challan", "Maintenance", "Challan"], ["maint.debit", "Maintenance", "Maintenance Debit"],
  ["maint.jobs", "Maintenance", "Job cards"],
  ["maint.spares", "Maintenance", "Spares"],
  ["maint.cash", "Maintenance", "Maintenance cash"],   // one tick and no page: whoever has it holds the maintenance cash
  ["hr.salary", "HR", "Salary"], ["hr.attendance", "HR", "Attendance"], ["hr.hiring", "HR", "Driver Hiring"],
  ["masters.rates", "Masters", "Rate cards"], ["masters.clients", "Masters", "Client entities"],
  ["masters.cost_centres", "Masters", "Cost centres"], ["masters.vehicles", "Masters", "Vehicle master"],
  ["masters.drivers", "Masters", "Driver master"], ["masters.attendance", "Masters", "Attendance master"], ["masters.expenses", "Masters", "Expense master"],
  ["accounts.khata", "Accounts", "Khata book"], ["accounts.expenses", "Accounts", "Expense Book"],
  ["accounts.approve", "Accounts", "Approve and pay"],   // one tick and no page: whoever has it is the accounts manager
  ["sign.invoices", "Signing", "Invoice Signing"], ["sign.accounts", "Signing", "Accounts Signing"],
  ["api.verify", "API", "Verification API"], ["api.master", "API", "Verification Master"], ["api.dashboard", "API", "API Dashboard"],
];
const EEE_ONE_TICK = { "accounts.approve": "the accounts manager: approves expenses, pays, sends the money asked for",
  "maint.cash": "holds the maintenance cash: gives the Maintenance Advance, and their cash expenses come out of it" };
const EEE_ACTIONS = [["s", "See"], ["a", "Add"], ["e", "Edit"], ["d", "Delete"]];
let _umRights = {};   // the ticks of the user in the pop-up: what they have beyond their type when they have one
let _umGroups = [];   // the user types (GET /api/auth/groups)
let _ut = { id: null, rights: {} };   // the user type being edited

function umGroupRights() {
  const group = _umGroups.find(g => g.id === $("#umGroup").value);
  return group ? group.rights : {};
}

// One grid for both pop-ups: the user's (ticks from their type are locked) and a user type's.
const RIGHTS_GRIDS = {
  umPermGrid: { get: () => _umRights, set: value => { _umRights = value; }, locked: umGroupRights },
  utGrid: { get: () => _ut.rights, set: value => { _ut.rights = value; }, locked: () => ({}) },
};

function umRightsSummary(u) {
  const rights = u.rights || {}, pages = EEE_PAGES.filter(([key]) => (rights[key] || "").includes("s")).length;
  const changes = EEE_PAGES.filter(([key]) => /[aed]/.test(rights[key] || "")).length;
  const what = !pages ? "no page yet" : `${pages} of ${EEE_PAGES.length} pages, ${changes ? `changes on ${changes}` : "see only"}`;
  if (u.group_name) {
    const more = Object.keys(u.extra || {}).length;
    return `<span class="badge perm" style="text-transform:none;">${rcEsc(u.group_name)}</span>${more ? ` <span class="badge" style="text-transform:none;">+ more on ${more}</span>` : ""} <span class="meta">${what}</span>`;
  }
  return pages ? `<span class="badge" style="text-transform:none;">No type</span> <span class="meta">${what}</span>` : `<span class="meta">None</span>`;
}

function rightsGrid(id) {
  const grid = RIGHTS_GRIDS[id], have = grid.get(), locked = grid.locked();
  const typed = Object.values(locked).some(Boolean) || (id === "umPermGrid" && $("#umGroup").value);
  let group = "";
  const rows = EEE_PAGES.map(([key, grp, label]) => {
    // The module's own line: a tick there is that tick on every page of it.
    const head = grp !== group ? `<tr class="um-grp"><th scope="row">${rcEsc(grp)}</th>${EEE_ACTIONS.map(([act, word]) =>
      `<td><input type="checkbox" data-mod="${rcEsc(grp)}" data-mact="${act}" aria-label="${rcEsc(`All of ${grp}: ${word}`)}" ${onAttr("rightsModule", id)} data-on="change" data-el></td>`).join("")}</tr>` : "";
    group = grp;
    if (EEE_ONE_TICK[key]) {
      const typed = (locked[key] || "").includes("e");
      return `${head}<tr><td>${rcEsc(label)}</td><td colspan="4"><label class="um-one"><input type="checkbox" data-page="${key}" data-act="e" data-one ${typed ? 'checked disabled title="From the user type"' : (have[key] || "").includes("e") ? "checked" : ""} ${onAttr("rightsTick", id)} data-on="change" data-el> ${rcEsc(EEE_ONE_TICK[key])}</label></td></tr>`;
    }
    return `${head}<tr><td>${rcEsc(label)}</td>${EEE_ACTIONS.map(([act, word]) => {
      const fromType = (locked[key] || "").includes(act);
      const state = fromType ? 'checked disabled title="From the user type"' : (have[key] || "").includes(act) ? "checked" : "";
      return `<td><input type="checkbox" data-page="${key}" data-of="${rcEsc(grp)}" data-act="${act}" aria-label="${rcEsc(`${label}: ${word}`)}" ${state} ${onAttr("rightsTick", id)} data-on="change" data-el></td>`;
    }).join("")}</tr>`;
  }).join("");
  const quick = [["s", "See all"], ["sae", "See, add, edit all"], ["saed", "Everything"], ["", "Clear"]].map(([acts, word]) =>
    `<button type="button" class="btn secondary xs" ${onAttr("rightsAll", id, acts)}>${word}</button>`).join("");
  $("#" + id).innerHTML = `<div class="um-rights-tools">Quick set: ${quick}</div>
    <table class="um-rights"><thead><tr><th>Page</th>${EEE_ACTIONS.map(([act, word]) =>
      `<th><button type="button" class="linkish" ${onAttr("rightsColumn", id, act)} title="Tick or untick the whole column">${word}</button></th>`).join("")}</tr></thead>
    <tbody>${rows}</tbody></table>
    <p class="meta">${typed ? "Grey ticks come from the user type and are changed there, for everyone of that type. Tick more here to give this one user extra rights. " : ""}Add, Edit or Delete ticks See too: a page that cannot be seen cannot be changed.</p>`;
  rightsModules(id);
}

// The module lines follow their pages: ticked when every page is, a dash when some are.
function rightsModules(id) {
  $$(`#${id} input[data-mod]`).forEach(box => {
    const pages = [...$$(`#${id} input[data-of="${box.dataset.mod}"][data-act="${box.dataset.mact}"]`)], on = pages.filter(b => b.checked).length;
    box.checked = on === pages.length;
    box.indeterminate = on > 0 && on < pages.length;
    box.disabled = pages.every(b => b.disabled);
  });
}
function rightsModule(id, box) {
  const on = box.checked;   // read before the pages' own ticks move this box
  [...$$(`#${id} input[data-of="${box.dataset.mod}"][data-act="${box.dataset.mact}"]:not(:disabled)`)].forEach(b => { b.checked = on; rightsTick(id, b); });
}

// The ticks that can be changed here (the locked ones belong to the user type).
function rightsRead(id) {
  const rights = {};
  $$(`#${id} input[data-page]:not(:disabled)`).forEach(box => { if (box.checked) rights[box.dataset.page] = (rights[box.dataset.page] || "") + box.dataset.act; });
  return rights;
}

function rightsTick(id, box) {
  if (box.dataset.one !== undefined) { RIGHTS_GRIDS[id].set(rightsRead(id)); return; }
  const row = [...$$(`#${id} input[data-page="${box.dataset.page}"]`)];
  if (box.checked && box.dataset.act !== "s") row.find(b => b.dataset.act === "s").checked = true;
  if (!box.checked && box.dataset.act === "s") row.forEach(b => { if (!b.disabled) b.checked = false; });
  RIGHTS_GRIDS[id].set(rightsRead(id));
  rightsModules(id);
}

function rightsAll(id, acts) {
  // A quick set is of the pages: who approves money is ticked by itself.
  const kept = rightsRead(id);
  RIGHTS_GRIDS[id].set(Object.fromEntries(EEE_PAGES.map(([key]) => [key, EEE_ONE_TICK[key] ? kept[key] || "" : acts])));
  rightsGrid(id);
}

function rightsColumn(id, act) {
  const boxes = [...$$(`#${id} input[data-act="${act}"]:not(:disabled):not([data-one])`)];
  const on = !boxes.every(b => b.checked);
  boxes.forEach(b => { b.checked = on; rightsTick(id, b); });
}

// The user's type: its rights show as locked ticks, and the user's own ticks stay on top of them.
const UM_ADMIN_TYPE = "__admin__";   // Admin is offered with the user types; it is the user's role underneath
function umGroupOptions() {
  const select = $("#umGroup"), was = select.value;
  select.innerHTML = `<option value="">No type: only the ticks below</option>` +
    `<option value="${UM_ADMIN_TYPE}">Admin</option>` +
    _umGroups.map(g => `<option value="${rcEsc(g.id)}">${rcEsc(g.name)}</option>`).join("");
  select.value = was === UM_ADMIN_TYPE || _umGroups.some(g => g.id === was) ? was : "";
}
function umGroupChange() {
  const value = $("#umGroup").value, group = _umGroups.find(g => g.id === value), adding = !$("#userModalId").value;
  const grid = $("#umPermGrid"), note = text => { grid.innerHTML = `<p class="meta" style="margin:0;">${text}</p>`; };
  $("#umGroupNote").textContent = value === UM_ADMIN_TYPE ? "Every right on every page, with the Users and User Rights screens."
    : group ? (group.note || "") : "This user has only the pages ticked below.";
  const driver = umIsDriverType();
  $("#umDriverRow").classList.toggle("hidden", !(driver && adding));
  if (driver && adding) umDriverList();
  if (driver) return note(`A driver's login has no page rights: he sees his own pages only.${adding ? " Pick the driver above." : ""}`);
  if (value === UM_ADMIN_TYPE) return note("An admin needs no ticks.");
  rightsGrid("umPermGrid");
}
// A driver's own login from the Users page (the user, 15 Dec 2026: "why from the Driver master?"): the Driver type
// asks which driver of the master, fills his e-mail, and is made through the Driver master's login route.
let _umDrivers = null;   // read once a sign-in and again each time the Users page is read, so a driver new in the master is offered
function umSignedOut() { _umDrivers = null; }
function umIsDriverType() {
  const group = _umGroups.find(g => g.id === $("#umGroup").value);
  return !!group && group.name.trim().toLowerCase() === "driver";
}
async function umDriverList() {
  if (!_umDrivers) {
    try { _umDrivers = (await api("/api/eee-taxi/drivers")).rows.filter(d => d.truein_id); } catch (e) { $("#userModalError").textContent = e.message; return; }
  }
  driverPick($("#umDriver"), { drivers: () => _umDrivers.map(d => ({ id: d.truein_id, name: d.name, mobile: d.mobile, active: d.status !== "Deactive", row: d })),
    label: d => `${d.name} (${d.id})` });
  $("#umDriver").onchange = async () => {
    const picked = driverPicked($("#umDriver"));
    if (!picked) return;
    $("#umEmail").value = picked.row.email || "";
    $("#umFullName").value = picked.row.name;
    // The password is this driver's: one filled in for the driver picked before does not stay in the box.
    if ($("#umPassword").value === _umFilledPassword) $("#umPassword").value = "";
    // The password by the rule (the user, 15 Dec 2026), and whether he has a login already.
    try {
      const login = await api(`/api/eee-taxi/drivers/${encodeURIComponent(picked.row.driver_id)}/login`);
      const now = driverPicked($("#umDriver"));
      if (!now || now.id !== picked.id) return;   // another driver was picked while this one was being read
      if (login.exists) $("#umEmail").value = login.email;
      if (login.exists) $("#umPassword").value = login.password || "";
      else if (login.suggested && !$("#umPassword").value) $("#umPassword").value = login.suggested;
      _umFilledPassword = $("#umPassword").value;
      $("#umPwdHint").textContent = login.suggested ? `(by the rule: ${login.suggested})` : "(no date of birth in Truein: type one)";
      $("#umPwdHint").style.display = "";
      $("#userModalError").textContent = login.exists ? `${picked.name} has a login already (${login.email}). Save changes its e-mail and password.` : "";
    } catch (e) { $("#userModalError").textContent = e.message; }
  };
}

// ── User Rights: the user type master and each user's rights (app/services/eee_user_groups.py) ──
function utRightsText(rights) {
  const pages = EEE_PAGES.filter(([key]) => rights[key]).length, changes = EEE_PAGES.filter(([key]) => /[aed]/.test(rights[key] || "")).length;
  return pages ? `${pages} of ${EEE_PAGES.length} pages, ${changes ? `changes on ${changes}` : "see only"}` : "no page yet";
}
function urSay(text, retry = null) { appSay(text, { tone: retry ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }
const UR_ACTS = { s: "See", a: "Add", e: "Edit", d: "Delete" };
let _urUsers = [];
const UT_COLUMNS = [
  { key: "name", name: "User type", card: "main", cell: g => `<b>${rcEsc(g.name)}</b><span class="hr-sub">${rcEsc(g.note || "")}</span>`, cardCell: g => rcEsc(g.name) },
  { key: "rights", name: "Rights", card: "meta", cell: g => (g.id ? utRightsText(g.rights) : "Everything") },
  { key: "users", name: "Users", number: true, card: "side", cell: g => fmtNum(g.users) },
];
// What a user has beyond the type, a badge a page.
function urMore(u) {
  return Object.entries(u.group_id ? (u.extra || {}) : {}).map(([key, acts]) => {
    const page = EEE_PAGES.find(([k]) => k === key);
    return page ? `<span class="badge plain">${rcEsc(page[2])}: ${[...acts].map(a => UR_ACTS[a]).join(", ")}</span>` : "";
  }).join(" ");
}
const UR_COLUMNS = [
  { key: "user", name: "User", card: "main", cell: u => `<b>${rcEsc(u.full_name || u.email.split("@")[0])}</b><span class="hr-sub">${rcEsc(u.email)}${u.is_active ? "" : " (switched off)"}</span>` },
  { key: "type", name: "User type", card: "side", cardCell: u => rcEsc(umTypeText(u)),
    cell: u => (u.role === "admin" ? `<span class="badge admin">${umTypeText(u)}</span>` : u.group_name ? `<span class="badge perm plain">${rcEsc(u.group_name)}</span>`
      : `<span class="badge plain">No type</span> <span class="meta">${utRightsText(u.rights || {})}</span>`) },
  { key: "more", name: "More than the type", card: "line", cell: u => urMore(u) || '<span class="meta">–</span>', cardCell: urMore },
];
async function urLoad() {
  try {
    const [groups, users] = await Promise.all([api("/api/auth/groups"), api("/api/auth/users")]);
    _umGroups = groups;
    _urUsers = users;
  } catch (e) { urSay("Could not load the users and their rights: " + e.message, () => urLoad()); return; }
  const admins = _urUsers.filter(u => u.role === "admin").length;
  // Admin is a role and not a type kept here: it stands first and cannot be changed.
  const types = [{ id: "", name: "Admin", note: "Every right on every page, with the Users and User Rights screens. Fixed: it cannot be changed.", users: admins }, ..._umGroups];
  $("#urSub").textContent = `${fmtNum(types.length)} user types · ${fmtNum(_urUsers.length)} users`;
  pgRender({ body: "#utBody", head: "#utHead", table: "#utRows", list: "#utList", columns: UT_COLUMNS, key: g => g.id, rows: () => types, empty: "No user type.",
    acts: g => (!g.id ? '<span class="meta">Fixed</span>' : pgAct("Edit rights", onAttr("utEdit", g.id), "", `of ${g.name}`)
      + pgAct("Delete", onAttr("utRemove", g.id) + (g.users ? ' disabled title="Users are of this type: move them to another type first"' : ""), "del", g.name)) });
  if (_urPick === null) _urPick = urFirstPick();
  urDraw();
}

// Which user type the list starts on. The drivers are over a hundred and all alike, so the page opens on the
// people whose rights are actually kept here; Dispatcher is the user's choice (15 Dec 2026). One tap changes it.
const UR_FIRST_PICK = "Dispatcher";
let _urPick = null;
function urTypeOf(user) { return user.role === "admin" ? "admin" : user.group_id ? `g:${user.group_id}` : "none"; }
function urFirstPick() {
  const wanted = _umGroups.find(g => g.name.trim().toLowerCase() === UR_FIRST_PICK.toLowerCase());
  if (wanted && _urUsers.some(u => urTypeOf(u) === `g:${wanted.id}`)) return `g:${wanted.id}`;
  return "all";
}
function urPick(key) { _urPick = key; urDraw(); }

function urDraw() {
  const search = ($("#urSearch").value || "").trim().toLowerCase();
  const count = key => _urUsers.filter(u => urTypeOf(u) === key).length;
  const chips = [["all", "All users", _urUsers.length], ["admin", "Admin", count("admin")],
    ..._umGroups.map(g => [`g:${g.id}`, g.name, count(`g:${g.id}`)]), ["none", "No type", count("none")]];
  pgChips("#urChips", chips.filter(([key, , n]) => n || key === _urPick || key === "all").map(([key, label, n]) => ({ key, label, count: n })), _urPick, urPick);
  // A search looks through everyone: a name is quicker to type than hunting for the right type first.
  pgRender({ body: "#urBody", head: "#urHead", table: "#urUsers", list: "#urList", count: "#urCount", noun: "users", columns: UR_COLUMNS, size: 50, scope: `${_urPick}|${search}`,
    key: u => u.id, total: () => _urUsers.length, rowClass: u => (u.is_active ? "" : "um-off"),
    rows: () => _urUsers.filter(u => (search ? `${u.full_name || ""} ${u.email}`.toLowerCase().includes(search) : _urPick === "all" || urTypeOf(u) === _urPick)),
    empty: _urUsers.length ? "Nobody here. Try another user type, or search a name." : "No user yet. Add one on the Users page.",
    acts: u => pgAct("Edit", onAttr("urEditUser", u.id), "", `the rights of ${u.full_name || u.email}`) });
}
function urEditUser(id) {
  const user = _urUsers.find(u => u.id === id);
  if (user) openEditUserModal(user);
}
function urRefresh() { if ($("#pane-user-rights").classList.contains("active")) urLoad(); }

function utClose() { $("#utModal").classList.add("hidden"); }
function utEdit(id) {
  const group = _umGroups.find(g => g.id === id);
  _ut = { id: group ? group.id : null, rights: { ...(group ? group.rights : {}) } };
  $("#utEditTitle").textContent = group ? `User type: ${group.name}` : "New user type";
  $("#utName").value = group ? group.name : "";
  $("#utNote").value = group ? group.note : "";
  $("#utUsers").textContent = group && group.users ? `${group.users} user${group.users === 1 ? " is" : "s are"} of this type: a change here reaches ${group.users === 1 ? "them" : "all of them"} at once.`
    : "Tick what a user of this type may see, add, edit and delete.";
  $("#utMessage").textContent = "";
  rightsGrid("utGrid");
  $("#utModal").classList.remove("hidden");
  $("#utName").focus();
}
async function utSave() {
  const name = $("#utName").value.trim();
  if (name.length < 2) { $("#utMessage").textContent = "Give the user type a name."; return; }
  $("#utSave").disabled = true;
  try {
    await api(_ut.id ? `/api/auth/groups/${_ut.id}` : "/api/auth/groups", { method: _ut.id ? "PUT" : "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, note: $("#utNote").value.trim() || null, rights: rightsRead("utGrid") }) });
    utClose();
    urSay(`The user type ${name} is saved.`);
    await urLoad();
  } catch (e) { $("#utMessage").textContent = e.message; }
  finally { $("#utSave").disabled = false; }
}
async function utRemove(id) {
  const group = _umGroups.find(g => g.id === id);
  if (!group) return;
  if (!await ask(`Delete the user type ${group.name}?`, { title: "Delete user type", okText: "Delete", danger: true })) return;
  try { await api(`/api/auth/groups/${id}`, { method: "DELETE" }); urSay(`The user type ${group.name} is deleted.`); await urLoad(); }
  catch (e) { urSay(e.message); }
}

// Any user changes their own password (a new user replaces the temporary one an admin gave).
function pwOpen() {
  ["#pwCurrent", "#pwNew", "#pwAgain"].forEach(id => { $(id).value = ""; });
  $("#pwMessage").textContent = "";
  $("#pwModal").classList.remove("hidden");
  $("#pwCurrent").focus();
}
function pwClose() { $("#pwModal").classList.add("hidden"); }
async function pwSave() {
  const current = $("#pwCurrent").value, next = $("#pwNew").value;
  const say = text => { $("#pwMessage").textContent = text; };
  if (!current) return say("Type your current password.");
  if (next.length < 8) return say("The new password needs at least 8 characters.");
  if (next !== $("#pwAgain").value) return say("The two new passwords are not the same.");
  $("#pwSave").disabled = true;
  try {
    await api("/api/auth/me/password", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_password: current, new_password: next }) });
    pwClose();
    appSay("Your password is changed. Use the new one next time you sign in.", { tone: "ok" });
  } catch (e) { say(e.message); }
  finally { $("#pwSave").disabled = false; }
}

// What the last save did, above the user list: a pop-up that just closes leaves the admin guessing.
function usersSay(text, retry = null) { appSay(text, { tone: retry ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }

let _umFilledPassword = "";  // the password the Add User form filled in for the driver picked, so the next driver picked does not keep it
let _umSavedPassword = "";   // a driver's password as the Edit pop-up opened: the box holds it, and it is sent only when changed

function umShowPassword(show) {
  $("#umShowPwd").checked = show;
  $("#umPassword").type = show ? "text" : "password";
}

function openCreateUserModal() {
  umShowPassword(true);
  $("#userModalId").value = "";
  $("#userModalTitle").textContent = "Add User";
  $("#userModalSub").textContent = "Pick a user type, or tick what this user may see, add, edit and delete.";
  $("#umEmail").value = ""; $("#umEmail").disabled = false;
  $("#umFullName").value = "";
  _umSavedPassword = "";
  $("#umPassword").value = "";
  $("#umPassword").placeholder = "Type a password";
  $("#umPwdHint").style.display = "none";
  $("#umPwdHint").textContent = "(leave blank to keep)";
  $("#umPwdLine").textContent = ""; $("#umPwdLine").style.display = "none";
  _umRights = {};
  umGroupOptions();
  $("#umGroup").value = "";
  driverPickSet($("#umDriver"), null);   // the box and the driver it holds: emptying the words alone kept the driver picked last time
  _umFilledPassword = "";
  umGroupChange();
  $("#userModalError").textContent = "";
  $("#userModal").classList.remove("hidden");
}

function openEditUserModal(u) {
  umShowPassword(true);
  $("#userModalId").value = u.id;
  $("#userModalTitle").textContent = "Edit User";
  $("#userModalSub").textContent = "The type, the ticks, the name or the password.";
  $("#umEmail").value = u.email; $("#umEmail").disabled = true;
  $("#umFullName").value = u.full_name || "";
  // The saved password is stored scrambled and cannot be shown: the box is empty, and says so (it used to show dots).
  // A driver's password is kept readable (the user, 15 Dec 2026) and is shown in the box itself, in full: as a grey
  // placeholder it was clipped by the box's width ("DAL@050" for DAL@050198). It is sent only when changed.
  _umSavedPassword = u.driver_id ? (u.driver_password || "") : "";
  $("#umPassword").value = _umSavedPassword;
  $("#umPassword").placeholder = u.driver_id ? "Driver's password is not kept" : "Saved one is hidden";
  $("#umPwdHint").textContent = u.driver_id ? "(the driver's password; change it here)" : "(leave blank to keep)";
  $("#umPwdHint").style.display = "";
  $("#umPwdLine").textContent = u.driver_id && u.driver_password ? `Driver's password: ${u.driver_password}` : "";
  $("#umPwdLine").style.display = u.driver_id && u.driver_password ? "" : "none";
  // Of a type: the ticks beyond it. Of none: all the user's rights (the old ticks too, turned into ticks by page).
  // An admin has no ticks of their own: made a user of a type, they start with the type's alone.
  _umRights = u.role === "admin" ? {} : { ...((u.group_id ? u.extra : u.rights) || {}) };
  umGroupOptions();
  $("#umGroup").value = u.role === "admin" ? UM_ADMIN_TYPE : u.group_id || "";
  umGroupChange();
  $("#userModalError").textContent = "";
  $("#userModal").classList.remove("hidden");
}

function closeUserModal() { $("#userModal").classList.add("hidden"); }

async function saveUserModal() {
  const id = $("#userModalId").value;
  const isEdit = !!id;
  const email = $("#umEmail").value.trim();
  const fullName = $("#umFullName").value.trim();
  // A driver's password opens shown in the box: left as it is, nothing is sent and it is kept.
  const password = isEdit && $("#umPassword").value === _umSavedPassword ? "" : $("#umPassword").value;
  const groupId = $("#umGroup").value, admin = groupId === UM_ADMIN_TYPE;
  if (!isEdit && umIsDriverType()) {   // a driver's login: through the Driver master's route
    const picked = driverPicked($("#umDriver"));
    $("#userModalError").textContent = "";
    if (!picked) { $("#userModalError").textContent = "Pick the driver from the list."; return; }
    if (!email) { $("#userModalError").textContent = "Email is required."; return; }
    if (password.length < 6) { $("#userModalError").textContent = "The password needs 6 or more characters."; return; }
    try {
      await api(`/api/eee-taxi/drivers/${encodeURIComponent(picked.row.driver_id)}/login`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password, is_active: true }) });
      closeUserModal();
      usersSay(`Driver login of ${picked.name} is created: ${email}. Password: ${password}`);
      refreshUsers();
      urRefresh();
    } catch (e) { $("#userModalError").textContent = e.message; }
    return;
  }
  const rights = admin ? {} : rightsRead("umPermGrid");
  $("#userModalError").textContent = "";
  if (!admin && !groupId && !Object.keys(rights).length) { $("#userModalError").textContent = "Choose a user type, or tick See on at least one page."; return; }
  const body = { full_name: fullName || null, ...(admin ? { role: "admin" } : { role: "user", rights, group_id: groupId }) };
  const send = (path, method) => api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  try {
    if (isEdit) {
      if (password) body.password = password;
      await send(`/api/auth/users/${id}`, "PATCH");
    } else {
      if (!email) { $("#userModalError").textContent = "Email is required."; return; }
      if (!password) { $("#userModalError").textContent = "Password is required."; return; }
      Object.assign(body, { email, password });
      await send("/api/auth/register", "POST");
    }
    closeUserModal();
    // The password is repeated exactly as it was sent, so the admin can read it or copy it for the user.
    usersSay(!isEdit ? `User ${email} is created. Password saved: ${password}`
      : password ? `Saved. New password of ${email}: ${password}`
      : `Saved. The password of ${email} was not changed.`);
    refreshUsers();
    urRefresh();
  } catch(e) { $("#userModalError").textContent = e.message; }
}

async function toggleUserActive(id, active) {
  try {
    await api(`/api/auth/users/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ is_active: active }) });
    refreshUsers();
  } catch(e) { appSay("Could not change the user: " + e.message, { tone: "err" }); }
}

async function deleteUser(id, email) {
  if (!await ask(`Delete user "${email}"? This cannot be undone.`, { title: "Delete user", okText: "Delete", danger: true })) return;
  try { await api(`/api/auth/users/${id}`, { method: "DELETE" }); refreshUsers(); }
  catch(e) { appSay("Could not delete the user: " + e.message, { tone: "err" }); }
}
