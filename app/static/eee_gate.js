// Operations: IN/OUT, the hub gate (the user, 18 Dec 2026; AppSheet's "Trip Allocation"). The guard takes a cab
// OUT with a driver who has punched in on Truein, with the readings, a checklist and photos, and brings the same
// entry IN when it is back. On the page standard (pg-*): the stat cards, the chips, a table on a computer and
// cards on a phone. Uses $, $$, api, authHeaders, rcEsc, rcModal, eeeCan, hrDayText, dcShrink, driverPick,
// driverPickMarkup, driverPicked, driverFace, facesWatch from the other scripts.
const GT_API = "/api/eee-taxi/gate";
const GT_RIGHT = "ops.in_out";
const _gt = { page: null, lookups: null, chip: "out", pictures: new Map(), filters: {}, sort: null, wired: false, sending: 0 };
const GT_COLUMNS = [
  { key: "cab", name: "Cab", values: e => [e.vehicle_no], cell: e => `<b>${gtEsc(e.vehicle_no)}</b>` },
  { key: "driver", name: "Driver", values: e => [e.driver_name],
    cell: e => `<div class="gt-who">${driverFace(e.driver_name, e.driver_photo)}<div><b>${gtEsc(e.driver_name)}</b><span class="hr-sub">${gtEsc(e.driver_id || "Not in the master")}</span></div></div>` },
  { key: "out", name: "Out", dates: true, text: dayText, values: e => [(e.out_at || "").slice(0, 10)], order: e => e.out_at, cell: e => `${gtWhen(e.out_at)}<div class="meta">${gtEsc(e.out_by)}</div>` },
  { key: "in", name: "In", dates: true, text: dayText, values: e => [(e.in_at || "").slice(0, 10)], order: e => e.in_at,
    cell: e => (e.in_at ? `${gtWhen(e.in_at)}<div class="meta">${e.hours != null ? e.hours + " h" : ""}</div>` : "–") },
  { key: "kms_out", name: "Kms out", number: true, values: e => [e.kms_out_manual], cell: e => gtReading(e.kms_out_manual, e.kms_out) },
  { key: "kms_in", name: "Kms in", number: true, values: e => [e.kms_in_manual], cell: e => gtReading(e.kms_in_manual, e.kms_in) },
  { key: "run", name: "Run", number: true, values: e => [e.run_kms], cell: e => (e.run_kms != null ? `<b>${gtNum(e.run_kms, 1)}</b>` : "–") },
  { key: "charge", name: "Charge", number: true, values: e => [e.soc_out_manual], cell: e => gtCharge(e) },
  { key: "checks", name: "Checks", values: e => (e.missing_out.length || (e.status === "in" && e.missing_in.length) ? ["Something missing"] : ["All fine"]), cell: e => gtChecks(e) },
  { key: "photos", name: "Photos", number: true, values: e => [gtPhotoNumber(e)], cell: e => gtPhotoCount(e) },
  { key: "status", name: "Status", values: e => [e.status === "out" ? "OUT" : "IN"], cell: e => gtPill(e), card: "side" },
];
function gtReading(typed, tracker) { return gtNum(typed) + (tracker != null ? `<div class="gt-reading">tracker ${gtNum(tracker)}</div>` : ""); }

function gtEsc(text) { return esc(text); }
function gtSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function gtNum(value, digits = 0) { return fmtNum(value, { places: digits }); }
// "2026-12-18T09:21" (India's time, as the guard reads it) -> "09:21, 18 Dec"
function gtWhen(iso) {   // "2026-12-18T09:21" (India's time, as the guard reads it) -> "09:21, 18 Dec"
  if (!iso) return "–";
  const [day, clock] = iso.split("T");
  return `${clock || ""}, ${dayShort(day)}`;
}
function gtCan(act) { return eeeCan(GT_RIGHT, act); }

