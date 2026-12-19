// EEE-Taxi -> Accounts -> Khata book: the cash in hand (app/services/eee_taxi_khata.py; the user, 15 Dec 2026).
// An opening balance set by an admin, then every rupee in and out with a running balance. A security deposit
// saved on the Driver master comes in by itself and its refund goes out; those lines are locked here.
// Uses $, $$, api, authHeaders, isAdmin, eeeCan, hrEsc, hrMoney, dcToday, dcDayText, dcShrink, DC_MAX_BYTES,
// driverPick, driverPicked, driverPickSync (eee_driver_pick.js), filterTable is not used: the list is small.
const KH_API = "/api/eee-taxi/khata";
const _kh = { body: null, started: false, editing: null, kind: "in", file: null };

function khSay(text, ok = false) {
  const box = $("#khMessage");
  box.textContent = text;
  box.className = ok ? "ok" : "";
}

function khInit() {
  if (!_kh.started) {
    _kh.started = true;
    document.addEventListener("keydown", event => {
      if (event.key === "Escape" && (!$("#khModal").classList.contains("hidden") || !$("#khOpeningModal").classList.contains("hidden"))) khClose();
    });
  }
  khLoad();
}

async function khLoad() {
  $("#khPane").classList.add("mis-loading");
  const month = $("#khMonth").value, branch = $("#khBranch").value;
  try {
    const body = await api(`${KH_API}?month=${encodeURIComponent(month)}&branch=${encodeURIComponent(branch)}`);
    _kh.body = body;
    khFillLists();
    khRender();
    khSay("");
  } catch (error) { khSay(error.message); }
  finally { $("#khPane").classList.remove("mis-loading"); }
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
  $("#khOpeningBtn").classList.toggle("hidden", !isAdmin());
  // Nothing can be entered before the opening balance (the service refuses it), so until the khata is
  // started the page's one button is what starts it rather than nothing at all.
  const started = !!body.opening, button = $("#khAddBtn");
  const canAdd = eeeCan("accounts.khata", "a") && started;
  button.textContent = started ? "+ Add line" : "Set opening balance";
  button.onclick = () => (started ? khOpen("") : khOpeningOpen());
  button.classList.toggle("hidden", started ? !canAdd : !isAdmin());
}

function khMonthText(month) {   // "2026-12" -> "December 2026"
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1, 1)).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
}

