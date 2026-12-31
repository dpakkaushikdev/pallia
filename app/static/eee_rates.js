// The masters that are still written as forms: the PWC rate card, Client entities, Cost centres, the EY card, and the
// masters page's own glue (mstShow, mstRowForm). Moved out of index.html on 24 Dec 2026 (Q-4).
// Declares only: $ and $$ are declared in index.html after every <script src>, so nothing here may run at load.

// ── EEE-Taxi rate card ────────────────────────────────────────────
let _rc = { saved: null, defaults: null, editing: false };

// Reads one master and shows it. A master is read again each time it is shown, and an edit under way is never
// drawn over: until 25 Dec 2026 an answer that came just after Edit was pressed put the saved figures back over what had
// been typed by then. ``id`` is the prefix of its elements (#cgMeta, #cgEdit), ``master()`` its state, ``again`` the loader.
// The strip of figures over it rides on the same request (?figures=1, mstDashTake): one request an open.
async function mstRead(id, master, url, what, show, again) {
  const asked = master(), first = !asked.saved, edit = $(`#${id}Edit`);
  if (asked.editing) return;
  if (first) edit.disabled = true;   // nothing to edit until it has been read once
  try {
    const data = await api(`${url}${url.includes("?") ? "&" : "?"}figures=1`);
    mstDashTake(data.figures);   // figures are of the saved master, so they are taken whether or not an edit has begun
    if (master() !== asked || asked.editing) return;
    show(data);
    if (first) edit.disabled = false;
  } catch (error) {
    if (master() !== asked) return;
    if (first) $(`#${id}Meta`).textContent = "Not read yet.";
    appSay(`Could not load ${what}: ${error.message}`, { tone: "err", action: { label: "Retry", fn: again } });
  }
}

// The Masters tabs a user may see (rights by page). Whoever opens the page names the master to show (mstShow), which is
// always one the user may see: shellMaster for a master of its own, switchTab for Maintenance's vehicle master.
function mstRights() {
  $$("#pane-eee-rates .seg-btn[data-mst]").forEach(b => { b.hidden = !eeeCan(MST_RIGHT[b.dataset.mst]); });
}

// **One master is read when it is shown, and only that one** (Q-15, 25 Dec 2026). Until then opening the page read all
// eleven and their figures, thirteen requests, whichever one was wanted, and refused two of them to whoever saw one master.
const MST_LOADS = { rates: () => rcLoad(), ey: () => eyLoad(), mongo: () => mgLoad(), capgemini: () => cgLoad(), dalmia: () => dlLoad(),
  decathlon: () => dtLoad(), clients: () => cmLoad(), cc: () => ccLoad(), vehicles: () => vmInit(), drivers: () => dmInit(), attendance: () => amInit(),
  expenses: () => emInit() };

function mstShow(which) {
  $$("#pane-eee-rates .seg-btn[data-mst]").forEach(b => {
    const on = b.dataset.mst === which;
    b.classList.toggle("active", on);
    b.setAttribute("aria-selected", String(on));
  });
  $("#mstRates").classList.toggle("hidden", which !== "rates");
  $("#mstCc").classList.toggle("hidden", which !== "cc");
  $("#mstEy").classList.toggle("hidden", which !== "ey");
  $("#mstMongo").classList.toggle("hidden", which !== "mongo");
  $("#mstCapgemini").classList.toggle("hidden", which !== "capgemini");
  $("#mstDalmia").classList.toggle("hidden", which !== "dalmia");
  $("#mstDecathlon").classList.toggle("hidden", which !== "decathlon");
  $("#mstClients").classList.toggle("hidden", which !== "clients");
  $("#mstVehicles").classList.toggle("hidden", which !== "vehicles");
  $("#mstDrivers").classList.toggle("hidden", which !== "drivers");
  $("#mstAttendance").classList.toggle("hidden", which !== "attendance");
  $("#mstExpenses").classList.toggle("hidden", which !== "expenses");
  // The module page is the picker, so the strip of the other masters is shown only inside Rate cards, between
  // its six, and the pane's header stands in only for a master with no pg-head of its own (MST_HEAD).
  const family = MST_FAMILY[which] || which, head = MST_HEAD[family], pane = $("#pane-eee-rates");
  pane.classList.toggle("mst-rates", family === "rates");
  pane.classList.toggle("mst-plain", !!head);
  if (head) { $("#mstHeadTitle").textContent = head[0]; $("#mstHeadMeta").textContent = head[1]; }
  // Each master has an address of its own, so the strip's buttons change it too (MST_FAMILY: the six rate
  // cards are one page). Not while Maintenance is showing the vehicle master, which keeps its own address.
  if (!_maintPage) pageAddress(`eee-rates/${MST_FAMILY[which] || which}`);
  railSync();   // each master is a page of its own on the rail and the home screen (shell.js)
  MST_LOADS[which]();
}

// Every save of a rate card, newest first: who, when and each figure's old and new value (rate_cards.py keeps them).
async function rateHistory(key) {
  let data;
  try { data = await api(`/api/eee-taxi/rate-cards/${key}/history`); }
  catch (e) { appSay("Could not load the change history: " + e.message, { tone: "err", action: { label: "Retry", fn: () => rateHistory(key) } }); return; }
  const line = c => `<li><span>${esc(c.what)}</span> ${c.was === null ? `<b>${esc(c.now)}</b> <em>added</em>`
    : c.now === null ? `<s>${esc(c.was)}</s> <em>deleted</em>` : `<s>${esc(c.was)}</s> <b>${esc(c.now)}</b>`}</li>`;
  rcModal({
    title: `${data.client} rates: change history`, closeOnly: true,
    bodyHtml: data.saves.length
      ? `<div class="rate-saves">${data.saves.map(s => `<section><h4>${esc(whenText(s.at, { year: true }))} <span>${esc(s.by)}</span></h4>
          ${s.changes.length ? `<ul>${s.changes.map(line).join("")}</ul>` : "<p>Saved with nothing changed.</p>"}</section>`).join("")}</div>`
      : `<p class="modal-sub">Nobody has saved this card since the history began on 24 December 2026.</p>`,
  });
}

