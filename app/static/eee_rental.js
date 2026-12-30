// EEE-Taxi -> Operations -> Rental (the user, 29 Dec 2026; layout A of data/design/rental-options.html, chosen the same day):
// the drivers on the rental model in one table, each row his cab, deposit held, the rent due and handed in over the period
// in the band, the km his cab ran, what he earned on trips and its repairs, with Edit and Refund. Tabs: On rental, Waiting
// to start (Daily Rental in Truein, no deposit yet: Start), Ended (deposit refunded). A row pressed opens the driver: his
// figures and a calendar of the days rent came in. Refunding ends the rental: the cab is free and no rent is due after it.
// The record is app/services/eee_taxi_rental.py's, the same the Driver master's details show. Prefix rn.
const RN_API = "/api/eee-taxi/rental";
const RN_PAGE = "ops.rental";
const _rn = { page: null, wired: false, tab: "on", att: null };
const _rnRows = { filters: {} };
const RN_TABS = { on: "On rental", new: "Waiting to start", ended: "Ended" };

function rnCan(act) { return eeeCan(RN_PAGE, act); }
function rnSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function rnRs(value) { return fmtMoney(value || 0, { places: 0 }); }
function rnPlate(no) { return no ? `<span class="rn-plate">${esc(no)}</span>` : '<span class="meta">No cab</span>'; }
// A driver's line: his record and his figures of the period, by Truein ID.
function rnRows() {
  if (!_rn.page) return [];
  const figures = {};
  (_rn.page.report || []).forEach(r => { figures[r.truein_id] = r; });
  return _rn.page.drivers.map(d => ({ ...(figures[d.truein_id] || {}), ...d }));
}
function rnRent(r) {
  if (!r.rent_due && !r.rent_paid) return '<span class="meta">–</span>';
  const share = r.rent_due ? Math.min(100, Math.round(100 * r.rent_paid / r.rent_due)) : 100;
  return `<span class="rn-bar"><i class="${r.rent_paid < r.rent_due ? "short" : ""}" style="width:${share}%"></i></span>${rnRs(r.rent_paid)}`;
}
// Days present in Truein over the band's dates, read by a request of its own after the page (rnAttendance).
function rnPresent(d) {
  const att = _rn.att;
  if (!att || !att.available) return null;
  return att.days[idKey(d.truein_id)] ?? 0;
}
function rnPresentCell(d) {
  const att = _rn.att;
  if (!att) return '<span class="meta">…</span>';
  if (!att.available) return `<span class="meta" title="${esc(att.reason)}">–</span>`;
  return fmtNum(rnPresent(d));
}
function rnDeposit(d) {
  if (d.state === "ended") return `Refunded ${rnRs(d.refund_amount)}${d.held ? ` · kept ${rnRs(d.held)}` : ""}`;
  if (!d.deposit_amount) return '<span class="pg-pill warn">No deposit</span>';
  return `${rnRs(d.held)}${d.deposit_mode ? ` · ${esc(d.deposit_mode)}` : ""}${d.has_proof ? "" : ' <span class="pg-pill warn">No proof</span>'}`;
}
// His rent a day, and whether he pays the charging himself (the user, 30 Dec 2026: Chandra Bhan 1,000, the rest 1,500).
function rnRentDay(d) {
  if (d.state === "new") return "–";
  return `${rnRs(d.daily_rent)}${d.charging_by === "driver" ? '<br><span class="meta">charges himself</span>' : ""}`;
}
// Attendance makes no sense for the rental model (the user, 30 Dec 2026): the Present column and its read from Truein are
// kept and switched off here.
const RN_SHOW_PRESENT = false;
function rnSum(rows, key) { return rows.reduce((s, r) => s + (r[key] || 0), 0); }

