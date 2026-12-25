// EEE-Taxi -> Masters -> Attendance master (20 Dec 2026): the branches with the places a punch counts at (up to
// two a branch, each a point and a radius) and the shifts, the roster the salary sheet pays by. The geofence of
// attendance in this app is checked against the branches here (app/services/eee_taxi_app_attendance.py).
// Uses $, api, rcEsc, rcModal, eeeCan, isAdmin, pgCards, pgHelp, pgMenu, mstConfirmDelete. Prefix am.
const AM_API = "/api/eee-taxi/attendance-master";
const AM_PAGE = "masters.attendance";
let _am = { branches: [], shifts: [], radius: { default: 150, min: 30, max: 2000 }, spotsABranch: 2, wired: false };

const AM_BRANCH_COLUMNS = [
  { key: "name", name: "Branch", card: "main", cell: b => `<b>${amEsc(b.name)}</b>${b.active ? "" : " · switched off"}` },
  { key: "spots", name: "Locations", card: "line", cardCell: b => b.spots.map(s => `${amEsc(s.label)} · ${s.lat.toFixed(5)}, ${s.lng.toFixed(5)} · within ${s.radius_m} m`).join("<br>") || "No location yet",
    cell: b => b.spots.map(s => `<span class="am-spot">${amEsc(s.label)} · ${s.lat.toFixed(5)}, ${s.lng.toFixed(5)}</span>`).join("") || '<span class="meta">No location yet</span>' },
  { key: "radius", name: "Radius", cell: b => b.spots.map(s => `<span class="am-spot">${s.radius_m} m</span>`).join("") },
];
const AM_SHIFT_COLUMNS = [
  { key: "name", name: "Shift", card: "main", cell: s => `<b>${amEsc(s.name)}</b>` },
  { key: "start", name: "From", card: "meta", cardCell: s => (s.start || s.end ? `${amEsc(s.start) || "–"} to ${amEsc(s.end) || "–"}` : "No times typed yet"),
    cell: s => amEsc(s.start) || '<span class="meta">–</span>' },
  { key: "end", name: "To", cell: s => amEsc(s.end) || '<span class="meta">–</span>' },
  { key: "hours", name: "Hours", number: true, card: "line", cardCell: s => `${s.hours} hours a day · ${s.weekly_offs} offs a month`, cell: s => String(s.hours) },
  { key: "offs", name: "Offs a month", number: true, cell: s => String(s.weekly_offs) },
];

function amEsc(value) { return esc(value); }
function amCan(act) { return eeeCan(AM_PAGE, act); }
function amMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

function amInit() {
  if (!_am.wired) {
    _am.wired = true;
    $("#amHelp").innerHTML = "<p>Where a punch counts and which shift a driver is on, for <b>attendance in this app</b>, which runs beside "
      + "Truein until it replaces it. <b>A branch has up to two locations</b> (an office and a hub or parking), each a point on the map and a "
      + "radius in metres: a driver's punch within that circle counts, one outside is kept and marked for HR. Standing at the place, press "
      + "<b>Use my position</b> in the form and the phone fills the point in. <b>Shifts</b> start as what Truein holds on the driver master "
      + "(their hours a day and weekly offs a month are what the salary sheet counts by); the start and end times are typed here. "
      + "<b>Add</b>, <b>Edit</b> and <b>Delete</b> show only to someone with that right on the page, and each is kept as soon as it is done.</p>";
  }
  amLoad();
}

async function amLoad() {
  try {
    const data = await api(AM_API);
    Object.assign(_am, { branches: data.branches, shifts: data.shifts, radius: data.radius, spotsABranch: data.spots_a_branch });
    amRender();
  } catch (error) { amMessage("Could not load the attendance master: " + error.message, false, () => amLoad()); }
}