function gtInit() {
  $("#gtOutBtn").classList.toggle("hidden", !gtCan("a"));
  if (!_gt.wired) {
    _gt.wired = true;
    filterTable({ name: "gt", state: _gt, columns: GT_COLUMNS, searched: gtShown, render: gtRender, head: "#gtHead",
      clear: "#gtClear", search: "#gtSearch", ready: () => !!_gt.page });
    filterListen();
    window.addEventListener("beforeunload", gtLeaving);
  }
  // Opened on one driver or one cab: all their entries, not only the cab that is out.
  if (pgFindFor("#gtSearch")) Object.assign(_gt, { chip: pgFindHeld("#gtSearch") ? "all" : "out", filters: {} });
  gtLoad();
}
async function gtLoad() {
  try {
    _gt.page = await api(GT_API);
    gtRender();   // a read that worked clears nobody's message (Q-15): Retry takes its own away
  } catch (error) { gtSay("Could not load the gate register: " + error.message, false, () => gtLoad()); }
}
function gtChip(chip) { _gt.chip = chip; gtRender(); }
function gtShown() {
  const q = $("#gtSearch").value.trim().toLowerCase();
  return (_gt.page ? _gt.page.entries : []).filter(e => (_gt.chip === "all" || e.status === "out")
    && (!q || [e.vehicle_no, e.driver_name, e.driver_id].some(v => (v || "").toLowerCase().includes(q))));
}
function gtPill(entry) { return `<span class="gt-pill ${entry.status}">${entry.status === "out" ? "OUT" : "IN"}</span>`; }
function gtChecks(entry) {
  const out = entry.missing_out.length ? `<span class="gt-miss">Out: ${gtEsc(entry.missing_out.join(", "))}</span>` : "";
  const back = entry.status === "in" && entry.missing_in.length ? `<span class="gt-miss">In: ${gtEsc(entry.missing_in.join(", "))}</span>` : "";
  return out || back ? [out, back].filter(Boolean).join("<br>") : '<span class="mis-ok">All fine</span>';
}
function gtPhotoNumber(entry) { return Object.keys(entry.photos.out || {}).length + Object.keys(entry.photos.in || {}).length; }
function gtPhotoCount(entry) {
  const count = gtPhotoNumber(entry);
  if (entry.appsheet_photos && !count) return '<span class="meta">In AppSheet</span>';
  return count ? `<button type="button" class="btn secondary xs" ${onAttr("gtPhotosOpen", entry.id)}>${count} photo${count === 1 ? "" : "s"}</button>` : '<span class="meta">None</span>';
}
function gtActs(entry) {
  const acts = [];
  if (entry.status === "out" && gtCan("a")) acts.push(pgAct("IN", onAttr("gtInOpen", entry.id), "go"));
  if (gtCan("e")) acts.push(pgAct("Edit", onAttr("gtFixOpen", entry.id)));
  if (gtCan("d")) acts.push(pgAct("Delete", onAttr("gtRemove", entry.id), "del"));
  return acts.join(" ");
}
function gtCharge(entry) {
  const out = entry.soc_out_manual != null ? `${entry.soc_out_manual}%` : "–";
  return entry.status === "in" ? `${out} → ${entry.soc_in_manual != null ? `${entry.soc_in_manual}%` : "–"}` : out;
}
function gtRender() {
  const p = _gt.page;
  if (!p) return;
  const c = p.cards;
  $("#gtSub").textContent = `${hrDayText(p.day)} · ${c.out_now} out now · the last ${p.days} days`;
  // Each card a filter of one click (pg.js): a key of its own, and the chip it picks decided here.
  pgCards("#gtCards", [
    { key: "out", label: "Out now", value: gtNum(c.out_now), tone: "lead", on: _gt.chip === "out",
      onClick: () => gtChip("out") },
    { key: "out_today", label: "Out today", value: gtNum(c.out_today),
      on: _gt.chip === "all", onClick: () => gtChip("all") },
    { key: "in_today", label: "Back today", value: gtNum(c.in_today), on: _gt.chip === "all",
      note: c.avg_hours != null ? `${c.avg_hours} h a trip on average` : "",
      onClick: () => gtChip("all") },
    { key: "km_today", label: "Km today", value: gtNum(c.run_today), on: _gt.chip === "all",
      onClick: () => gtChip("all") },
  ]);
  pgChips("#gtChips", [{ key: "out", label: "Out now" }, { key: "all", label: `All of ${p.days} days` }], _gt.chip, gtChip);
  pgRender({ name: "gt", body: "#gtBody", table: "#gtRows", list: "#gtList", count: "#gtCount", noun: "entries",
    rows: gtShown, total: () => p.entries.length, key: e => e.id, empty: _gt.chip === "out" ? "No cab is out." : "Nothing in these days.",
    acts: ["a", "e", "d"].some(gtCan) ? gtActs : null, face: e => driverFace(e.driver_name, e.driver_photo),
    main: e => `${gtEsc(e.vehicle_no)} · ${gtEsc(e.driver_name)}`,
    meta: e => `Out ${gtWhen(e.out_at)}${e.in_at ? ` · In ${gtWhen(e.in_at)}` : ""}`,
    line: e => `Kms ${gtNum(e.kms_out_manual)}${e.status === "in" ? ` → ${gtNum(e.kms_in_manual)}` : ""} · ${gtCharge(e)}`,
    note: e => (e.run_kms != null ? gtNum(e.run_kms, 1) + " km" : ""), cardActs: e => `${gtPhotoCount(e)} ${gtActs(e)}` });
}