const RN_COLUMNS = [
  { key: "name", name: "Driver", values: d => [d.name], card: "main",
    cell: d => `${driverFace(d.name, d.photo, "sm")} <b>${esc(d.name)}</b>` },
  // Truein's status (the user, 30 Dec 2026: "show active deactive status").
  { key: "status", name: "Status", values: d => [d.status || "–"], card: "meta",
    cell: d => `<span class="pg-pill ${d.status === "Deactive" ? "bad" : "ok"}">${esc(d.status || "–")}</span>` },
  { key: "vehicle_no", name: "Cab", values: d => [d.vehicle_no || ""], card: "side", cell: d => rnPlate(d.vehicle_no) },
  { key: "since", name: "Since", values: d => [(d.state === "ended" ? d.refunded_on : d.assigned_on) || ""], text: v => dayText(v), card: "meta",
    cell: d => (d.state === "ended" ? (d.refunded_on ? `Ended ${dayText(d.refunded_on)}` : "–") : d.assigned_on ? dayText(d.assigned_on) : "–") },
  { key: "held", name: "Deposit held", values: d => [d.held || 0], money: true, number: true, foot: "sum", card: "line", cell: rnDeposit,
    cardCell: d => (d.deposit_amount && d.state !== "ended" ? `Deposit ${rnDeposit(d)}` : rnDeposit(d)) },
  // The days he had a cab in the dates of the band (from the 1st, or from the day he got it), and the days Truein has him
  // present; then the rent those days come to and the rent he handed in between the dates (the user, 30 Dec 2026).
  { key: "daily_rent", name: "Rent a day", values: d => [d.state === "new" ? 0 : d.daily_rent || 0], money: true, number: true,
    cell: rnRentDay, cardCell: d => (d.state === "new" ? "" : `${rnRs(d.daily_rent)}/day${d.charging_by === "driver" ? " · charges himself" : ""}`) },
  { key: "days", name: "Days with cab", values: d => [d.days || 0], number: true, foot: "sum", cell: d => (d.days ? fmtNum(d.days) : "–") },
  // The days he is to work of those: 26 of a 30-day month, 27 of a 31-day one, rounded down; the rent due is theirs.
  { key: "ideal_days", name: "Expected present days", values: d => [d.ideal_days || 0], number: true, foot: "sum",
    cell: d => (d.days ? `<span title="${esc(`${d.ideal_days} of the ${d.days} days with the cab: four days off a month`)}">${fmtNum(d.ideal_days)}</span>` : "–") },
  { key: "present", name: "Present", values: d => [rnPresent(d) ?? ""], number: true, cell: d => rnPresentCell(d),
    cardCell: d => (rnPresent(d) != null ? `Present ${fmtNum(rnPresent(d))} days` : "") },
  { key: "rent_due", name: "Expected collection", values: d => [d.rent_due || 0], money: true, number: true, foot: "sum", cell: d => (d.rent_due ? rnRs(d.rent_due) : "–") },
  { key: "rent_paid", name: "Collected", values: d => [d.rent_paid || 0], money: true, card: "line", cell: rnRent, foot: "sum",
    cardCell: d => (d.rent_due || d.rent_paid ? `Rent ${rnRs(d.rent_paid)} of ${rnRs(d.rent_due)}` : "") },
  { key: "rent_short", name: "Short", values: d => [Math.max(d.rent_short || 0, 0)], money: true, number: true, card: "side",
    foot: rows => `<b>${rnRs(rows.reduce((s, r) => s + Math.max(r.rent_short || 0, 0), 0))}</b>`,
    cell: d => (d.rent_short > 0 ? `<b class="text-err">${rnRs(d.rent_short)}</b>` : "–"), cardCell: d => (d.rent_short > 0 ? `<b class="text-err">Short ${rnRs(d.rent_short)}</b>` : "") },
  { key: "km", name: "Run km", values: d => [Math.round(d.km || 0)], number: true, foot: "sum", card: "note", cell: d => (d.km ? fmtNum(Math.round(d.km)) : "–"),
    cardCell: d => (d.km || d.revenue ? `${fmtNum(Math.round(d.km || 0))} km · earned ${rnRs(d.revenue)}` : "") },
  { key: "revenue", name: "His earnings", values: d => [d.revenue || 0], money: true, number: true, foot: "sum", cell: d => (d.revenue ? rnRs(d.revenue) : "–") },
  // His Uber money paid online in the dates: Uber's earnings less the cash the riders paid him (shown here only).
  { key: "uber_online", name: "Uber online", values: d => [d.uber_online || 0], money: true, number: true, foot: "sum",
    cell: d => (d.uber_online ? rnRs(d.uber_online) : "–"), cardCell: d => (d.uber_online ? `Uber online ${rnRs(d.uber_online)}` : "") },
  { key: "job_cost", name: "Repairs", values: d => [d.job_cost || 0], money: true, number: true, cell: d => (d.jobs ? `${fmtNum(d.jobs)} · ${rnRs(d.job_cost)}` : "–") },
].filter(c => RN_SHOW_PRESENT || c.key !== "present");