function amRender() {
  const spots = _am.branches.reduce((n, b) => n + b.spots.length, 0), noSpot = _am.branches.filter(b => !b.spots.length).length;
  pgCards("#amCards", [
    { key: "branches", label: "Branches", value: _am.branches.length, tone: "lead", note: `${spots} location${spots === 1 ? "" : "s"} a punch counts at` },
    { key: "nospot", label: "Without a location", value: noSpot, tone: noSpot ? "bad" : "", note: noSpot ? "a punch there cannot be checked" : "every branch has a place" },
    { key: "shifts", label: "Shifts", value: _am.shifts.length, note: `${_am.shifts.filter(s => !s.start).length} without a start time` },
  ]);
  $("#amSub").textContent = `${_am.branches.length} branches · ${spots} locations · ${_am.shifts.length} shifts`;
  $("#amPrimary").classList.toggle("hidden", !amCan("e"));
  $("#amAddShift").hidden = !amCan("e");
  const sheet = (kind, columns, rows, empty) => pgRender({
    body: `#am${kind}Body`, table: `#am${kind}Rows`, list: `#am${kind}List`, head: `#am${kind}Head`, columns, key: row => row.name, rows: () => rows, empty, rowClass: row => (row.active ? "" : "meta"),
    acts: !amCan("e") ? null : row => pgAct("Edit", onAttr(`am${kind}Form`, rows.indexOf(row)))
      + pgAct("Delete", onAttr(`am${kind}Delete`, rows.indexOf(row)), "del"),
  });
  sheet("Branch", AM_BRANCH_COLUMNS, _am.branches, "No branch yet. Add the branches and where a punch counts.");
  sheet("Shift", AM_SHIFT_COLUMNS, _am.shifts, "No shift yet: they are copied from the driver master the first time this page opens.");
}