// ---- the forms: OUT, IN and a correction ----
function gtChecklist(prefix, values, checks) {
  return `<div class="gt-checks">${checks.map(([key, label]) =>
    `<label><input type="checkbox" data-check="${prefix}:${key}" ${values[key] === false ? "" : "checked"}>${gtEsc(label)}</label>`).join("")}</div>`;
}
function gtReadChecks(form, prefix) {
  const found = {};
  form.querySelectorAll(`[data-check^="${prefix}:"]`).forEach(box => { found[box.dataset.check.split(":")[1]] = box.checked; });
  return found;
}
function gtShots(phase, kinds) {
  return `<div class="gt-shots">${kinds.map(([kind, label]) =>
    `<label class="gt-shot" data-shot="${phase}:${kind}"><b>${gtEsc(label)}</b><span>Take photo</span><input type="file" accept="image/*" capture="environment"></label>`).join("")}</div>`;
}
// The photos chosen in a form, shrunk on the phone before they are sent: 1280px and JPEG, about 120 KB a photo where
// the other pages' 1600px gave 200 to 300 (measured on live, 30 Dec 2026). A cab's side is read at 1280 as well.
const GT_PHOTO_SIDE = 1280;
const GT_PHOTO_AT_ONCE = 3;   // photos sent side by side after the entry is saved
function gtWireShots(form, shots) {
  form.querySelectorAll(".gt-shot input").forEach(input => input.addEventListener("change", async () => {
    const slot = input.closest(".gt-shot"), file = input.files && input.files[0];
    if (!file) return;
    const small = await dcShrink(file, GT_PHOTO_SIDE);
    shots[slot.dataset.shot] = small;
    slot.classList.add("has");
    let img = slot.querySelector("img");
    if (!img) { img = document.createElement("img"); slot.insertBefore(img, slot.firstChild); }
    img.src = URL.createObjectURL(small);
    slot.querySelector("span").textContent = "Retake";
  }));
}
async function gtSendShots(entryId, shots) {
  const keys = Object.keys(shots), failed = {};
  let next = 0, sent = 0;
  const one = async () => {
    while (next < keys.length) {
      const key = keys[next++], [phase, kind] = key.split(":"), body = new FormData();
      body.append("file", shots[key], `${kind}.jpg`);
      try { await api(`${GT_API}/${encodeURIComponent(entryId)}/photos/${phase}/${kind}`, { method: "POST", body, wait: false }); sent += 1; }
      catch (error) { console.warn(`Gate photo ${key} not sent`, error); failed[key] = shots[key]; }
      gtPhotoProgress(sent + Object.keys(failed).length, keys.length);
    }
  };
  await Promise.all(Array.from({ length: Math.min(GT_PHOTO_AT_ONCE, keys.length) }, one));
  return { sent, failed };
}
// The entry is saved and the form closed first; its photos then go up while the guard carries on (the user, 30 Dec
// 2026: the guard waited for seven photos one after another). Leaving the page while they go asks first.
// One strip says how far the photos have gone, its words changed as they go, and it leaves when they are all in.
function gtPhotoProgress(done, total) {
  const words = `Sending photos: ${done} of ${total} sent…`;
  if (_gt.progress && _gt.progress.isConnected) _gt.progress.querySelector(".toast-text").textContent = words;
  else _gt.progress = appSay(words, { tone: "info", stay: true });
}
async function gtPhotosAfter(entryId, shots, what) {
  if (!Object.keys(shots).length) return;
  _gt.sending += 1;
  gtPhotoProgress(0, Object.keys(shots).length);
  try {
    const { sent, failed } = await gtSendShots(entryId, shots);
    const left = Object.keys(failed).length;
    if (_gt.progress) { _gt.progress.remove(); _gt.progress = null; }
    if (left) gtSay(`${what}: ${left} photo${left === 1 ? "" : "s"} could not be sent.`, false, () => gtPhotosAfter(entryId, failed, what));
    else gtSay(`${what}: ${sent} photo${sent === 1 ? "" : "s"} kept.`, true);
    if (_gt.page) gtLoad();
  } finally { _gt.sending -= 1; }
}
function gtLeaving(event) { if (_gt.sending) { event.preventDefault(); event.returnValue = ""; } }