function rnInit() {
  $("#rnAdd").classList.toggle("hidden", !rnCan("a"));
  if (!_rn.wired) {
    _rn.wired = true;
    pgBand("#rnBand", { boxes: ["#rnFrom", "#rnTo"], quick: ["month", "last"], load: rnLoad, shown: () => _rn.page && [_rn.page.date_from, _rn.page.date_to] });
    pgBandSet("#rnBand", PG_QUICK.month[1](istToday()));
    filterTable({ name: "rnRows", state: _rnRows, columns: RN_COLUMNS, searched: rnShown, render: rnRender, head: "#rnHead", clear: "#rnClear", search: "#rnSearch", ready: () => !!_rn.page });
    filterListen();
  }
  rnLoad();
}
async function rnLoad() {
  const turn = pgBandStart("#rnBand");
  try {
    const page = await api(`${RN_API}?${new URLSearchParams({ date_from: $("#rnFrom").value, date_to: $("#rnTo").value })}`, { wait: "Getting the rental drivers…" });
    if (!pgBandLast("#rnBand", turn)) return;
    _rn.page = page;
    _rn.att = null;
    rnRender();
    if (RN_SHOW_PRESENT) rnAttendance(page.date_from, page.date_to);
  } catch (error) { rnSay("Could not load the rental drivers: " + error.message, false, () => rnLoad()); }
  finally { pgBandEnd("#rnBand", turn); }
}
async function rnAttendance(from, to) {
  let att;
  try { att = await api(`${RN_API}/attendance?${new URLSearchParams({ date_from: from, date_to: to })}`, { wait: false }); }
  catch (error) { att = { available: false, reason: error.message, days: {} }; }
  if (!_rn.page || _rn.page.date_from !== from || _rn.page.date_to !== to) return;   // a later Get data has begun
  _rn.att = att;
  rnRender();
}
function rnTab(tab) { _rn.tab = tab; rnRender(); }
function rnShown() {
  const q = $("#rnSearch").value.trim().toLowerCase();
  return rnRows().filter(d => d.state === _rn.tab && (!q || `${d.name} ${d.truein_id} ${d.vehicle_no || ""} ${d.mobile || ""}`.toLowerCase().includes(q)));
}
function rnRender() {
  if (!_rn.page) return;
  const all = rnRows(), on = all.filter(d => d.state === "on"), waiting = all.filter(d => d.state === "new");
  const shortOf = all.filter(r => r.rent_short > 0), due = rnSum(all, "rent_due"), paid = rnSum(all, "rent_paid");
  const noProof = on.filter(d => d.deposit_amount && !d.has_proof).length;
  const plural = (n, one) => `${fmtNum(n)} ${one}${n === 1 ? "" : "s"}`;
  $("#rnSub").textContent = `${fmtNum(on.length)} on rental · ${fmtNum(waiting.length)} waiting to start`;
  pgCards("#rnCards", [
    { key: "on", label: "On rental", value: fmtNum(on.length), line: `${rnRs(rnSum(on.filter(d => d.vehicle_no), "daily_rent"))} rent a day`, tone: "lead" },
    { key: "held", label: "Deposits held", value: rnRs(rnSum(on, "held")), line: `${plural(on.filter(d => d.deposit_amount).length, "deposit")}${noProof ? ` · ${fmtNum(noProof)} without proof` : ""}` },
    { key: "due", label: "Expected collection", value: rnRs(due), line: `${plural(rnSum(all, "ideal_days"), "expected day")} of ${fmtNum(rnSum(all, "days"))} with a cab` },
    { key: "paid", label: "Collected", value: rnRs(paid), line: due ? `${Math.round(100 * paid / due)}% of expected` : "" },
    { key: "short", label: "Short", value: rnRs(shortOf.reduce((s, r) => s + r.rent_short, 0)), line: plural(shortOf.length, "driver"), tone: shortOf.length ? "bad" : "" },
  ]);
  $("#rnTabs").innerHTML = Object.entries(RN_TABS).map(([key, label]) =>
    `<button type="button" class="seg-btn${_rn.tab === key ? " active" : ""}" role="tab" aria-selected="${_rn.tab === key}" ${onAttr("rnTab", key)}>${esc(label)}<i class="rn-count">${fmtNum(all.filter(d => d.state === key).length)}</i></button>`).join("");
  pgRender({ name: "rnRows", body: "#rnBody", table: "#rnRows", list: "#rnList", count: "#rnCount", foot: "#rnFoot", noun: "drivers",
    rows: rnShown, total: () => all.filter(d => d.state === _rn.tab).length, key: d => d.driver_id, scope: _rn.tab,
    empty: _rn.tab === "on" ? (waiting.length ? "Nobody is on rental yet. Start one from Waiting to start." : "Nobody is on rental yet.")
      : _rn.tab === "new" ? "Nobody is waiting. A driver waits here when his department in Truein is Daily Rental and he has no deposit yet." : "No rental has ended.",
    acts: rnActs, click: d => rnDetails(d.driver_id) });
  facesWatch($("#rnPane"));
}
function rnActs(d) {
  if (d.state === "new") return rnCan("a") ? pgAct("Start", onAttr("rnForm", d.driver_id), "go", d.name) : "";
  if (d.state === "ended") return rnCan("a") && d.is_rental && d.status !== "Deactive" ? pgAct("Start again", onAttr("rnForm", d.driver_id), "go", d.name) : "";
  return [rnCan("a") && pgAct("Edit", onAttr("rnForm", d.driver_id), "", d.name),
    rnCan("a") && d.deposit_amount && pgAct("Refund", onAttr("rnRefund", d.driver_id), "del", d.name)].filter(Boolean).join(" ");
}

