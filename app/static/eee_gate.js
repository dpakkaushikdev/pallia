// Operations: IN/OUT, the hub gate (the user, 18 Dec 2026; AppSheet's "Trip Allocation"). The guard takes a cab
// OUT with a driver who has punched in on Truein, with the readings, a checklist and photos, and brings the same
// entry IN when it is back. On the page standard (pg-*): the stat cards, the chips, a table on a computer and
// cards on a phone. Uses $, $$, api, authHeaders, rcEsc, rcModal, eeeCan, hrDayText, dcShrink, driverPick,
// driverPickMarkup, driverPicked, driverFace, facesWatch from the other scripts.
const GT_API = "/api/eee-taxi/gate";
const GT_RIGHT = "ops.in_out";
let _gt = { page: null, lookups: null, chip: "out", pictures: new Map() };

function gtEsc(text) { return rcEsc(text == null ? "" : String(text)); }
function gtSay(text, ok = false) {
  const box = $("#gtMessage");
  box.className = text ? "extraction-note " + (ok ? "ok" : "err") : "";
  box.textContent = text || "";
}
function gtNum(value, digits = 0) {
  return value == null || value === "" ? "–" : Number(value).toLocaleString("en-IN", { maximumFractionDigits: digits });
}
// "2026-12-18T09:21" (India's time, as the guard reads it) -> "09:21, 18 Dec"
function gtWhen(iso) {
  if (!iso) return "–";
  const [day, clock] = iso.split("T");
  const d = new Date(day + "T00:00:00");
  return `${clock || ""}, ${d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}`;
}
function gtCan(act) { return eeeCan(GT_RIGHT, act); }