const RC_LABELS = {
  small_fare: "Package A fare", small_hours: "Package A hours", small_kms: "Package A kms",
  large_fare: "Package B fare", large_hours: "Package B hours", large_kms: "Package B kms",
  extra_hour_rate: "Extra hour rate", extra_km_rate: "Extra km rate", night_charge: "Night charge",
  night_start_hour: "Night starts hour", night_start_minute: "Night starts minute",
  night_end_hour: "Night ends hour", night_end_minute: "Night ends minute",
  partial_hour_minutes: "Round up extra hour after", upgrade_minutes: "Upgrade after (minutes)",
  upgrade_kms: "Upgrade at (kms)",
};

function rcInputs() { return $$("#pane-eee-rates [data-rc]"); }
function rcNum(v) { return v === "" || v == null ? "" : String(Number(v)); }

function rcShowMsg(text, ok, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function rcHideMsg() { appSay(""); }

function rcMetaText(data) {
  // Setting the edit password creates the row before any rate is saved, so
  // only a row with an editor counts as changed.
  return data.updated_at && data.updated_by
    ? `Last changed by ${data.updated_by} on ${new Date(data.updated_at).toLocaleString("en-IN")}`
    : "Using built-in defaults — not changed yet.";
}

function rcRouteRow(r = { from_area: "", to_area: "", fare: "" }) {
  return `<tr>
    <td><input type="text" list="rcAreaList" maxlength="40" data-k="from_area" aria-label="From area" value="${rcEsc(r.from_area)}"></td>
    <td><input type="text" list="rcAreaList" maxlength="40" data-k="to_area" aria-label="To area" value="${rcEsc(r.to_area)}"></td>
    <td><input type="number" min="1" step="0.01" data-k="fare" aria-label="Fare in rupees" value="${rcEsc(rcNum(r.fare))}"></td>
    <td><button class="btn danger xs rc-edit-only" title="Delete" onclick="this.closest('tr').remove()">✕</button></td>
  </tr>`;
}
function rcZoneRow(z = { zone: "", area: "" }) {
  return `<tr>
    <td><input type="text" maxlength="40" data-k="zone" aria-label="Zone as the CSV names it" value="${rcEsc(z.zone)}"></td>
    <td><input type="text" list="rcAreaList" maxlength="40" data-k="area" aria-label="Rate-card area" value="${rcEsc(z.area)}"></td>
    <td><button class="btn danger xs rc-edit-only" title="Delete" onclick="this.closest('tr').remove()">✕</button></td>
  </tr>`;
}

function rcFill(rates) {
  rcInputs().forEach(inp => { inp.value = rcNum(rates[inp.dataset.rc]); inp.classList.remove("invalid"); });
  $("#rcRoutes tbody").innerHTML = (rates.routes || []).map(rcRouteRow).join("");
  $("#rcZones tbody").innerHTML = (rates.zone_areas || []).map(rcZoneRow).join("");
  const areas = new Set();
  (rates.routes || []).forEach(r => { areas.add(r.from_area); areas.add(r.to_area); });
  $("#rcAreaList").innerHTML = [...areas].sort().map(a => `<option value="${rcEsc(a)}">`).join("");
  rcUpdateHint();
  rcApplyMode();
}

function rcApplyMode() {
  const editing = _rc.editing;
  $("#rcReadOnly").classList.add("hidden");
  $("#rcLockedActions").classList.toggle("hidden", editing);
  $("#rcEditActions").classList.toggle("hidden", !editing);
  $("#rcEditBanner").classList.toggle("hidden", !editing);
  $$("#mstRates input").forEach(inp => { inp.disabled = !editing; });
  $$("#mstRates .rc-edit-only").forEach(el => el.classList.toggle("hidden", !editing));
}

function rcUpdateHint() {
  const inp = $('#pane-eee-rates [data-rc="upgrade_minutes"]');
  const m = parseInt(inp && inp.value, 10);
  $("#rcUpgradeHint").textContent = Number.isFinite(m) ? `= ${Math.floor(m / 60)} h ${m % 60} m` : "";
}

function rcLoad() {
  return mstRead("rc", () => _rc, "/api/eee-taxi/rate-cards/pwc", "the PWC rates", data => {
    _rc.saved = data.rates;
    _rc.defaults = data.defaults;
    rcFill(data.rates);
    $("#rcMeta").textContent = rcMetaText(data);
  }, rcLoad);
}

// Collect the form; returns null (and marks the first bad field) when invalid.
function rcCollect() {
  const out = {};
  const bad = inp => { inp.classList.add("invalid"); inp.focus(); return null; };
  for (const inp of rcInputs()) {
    inp.classList.remove("invalid");
    if (inp.value === "" || !inp.checkValidity()) return bad(inp);
    out[inp.dataset.rc] = inp.value;
  }
  const readRows = (sel, keys) => {
    const rows = [];
    for (const tr of $$(sel + " tbody tr")) {
      const row = {};
      for (const k of keys) {
        const inp = tr.querySelector(`[data-k="${k}"]`);
        inp.classList.remove("invalid");
        if (!inp.value.trim() || !inp.checkValidity()) return bad(inp);
        row[k] = inp.value.trim();
      }
      rows.push(row);
    }
    return rows;
  };
  out.routes = readRows("#rcRoutes", ["from_area", "to_area", "fare"]);
  if (!out.routes) return null;
  out.zone_areas = readRows("#rcZones", ["zone", "area"]);
  if (!out.zone_areas) return null;
  return out;
}

function rcDiff(before, after) {
  const lines = [];
  for (const k of Object.keys(RC_LABELS)) {
    if (rcNum(before[k]) !== rcNum(after[k])) {
      lines.push({ kind: "changed", text: `${RC_LABELS[k]}: ${rcNum(before[k])} → ${rcNum(after[k])}` });
    }
  }
  const keyed = (list, keyFn) => new Map(list.map(x => [keyFn(x), x]));
  const rk = r => (r.from_area + "→" + r.to_area).toLowerCase().replace(/\s+/g, " ");
  const rb = keyed(before.routes || [], rk), ra = keyed(after.routes || [], rk);
  for (const [k, r] of ra) {
    const old = rb.get(k);
    const name = `${r.from_area} → ${r.to_area}`;
    if (!old) lines.push({ kind: "added", text: `Route added: ${name} = ₹${rcNum(r.fare)}` });
    else if (rcNum(old.fare) !== rcNum(r.fare)) lines.push({ kind: "changed", text: `Route ${name}: ₹${rcNum(old.fare)} → ₹${rcNum(r.fare)}` });
  }
  for (const [k, r] of rb) if (!ra.has(k)) lines.push({ kind: "removed", text: `Route deleted: ${r.from_area} → ${r.to_area} (was ₹${rcNum(r.fare)})` });
  const zk = z => z.zone.toLowerCase().replace(/\s+/g, " ");
  const zb = keyed(before.zone_areas || [], zk), za = keyed(after.zone_areas || [], zk);
  for (const [k, z] of za) {
    const old = zb.get(k);
    if (!old) lines.push({ kind: "added", text: `Zone added: ${z.zone} → ${z.area}` });
    else if (old.area !== z.area) lines.push({ kind: "changed", text: `Zone ${z.zone}: ${old.area} → ${z.area}` });
  }
  for (const [k, z] of zb) if (!za.has(k)) lines.push({ kind: "removed", text: `Zone deleted: ${z.zone} (was ${z.area})` });
  return lines;
}

function rcEnterEditMode() {
  _rc.editing = true;
  rcApplyMode();
}

// The masters ask for no password (the user, 18 Dec 2026): the server checks the Edit right on the page. A page is
// being edited when its own `editing` says so, never when a password is there: until 24 Dec 2026 five rate cards
// went by the password, which had been empty since that day, so their Edit button did nothing.
function rcStartEdit() {
  if (!_rc.saved) return;
  rcHideMsg();
  rcEnterEditMode();
}

function rcCancelEdit() {
  rcFill(_rc.saved);
  _rc.editing = false;
  rcApplyMode();
  rcShowMsg("Edits discarded. The rate card is locked again.", true);
}

function rcFillDefaults() {
  if (!_rc.defaults) return;
  rcFill(_rc.defaults);
  rcShowMsg("Default values filled in. Review & save to apply them.", true);
}

function rcReview() {
  rcHideMsg();
  const after = rcCollect();
  if (!after) { rcShowMsg("Please fill in every field with a valid value.", false); return; }
  const changes = rcDiff(_rc.saved, after);
  if (!changes.length) { rcShowMsg("No changes to save.", true); return; }
  const colour = { added: "var(--ok)", removed: "var(--err)", changed: "var(--text)" };
  const list = `<ul style="margin:6px 0 0 18px;max-height:300px;overflow:auto;font-size:13.5px;line-height:1.8;">
      ${changes.map(c => `<li style="color:${colour[c.kind]}">${rcEsc(c.text)}</li>`).join("")}
    </ul>`;
  rcModal({
    title: `Confirm ${changes.length} change${changes.length > 1 ? "s" : ""}`,
    sub: "These rates will be used for every new calculation and batch.",
    bodyHtml: list,
    okText: "Confirm & save",
    onOk: async () => {
      const data = await api("/api/eee-taxi/rate-cards/pwc", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rates: after }),
      });
      _rc.saved = data.rates;
      _rc.editing = false;
      rcFill(data.rates);
      $("#rcMeta").textContent = rcMetaText(data);
      mstDashSaved("pwc", data);
      rcShowMsg(`Saved ${changes.length} change${changes.length > 1 ? "s" : ""}. The rate card is locked again.`, true);
    },
  });
}