// Start a rental (a waiting driver, or one picked from them) or change one on rental: the deposit and the cab.
function rnForm(driverId = "") {
  if (!_rn.page) return;
  const d = _rn.page.drivers.find(x => x.driver_id === driverId) || null;
  const waiting = _rn.page.drivers.filter(x => x.state === "new" && x.is_rental && x.status !== "Deactive");
  if (!d && !waiting.length) { rnSay("Nobody is waiting to start. A driver waits when his department in Truein is Daily Rental; the master copies it within half an hour."); return; }
  const pick = d ? "" : `<fieldset><legend>Driver</legend><div class="mis-grid"><label class="wide">Driver *<select data-f="driver"><option value="">Choose the driver</option>${
    waiting.map(x => `<option value="${esc(x.driver_id)}">${esc(x.name)} (${esc(x.truein_id)})</option>`).join("")}</select></label></div></fieldset>`;
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.onclick = event => { if (event.target === wrap) wrap.remove(); };
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="rnTitle" novalidate style="max-width:620px;">
      <h3 id="rnTitle">${d ? (d.state === "new" ? `Start the rental of ${esc(d.name)}` : d.state === "ended" ? `${esc(d.name)} starts again` : `Rental of ${esc(d.name)}`) : "Start a rental"}</h3>
      <p class="modal-sub">${d ? `${esc(d.truein_id)} · ` : ""}${d && d.state === "ended" ? `A new deposit; his last rental (deposit ${rnRs(d.deposit_amount)}, refunded ${rnRs(d.refund_amount)}) stays on record. ` : ""}A cab is with one rental driver at a time.</p>
      ${pick}
      <fieldset><legend>Security deposit</legend><div class="mis-grid">
        <label>Amount (Rs)<input type="number" data-f="deposit_amount" min="0" step="1" inputmode="numeric"></label>
        <label>Paid on *<input type="date" data-f="deposit_paid_on" max="${_rn.page.today}"></label>
        <label>Paid in *<select data-f="deposit_mode"><option value="">Choose</option>${_rn.page.modes.map(m => `<option>${esc(m)}</option>`).join("")}</select></label>
        <label>Entered by<input type="text" data-by readonly></label>
        <label class="wide">Proof of payment * (photo or PDF)<input type="file" data-proof accept=".pdf,application/pdf,image/*"><span class="meta" data-proofnote></span></label>
        <label class="wide">Note<input type="text" data-f="deposit_note" maxlength="200"></label>
      </div></fieldset>
      <fieldset><legend>Cab and rent</legend><div class="mis-grid">
        <label>Cab${cabPickMarkup('<input type="text" data-f="vehicle_no" placeholder="Type the number, e.g. 3509" />', "rnCabList")}</label>
        <label>Model<input type="text" data-model readonly tabindex="-1" placeholder="Comes with the cab"></label>
        <label>Since<input type="date" data-f="assigned_on" max="${_rn.page.today}"></label>
        <label>Daily rent (Rs)<input type="number" data-f="daily_rent" min="0" step="1" inputmode="numeric"></label>
        <label>Charging paid by<select data-f="charging_by">${Object.entries(_rn.page.charging || { us: "By us", driver: "By the driver" }).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("")}</select></label>
      </div><p class="meta">A cab another rental driver has cannot be picked. The rent is any amount: it differs by the cab and by who pays the charging. It is due for 26 working days of a 30-day month, 27 of a 31-day one, and is handed in on Cash Collection as Daily Rental.</p></fieldset>
      <div class="text-err" data-err style="min-height:18px;margin-top:10px;" aria-live="assertive"></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">${d && d.state === "on" ? "Save" : "Start rental"}</button></div>
    </form>`;
  document.body.appendChild(wrap);
  const f = key => wrap.querySelector(`[data-f="${key}"]`);
  const me = (currentUser && (currentUser.full_name || currentUser.email)) || "";
  // The app's one cab box: a cab another rental driver has is listed with whose it is, and cannot be picked.
  let rnFor = "";
  cabPick(f("vehicle_no"), { model: wrap.querySelector("[data-model]"),
    cabs: () => _rn.page.cabs.map(c => ({ vehicle_no: c.vehicle_no, make: c.make, taken: c.with && c.with !== rnFor ? `with ${c.with}` : "" })) });
  const fill = one => {
    const r = one && one.state !== "ended" ? one : { name: one ? one.name : "", daily_rent: one ? one.daily_rent : undefined };
    f("deposit_amount").value = r.deposit_amount || "";
    f("deposit_paid_on").value = r.deposit_paid_on || _rn.page.today;
    f("deposit_mode").value = r.deposit_mode || "";
    f("deposit_note").value = r.deposit_note || "";
    rnFor = r.name || "";
    cabPickSet(f("vehicle_no"), r.vehicle_no || "");
    f("assigned_on").value = r.assigned_on || _rn.page.today;
    f("daily_rent").value = r.daily_rent ?? _rn.page.daily_rent;
    f("charging_by").value = r.charging_by || "us";
    wrap.querySelector("[data-by]").value = r.deposit_by || me;
    wrap.querySelector("[data-proofnote]").textContent = r.has_proof ? `Attached: ${r.proof_name}. Choose another to replace it.` : "";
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
    const one = _rn.page.drivers.find(x => x.driver_id === id) || {};
    const starting = one.state !== "on", again = one.state === "ended";
    const picked = wrap.querySelector("[data-proof]").files[0];
    // The refund is the Refund button's; what is kept of it goes back unchanged.
    const body = { deposit_amount: Number(f("deposit_amount").value || 0), deposit_paid_on: f("deposit_paid_on").value || null,
      deposit_mode: f("deposit_mode").value, deposit_note: f("deposit_note").value.trim(), vehicle_no: (cabPicked(f("vehicle_no")) || {}).vehicle_no || "",
      assigned_on: f("assigned_on").value || null, daily_rent: Number(f("daily_rent").value || 0), charging_by: f("charging_by").value,
      refund_amount: again ? 0 : one.refund_amount || 0, refunded_on: again ? null : one.refunded_on || null, refund_note: again ? "" : one.refund_note || "" };
    const gap = !id ? "Choose the driver."
      : f("vehicle_no").value.trim() && !cabPicked(f("vehicle_no")) ? "Choose the cab from the list, or leave it empty."
      : again && !body.deposit_amount ? "Enter the new security deposit."
      // A driver may be on rental with no deposit yet (the sheet of 30 Dec 2026 had five): the day, cash or online and
      // the proof are asked for only once an amount is typed.
      : !body.deposit_amount && !body.vehicle_no ? "Enter the security deposit, or pick his cab."
      : body.deposit_amount && !body.deposit_paid_on ? "Enter the day the deposit was paid."
      : body.deposit_amount && !body.deposit_mode ? "Say whether the deposit was paid in cash or online."
      : body.deposit_amount && !picked && (again || !one.has_proof) ? "Attach the proof of payment of the deposit."
      : "";
    if (!body.deposit_amount) body.deposit_paid_on = null;
    if (gap) { err.textContent = gap; return; }
    button.disabled = true;
    err.textContent = "";
    try {
      await api(`${RN_API}/${encodeURIComponent(id)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (picked) {
        const file = picked.type.startsWith("image/") ? await dcShrink(picked) : picked;
        const form = new FormData();
        form.append("proof", file, file.name || picked.name);
        await api(`${RN_API}/${encodeURIComponent(id)}/proof`, { method: "POST", body: form });
      }
      close();
      if (starting) _rn.tab = "on";
      await rnLoad();
      rnSay(again ? `${one.name} is on rental again.` : starting ? `${one.name} is on rental.` : `Rental of ${one.name} saved.`, true);
    } catch (error) { err.textContent = error.message; button.disabled = false; }
  });
  (d ? f("deposit_amount") : f("driver")).focus();
}

