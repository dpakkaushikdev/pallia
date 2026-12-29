// EEE-Taxi -> Operations -> Rental (the user, 29 Dec 2026): a driver on the rental model takes a cab against a security
// deposit and pays a daily rent (1,500) through Cash Collection's Daily Rental. Drivers: who is on rental, his deposit
// (amount, day, cash or online, its proof, who entered it) and his cab, one cab to one rental driver. Report: for a
// period, the rent due against what was handed in, the km his cab ran, what he earned on trips and its repairs.
// The record is app/services/eee_taxi_rental.py's, the same the Driver master's details show. Prefix rn.
const RN_API = "/api/eee-taxi/rental";
const RN_PAGE = "ops.rental";
const _rn = { page: null, report: null, wired: false, chip: "all" };
const _rnRows = { filters: {} };
const _rnRep = { filters: {} };

function rnCan(act) { return eeeCan(RN_PAGE, act); }
function rnSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function rnRs(value) { return fmtMoney(value || 0, { places: 0 }); }

const RN_COLUMNS = [
  { key: "name", values: d => [d.name], name: "Driver", card: "main", cell: d => `${driverFace(d.name, d.photo, "sm")} <b>${esc(d.name)}</b>${d.status === "Deactive" ? ' <span class="pg-pill bad">Deactive</span>' : ""}` },
  { key: "truein_id", values: d => [d.truein_id], name: "Truein ID", card: "meta", cell: d => esc(d.truein_id) },
  { key: "vehicle_no", values: d => [d.vehicle_no], name: "Cab", card: "side", cell: d => (d.vehicle_no ? `<b>${esc(d.vehicle_no)}</b>` : '<span class="meta">No cab</span>') },
  { key: "assigned_on", values: d => [d.assigned_on || ""], text: v => dayText(v), name: "Since", card: "meta", cell: d => (d.assigned_on ? dayText(d.assigned_on) : "–") },
  { key: "deposit_amount", values: d => [d.deposit_amount], money: true, name: "Deposit", number: true, card: "line", foot: "sum",
    cell: d => (d.deposit_amount ? `${rnRs(d.deposit_amount)}${d.deposit_mode ? ` · ${esc(d.deposit_mode)}` : ""}` : '<span class="pg-pill warn">Not paid</span>'),
    cardCell: d => (d.deposit_amount ? `Deposit ${rnRs(d.deposit_amount)}${d.deposit_mode ? ` · ${esc(d.deposit_mode)}` : ""}` : "No deposit yet") },
  { key: "deposit_paid_on", values: d => [d.deposit_paid_on || ""], text: v => dayText(v), name: "Paid on", card: "meta", cell: d => (d.deposit_paid_on ? dayText(d.deposit_paid_on) : "–") },
  { key: "deposit_by", values: d => [d.deposit_by], name: "Entered by", cell: d => esc(d.deposit_by || "–") },
  { key: "proof", values: d => [d.has_proof ? "Attached" : "None"], name: "Proof", plain: true,
    cell: d => (d.has_proof ? `<button type="button" class="btn secondary sm" ${onAttr("rnProof", d.driver_id)} data-stop>Open</button>` : (d.deposit_amount ? '<span class="pg-pill warn">None</span>' : "–")) },
  { key: "held", values: d => [d.held], money: true, name: "Held", number: true, foot: "sum", cell: d => rnRs(d.held) },
  { key: "daily_rent", values: d => [d.daily_rent], money: true, name: "Daily rent", number: true, card: "note", cell: d => rnRs(d.daily_rent), cardCell: d => `Rent ${rnRs(d.daily_rent)} a day` },
];