function khRender() {
  const body = _kh.body;
  if (!body) return;
  const kind = $("#khKind").value, q = $("#khSearch").value.trim().toLowerCase();
  const rows = body.rows.filter(row => (!kind || row.kind === kind)
    && (!q || [row.category, row.driver_name, row.driver_id, row.vehicle_no, row.remarks, row.branch, row.entered_by].some(text => (text || "").toLowerCase().includes(q))));
  const canEdit = eeeCan("accounts.khata", "e");
  $("#khRows").innerHTML = rows.map(row => `<tr${row.locked ? ' class="kh-locked"' : ""}>
      <td class="ch-when">${hrEsc(dcDayText(row.entry_date))}</td>
      <td><span class="hr-pill ${row.kind === "in" ? "earned" : "missed"}">${row.kind === "in" ? "In" : "Out"}</span></td>
      <td><b>${hrEsc(row.category)}</b>${row.locked ? '<span class="hr-sub">Posted by the app</span>' : ""}</td>
      <td class="num dc-credit">${row.kind === "in" ? hrMoney(row.amount) : ""}</td>
      <td class="num dc-debit">${row.kind === "out" ? hrMoney(row.amount) : ""}</td>
      <td class="num"><b>${hrMoney(row.balance)}</b></td>
      <td>${hrEsc(row.branch || "")}</td>
      <td>${row.driver_name ? `<b>${hrEsc(row.driver_name)}</b><span class="hr-sub">${hrEsc(row.driver_id)}</span>` : ""}</td>
      <td>${hrEsc(row.vehicle_no || "")}</td>
      <td class="dc-remarks">${hrEsc(row.remarks || "")}</td>
      <td>${row.has_proof ? `<button type="button" class="ch-quick" onclick="khProof('${row.id}', this)">Open</button>` : '<span class="ch-no">–</span>'}</td>
      <td><span class="hr-sub">${hrEsc(row.entered_by || "")}</span></td>
      <td>${canEdit && !row.locked ? `<button type="button" class="btn secondary xs" onclick="khOpen('${row.kind}', '${row.id}')">Edit</button>` : ""}</td>
    </tr>`).join("") || `<tr><td colspan="13" class="hr-empty">${body.opening ? "No line matches." : "Set the opening balance to start the khata."}</td></tr>`;
  $("#khCount").textContent = `${rows.length.toLocaleString("en-IN")} line${rows.length === 1 ? "" : "s"}`;
  const t = body.totals, top = t.by_category.slice(0, 3).map(([name, amount]) => `${name} ${hrMoney(amount)}`).join(" · ");
  pgCards("#khCards", [
    { key: "balance", tone: "lead", label: "Cash in hand now", value: hrMoney(body.balance),
      note: body.opening ? `Started ${dcDayText(body.opening.entry_date)} with ${hrMoney(body.opening.amount)}` : "No opening balance yet" },
    { key: "in", label: `In, ${khMonthText(body.month)}`, value: hrMoney(t.in), note: "Deposits, cash in, rent and other income" },
    { key: "out", label: `Out, ${khMonthText(body.month)}`, value: hrMoney(t.out), note: top || "No expense this month" },
    { key: "lines", label: "Lines this month", value: String(t.entries), note: "In and out together" },
  ]);
  $("#khSub").textContent = body.opening
    ? `${hrMoney(body.balance)} in hand · ${t.entries} line${t.entries === 1 ? "" : "s"} in ${khMonthText(body.month)}`
    : "No opening balance yet: set it from the ... menu to start the khata";
  // A phone reads the book as cards: the day and what for, the amount, and the running balance under it.
  $("#khList").innerHTML = rows.map(row => pgRow({
    key: row.id,
    main: `${hrEsc(row.category)}`,
    meta: `${hrEsc(dcDayText(row.entry_date))}${row.branch ? " · " + hrEsc(row.branch) : ""}${row.driver_name ? " · " + hrEsc(row.driver_name) : ""}`,
    side: `<span class="${row.kind === "in" ? "dc-credit" : "dc-debit"}">${row.kind === "in" ? "+" : "−"}${hrMoney(row.amount)}</span>`,
    sideNote: `Balance ${hrMoney(row.balance)}`,
    acts: canEdit && !row.locked ? `<button type="button" class="btn secondary xs" onclick="khOpen('${row.kind}', '${row.id}')">Edit</button>` : "",
  })).join("") || `<div class="hr-empty">${body.opening ? "No line matches." : "Set the opening balance to start the khata."}</div>`;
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
  $("#khDelete").classList.toggle("hidden", !row || !eeeCan("accounts.khata", "d"));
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
    driver_id: driver ? driver.id : "", vehicle_no: $("#khVehicle").value, remarks: $("#khRemarks").value };
}

async function khSave() {
  const button = $("#khSaveBtn");
  try {
    const data = khData();
    button.disabled = true;
    const row = _kh.editing;
    const saved = await api(row ? `${KH_API}/${row.id}` : KH_API, { method: row ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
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
  if (!row || !window.confirm(`Remove this line of ${hrMoney(row.amount)} (${row.category})? This cannot be undone.`)) return;
  try {
    await api(`${KH_API}/${row.id}`, { method: "DELETE" });
    khClose();
    await khLoad();
    khSay("Line removed.", true);
  } catch (error) { $("#khFormMessage").textContent = error.message; }
}

// ---- the opening balance (an admin) ----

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
    await api(`${KH_API}/opening`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ amount, on }) });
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
    const response = await fetch(`${KH_API}/${id}/proof?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the bill. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); khSay(error.message); }
  finally { button.disabled = false; }
}