// The deposit given back ends the rental: the cab is free from that day and no rent is due after it.
function rnRefund(driverId) {
  const d = _rn.page.drivers.find(x => x.driver_id === driverId);
  if (!d) return;
  rcModal({
    title: `Refund the deposit of ${d.name}`, okText: "Refund and end rental", danger: true,
    sub: `Deposit ${rnRs(d.deposit_amount)}${d.deposit_mode ? ` (${d.deposit_mode})` : ""}. ${d.vehicle_no ? `${d.vehicle_no} is free from the refund's day and n` : "N"}o rent is due after it. The refund goes out of the khata book.`,
    bodyHtml: `<label class="field" for="rnRefAmount" style="margin-top:10px">Amount refunded (Rs) *</label>
      <input type="number" id="rnRefAmount" min="0" max="${d.deposit_amount}" step="1" inputmode="numeric" value="${d.deposit_amount}">
      <label class="field" for="rnRefOn" style="margin-top:10px">Refunded on *</label>
      <input type="date" id="rnRefOn" max="${_rn.page.today}" value="${_rn.page.today}">
      <label class="field" for="rnRefNote" style="margin-top:10px">Note, why, when some is kept back</label>
      <input type="text" id="rnRefNote" maxlength="200" autocomplete="off">`,
    onOk: async () => {
      const typed = $("#rnRefAmount").value, amount = Number(typed), on = $("#rnRefOn").value, note = $("#rnRefNote").value.trim();
      if (typed === "" || amount < 0) throw new Error("Enter the amount refunded.");
      if (amount > d.deposit_amount) throw new Error(`The refund cannot be more than the deposit (${rnRs(d.deposit_amount)}).`);
      if (!on) throw new Error("Enter the day it was refunded.");
      if (amount < d.deposit_amount && note.length < 3) throw new Error(`Say why ${rnRs(d.deposit_amount - amount)} is kept back.`);
      await api(`${RN_API}/${encodeURIComponent(d.driver_id)}/refund`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refund_amount: amount, refunded_on: on, refund_note: note }) });
      await rnLoad();
      rnSay(`The rental of ${d.name} has ended: ${rnRs(amount)} refunded.`, true);
    },
  });
}