function gtModal(html) {
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" novalidate>${html}</form>`;
  document.body.appendChild(wrap);
  const form = wrap.querySelector("form"), err = wrap.querySelector("[data-err]");
  const close = () => wrap.remove();
  form.querySelector("[data-cancel]").onclick = close;
  wrap.addEventListener("keydown", event => { if (event.key === "Escape" && document.body.lastElementChild === wrap) close(); });
  return { wrap, form, err, close };
}
function gtNumber(form, key) {
  const value = form.querySelector(`[data-gt="${key}"]`).value.trim();
  return value === "" ? null : Number(value);
}

// The cab is typed and picked, not scrolled for (the user, 30 Dec 2026): "3509", "GD3509" or "HR26GD" each find the
// cabs whose number holds what is typed, spaces and dashes ignored, the ones ending in it first.
function gtCabKey(text) { return String(text || "").toUpperCase().replace(/[^A-Z0-9]/g, ""); }
function gtCabMatches(cabs, typed) {
  const want = gtCabKey(typed);
  const found = cabs.filter(c => gtCabKey(c.vehicle_no).includes(want));
  return want ? found.sort((a, b) => Number(gtCabKey(b.vehicle_no).endsWith(want)) - Number(gtCabKey(a.vehicle_no).endsWith(want))) : found;
}
function gtCabChosen(input, cabs) {
  const key = gtCabKey(input.dataset.vehicle || input.value);
  return cabs.find(c => gtCabKey(c.vehicle_no) === key) || null;
}
function gtCabPick(input, cabs) {
  const list = input.parentElement.querySelector(".drv-list");
  let shown = [];
  input.addEventListener("input", () => { delete input.dataset.vehicle; });
  listPick(input, list, {
    find: typing => {
      shown = gtCabMatches(cabs, typing ? input.value : "").slice(0, 60);
      return { lines: shown.map(c => `<span><b>${gtEsc(c.vehicle_no)}</b></span>${c.soc != null ? `<span class="drv-in">${gtEsc(c.soc)}%</span>` : ""}`),
        note: shown.length ? "" : "No cab in the hub has that number" };
    },
    pick: index => { const c = shown[index]; if (!c) return false; input.value = c.vehicle_no; input.dataset.vehicle = c.vehicle_no; return true; },
  });
}