const RN_REPORT_COLUMNS = [
  { key: "name", values: r => [r.name], name: "Driver", card: "main", cell: r => `<b>${esc(r.name)}</b>` },
  { key: "truein_id", values: r => [r.truein_id], name: "Truein ID", card: "meta", cell: r => esc(r.truein_id) },
  { key: "cabs", values: r => (r.cabs.length ? r.cabs : [""]), name: "Cab", card: "meta", cell: r => esc(r.cabs.join(", ") || "–") },
  { key: "days", values: r => [r.days], name: "Days with a cab", number: true, foot: "sum", cell: r => fmtNum(r.days) },
  { key: "rent_due", values: r => [r.rent_due], money: true, name: "Rent due", number: true, foot: "sum", cell: r => rnRs(r.rent_due) },
  { key: "rent_paid", values: r => [r.rent_paid], money: true, name: "Rent collected", number: true, foot: "sum", card: "side", cell: r => rnRs(r.rent_paid), cardCell: r => `${rnRs(r.rent_paid)} collected` },
  { key: "rent_short", values: r => [r.rent_short], money: true, name: "Short", number: true, foot: "sum", card: "line",
    cell: r => (r.rent_short > 0 ? `<b class="text-err">${rnRs(r.rent_short)}</b>` : rnRs(r.rent_short)),
    cardCell: r => `Due ${rnRs(r.rent_due)} · ${r.rent_short > 0 ? `short ${rnRs(r.rent_short)}` : "paid up"}` },
  { key: "km", values: r => [r.km], name: "Km", number: true, foot: "sum", card: "note", cell: r => fmtNum(Math.round(r.km)),
    cardCell: r => `${fmtNum(Math.round(r.km))} km · earned ${rnRs(r.revenue)} on ${fmtNum(r.trips)} trips` },
  { key: "trips", values: r => [r.trips], name: "Trips", number: true, foot: "sum", cell: r => fmtNum(r.trips) },
  { key: "revenue", values: r => [r.revenue], money: true, name: "His revenue", number: true, foot: "sum", cell: r => rnRs(r.revenue) },
  { key: "jobs", values: r => [r.jobs], name: "Job cards", number: true, foot: "sum", cell: r => fmtNum(r.jobs) },
  { key: "job_cost", values: r => [r.job_cost], money: true, name: "Repair cost", number: true, foot: "sum", cell: r => rnRs(r.job_cost) },
  { key: "maint_debits", values: r => [r.maint_debits], money: true, name: "Maintenance debits", number: true, foot: "sum", cell: r => rnRs(r.maint_debits) },
];