function gtInit() {
  $("#gtOutBtn").classList.toggle("hidden", !gtCan("a"));
  gtLoad();
}
async function gtLoad() {
  $("#ioPane").classList.add("mis-loading");
  try {
    _gt.page = await api(GT_API);
    gtRender();
    gtSay("");
  } catch (error) { gtSay("Could not load the gate register: " + error.message); }
  finally { $("#ioPane").classList.remove("mis-loading"); }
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
function gtPhotoCount(entry) {
  const count = Object.keys(entry.photos.out || {}).length + Object.keys(entry.photos.in || {}).length;
  if (entry.appsheet_photos && !count) return '<span class="meta">In AppSheet</span>';
  return count ? `<button type="button" class="btn secondary xs" onclick="gtPhotosOpen('${gtEsc(entry.id)}')">${count} photo${count === 1 ? "" : "s"}</button>` : '<span class="meta">None</span>';
}
function gtActs(entry) {
  const acts = [];
  if (entry.status === "out" && gtCan("a")) acts.push(`<button type="button" class="btn sm" onclick="gtInOpen('${gtEsc(entry.id)}')">IN</button>`);
  if (gtCan("e")) acts.push(`<button type="button" class="btn secondary xs" onclick="gtFixOpen('${gtEsc(entry.id)}')">Edit</button>`);
  if (gtCan("d")) acts.push(`<button type="button" class="btn secondary xs dc-del" onclick="gtRemove('${gtEsc(entry.id)}')">Delete</button>`);
  return acts.join(" ");
}
function gtCharge(entry) {
  const out = entry.soc_out_manual != null ? `${entry.soc_out_manual}%` : "–";
  return entry.status === "in" ? `${out} → ${entry.soc_in_manual != null ? `${entry.soc_in_manual}%` : "–"}` : out;
}
function gtRow(e) {
  return `<tr>
    <td><b>${gtEsc(e.vehicle_no)}</b></td>
    <td><div class="gt-who">${driverFace(e.driver_name, e.driver_photo)}<div><b>${gtEsc(e.driver_name)}</b><span class="meta">${gtEsc(e.driver_id || "Not in the master")}</span></div></div></td>
    <td>${gtWhen(e.out_at)}<div class="meta">${gtEsc(e.out_by)}</div></td>
    <td>${e.in_at ? `${gtWhen(e.in_at)}<div class="meta">${e.hours != null ? e.hours + " h" : ""}</div>` : "–"}</td>
    <td class="num">${gtNum(e.kms_out_manual)}${e.kms_out != null ? `<div class="gt-reading">tracker ${gtNum(e.kms_out)}</div>` : ""}</td>
    <td class="num">${gtNum(e.kms_in_manual)}${e.kms_in != null ? `<div class="gt-reading">tracker ${gtNum(e.kms_in)}</div>` : ""}</td>
    <td class="num">${e.run_kms != null ? `<b>${gtNum(e.run_kms, 1)}</b>` : "–"}</td>
    <td class="num">${gtCharge(e)}</td>
    <td>${gtChecks(e)}</td><td>${gtPhotoCount(e)}</td><td>${gtPill(e)}</td><td class="dc-acts">${gtActs(e)}</td></tr>`;
}
function gtCard(e) {
  return `<div class="pg-row">
    <div class="pg-row-main" style="display:flex;gap:10px;align-items:center">${driverFace(e.driver_name, e.driver_photo)}<div style="min-width:0"><b>${gtEsc(e.vehicle_no)} · ${gtEsc(e.driver_name)}</b><span class="meta">Out ${gtWhen(e.out_at)}${e.in_at ? ` · In ${gtWhen(e.in_at)}` : ""}</span><span class="meta">Kms ${gtNum(e.kms_out_manual)}${e.status === "in" ? ` → ${gtNum(e.kms_in_manual)}` : ""} · ${gtCharge(e)}</span></div></div>
    <div class="pg-row-side">${gtPill(e)}<small>${e.run_kms != null ? gtNum(e.run_kms, 1) + " km" : ""}</small></div>
    <div class="pg-row-acts">${gtPhotoCount(e)} ${gtActs(e)}</div></div>`;
}
function gtRender() {
  const p = _gt.page;
  if (!p) return;
  const c = p.cards, rows = gtShown();
  $("#gtSub").textContent = `${hrDayText(p.day)} · ${c.out_now} out now · the last ${p.days} days`;
  // Each card a filter of one click (pg.js): a key of its own, and the chip it picks decided here.
  pgCards("#gtCards", [
    { key: "out", label: "Out now", value: gtNum(c.out_now), tone: "lead", on: _gt.chip === "out",
      note: c.out_now ? "cabs away from the hub" : "every cab is in", onClick: () => gtChip("out") },
    { key: "out_today", label: "Out today", value: gtNum(c.out_today), note: "went out today",
      on: _gt.chip === "all", onClick: () => gtChip("all") },
    { key: "in_today", label: "Back today", value: gtNum(c.in_today), on: _gt.chip === "all",
      note: c.avg_hours != null ? `${c.avg_hours} h a trip on average` : "trips completed",
      onClick: () => gtChip("all") },
    { key: "km_today", label: "Km today", value: gtNum(c.run_today), on: _gt.chip === "all",
      note: "by the guard's readings, cabs back", onClick: () => gtChip("all") },
  ]);
  $("#gtChips").innerHTML = [["out", "Out now"], ["all", `All of ${p.days} days`]].map(([chip, label]) =>
    `<button type="button" class="mis-chip${_gt.chip === chip ? " on" : ""}" onclick="gtChip('${chip}')">${gtEsc(label)}</button>`).join("");
  $("#gtRows").innerHTML = rows.map(gtRow).join("") || `<tr><td colspan="12" class="hr-empty">${_gt.chip === "out" ? "No cab is out." : "Nothing in these days."}</td></tr>`;
  $("#gtList").innerHTML = rows.map(gtCard).join("") || `<div class="hr-empty">${_gt.chip === "out" ? "No cab is out." : "Nothing in these days."}</div>`;
  $("#gtCount").textContent = `${rows.length} of ${p.entries.length} entries`;
  facesWatch($("#gtRows"));
  facesWatch($("#gtList"));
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
// The photos chosen in a form, shrunk on the phone before they are sent (dcShrink: 1600px, JPEG).
function gtWireShots(form, shots) {
  form.querySelectorAll(".gt-shot input").forEach(input => input.addEventListener("change", async () => {
    const slot = input.closest(".gt-shot"), file = input.files && input.files[0];
    if (!file) return;
    const small = await dcShrink(file);
    shots[slot.dataset.shot] = small;
    slot.classList.add("has");
    let img = slot.querySelector("img");
    if (!img) { img = document.createElement("img"); slot.insertBefore(img, slot.firstChild); }
    img.src = URL.createObjectURL(small);
    slot.querySelector("span").textContent = "Retake";
  }));
}
async function gtSendShots(entryId, shots) {
  let sent = 0, failed = 0;
  for (const [key, file] of Object.entries(shots)) {
    const [phase, kind] = key.split(":");
    const body = new FormData();
    body.append("file", file, `${kind}.jpg`);
    try { await api(`${GT_API}/${encodeURIComponent(entryId)}/photos/${phase}/${kind}`, { method: "POST", body }); sent += 1; }
    catch (error) { failed += 1; }
  }
  return { sent, failed };
}
function gtModal(html) {
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form gt-form" role="dialog" aria-modal="true" novalidate>${html}</form>`;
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
  catch (error) { gtSay("Could not get the cabs and drivers: " + error.message); return; }
  const look = _gt.lookups, shots = {};
  // Every cab offered here is IN by the gate's own rule (the user, 22 Dec 2026), so the master's old
  // typed availability is not shown beside it: it would read "Not Available" on a cab standing in the hub.
  const cabs = look.cabs.map(c => `<option value="${gtEsc(c.vehicle_no)}">${gtEsc(c.vehicle_no)} · ${gtEsc(c.make)}${c.soc != null ? ` · ${c.soc}%` : ""}</option>`).join("");
  const { form, err, close } = gtModal(`
    <h3>Cab OUT</h3>
    <p class="modal-sub">${look.attendance.available ? `${look.drivers.length} drivers punched in and not out · ${look.cabs.length} cabs in the hub` : gtEsc(look.attendance.note)}</p>
    <div class="mis-grid">
      <label>Cab *<select data-gt="vehicle_no" required><option value="">Choose the cab</option>${cabs}</select><span class="field-hint" id="gtCabHint"></span></label>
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
  const cab = form.querySelector('[data-gt="vehicle_no"]');
  cab.addEventListener("change", () => {
    const chosen = look.cabs.find(c => c.vehicle_no === cab.value);
    $("#gtCabHint").textContent = chosen && chosen.kms != null ? `Tracker reads ${gtNum(chosen.kms)} km${chosen.soc != null ? `, ${chosen.soc}%` : ""} right now` : "";
    const kms = form.querySelector('[data-gt="kms_manual"]'), soc = form.querySelector('[data-gt="soc_manual"]');
    if (chosen && chosen.kms != null && !kms.value) kms.value = Math.round(chosen.kms);
    if (chosen && chosen.soc != null && !soc.value) soc.value = chosen.soc;
  });
  gtWireShots(form, shots);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const driver = driverPicked(input);
    if (!cab.value) { err.textContent = "Choose the cab."; return; }
    if (!driver) { err.textContent = "Choose the driver from the list."; return; }
    if (gtNumber(form, "kms_manual") == null) { err.textContent = "Read the odometer: Kms out is needed."; return; }
    form.querySelectorAll("button").forEach(b => { b.disabled = true; });
    try {
      const entry = await api(GT_API, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
        vehicle_no: cab.value, driver_id: driver.truein_id, kms_manual: gtNumber(form, "kms_manual"), soc_manual: gtNumber(form, "soc_manual"),
        checks: gtReadChecks(form, "out"), remarks: form.querySelector('[data-gt="remarks"]').value.trim() }) });
      const photos = await gtSendShots(entry.id, shots);
      close();
      await gtLoad();
      gtSay(`${entry.vehicle_no} is out with ${entry.driver_name}.${photos.sent ? ` ${photos.sent} photo${photos.sent === 1 ? "" : "s"} kept.` : ""}${photos.failed ? ` ${photos.failed} photo${photos.failed === 1 ? "" : "s"} could not be sent: open Edit and try again.` : ""}`, !photos.failed);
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
      const photos = await gtSendShots(id, shots);
      close();
      await gtLoad();
      gtSay(`${entry.vehicle_no} is in.${photos.sent ? ` ${photos.sent} photo${photos.sent === 1 ? "" : "s"} kept.` : ""}${photos.failed ? ` ${photos.failed} could not be sent.` : ""}`, !photos.failed);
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
    `<figure><img alt="${gtEsc(labels[kind] || kind)}" data-pic="${GT_API}/${encodeURIComponent(id)}/photos/${photo.id}/thumb?v=${gtEsc(photo.v)}" onclick="gtPhotoFull('${gtEsc(id)}','${gtEsc(photo.id)}')"><figcaption>${gtEsc(labels[kind] || kind)}</figcaption></figure>`).join("") || '<p class="meta">No photos.</p>';
  const { form } = gtModal(`
    <h3>${gtEsc(entry.vehicle_no)} · ${gtEsc(entry.driver_name)}</h3>
    <p class="modal-sub">Out ${gtWhen(entry.out_at)}${entry.in_at ? ` · In ${gtWhen(entry.in_at)}` : ""}. Tap a photo for the full picture.</p>
    <fieldset><legend>Out</legend><div class="gt-gallery">${gallery("out")}</div></fieldset>
    ${entry.status === "in" ? `<fieldset><legend>In</legend><div class="gt-gallery">${gallery("in")}</div></fieldset>` : ""}
    <div class="mis-foot"><span data-err></span></div>
    <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Close</button></div>`);
  form.querySelectorAll("img[data-pic]").forEach(img => gtPictureUrl(img.dataset.pic).then(url => { img.src = url; }).catch(() => { img.alt = "Could not load"; }));
}