let _cc = { saved: null, editing: false };

function ccShowMsg(text, ok, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function ccHideMsg() { appSay(""); }
function ccHideImportNote() { $("#ccImportNote").classList.add("hidden"); }
function ccNorm(v) { return String(v || "").toUpperCase().replace(/[^A-Z0-9]/g, ""); }

function ccRow(r = { vehicle_no: "", cost_centre: "" }) {
  return `<tr>
    <td><input type="text" maxlength="20" data-k="vehicle_no" value="${rcEsc(r.vehicle_no)}" aria-label="Car number"></td>
    <td><input type="text" maxlength="100" data-k="cost_centre" value="${rcEsc(r.cost_centre)}" aria-label="Cost centre name in Tally"></td>
    <td><button class="btn danger xs cc-edit-only" title="Delete" onclick="this.closest('tr').remove();ccFilter()">✕</button></td>
  </tr>`;
}

function ccFill(rows) {
  $("#ccTable tbody").innerHTML = rows.map(ccRow).join("");
  ccFilter();
  ccApplyMode();
}

function ccApplyMode() {
  const editing = _cc.editing;
  $("#ccLockedActions").classList.toggle("hidden", editing);
  $("#ccEditActions").classList.toggle("hidden", !editing);
  $("#ccEditBanner").classList.toggle("hidden", !editing);
  $$("#ccTable tbody input").forEach(inp => { inp.disabled = !editing; });
  $$("#mstCc .cc-edit-only").forEach(el => el.classList.toggle("hidden", !editing));
}

function ccFilter() {
  const q = ccNorm($("#ccSearch").value) || ($("#ccSearch").value || "").trim().toLowerCase();
  let shown = 0, total = 0;
  $$("#ccTable tbody tr").forEach(tr => {
    total++;
    const text = [...tr.querySelectorAll("input")].map(i => i.value).join(" ");
    const hit = !q || ccNorm(text).includes(q) || text.toLowerCase().includes(q);
    tr.classList.toggle("hidden", !hit);
    if (hit) shown++;
  });
  $("#ccCount").textContent = q ? `${shown} of ${total} shown` : `${total} car${total === 1 ? "" : "s"}`;
  $("#ccEmpty").classList.toggle("hidden", total > 0);
  $("#ccTable").classList.toggle("hidden", total === 0);
}

function ccMetaText(data) {
  const n = data.rows.length;
  if (!n) return "No cost centres saved yet.";
  const cars = `${n} car${n === 1 ? "" : "s"}`;
  return data.updated_at
    ? `${cars} · last changed by ${data.updated_by} on ${new Date(data.updated_at).toLocaleString("en-IN")}`
    : cars;
}

function ccLoad() {
  return mstRead("cc", () => _cc, "/api/eee-taxi/cost-centres", "the cost centres", data => {
    _cc.saved = data.rows;
    ccHideImportNote();
    ccFill(data.rows);
    $("#ccMeta").textContent = ccMetaText(data);
  }, ccLoad);
}

function ccStartEdit() {
  if (!_cc.saved) return;
  ccHideMsg();
  _cc.editing = true; ccApplyMode();
}

function ccCancelEdit() {
  _cc.editing = false;
  ccFill(_cc.saved);
  ccHideImportNote();
  ccShowMsg("Edits discarded. The cost centres are locked again.", true);
}

function ccAddRow() {
  $("#ccSearch").value = "";
  $("#ccTable tbody").insertAdjacentHTML("afterbegin", ccRow());
  ccFilter();
  ccApplyMode();
  $("#ccTable tbody tr:first-child input").focus();
}

// Rows from the table, normalised and sorted; null (with the bad field marked) when invalid.
function ccCollect() {
  const rows = [];
  const seen = new Set();
  const bad = (inp, msg) => {
    $("#ccSearch").value = "";
    ccFilter();
    inp.classList.add("invalid");
    inp.focus();
    ccShowMsg(msg, false);
    return null;
  };
  for (const tr of $$("#ccTable tbody tr")) {
    const vIn = tr.querySelector('[data-k="vehicle_no"]');
    const nIn = tr.querySelector('[data-k="cost_centre"]');
    vIn.classList.remove("invalid");
    nIn.classList.remove("invalid");
    const vehicle_no = ccNorm(vIn.value);
    const cost_centre = nIn.value.trim();
    if (!vehicle_no && !cost_centre) continue;   // an untouched new row
    if (!vehicle_no) return bad(vIn, "Enter the car number.");
    if (!cost_centre) return bad(nIn, `Enter the Tally cost centre name for ${vehicle_no}.`);
    if (seen.has(vehicle_no)) return bad(vIn, `${vehicle_no} is listed twice.`);
    seen.add(vehicle_no);
    rows.push({ vehicle_no, cost_centre });
  }
  return rows.sort((a, b) => a.vehicle_no.localeCompare(b.vehicle_no));
}

function ccDiff(before, after) {
  const b = new Map(before.map(r => [r.vehicle_no, r.cost_centre]));
  const a = new Map(after.map(r => [r.vehicle_no, r.cost_centre]));
  const lines = [];
  for (const [car, name] of a) {
    if (!b.has(car)) lines.push({ kind: "added", text: `Added: ${car} → ${name}` });
    else if (b.get(car) !== name) lines.push({ kind: "changed", text: `${car}: ${b.get(car)} → ${name}` });
  }
  for (const [car, name] of b) if (!a.has(car)) lines.push({ kind: "removed", text: `Deleted: ${car} (was ${name})` });
  return lines;
}

function ccReview() {
  ccHideMsg();
  const after = ccCollect();
  if (!after) return;
  const changes = ccDiff(_cc.saved, after);
  if (!changes.length) { ccShowMsg("No changes to save.", true); return; }
  const colour = { added: "var(--ok)", removed: "var(--err)", changed: "var(--text)" };
  const list = `<ul style="margin:6px 0 0 18px;max-height:300px;overflow:auto;font-size:13.5px;line-height:1.8;">
      ${changes.map(c => `<li style="color:${colour[c.kind]}">${rcEsc(c.text)}</li>`).join("")}
    </ul>`;
  rcModal({
    title: `Confirm ${changes.length} change${changes.length > 1 ? "s" : ""}`,
    sub: "These names will be used to tag invoice lines in the Tally export.",
    bodyHtml: list,
    okText: "Confirm & save",
    onOk: async () => {
      const data = await api("/api/eee-taxi/cost-centres", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rows: after }),
      });
      _cc.saved = data.rows;
      _cc.editing = false;
      ccFill(data.rows);
      ccHideImportNote();
      $("#ccMeta").textContent = ccMetaText(data);
      ccShowMsg(`Saved ${changes.length} change${changes.length > 1 ? "s" : ""}. The cost centres are locked again.`, true);
    },
  });
}