// A driver pressed: his figures of the period and a calendar of the days rent came in.
async function rnDetails(driverId) {
  const d = rnRows().find(x => x.driver_id === driverId);
  if (!d) return;
  let more;
  try { more = await api(`${RN_API}/${encodeURIComponent(driverId)}/days?${new URLSearchParams({ date_from: _rn.page.date_from, date_to: _rn.page.date_to })}`, { wait: "Getting his days…" }); }
  catch (error) { rnSay(error.message); return; }
  const first = more.days.length ? new Date(more.days[0].day + "T00:00").getDay() : 1;   // a week starts on Monday
  const blanks = Array.from({ length: (first + 6) % 7 }, () => '<i class="rn-day none"></i>').join("");
  const cells = more.days.map(x => {
    const cls = x.paid ? "paid" : x.cab ? "unpaid" : "none";
    const tip = `${dayText(x.day)}: ${x.paid ? `${rnRs(x.paid)} handed in` : x.cab ? "had a cab, no rent handed in" : "no cab"}`;
    return `<i class="rn-day ${cls}" title="${esc(tip)}">${Number(x.day.slice(8))}${x.paid ? `<small>${fmtNum(x.paid)}</small>` : ""}</i>`;
  }).join("");
  const box = (label, value, line) => `<div class="rn-box"><span>${esc(label)}</span><b>${value}</b>${line ? `<em>${line}</em>` : ""}</div>`;
  const spells = more.history.length ? pgMini({ columns: [{ name: "Cab", cell: s => esc(s.vehicle_no) }, { name: "From", cell: s => dayText(s.from_date) },
    { name: "To", cell: s => (s.to_date ? dayText(s.to_date) : "<b>Now</b>") }, { name: "Why it ended", cell: s => esc(s.reason || "") }], rows: more.history, empty: "" }) : "";
  const jobs = more.jobs.length ? pgMini({ columns: [{ name: "Card", cell: j => esc(j.number) }, { name: "Cab", cell: j => esc(j.vehicle_no) },
    { name: "Opened", cell: j => dayText(j.opened_at) }, { name: "Complaint", cell: j => esc(j.complaint) }, { name: "Cost", number: true, cell: j => rnRs(j.cost) }], rows: more.jobs, empty: "" }) : "";
  const past = (more.past || []).length ? pgMini({ columns: [{ name: "Deposit", cell: x => `${rnRs(x.deposit_amount)}${x.deposit_mode ? ` · ${esc(x.deposit_mode)}` : ""}` },
    { name: "Paid on", cell: x => (x.deposit_paid_on ? dayText(x.deposit_paid_on) : "–") }, { name: "Refunded", cell: x => `${rnRs(x.refund_amount)}${x.refunded_on ? ` on ${dayText(x.refunded_on)}` : ""}` },
    { name: "Kept back", cell: x => (x.kept ? `${rnRs(x.kept)}${x.refund_note ? ` · ${esc(x.refund_note)}` : ""}` : "–") }], rows: more.past, empty: "" }) : "";
  const deposit = d.deposit_amount ? [d.deposit_mode, d.deposit_paid_on && dayText(d.deposit_paid_on), d.deposit_by && `by ${d.deposit_by}`, d.has_proof ? "proof attached" : "no proof"].filter(Boolean).map(esc).join(" · ") : "No deposit";
  const where = d.state === "ended" ? `rental ended${d.refunded_on ? ` ${dayText(d.refunded_on)}` : ""}` : d.state === "new" ? "waiting to start" : `on rental${d.assigned_on ? ` since ${dayText(d.assigned_on)}` : ""}`;
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.onclick = event => { if (event.target === wrap) wrap.remove(); };
  wrap.innerHTML = `<div class="modal rn-detail" role="dialog" aria-modal="true" aria-labelledby="rnDetTitle" style="max-width:760px;">
      <div class="rn-who">${driverFace(d.name, d.photo, "lg")}<div><h3 id="rnDetTitle">${esc(d.name)}</h3>
        <p class="modal-sub">${esc(d.truein_id)}${d.mobile ? ` · ${esc(d.mobile)}` : ""} · ${where} ${d.vehicle_no ? rnPlate(d.vehicle_no) : ""}</p></div></div>
      <div class="rn-boxes">
        ${box(d.state === "ended" ? "Kept back from the deposit" : "Deposit held", rnRs(d.held), d.state === "ended" ? `${rnRs(d.deposit_amount)} paid, ${rnRs(d.refund_amount)} refunded` : deposit)}
        ${box("Rent in these dates", rnRs(d.rent_paid), `of ${rnRs(d.rent_due)}${d.rent_short > 0 ? ` · <b class="text-err">short ${rnRs(d.rent_short)}</b>` : ""}`)}
        ${box("Km", fmtNum(Math.round(d.km || 0)), d.days ? `${fmtNum(Math.round((d.km || 0) / d.days))} a day with a cab` : "")}
        ${box("His earnings", rnRs(d.revenue), `${fmtNum(d.trips || 0)} trips${d.maint_debits ? ` · ${rnRs(d.maint_debits)} maintenance debits` : ""}`)}
      </div>
      <h4>Rent handed in, ${esc(dayText(_rn.page.date_from))} to ${esc(dayText(_rn.page.date_to))}</h4>
      <div class="rn-cal"><b>Mon</b><b>Tue</b><b>Wed</b><b>Thu</b><b>Fri</b><b>Sat</b><b>Sun</b>${blanks}${cells}</div>
      <p class="meta rn-keys"><span class="rn-key paid"></span>rent handed in <span class="rn-key unpaid"></span>had a cab, nothing handed in <span class="rn-key none"></span>no cab</p>
      ${d.state === "ended" && d.refund_note ? `<p class="meta">Refund note: ${esc(d.refund_note)}</p>` : ""}
      ${past ? `<h4>Earlier rentals</h4>${past}` : ""}${spells ? `<h4>Cabs</h4>${spells}` : ""}${jobs ? `<h4>Repairs of his cab</h4>${jobs}` : ""}
      <div class="modal-actions">${d.has_proof ? '<button type="button" class="btn secondary" data-proof>Open the proof</button>' : ""}<button type="button" class="btn" data-cancel>Close</button></div>
    </div>`;
  document.body.appendChild(wrap);
  facesWatch(wrap);
  wrap.querySelector("[data-cancel]").onclick = () => wrap.remove();
  const proof = wrap.querySelector("[data-proof]");
  if (proof) proof.onclick = () => rnProof(d.driver_id);
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") wrap.remove(); });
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