function rnInit() {
  $("#rnAdd").classList.toggle("hidden", !rnCan("a"));
  if (!_rn.wired) {
    _rn.wired = true;
    pgBand("#rnBand", { boxes: ["#rnFrom", "#rnTo"], quick: ["month", "last"], load: rnReport, shown: () => _rn.report && [_rn.report.date_from, _rn.report.date_to] });
    pgBandSet("#rnBand", PG_QUICK.month[1](istToday()));
    filterTable({ name: "rnRows", state: _rnRows, columns: RN_COLUMNS, searched: rnShown, render: rnRender, head: "#rnHead", clear: "#rnClear", search: "#rnSearch", ready: () => !!_rn.page });
    filterTable({ name: "rnRep", state: _rnRep, columns: RN_REPORT_COLUMNS, searched: rnRepShown, render: rnReportRender, head: "#rnRepHead", clear: "#rnRepClear", search: "#rnRepSearch", ready: () => !!_rn.report });
    filterListen();
    pgTabs({ key: "rn", nav: "#rnTabs", views: { drivers: "#rnDrivers", report: "#rnReport" }, labels: { drivers: "Drivers", report: "Report" }, start: "drivers",
      on: view => { if (view === "report" && !_rn.report) rnReport(); } });
  }
  rnLoad();
}
async function rnLoad() {
  try { _rn.page = await api(RN_API, { wait: "Getting the rental drivers…" }); }
  catch (error) { rnSay("Could not load the rental drivers: " + error.message, false, () => rnLoad()); return; }
  rnRender();
}
function rnChip(chip) { _rn.chip = chip; rnRender(); }
function rnShown() {
  if (!_rn.page) return [];
  const q = $("#rnSearch").value.trim().toLowerCase();
  return _rn.page.drivers.filter(d => (_rn.chip === "all" || (_rn.chip === "on" ? d.vehicle_no : _rn.chip === "free" ? !d.vehicle_no : _rn.chip === "proof" ? d.deposit_amount && !d.has_proof : !d.deposit_amount))
    && (!q || `${d.name} ${d.truein_id} ${d.vehicle_no || ""} ${d.mobile || ""}`.toLowerCase().includes(q)));
}
function rnRender() {
  if (!_rn.page) return;
  const all = _rn.page.drivers, withCab = all.filter(d => d.vehicle_no), held = all.reduce((sum, d) => sum + (d.held || 0), 0);
  const free = _rn.page.cabs.filter(c => !c.with).length;
  $("#rnSub").textContent = `${withCab.length} of ${all.length} rental drivers have a cab`;
  pgCards("#rnCards", [
    { key: "on", label: "With a cab", value: fmtNum(withCab.length), line: `${rnRs(withCab.reduce((s, d) => s + (d.daily_rent || 0), 0))} rent a day`, tone: "lead", on: _rn.chip === "on", onClick: () => rnChip(_rn.chip === "on" ? "all" : "on") },
    { key: "free", label: "No cab", value: fmtNum(all.length - withCab.length), on: _rn.chip === "free", onClick: () => rnChip(_rn.chip === "free" ? "all" : "free") },
    { key: "unpaid", label: "No deposit", value: fmtNum(all.filter(d => !d.deposit_amount).length), tone: all.some(d => !d.deposit_amount) ? "warn" : "", on: _rn.chip === "unpaid", onClick: () => rnChip(_rn.chip === "unpaid" ? "all" : "unpaid") },
    { key: "proof", label: "Deposit without proof", value: fmtNum(all.filter(d => d.deposit_amount && !d.has_proof).length), on: _rn.chip === "proof", onClick: () => rnChip(_rn.chip === "proof" ? "all" : "proof") },
    { key: "held", label: "Deposits held", value: rnRs(held) },
    { key: "cabs", label: "Cabs not on rental", value: fmtNum(free), line: `of ${fmtNum(_rn.page.cabs.length)}` },
  ]);
  pgRender({ name: "rnRows", body: "#rnBody", table: "#rnRows", list: "#rnList", count: "#rnCount", foot: "#rnFoot", noun: "rental drivers",
    rows: rnShown, total: () => all.length, key: d => d.driver_id,
    empty: all.length ? "No rental driver matches." : "No Daily Rental driver yet. A driver is on rental when his department in Truein is Daily Rental.",
    acts: rnCan("e") || rnCan("a") ? d => pgAct("Edit", onAttr("rnForm", d.driver_id), "go", d.name) : null, click: d => rnCan("e") || rnCan("a") ? rnForm(d.driver_id) : null });
  facesWatch($("#rnDrivers"));
}

