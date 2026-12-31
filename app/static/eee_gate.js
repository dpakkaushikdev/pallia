// Operations: IN/OUT, the hub gate (the user, 18 Dec 2026; AppSheet's "Trip Allocation"). The guard takes a cab
// OUT with a driver who has punched in on Truein, with the readings, a checklist and photos, and brings the same
// entry IN when it is back. On the page standard (pg-*): the stat cards, the chips, a table on a computer and
// cards on a phone. Uses $, $$, api, authHeaders, rcEsc, rcModal, eeeCan, hrDayText, dcShrink, driverPick,
// driverPickMarkup, driverPicked, driverFace, facesWatch from the other scripts.
const GT_API = "/api/eee-taxi/gate";
const GT_RIGHT = "ops.in_out";
const _gt = { page: null, hist: null, lookups: null, chip: "out", pictures: new Map(), filters: {}, sort: null, wired: false, sending: 0, db: null, flushing: null, loose: [] };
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
    // Trip history (the user, 30 Dec 2026): the latest 15 trips back come with the page; older ones only by their dates.
    pgBand("#gtBand", { boxes: ["#gtFrom", "#gtTo"], blank: true, all: `The latest ${GT_LATEST} trips back`,
      quick: [["latest", `Latest ${GT_LATEST}`, () => ["", ""]], "today", "yesterday", "week", "month", "last"],
      load: gtHistLoad, shown: () => (!_gt.page ? null : _gt.hist ? [_gt.hist.date_from, _gt.hist.date_to] : "") });
    window.addEventListener("beforeunload", gtLeaving);
    window.addEventListener("online", () => gtQueueFlush());
  }
  // Opened on one driver or one cab: all their entries, not only the cab that is out.
  if (pgFindFor("#gtSearch")) Object.assign(_gt, { chip: pgFindHeld("#gtSearch") ? "history" : "out", filters: {} });
  gtLoad();
  gtQueueFlush();   // what an earlier visit could not send
}
async function gtLoad() {
  try {
    _gt.page = await api(GT_API);
    if (_gt.hist) {   // dates asked earlier stay asked: their trips are read again with the page (a correction, a delete)
      const { date_from, date_to } = _gt.hist;
      _gt.hist = await api(`${GT_API}/history?${new URLSearchParams({ date_from, date_to })}`, { wait: false });
    }
    gtRender();   // a read that worked clears nobody's message (Q-15): Retry takes its own away
  } catch (error) { gtSay("Could not load the gate register: " + error.message, false, () => gtLoad()); }
}
const GT_LATEST = 15;
// The trips back of the dates asked; with both boxes empty, back to the latest 15 that came with the page.
async function gtHistLoad() {
  const from = $("#gtFrom").value, to = $("#gtTo").value;
  if (!from && !to) { _gt.hist = null; gtRender(); return; }
  if (!from || !to) { gtSay("Pick both days, or neither for the latest trips back."); return; }
  const turn = pgBandStart("#gtBand");
  try {
    const hist = await api(`${GT_API}/history?${new URLSearchParams({ date_from: from, date_to: to })}`, { wait: "Getting the trips back…" });
    if (!pgBandLast("#gtBand", turn)) return;
    _gt.hist = hist;
    gtRender();
  } catch (error) { gtSay("Could not load the trip history: " + error.message, false, () => gtHistLoad()); }
  finally { pgBandEnd("#gtBand", turn); }
}
function gtEntry(id) { return [...(_gt.page ? _gt.page.entries : []), ...(_gt.hist ? _gt.hist.entries : [])].find(e => e.id === id); }
function gtChip(chip) { _gt.chip = chip === "all" ? "history" : chip; gtRender(); }
function gtTabRows() {
  if (!_gt.page) return [];
  if (_gt.chip === "out") return _gt.page.entries.filter(e => e.status === "out");
  return _gt.hist ? _gt.hist.entries : _gt.page.entries.filter(e => e.status !== "out");
}
function gtShown() {
  const q = $("#gtSearch").value.trim().toLowerCase();
  return gtTabRows().filter(e => !q || [e.vehicle_no, e.driver_name, e.driver_id].some(v => (v || "").toLowerCase().includes(q)));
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
  const hist = _gt.chip === "history";
  $("#gtSub").textContent = `${hrDayText(p.day)} · ${c.out_now} out now`;
  $("#gtBand").classList.toggle("hidden", !hist);
  pgBandShow("#gtBand");   // the band names what is on the page: the latest trips back, or the dates read
  // Each card a filter of one click (pg.js): Out now opens the cabs out, the day's other figures the trips back.
  pgCards("#gtCards", [
    { key: "out", label: "Out now", value: gtNum(c.out_now), tone: "lead", on: !hist, onClick: () => gtChip("out") },
    { key: "out_today", label: "Out today", value: gtNum(c.out_today) },
    { key: "in_today", label: "Back today", value: gtNum(c.in_today), on: hist,
      note: c.avg_hours != null ? `${c.avg_hours} h a trip on average` : "", onClick: () => gtChip("history") },
    { key: "km_today", label: "Km today", value: gtNum(c.run_today) },
  ]);
  pgChips("#gtChips", [{ key: "out", label: "Out now" }, { key: "history", label: "Trip history" }], _gt.chip, gtChip);
  pgRender({ name: "gt", body: "#gtBody", table: "#gtRows", list: "#gtList", count: "#gtCount", noun: "entries",
    rows: gtShown, total: () => gtTabRows().length, key: e => e.id, scope: _gt.chip,
    empty: !hist ? "No cab is out." : _gt.hist ? "No trip came back on these days." : "No trip has come back yet.",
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
// A photo is kept on the phone until the server has it (the user, 30 Dec 2026: "if guard close the app without all
// images sent to server will my images be lost. i dont want that"). The entry is saved and the form closed first; its
// photos go into the phone's own store (IndexedDB, "pallia-gate", one record a photo) and are sent from there, three
// at a time; each leaves the store only when the server answers. What the phone could not send -- no signal, the app
// closed half way -- goes at the next opening of IN/OUT or when the signal comes back. As AppSheet did: saved on the
// phone first, synced after.
const GT_STORE = "photos";
function gtStore() {
  if (!_gt.db) _gt.db = new Promise((done, fail) => {
    const open = indexedDB.open("pallia-gate", 1);
    open.onupgradeneeded = () => open.result.createObjectStore(GT_STORE, { keyPath: "key" });
    open.onsuccess = () => done(open.result);
    open.onerror = () => fail(open.error);
  });
  return _gt.db;
}
async function gtStoreDo(mode, work) {
  const db = await gtStore();
  return new Promise((done, fail) => {
    const tx = db.transaction(GT_STORE, mode), store = tx.objectStore(GT_STORE);
    const request = work(store);
    tx.oncomplete = () => done(request ? request.result : undefined);
    tx.onerror = tx.onabort = () => fail(tx.error);
  });
}
async function gtQueuePut(entryId, shots, what) {
  const at = Date.now();
  await gtStoreDo("readwrite", store => {
    for (const [key, file] of Object.entries(shots)) {
      const [phase, kind] = key.split(":");
      store.put({ key: `${entryId}:${key}`, entryId, phase, kind, file, what, at });
    }
  });
}
function gtQueueAll() { return gtStoreDo("readonly", store => store.getAll()); }
function gtQueueDrop(key) { return gtStoreDo("readwrite", store => { store.delete(key); }); }
// A refusal that will never change (the entry deleted, a picture the server cannot read) leaves the store; no signal,
// a server error, a sign-in that ran out and a busy server keep the photo for the next try.
function gtGiveUp(error) { const st = error && error.status; return st >= 400 && st < 500 && ![401, 403, 408, 429].includes(st); }

// One strip says how far the photos have gone, its words changed as they go, and it leaves when they are all in.
function gtPhotoProgress(done, total) {
  const words = `Sending photos: ${done} of ${total} sent…`;
  if (_gt.progress && _gt.progress.isConnected) _gt.progress.querySelector(".toast-text").textContent = words;
  else _gt.progress = appSay(words, { tone: "info", stay: true });
}
async function gtPhotosAfter(entryId, shots) {
  if (!Object.keys(shots).length) return;
  try { await gtQueuePut(entryId, shots); }
  catch (error) {   // a phone with no room or a private window: sent straight away, as before
    console.warn("Gate photos not kept on the phone", error);
    _gt.loose = (_gt.loose || []).concat(Object.entries(shots).map(([key, file]) => {
      const [phase, kind] = key.split(":");
      return { key: `${entryId}:${key}`, entryId, phase, kind, file, loose: true };
    }));
  }
  return gtQueueFlush();
}
async function gtQueueFlush() {
  // Photos queued while a send is running are not in the list it read: it runs once more when it ends.
  if (_gt.flushing) { _gt.again = true; return _gt.flushing; }
  _gt.flushing = (async () => {
    let items = [];
    try { items = await gtQueueAll(); } catch (error) { console.warn("Gate photo store not read", error); }
    items = items.concat(_gt.loose || []);
    _gt.loose = [];
    if (!items.length) return;
    _gt.sending += 1;
    let next = 0, sent = 0, gone = 0;
    const left = [];
    gtPhotoProgress(0, items.length);
    const one = async () => {
      while (next < items.length) {
        const item = items[next++], body = new FormData();
        body.append("file", item.file, `${item.kind}.jpg`);
        try {
          await api(`${GT_API}/${encodeURIComponent(item.entryId)}/photos/${item.phase}/${item.kind}`, { method: "POST", body, wait: false });
          sent += 1;
          if (!item.loose) await gtQueueDrop(item.key).catch(() => {});
        } catch (error) {
          console.warn(`Gate photo ${item.key} not sent`, error);
          if (gtGiveUp(error)) { gone += 1; if (!item.loose) await gtQueueDrop(item.key).catch(() => {}); }
          else if (item.loose) left.push(item); else left.push(null);
        }
        gtPhotoProgress(sent + gone + left.length, items.length);
      }
    };
    try { await Promise.all(Array.from({ length: Math.min(GT_PHOTO_AT_ONCE, items.length) }, one)); }
    finally {
      _gt.sending -= 1;
      _gt.loose = left.filter(Boolean).concat(_gt.loose || []);
      if (_gt.progress) { _gt.progress.remove(); _gt.progress = null; }
    }
    const waiting = left.length, plural = n => `${n} photo${n === 1 ? "" : "s"}`;
    if (waiting) gtSay(`${plural(waiting)} not sent yet: kept on this phone, they go when the signal is back.`, false, () => gtQueueFlush());
    else if (sent) gtSay(`${plural(sent)} kept.`, true);
    if (gone) gtSay(`${plural(gone)} could not be kept: the server refused ${gone === 1 ? "it" : "them"}.`);
    if (_gt.page && sent) gtLoad();
  })();
  try { return await _gt.flushing; }
  finally {
    _gt.flushing = null;
    if (_gt.again) { _gt.again = false; gtQueueFlush(); }
  }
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
      <label>Cab *${cabPickMarkup('<input type="text" id="gtCab" placeholder="Type the number, e.g. 3509" />', "gtCabList")}<span class="field-hint" id="gtCabHint"></span></label>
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
  // The cab box is the app's one (cabPick): the number alone in the list, the charge as its tag, the make in Model.
  cabPick(cab, { cabs: () => look.cabs.map(c => ({ ...c, tag: c.soc != null ? `${c.soc}%` : "" })), model });
  cab.addEventListener("input", () => { $("#gtCabHint").textContent = ""; });
  cab.addEventListener("change", () => {
    const chosen = cabPicked(cab);
    $("#gtCabHint").textContent = chosen && chosen.kms != null ? `Tracker reads ${gtNum(chosen.kms)} km${chosen.soc != null ? `, ${chosen.soc}%` : ""} right now` : "";
    const kms = form.querySelector('[data-gt="kms_manual"]'), soc = form.querySelector('[data-gt="soc_manual"]');
    if (chosen && chosen.kms != null && !kms.value) kms.value = Math.round(chosen.kms);
    if (chosen && chosen.soc != null && !soc.value) soc.value = chosen.soc;
  });
  gtWireShots(form, shots);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const driver = driverPicked(input);
    const chosenCab = cabPicked(cab);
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
      gtPhotosAfter(entry.id, shots);   // kept on the phone before anything else is read: the app may be closed meanwhile
      await gtLoad();
    } catch (error) { err.textContent = error.message; form.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  });
  cab.focus();
}

async function gtInOpen(id) {
  const entry = gtEntry(id);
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
      gtPhotosAfter(id, shots);   // kept on the phone before anything else is read: the app may be closed meanwhile
      await gtLoad();
    } catch (error) { err.textContent = error.message; form.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  });
  form.querySelector('[data-gt="kms_manual"]').focus();
}

// A correction by someone with Edit: the readings, the checklists and the remarks; photos can be added again.
function gtFixOpen(id) {
  const entry = gtEntry(id);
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
      close();
      gtSay("Saved.", true);
      gtPhotosAfter(id, shots);   // kept on the phone before anything else is read: the app may be closed meanwhile
      await gtLoad();
    } catch (error) { err.textContent = error.message; form.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  });
}

function gtRemove(id) {
  const entry = gtEntry(id);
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
  const entry = gtEntry(id);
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