async function gtOutOpen() {
  try { _gt.lookups = await api(`${GT_API}/lookups`); }
  catch (error) { gtSay("Could not get the cabs and drivers: " + error.message, false, () => gtOutOpen()); return; }
  const look = _gt.lookups, shots = {};
  // Every cab offered here is IN by the gate's own rule (the user, 22 Dec 2026), so the master's old
  // typed availability is not shown beside it: it would read "Not Available" on a cab standing in the hub.
  const { form, err, close } = gtModal(`
    <h3>Cab OUT</h3>
    <p class="modal-sub">${look.attendance.available ? `${look.drivers.length} drivers punched in and not out · ${look.cabs.length} cabs in the hub` : gtEsc(look.attendance.note)}</p>
    <div class="mis-grid">
      <label>Cab *<div class="drv-pick"><input type="text" id="gtCab" placeholder="Type the number, e.g. 3509" autocomplete="off" autocapitalize="characters" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="gtCabList" /><ul class="drv-list hidden" id="gtCabList" role="listbox" aria-label="Cabs"></ul></div><span class="field-hint" id="gtCabHint"></span></label>
      <label>Model<input type="text" id="gtCabModel" readonly tabindex="-1" placeholder="Comes with the cab"></label>
      <label>Driver *${driverPickMarkup('<input type="text" id="gtDriver" placeholder="Type the driver\'s name" autocomplete="off" />', "gtDriverList")}</label>
      <label>Kms out (odometer) *<input type="number" data-gt="kms_manual" min="0" step="any" inputmode="decimal" required></label>
      <label>Charge % (SOC)<input type="number" data-gt="soc_manual" min="0" max="100" step="1" inputmode="numeric"></label>
    </div>
    <fieldset><legend>Checklist</legend>${gtChecklist("out", {}, look.checks)}</fieldset>
    <fieldset><legend>Photos</legend>${gtShots("out", look.photos.out)}</fieldset>
    <label>Remarks<input type="text" data-gt="remarks" maxlength="300"></label>
    <div class="mis-foot"><span class="text-err" data-err aria-live="assertive"></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save OUT</button></div>`);
  const input = form.querySelector("#gtDriver");
  driverPick(input, { drivers: () => look.drivers, label: d => `${d.name} (${d.truein_id})`,
    show: d => ({ name: d.name, id: d.truein_id, photo: d.photo, inactive: d.status === "Deactive", tag: d.in ? "In " + d.in : "" }) });
  const cab = form.querySelector("#gtCab"), model = form.querySelector("#gtCabModel");
  gtCabPick(cab, look.cabs);
  cab.addEventListener("input", () => { model.value = ""; $("#gtCabHint").textContent = ""; });
  cab.addEventListener("change", () => {
    const chosen = gtCabChosen(cab, look.cabs);
    model.value = chosen ? chosen.make || "" : "";
    $("#gtCabHint").textContent = chosen && chosen.kms != null ? `Tracker reads ${gtNum(chosen.kms)} km${chosen.soc != null ? `, ${chosen.soc}%` : ""} right now` : "";
    const kms = form.querySelector('[data-gt="kms_manual"]'), soc = form.querySelector('[data-gt="soc_manual"]');
    if (chosen && chosen.kms != null && !kms.value) kms.value = Math.round(chosen.kms);
    if (chosen && chosen.soc != null && !soc.value) soc.value = chosen.soc;
  });
  gtWireShots(form, shots);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const driver = driverPicked(input);
    const chosenCab = gtCabChosen(cab, look.cabs);
    if (!chosenCab) { err.textContent = "Choose the cab from the list."; return; }
    if (!driver) { err.textContent = "Choose the driver from the list."; return; }
    if (gtNumber(form, "kms_manual") == null) { err.textContent = "Read the odometer: Kms out is needed."; return; }
    form.querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      const entry = await api(GT_API, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        vehicle_no: chosenCab.vehicle_no, driver_id: driver.truein_id, kms_manual: gtNumber(form, "kms_manual"), soc_manual: gtNumber(form, "soc_manual"),
        checks: gtReadChecks(form, "out"), remarks: form.querySelector('[data-gt="remarks"]').value.trim() }) });
      close();
      gtSay(`${entry.vehicle_no} is out with ${entry.driver_name}.`, true);
      await gtLoad();
      gtPhotosAfter(entry.id, shots, `${entry.vehicle_no} out`);
    } catch (error) { err.textContent = error.message; form.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  });
  cab.focus();
}