// Add (no driver yet: the list of Daily Rental drivers without a deposit or cab is offered) or edit one driver.
async function rnForm(driverId = "") {
  if (!_rn.page) await rnLoad();
  if (!_rn.page) return;
  const drivers = _rn.page.drivers.filter(d => d.is_rental && d.status !== "Deactive");
  const d = _rn.page.drivers.find(x => x.driver_id === driverId) || null;
  if (!d && !drivers.length) { rnSay("No Daily Rental driver is in the driver master. Set his department to Daily Rental in Truein; the master copies it within half an hour."); return; }
  const pick = d ? "" : `<label class="wide">Driver *<select data-f="driver"><option value="">Choose the driver</option>${drivers.map(x => `<option value="${esc(x.driver_id)}">${esc(x.name)} (${esc(x.truein_id)})${x.vehicle_no ? ` · ${esc(x.vehicle_no)}` : ""}</option>`).join("")}</select>
      <span class="meta">Only drivers whose department in Truein is Daily Rental.</span></label>`;
  const cabs = me => _rn.page.cabs.map(c => {
    const other = c.with && c.with !== me;
    return `<option value="${esc(c.vehicle_no)}"${other ? " disabled" : ""}>${esc(c.vehicle_no)}${c.make ? ` · ${esc(c.make)}` : ""}${other ? ` (with ${esc(c.with)})` : ""}</option>`;
  }).join("");
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.onclick = event => { if (event.target === wrap) wrap.remove(); };
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="rnTitle" novalidate style="max-width:640px;">
      <h3 id="rnTitle">${d ? `Rental: ${esc(d.name)}` : "Add a rental driver"}</h3>
      <p class="modal-sub">${d ? `${esc(d.truein_id)} · ${esc(d.status)}. ` : ""}A cab is with one rental driver at a time.</p>
      ${pick ? `<fieldset><legend>Driver</legend><div class="mis-grid">${pick}</div></fieldset>` : ""}
      <fieldset><legend>Security deposit</legend><div class="mis-grid">
        <label>Amount (Rs)<input type="number" data-f="deposit_amount" min="0" step="1" inputmode="numeric"></label>
        <label>Paid on<input type="date" data-f="deposit_paid_on" max="${_rn.page.today}"></label>
        <label>Paid in<select data-f="deposit_mode"><option value="">Choose</option>${_rn.page.modes.map(m => `<option>${esc(m)}</option>`).join("")}</select></label>
        <label>Entered by<input type="text" data-by readonly></label>
        <label class="wide">Proof of payment (photo or PDF)<input type="file" data-proof accept=".pdf,application/pdf,image/*"><span class="meta" data-proofnote></span></label>
        <label class="wide">Note<input type="text" data-f="deposit_note" maxlength="200"></label>
      </div></fieldset>
      <fieldset><legend>Cab and rent</legend><div class="mis-grid">
        <label class="wide">Cab assigned<select data-f="vehicle_no"><option value="">No cab</option></select></label>
        <label>Since<input type="date" data-f="assigned_on"></label>
        <label>Daily rent (Rs)<input type="number" data-f="daily_rent" min="0" step="1" inputmode="numeric"></label>
      </div></fieldset>
      <fieldset><legend>Refund (when the driver leaves)</legend><div class="mis-grid">
        <label>Refunded (Rs)<input type="number" data-f="refund_amount" min="0" step="1" inputmode="numeric"></label>
        <label>Refunded on<input type="date" data-f="refunded_on" max="${_rn.page.today}"></label>
        <label class="wide">Refund note<input type="text" data-f="refund_note" maxlength="200"></label>
      </div><p class="meta">The deposit goes into the khata book as cash in, and the refund comes out of it.</p></fieldset>
      <div class="text-err" data-err style="min-height:18px;margin-top:10px;" aria-live="assertive"></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save</button></div>
    </form>`;
  document.body.appendChild(wrap);
  const f = key => wrap.querySelector(`[data-f="${key}"]`);
  const me = (currentUser && (currentUser.full_name || currentUser.email)) || "";
  // What is on the form follows the driver: a chosen one may already have a deposit or a cab.
  const fill = one => {
    const r = one || {};
    f("deposit_amount").value = r.deposit_amount || "";
    f("deposit_paid_on").value = r.deposit_paid_on || "";
    f("deposit_mode").value = r.deposit_mode || "";
    f("deposit_note").value = r.deposit_note || "";
    f("vehicle_no").innerHTML = `<option value="">No cab</option>${cabs(r.name || "")}`;
    f("vehicle_no").value = r.vehicle_no || "";
    f("assigned_on").value = r.assigned_on || _rn.page.today;
    f("daily_rent").value = r.daily_rent ?? _rn.page.daily_rent;
    f("refund_amount").value = r.refund_amount || "";
    f("refunded_on").value = r.refunded_on || "";
    f("refund_note").value = r.refund_note || "";
    wrap.querySelector("[data-by]").value = r.deposit_by || me;
    wrap.querySelector("[data-proofnote]").textContent = r.has_proof ? `Attached: ${r.proof_name}. Choose another to replace it.` : "Needed with a deposit.";
  };
  fill(d);
  if (!d) f("driver").addEventListener("change", () => fill(_rn.page.drivers.find(x => x.driver_id === f("driver").value)));
  const close = () => wrap.remove();
  wrap.querySelector("[data-cancel]").onclick = close;
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  wrap.querySelector("form").addEventListener("submit", async event => {
    event.preventDefault();
    const err = wrap.querySelector("[data-err]"), button = wrap.querySelector("[type=submit]");
    const id = d ? d.driver_id : f("driver").value;
    const one = _rn.page.drivers.find(x => x.driver_id === id);
    const picked = wrap.querySelector("[data-proof]").files[0];
    const body = { deposit_amount: Number(f("deposit_amount").value || 0), deposit_paid_on: f("deposit_paid_on").value || null,
      deposit_mode: f("deposit_mode").value, deposit_note: f("deposit_note").value.trim(), vehicle_no: f("vehicle_no").value,
      assigned_on: f("assigned_on").value || null, daily_rent: Number(f("daily_rent").value || 0),
      refund_amount: Number(f("refund_amount").value || 0), refunded_on: f("refunded_on").value || null, refund_note: f("refund_note").value.trim() };
    const gap = !id ? "Choose the driver."
      : body.deposit_amount && !body.deposit_paid_on ? "Enter the day the deposit was paid."
      : body.deposit_amount && !body.deposit_mode ? "Say whether the deposit was paid in cash or online."
      : body.deposit_amount && !picked && !(one && one.has_proof) ? "Attach the proof of payment of the deposit."
      : "";
    if (gap) { err.textContent = gap; return; }
    button.disabled = true;
    err.textContent = "";
    try {
      _rn.page = await api(`${RN_API}/${encodeURIComponent(id)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (picked) {
        const file = picked.type.startsWith("image/") ? await dcShrink(picked) : picked;
        const form = new FormData();
        form.append("proof", file, file.name || picked.name);
        _rn.page = await api(`${RN_API}/${encodeURIComponent(id)}/proof`, { method: "POST", body: form });
      }
      close();
      rnRender();
      _rn.report = null;
      rnSay(`Rental of ${one ? one.name : "the driver"} saved.`, true);
    } catch (error) { err.textContent = error.message; button.disabled = false; }
  });
  (d ? f("deposit_amount") : f("driver")).focus();
}