// ---- a branch and its locations: one form, the phone can fill a point in ----
function amBranchForm(at) {
  const branch = at >= 0 ? _am.branches[at] : { name: "", active: true, spots: [] };
  const spot = (n, s = {}) => `<fieldset><legend>Location ${n + 1}${n ? " (optional)" : ""}</legend><div class="mis-grid">
      <label>Name<input type="text" data-s="${n}" data-f="label" value="${amEsc(s.label || (n ? "" : "Main"))}" placeholder="Office, hub, parking" maxlength="60"></label>
      <label>Radius (m)<input type="number" data-s="${n}" data-f="radius_m" value="${s.radius_m || _am.radius.default}" min="${_am.radius.min}" max="${_am.radius.max}" step="10" inputmode="numeric"></label>
      <label>Latitude<input type="text" data-s="${n}" data-f="lat" value="${s.lat ?? ""}" inputmode="decimal" placeholder="28.5245"></label>
      <label>Longitude<input type="text" data-s="${n}" data-f="lng" value="${s.lng ?? ""}" inputmode="decimal" placeholder="77.1855"></label>
      <div class="wide row-actions"><button type="button" class="btn secondary sm" data-here="${n}">Use my position</button><span class="meta" data-note="${n}"></span></div>
    </div></fieldset>`;
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="amBranchTitle" novalidate style="max-width:640px;">
      <h3 id="amBranchTitle">${at >= 0 ? "Edit branch" : "Add branch"}</h3>
      <p class="modal-sub">A punch within a location's radius counts; one outside every location is kept and marked for HR.</p>
      <fieldset><legend>Branch</legend><div class="mis-grid"><label class="wide">Name<input type="text" data-f="name" value="${amEsc(branch.name)}" maxlength="80"></label>
        <label class="mis-tick"><input type="checkbox" data-f="active"${branch.active ? " checked" : ""}> In use</label></div></fieldset>
      ${Array.from({ length: _am.spotsABranch }, (_, n) => spot(n, branch.spots[n])).join("")}
      <div class="text-err" data-err style="min-height:18px;margin-top:10px;" aria-live="assertive"></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save</button></div>
    </form>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.querySelector("[data-cancel]").onclick = close;
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  wrap.querySelectorAll("[data-here]").forEach(button => button.onclick = () => amHere(wrap, button.dataset.here));
  wrap.querySelector("form").addEventListener("submit", async event => {
    event.preventDefault();
    const err = wrap.querySelector("[data-err]"), button = wrap.querySelector("[type=submit]");
    const value = (n, f) => wrap.querySelector(`[data-s="${n}"][data-f="${f}"]`).value.trim();
    const spots = [];
    for (let n = 0; n < _am.spotsABranch; n++) {
      if (!value(n, "lat") && !value(n, "lng")) continue;   // an empty second location is simply not there
      spots.push({ label: value(n, "label"), lat: value(n, "lat"), lng: value(n, "lng"), radius_m: value(n, "radius_m") });
    }
    const made = { id: branch.id || "", name: wrap.querySelector('[data-f="name"]').value.trim(), active: wrap.querySelector('[data-f="active"]').checked, spots };
    const list = at >= 0 ? _am.branches.map((b, ix) => (ix === at ? made : b)) : [..._am.branches, made];
    button.disabled = true;
    err.textContent = "";
    try {
      await amSave("branches", { branches: list }, `${made.name} saved.`);
      close();
    } catch (error) { err.textContent = error.message; button.disabled = false; }
  });
  wrap.querySelector('[data-f="name"]').focus();
}
// The phone's own position goes into the location: the admin stands at the branch and presses the button.
function amHere(wrap, n) {
  const note = wrap.querySelector(`[data-note="${n}"]`);
  if (!navigator.geolocation) { note.textContent = "This browser gives no position."; return; }
  note.textContent = "Asking the phone…";
  navigator.geolocation.getCurrentPosition(position => {
    wrap.querySelector(`[data-s="${n}"][data-f="lat"]`).value = position.coords.latitude.toFixed(6);
    wrap.querySelector(`[data-s="${n}"][data-f="lng"]`).value = position.coords.longitude.toFixed(6);
    note.textContent = `Filled in, within ${Math.round(position.coords.accuracy)} m.`;
  }, () => { note.textContent = "The phone gave no position. Allow location for this app, or type it in."; },
  { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
}
function amBranchDelete(at) {
  const gone = _am.branches[at];
  mstConfirmDelete(`Delete branch ${gone.name}?`, () => amSave("branches", { branches: _am.branches.filter((_, ix) => ix !== at) }, `${gone.name} removed.`).catch(error => amMessage(error.message)));
}

// ---- a shift ----
function amShiftForm(at) {
  const shift = at >= 0 ? _am.shifts[at] : { name: "", start: "", end: "", hours: 12, weekly_offs: 4, active: true };
  rcModal({
    title: at >= 0 ? "Edit shift" : "Add shift",
    sub: "The hours a day and the weekly offs a month are what the salary sheet pays by: 15 hours has 8 offs, 11 and 12 hours have 4.",
    fields: [
      { id: "name", label: "Shift", value: shift.name, type: "text" },
      { id: "start", label: "Starts (HH:MM)", value: shift.start, type: "text" },
      { id: "end", label: "Ends (HH:MM)", value: shift.end, type: "text" },
      { id: "hours", label: "Hours a day", value: String(shift.hours), type: "number" },
      { id: "weekly_offs", label: "Weekly offs a month", value: String(shift.weekly_offs), type: "number" },
    ],
    okText: "Save",
    onOk: async values => {
      const made = { id: shift.id || "", active: shift.active, name: values.name, start: values.start, end: values.end, hours: values.hours, weekly_offs: values.weekly_offs };
      const list = at >= 0 ? _am.shifts.map((s, ix) => (ix === at ? made : s)) : [..._am.shifts, made];
      await amSave("shifts", { shifts: list }, `${made.name} saved.`);
    },
  });
}
function amShiftDelete(at) {
  const gone = _am.shifts[at];
  mstConfirmDelete(`Delete shift ${gone.name}?`, () => amSave("shifts", { shifts: _am.shifts.filter((_, ix) => ix !== at) }, `${gone.name} removed.`).catch(error => amMessage(error.message)));
}

async function amSave(what, body, said) {
  const data = await api(`${AM_API}/${what}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  Object.assign(_am, { branches: data.branches, shifts: data.shifts });
  amRender();
  amMessage(said, true);
}