async function gtInOpen(id) {
  const entry = _gt.page.entries.find(e => e.id === id);
  if (!entry) return;
  const shots = {};
  const { form, err, close } = gtModal(`
    <h3>Cab IN · ${gtEsc(entry.vehicle_no)}</h3>
    <p class="modal-sub">${gtEsc(entry.driver_name)} · out at ${gtWhen(entry.out_at)} · Kms out ${gtNum(entry.kms_out_manual)}</p>
    <div class="mis-grid">
      <label>Kms in (odometer) *<input type="number" data-gt="kms_manual" min="0" step="any" inputmode="decimal" required></label>
      <label>Charge % (SOC)<input type="number" data-gt="soc_manual" min="0" max="100" step="1" inputmode="numeric"></label>
    </div>
    <fieldset><legend>Checklist</legend>${gtChecklist("in", {}, _gt.page.checks)}</fieldset>
    <fieldset><legend>Photos</legend>${gtShots("in", _gt.page.photos.in)}</fieldset>
    <label>Remarks<input type="text" data-gt="remarks" maxlength="300"></label>
    <div class="mis-foot"><span class="text-err" data-err aria-live="assertive"></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save IN</button></div>`);
  gtWireShots(form, shots);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (gtNumber(form, "kms_manual") == null) { err.textContent = "Read the odometer: Kms in is needed."; return; }
    form.querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      await api(`${GT_API}/${encodeURIComponent(id)}/in`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        kms_manual: gtNumber(form, "kms_manual"), soc_manual: gtNumber(form, "soc_manual"), checks: gtReadChecks(form, "in"),
        remarks: form.querySelector('[data-gt="remarks"]').value.trim() }) });
      close();
      gtSay(`${entry.vehicle_no} is in.`, true);
      await gtLoad();
      gtPhotosAfter(id, shots, `${entry.vehicle_no} in`);
    } catch (error) { err.textContent = error.message; form.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  });
  form.querySelector('[data-gt="kms_manual"]').focus();
}