// The proof is fetched with the sign-in token and shown in a new tab, opened first so no pop-up blocker stops it.
async function rnProof(driverId) {
  const tab = window.open("", "_blank");
  try {
    const response = await waitFetch("Opening the file…", `${RN_API}/${encodeURIComponent(driverId)}/proof?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the proof. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); rnSay(error.message); }
}

// ---- Report: a period, read on Get data ----
async function rnReport() {
  const turn = pgBandStart("#rnBand");
  try {
    const query = new URLSearchParams({ date_from: $("#rnFrom").value, date_to: $("#rnTo").value });
    const report = await api(`${RN_API}/report?${query}`, { wait: "Adding up the rent…" });
    if (!pgBandLast("#rnBand", turn)) return;
    _rn.report = report;
    rnReportRender();
  } catch (error) { rnSay("Could not load the rental report: " + error.message, false, () => rnReport()); }
  finally { pgBandEnd("#rnBand", turn); }
}
function rnRepShown() {
  const q = ($("#rnRepSearch").value || "").trim().toLowerCase();
  return (_rn.report ? _rn.report.rows : []).filter(r => !q || `${r.name} ${r.truein_id} ${r.cabs.join(" ")}`.toLowerCase().includes(q));
}
function rnReportRender() {
  if (!_rn.report) return;
  const rows = _rn.report.rows, sum = key => rows.reduce((s, r) => s + (r[key] || 0), 0);
  const due = sum("rent_due"), paid = sum("rent_paid"), short = rows.reduce((s, r) => s + Math.max(r.rent_short, 0), 0);
  pgCards("#rnRepCards", [
    { key: "paid", label: "Rent collected", value: rnRs(paid), line: `of ${rnRs(due)} due`, tone: "lead" },
    { key: "short", label: "Rent short", value: rnRs(short), line: (n => `${fmtNum(n)} driver${n === 1 ? "" : "s"}`)(rows.filter(r => r.rent_short > 0).length), tone: short > 0 ? "bad" : "" },
    { key: "km", label: "Km run", value: fmtNum(Math.round(sum("km"))) },
    { key: "revenue", label: "Their revenue", value: rnRs(sum("revenue")), line: `${fmtNum(sum("trips"))} trips` },
    { key: "repairs", label: "Repairs", value: rnRs(sum("job_cost")), line: `${fmtNum(sum("jobs"))} job cards · ${rnRs(sum("maint_debits"))} debited` },
  ]);
  pgRender({ name: "rnRep", body: "#rnRepBody", table: "#rnRepRows", list: "#rnRepList", count: "#rnRepCount", foot: "#rnRepFoot", noun: "rental drivers",
    rows: rnRepShown, total: () => rows.length, key: r => r.truein_id,
    empty: "No rental driver had a cab in these dates." });
}