// Read the Tally Excel, merge it into the table (file wins) and explain what happened.
async function ccImport(input) {
  const file = input.files && input.files[0];
  input.value = "";
  if (!file) return;
  ccHideMsg();
  ccHideImportNote();
  const fd = new FormData();
  fd.append("file", file);
  let data;
  try {
    data = await api("/api/eee-taxi/cost-centres/import-tally", { method: "POST", body: fd });
  } catch (e) {
    ccShowMsg("Could not read the file: " + e.message, false);
    return;
  }
  const current = new Map();
  $$("#ccTable tbody tr").forEach(tr => {
    const car = ccNorm(tr.querySelector('[data-k="vehicle_no"]').value);
    const name = tr.querySelector('[data-k="cost_centre"]').value.trim();
    if (car) current.set(car, name);
  });
  const fromFile = new Set(data.rows.map(r => r.vehicle_no));
  const keptOnly = [...current.keys()].filter(car => !fromFile.has(car)).sort();
  const merged = new Map(current);
  data.rows.forEach(r => merged.set(r.vehicle_no, r.cost_centre));
  $("#ccSearch").value = "";
  ccFill([...merged].map(([vehicle_no, cost_centre]) => ({ vehicle_no, cost_centre }))
    .sort((a, b) => a.vehicle_no.localeCompare(b.vehicle_no)));

  const mono = s => `<span class="mono">${rcEsc(s)}</span>`;
  const items = [];
  if (data.picked.length) {
    items.push(`${data.picked.length} car${data.picked.length > 1 ? "s are" : " is"} in Tally twice; the name with the model was used: ` +
      data.picked.map(p => `${mono(p.chosen)} (not ${p.others.map(mono).join(", ")})`).join("; ") + ".");
  }
  const skipped = [...data.not_cars, ...data.multi_car];
  if (skipped.length) {
    items.push(`Skipped because they are not a single car: ${skipped.map(mono).join(", ")}.`);
  }
  if (keptOnly.length) {
    items.push(`Kept from before but not in this file: ${keptOnly.map(mono).join(", ")}. Delete them if they no longer exist in Tally.`);
  }
  const note = $("#ccImportNote");
  note.innerHTML = `<b>Read ${data.rows.length} cars from ${rcEsc(file.name)}.</b> Nothing is saved until you click Review &amp; save.` +
    (items.length ? `<ul>${items.map(i => `<li>${i}</li>`).join("")}</ul>` : "");
  note.classList.remove("hidden");
}