// A correction by someone with Edit: the readings, the checklists and the remarks; photos can be added again.
function gtFixOpen(id) {
  const entry = _gt.page.entries.find(e => e.id === id);
  if (!entry) return;
  const shots = {}, back = entry.status === "in";
  const field = (label, key, value, attrs) => `<label>${label}<input type="number" data-gt="${key}" value="${value == null ? "" : gtEsc(value)}" ${attrs}></label>`;
  const { form, err, close } = gtModal(`
    <h3>Edit · ${gtEsc(entry.vehicle_no)}</h3>
    <p class="modal-sub">${gtEsc(entry.driver_name)} · out ${gtWhen(entry.out_at)}${back ? ` · in ${gtWhen(entry.in_at)}` : ""}</p>
    <div class="mis-grid">
      ${field("Kms out", "kms_out_manual", entry.kms_out_manual, 'min="0" step="any"')}${field("Charge % out", "soc_out_manual", entry.soc_out_manual, 'min="0" max="100"')}
      ${back ? field("Kms in", "kms_in_manual", entry.kms_in_manual, 'min="0" step="any"') + field("Charge % in", "soc_in_manual", entry.soc_in_manual, 'min="0" max="100"') : ""}
    </div>
    <fieldset><legend>Checklist out</legend>${gtChecklist("out", entry.checks_out, _gt.page.checks)}</fieldset>
    ${back ? `<fieldset><legend>Checklist in</legend>${gtChecklist("in", entry.checks_in, _gt.page.checks)}</fieldset>` : ""}
    <label>Remarks out<input type="text" data-gt="remarks_out" value="${gtEsc(entry.remarks_out)}" maxlength="300"></label>
    ${back ? `<label>Remarks in<input type="text" data-gt="remarks_in" value="${gtEsc(entry.remarks_in)}" maxlength="300"></label>` : ""}
    <fieldset><legend>Photos out</legend>${gtShots("out", _gt.page.photos.out)}</fieldset>
    ${back ? `<fieldset><legend>Photos in</legend>${gtShots("in", _gt.page.photos.in)}</fieldset>` : ""}
    <div class="mis-foot"><span class="text-err" data-err aria-live="assertive"></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save</button></div>`);
  gtWireShots(form, shots);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    form.querySelectorAll("button").forEach(b => { b.disabled = true; });
    const body = { kms_out_manual: gtNumber(form, "kms_out_manual"), soc_out_manual: gtNumber(form, "soc_out_manual"),
      checks_out: gtReadChecks(form, "out"), remarks_out: form.querySelector('[data-gt="remarks_out"]').value.trim() };
    if (back) Object.assign(body, { kms_in_manual: gtNumber(form, "kms_in_manual"), soc_in_manual: gtNumber(form, "soc_in_manual"),
      checks_in: gtReadChecks(form, "in"), remarks_in: form.querySelector('[data-gt="remarks_in"]').value.trim() });
    try {
      await api(`${GT_API}/${encodeURIComponent(id)}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const photos = await gtSendShots(id, shots);
      close();
      await gtLoad();
      gtSay(`Saved.${photos.sent ? ` ${photos.sent} photo${photos.sent === 1 ? "" : "s"} kept.` : ""}`, true);
    } catch (error) { err.textContent = error.message; form.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  });
}

function gtRemove(id) {
  const entry = _gt.page.entries.find(e => e.id === id);
  if (!entry) return;
  rcModal({ title: `Delete the entry of ${entry.vehicle_no}?`, sub: `${entry.driver_name}, out at ${gtWhen(entry.out_at)}. Its photos go with it.`, okText: "Delete",
    onOk: async () => { await api(`${GT_API}/${encodeURIComponent(id)}`, { method: "DELETE" }); await gtLoad(); gtSay("Entry deleted.", true); } });
}

// ---- the photos: fetched with the login and kept for the visit; a tap opens the full picture ----
function gtPictureUrl(address) {
  if (_gt.pictures.has(address)) return _gt.pictures.get(address);
  const promise = fetch(address, { headers: authHeaders() }).then(response => {
    if (!response.ok) throw new Error("The photo could not be opened.");
    return response.blob();
  }).then(blob => URL.createObjectURL(blob));
  _gt.pictures.set(address, promise);
  promise.catch(() => _gt.pictures.delete(address));
  return promise;
}
async function gtPhotoFull(entryId, fileId) {
  try { window.open(await gtPictureUrl(`${GT_API}/${encodeURIComponent(entryId)}/photos/${fileId}?inline=true`), "_blank"); }
  catch (error) { gtSay(error.message); }
}
function gtPhotosOpen(id) {
  const entry = _gt.page.entries.find(e => e.id === id);
  if (!entry) return;
  const labels = Object.fromEntries([..._gt.page.photos.out, ..._gt.page.photos.in]);
  const gallery = phase => Object.entries(entry.photos[phase] || {}).map(([kind, photo]) =>
    `<figure><img alt="${gtEsc(labels[kind] || kind)}" data-pic="${GT_API}/${encodeURIComponent(id)}/photos/${photo.id}/thumb?v=${gtEsc(photo.v)}" ${onAttr("gtPhotoFull", id, photo.id)}><figcaption>${gtEsc(labels[kind] || kind)}</figcaption></figure>`).join("") || '<p class="meta">No photos.</p>';
  const { form } = gtModal(`
    <h3>${gtEsc(entry.vehicle_no)} · ${gtEsc(entry.driver_name)}</h3>
    <p class="modal-sub">Out ${gtWhen(entry.out_at)}${entry.in_at ? ` · In ${gtWhen(entry.in_at)}` : ""}. Tap a photo for the full picture.</p>
    <fieldset><legend>Out</legend><div class="gt-gallery">${gallery("out")}</div></fieldset>
    ${entry.status === "in" ? `<fieldset><legend>In</legend><div class="gt-gallery">${gallery("in")}</div></fieldset>` : ""}
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Close</button></div>`);
  form.querySelectorAll("img[data-pic]").forEach(img => gtPictureUrl(img.dataset.pic).then(url => { img.src = url; }).catch(() => { img.alt = "Could not load"; }));
}