function rcAddRoute() { $("#rcRoutes tbody").insertAdjacentHTML("beforeend", rcRouteRow()); rcApplyMode(); $("#rcRoutes tbody tr:last-child input").focus(); }
function rcAddZone()  { $("#rcZones tbody").insertAdjacentHTML("beforeend", rcZoneRow());  rcApplyMode(); $("#rcZones tbody tr:last-child input").focus(); }

// Row-at-a-time editing shared by the vehicle and driver masters.
// One row's form: a wide dialog with the fields side by side under headings, so nothing needs scrolling.
function mstRowForm(title, fields, row, onSave, choices = {}, sections = [["Details", Object.keys(fields)]], locked = []) {
  const control = id => locked.includes(id) ? `<input type="text" data-f="${id}" value="${rcEsc(row[id] || "")}" readonly tabindex="-1">` : choices[id]
    ? `<select data-f="${id}">${choices[id].map(o => `<option${o === row[id] ? " selected" : ""}>${rcEsc(o)}</option>`).join("")}</select>`
    : `<input type="text" data-f="${id}" value="${rcEsc(row[id] || "")}" autocomplete="off">`;
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="mstFormTitle" novalidate>
      <h3 id="mstFormTitle">${rcEsc(title)}</h3>
      ${sections.map(([heading, ids]) => `<fieldset><legend>${rcEsc(heading)}</legend><div class="mis-grid">${ids.map(id => `<label>${rcEsc(fields[id])}${control(id)}</label>`).join("")}</div></fieldset>`).join("")}
      <div class="text-err" data-err style="min-height:18px;margin-top:10px;" aria-live="assertive"></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Done</button></div>
    </form>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.querySelector("[data-cancel]").onclick = close;
  // The form waits for the save: it closes when the row is kept, and stays open with the reason when it is not.
  // (Until Q-18 it closed at once, and a refusal came up as "Something went wrong" with what was typed gone.)
  wrap.querySelector("form").addEventListener("submit", async event => {
    event.preventDefault();
    const values = Object.fromEntries([...wrap.querySelectorAll("[data-f]")].map(input => [input.dataset.f, input.value.trim()]));
    const done = wrap.querySelector("[type=submit]"), err = wrap.querySelector("[data-err]");
    done.disabled = true; err.textContent = "";
    try { await onSave(values); close(); } catch (error) { err.textContent = error.message; done.disabled = false; }
  });
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  (wrap.querySelector("[data-f]:not([readonly])") || wrap.querySelector("[data-cancel]")).focus();
}
// Saves the master as it is stored (not edits still unsaved, so the button is hidden while editing).
// master: "vehicles" or "drivers"; only: "" every row, or which ones (available / unavailable,
// active / deactive). The file is named for what is in it.
async function mstDownload(master, button, message, only = "") {
  button.disabled = true;
  try {
    const where = `/api/eee-taxi/${master}/export${only ? `?only=${encodeURIComponent(only)}` : ""}`;
    const resp = await waitFetch("Making the Excel…", where, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    const url = URL.createObjectURL(await resp.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = ((resp.headers.get("content-disposition") || "").match(/filename="([^"]+)"/) || [])[1] || master + ".xlsx";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    message("");
  } catch (error) { message("Could not download the Excel: " + error.message); }
  finally { button.disabled = false; }
}
function mstConfirmDelete(title, onDelete) {
  rcModal({ title, okText: "Delete", danger: true, onOk: () => onDelete() });
}

// Buyer entity masters are separate for PWC and EY.
let _cm = { saved: null, editing: false, profile: "" };   // profile: whose entities these are
const CM_STATES = {"01":"Jammu and Kashmir","02":"Himachal Pradesh","03":"Punjab","04":"Chandigarh","05":"Uttarakhand","06":"Haryana","07":"Delhi","08":"Rajasthan","09":"Uttar Pradesh","10":"Bihar","11":"Sikkim","12":"Arunachal Pradesh","13":"Nagaland","14":"Manipur","15":"Mizoram","16":"Tripura","17":"Meghalaya","18":"Assam","19":"West Bengal","20":"Jharkhand","21":"Odisha","22":"Chhattisgarh","23":"Madhya Pradesh","24":"Gujarat","25":"Daman and Diu","26":"Dadra and Nagar Haveli","27":"Maharashtra","28":"Andhra Pradesh","29":"Karnataka","30":"Goa","31":"Lakshadweep","32":"Kerala","33":"Tamil Nadu","34":"Puducherry","35":"Andaman and Nicobar Islands","36":"Telangana","37":"Andhra Pradesh","38":"Ladakh"};
function cmProfile() { return $("#cmProfile").value; }
function cmShowMsg(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function cmRow(r = {}) {
  const gstin = r.gstin || "";
  const state = r.state_name || CM_STATES[gstin.slice(0, 2)] || (gstin.length >= 2 ? "Unknown state code" : "");
  return `<tr>
    <td><input data-cm="gstin" maxlength="15" value="${rcEsc(gstin)}" aria-label="GSTIN" oninput="cmUpdateState(this)"></td>
    <td><input data-cm="entity_name" maxlength="255" value="${rcEsc(r.entity_name || "")}" aria-label="Entity name"></td>
    <td><textarea data-cm="address" maxlength="600" rows="3" aria-label="Invoice address" style="width:100%;min-height:76px;box-sizing:border-box;white-space:pre-wrap;overflow-wrap:anywhere;resize:vertical;">${rcEsc(r.address || "")}</textarea></td>
    <td class="meta" data-cm-state>${rcEsc(state)}</td>
    <td><button class="btn danger xs cm-edit-only" title="Delete entity" onclick="this.closest('tr').remove();cmApplyMode()">×</button></td>
  </tr>`;
}
function cmUpdateState(input) {
  const gstin = input.value.trim().toUpperCase();
  input.value = gstin;
  input.closest("tr").querySelector("[data-cm-state]").textContent = CM_STATES[gstin.slice(0, 2)] || (gstin.length >= 2 ? "Unknown state code" : "");
}
function cmFill(rows) {
  _cm.saved = rows;
  cmRender();
  cmApplyMode();
}
function cmRender() {
  const name = (_cm.editing ? "" : $("#cmFilterName").value).trim().toLocaleLowerCase();
  const state = _cm.editing ? "" : $("#cmFilterState").value;
  const all = _cm.saved || [], rows = all.filter(r => {
    const gstinState = CM_STATES[(r.gstin || "").slice(0, 2)] || "Unknown state code";
    return (!name || (r.entity_name || "").toLocaleLowerCase().includes(name)) && (!state || gstinState === state);
  });
  $("#cmTable tbody").innerHTML = rows.map(cmRow).join("");
  $("#cmEmpty").classList.toggle("hidden", rows.length > 0);
  $("#cmTable").classList.toggle("hidden", rows.length === 0);
  $("#cmFilterCount").textContent = `${rows.length} of ${all.length} entities`;
  cmApplyMode();
}
function cmApplyMode() {
  const editing = _cm.editing;
  $("#cmProfile").disabled = editing;
  $("#cmEdit").classList.toggle("hidden", editing);
  $("#cmEdit").disabled = !_cm.saved;
  $("#cmAdd").classList.toggle("hidden", !editing);
  $("#cmCancel").classList.toggle("hidden", !editing);
  $("#cmSave").classList.toggle("hidden", !editing);
  $("#cmImportBtn").classList.toggle("hidden", !editing || cmProfile() !== "pwc");
  $("#cmFilterName").disabled = editing;
  $("#cmFilterState").disabled = editing;
  $$("#cmTable input, #cmTable textarea").forEach(input => { input.disabled = !editing; });
  $$("#cmTable .cm-edit-only").forEach(button => button.classList.toggle("hidden", !editing));
}
function cmMetaText(data) {
  const n = data.rows.length;
  const label = `${n} entity ${n === 1 ? "registration" : "registrations"}`;
  return data.updated_at ? `${label} · last changed by ${data.updated_by} on ${new Date(data.updated_at).toLocaleString("en-IN")}` : label;
}
function cmLoad() {
  const profile = cmProfile();
  // The other client is chosen: a state of its own, so that an answer still on its way for the first is not shown as its.
  if (_cm.profile !== profile) _cm = { saved: null, editing: false, profile };
  if ($("#cmFilterState").options.length === 1) {
    for (const name of [...new Set(Object.values(CM_STATES))].sort()) $("#cmFilterState").add(new Option(name, name));
  }
  return mstRead("cm", () => _cm, `/api/eee-taxi/clients?client_profile=${encodeURIComponent(profile)}`, "the client entities", data => {
    cmFill(data.rows);
    $("#cmMeta").textContent = cmMetaText(data);
  }, cmLoad);
}
function cmStartEdit() {
  if (!_cm.saved) return;
  cmShowMsg("");
  $("#cmFilterName").value = ""; $("#cmFilterState").value = ""; _cm.editing = true; cmRender();
}
function cmCancelEdit() {
  _cm.editing = false;
  cmFill(_cm.saved);
  cmShowMsg("Edits discarded. The client master is locked again.", true);
}
function cmAddRow() {
  $("#cmTable tbody").insertAdjacentHTML("afterbegin", cmRow());
  cmApplyMode();
  $("#cmTable tbody tr:first-child [data-cm=gstin]").focus();
}
async function cmImportWorkbook() {
  const input = $("#cmWorkbook"), file = input.files?.[0];
  if (!file) return;
  try {
    if (cmProfile() !== "pwc" || !_cm.editing) throw new Error("Unlock PWC master editing before importing.");
    if (!await ask(`Replace all ${_cm.saved.length} PWC registrations with the data in “${file.name}”? EY data will not change.`,
        { title: "Replace the PWC entity master", okText: "Replace", danger: true })) return;
    const form = new FormData(); form.append("file", file);
    const data = await api("/api/eee-taxi/clients/import?client_profile=pwc", {method:"POST", body:form});
    _cm.saved = data.rows; _cm.editing = false;
    $("#cmFilterName").value = ""; $("#cmFilterState").value = "";
    cmRender(); $("#cmMeta").textContent = cmMetaText(data);
    cmShowMsg(`Replaced the PWC entity master with ${data.rows.length} registrations from the workbook.`, true);
  } catch (error) { cmShowMsg("Workbook import failed: " + error.message); }
  finally { input.value = ""; }
}
function cmCollect() {
  const rows = [], seen = new Set();
  for (const tr of $$("#cmTable tbody tr")) {
    const fields = Object.fromEntries([...tr.querySelectorAll("[data-cm]")].map(el => [el.dataset.cm, el.value.trim()]));
    for (const el of tr.querySelectorAll("[data-cm]")) el.classList.remove("invalid");
    if (!fields.gstin && !fields.entity_name && !fields.address) continue;
    const fail = (key, message) => { const el = tr.querySelector(`[data-cm="${key}"]`); el.classList.add("invalid"); el.focus(); cmShowMsg(message); return null; };
    fields.gstin = fields.gstin.toUpperCase();
    if (!/^\d{2}[A-Z0-9]{13}$/.test(fields.gstin)) return fail("gstin", "Enter a valid 15-character GSTIN.");
    if (!fields.entity_name) return fail("entity_name", "Enter the legal entity name.");
    if (!fields.address) return fail("address", "Enter the full invoice address.");
    if (seen.has(fields.gstin)) return fail("gstin", `GSTIN ${fields.gstin} is listed more than once.`);
    seen.add(fields.gstin);
    rows.push(fields);
  }
  if (!rows.length) { cmShowMsg("Keep at least one entity in the client master."); return null; }
  return rows.sort((a, b) => a.gstin.localeCompare(b.gstin));
}
function cmReview() {
  const rows = cmCollect();
  if (!rows) return;
  const before = new Map(_cm.saved.map(r => [r.gstin, r]));
  const after = new Map(rows.map(r => [r.gstin, r]));
  const changes = [];
  for (const [gstin, row] of after) {
    if (!before.has(gstin)) changes.push(`Added ${gstin}: ${row.entity_name}`);
    else if (before.get(gstin).entity_name !== row.entity_name || before.get(gstin).address !== row.address) changes.push(`Changed ${gstin}: ${row.entity_name}`);
  }
  for (const [gstin, row] of before) if (!after.has(gstin)) changes.push(`Deleted ${gstin}: ${row.entity_name}`);
  if (!changes.length) { cmShowMsg("No changes to save.", true); return; }
  rcModal({ title: `Save ${changes.length} client master change${changes.length === 1 ? "" : "s"}`,
    sub: `${cmProfile().toUpperCase()} entries will be used for new batches.`,
    bodyHtml: `<ul style="margin:6px 0 0 18px;max-height:300px;overflow:auto;font-size:13.5px;line-height:1.8;">${changes.map(x => `<li>${rcEsc(x)}</li>`).join("")}</ul>`,
    okText: "Save client master",
    onOk: async () => {
      const url = `/api/eee-taxi/clients?client_profile=${encodeURIComponent(cmProfile())}`;
      const data = await api(url, {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify({rows})});
      _cm.saved = data.rows;
      _cm.editing = false;
      cmFill(data.rows);
      $("#cmMeta").textContent = cmMetaText(data);
      cmShowMsg(`Saved ${changes.length} change${changes.length === 1 ? "" : "s"}.`, true);
    }
  });
}

// EY has independent rate fields and persistence.
let _ey = { saved: null, editing: false };
const EY_FIELDS = {
  eyP2pFields: { p2p_per_minute: "Per minute (Rs)", p2p_per_km: "Per km (Rs)", p2p_grace_minutes: "Grace minutes", p2p_minimum: "Minimum fare (Rs)" },
  eyRentalFields: { extra_km_rate: "Extra km (Rs)", extra_minute_rate: "Extra minute (Rs)", rental_grace_minutes: "Extra-time grace minutes", night_charge: "Rental night charge (Rs)", night_start_hour: "Night starts hour (0–23)", night_start_minute: "Night starts minute (0–59)", night_end_hour: "Night ends hour (0–23)", night_end_minute: "Night ends minute (0–59)" },
  eyUpgradeFields: { medium_upgrade_minutes: "4/40 to 6/60 after total minutes", medium_upgrade_kms: "4/40 to 6/60 after total km", large_upgrade_minutes: "Upgrade to 8/80 after total minutes", large_upgrade_kms: "Upgrade to 8/80 after total km" },
  eyTallyFields: { tally_company: "Exact Tally company name", tally_voucher_type: "Tally voucher type", tally_registration: "GST registration name", tally_sales_local: "Local rental ledger", tally_sales_interstate: "Interstate rental ledger", tally_toll: "Local toll and parking ledger", tally_toll_interstate: "Interstate toll and parking ledger", tally_cgst: "CGST ledger", tally_sgst: "SGST ledger", tally_igst: "IGST ledger" },
};
function eyMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function eyFill(rates) {
  for (const [container, fields] of Object.entries(EY_FIELDS)) {
    $("#" + container).innerHTML = Object.entries(fields).map(([name, label]) =>
      `<div><label class="field" for="ey-${name}">${rcEsc(label)}</label><input id="ey-${name}" data-ey="${name}" type="${name.startsWith("tally_") ? "text" : "number"}" ${name.startsWith("tally_") ? "" : 'min="0" step="any"'} value="${rcEsc(rates[name])}"></div>`).join("");
  }
  $("#eyPackageFields").innerHTML = rates.packages.map((pkg, i) => `<div class="grid-3" style="margin-top:10px;">${["fare", "hours", "kms"].map(key =>
    `<div><label class="field" for="ey-pkg-${i}-${key}">Package ${i+1} ${key}</label><input id="ey-pkg-${i}-${key}" type="number" min="1" step="1" data-ey-package="${i}" data-ey-key="${key}" value="${rcEsc(pkg[key])}"></div>`).join("")}</div>`).join("");
  eyApplyMode();
}
function eyApplyMode() {
  const editing = _ey.editing;
  $$("#mstEy input").forEach(el => { el.disabled = !editing; });
  $("#eyEdit").classList.toggle("hidden", editing);
  $("#eyEdit").disabled = !_ey.saved;
  $("#eyCancel").classList.toggle("hidden", !editing);
  $("#eySave").classList.toggle("hidden", !editing);
}
function eyLoad() {
  return mstRead("ey", () => _ey, "/api/eee-taxi/rate-cards/ey", "the EY rates", data => {
    _ey.saved = data.rates;
    $("#eyMeta").textContent = "EY · " + rcMetaText(data);
    eyFill(data.rates);
  }, eyLoad);
}
function eyStartEdit() {
  if (!_ey.saved) return;
  _ey.editing = true; eyApplyMode(); eyMessage("Editing EY rates. Review and save when ready.", true);
}
function eyCancelEdit() {
  _ey.editing = false;
  eyFill(_ey.saved);
  eyMessage("");
}
function eyReview() {
  const next = structuredClone(_ey.saved);
  $$("#mstEy [data-ey]").forEach(el => {
    next[el.dataset.ey] = el.type === "checkbox" ? el.checked : el.type === "number" ? Number(el.value) : el.value.trim();
  });
  $$("#mstEy [data-ey-package]").forEach(el => { next.packages[+el.dataset.eyPackage][el.dataset.eyKey] = Number(el.value); });
  // The server sends a rate as text ("1.5") and a number box gives a number: compared as they came, every rate read as
  // changed, and the page could never say that nothing was.
  const plain = value => JSON.stringify(value, (key, v) => (typeof v === "string" && v.trim() !== "" && isFinite(v) ? Number(v) : v));
  const changed = Object.keys(next).filter(k => plain(next[k]) !== plain(_ey.saved[k]));
  if (!changed.length) { eyMessage("No changes to save.", true); return; }
  const labels = Object.assign({}, ...Object.values(EY_FIELDS), {packages: "Rental packages"});
  const showValue = value => typeof value === "object" ? value.map(p => `${p.hours}h/${p.kms}km: Rs ${p.fare}`).join("; ") : String(value);
  rcModal({ title: "Save EY master changes", sub: "New batches use these rates. Existing batches keep their saved rates.",
    bodyHtml: `<table class="data-table"><thead><tr><th>Setting</th><th>Before</th><th>After</th></tr></thead><tbody>${changed.map(k => `<tr><td>${rcEsc(labels[k] || k)}</td><td>${rcEsc(showValue(_ey.saved[k]))}</td><td>${rcEsc(showValue(next[k]))}</td></tr>`).join("")}</tbody></table>`,
    okText: "Save EY master",
    onOk: async () => {
      const data = await api("/api/eee-taxi/rate-cards/ey", {method: "PUT", headers: {"Content-Type": "application/json"}, body: JSON.stringify({rates: next})});
      _ey.saved = data.rates;
      _ey.editing = false;
      eyFill(data.rates);
      $("#eyMeta").textContent = "EY · " + rcMetaText(data);
      mstDashSaved("ey", data);
      eyMessage("EY master saved.", true);
    }
  });
}
