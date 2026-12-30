// EEE-Taxi -> Masters -> Driver master, on the page standard with Overview and Data (UI-11, 19 Dec 2026;
// the user: "do same way with masters like you just did with revenue", and "the master doesnt change so
// rapidly with time, so the dashboard dont need date filters just a static dashboard"). So Overview is the
// team as it stands -- who the drivers are, what needs someone, who is on duty -- and Data is the list.
//
// With Truein connected the rows are a copy of Truein's staff (app/services/eee_taxi_drivers.py): nobody is
// added or deleted here and only the details Truein does not hold can be edited. Today's punch, each driver's
// hiring photo, his rental deposit and cab and his phone's last position ride along with the list.
//
// Uses $, $$, api, rcEsc, driverFace, facesWatch, isAdmin, eeeCan, dcShrink, authHeaders, mstRowForm,
// mstConfirmDelete, mstDownload, vmExpiry (the same question of a date as the vehicle master's papers),
// pg.js and eee_hr_filter.js. Prefix dm.
const DM_API = "/api/eee-taxi/drivers";
const DM_PAGE = "masters.drivers";
const DM_FIELDS = { name: "Name", truein_id: "Truein ID", mobile: "Mobile", alternate_mobile: "Alternate mobile", father_name: "Father name", email: "Email", status: "Status", availability: "Availability", branch: "Branch", department: "Department", designation: "Designation", date_of_joining: "Date of joining (DD/MM/YYYY)", gender: "Gender", shift: "Shift", category: "Hours category", staff_type: "Staff type", contractor: "Contractor", date_of_birth: "Date of birth", blood_group: "Blood group", marital_status: "Marital status", qualification: "Qualification", dl_number: "DL number", dl_expiry: "DL expiry (DD/MM/YYYY)", id_type: "ID type in Truein", id_number: "ID number in Truein", id_valid_until: "ID valid until in Truein", deactive_reason: "Deactive reason", last_working_day: "Last working day", emergency_contact_name: "Emergency contact name", emergency_contact_number: "Emergency contact number", emergency_contact_relationship: "Emergency contact relationship", part_time_share: "Part time share (% of Trip Fare)", room_charge: "Driver Room Charge (Rs a month, empty if not in the room)", uber_name: "Uber name (only when Uber shows another name)", rental_vehicle: "Rental cab" };
const DM_DETAIL_SECTIONS = [
  ["Contact", ["mobile", "alternate_mobile", "email", "father_name"]],
  ["Work", ["truein_id", "status", "availability", "department", "designation", "branch", "date_of_joining", "shift", "category", "staff_type", "contractor", "gender"]],
  ["Personal", ["date_of_birth", "blood_group", "marital_status", "qualification"]],
  ["Licence and ID", ["dl_number", "dl_expiry", "id_type", "id_number", "id_valid_until"]],
  ["Left", ["deactive_reason", "last_working_day"]],
  ["Emergency contact", ["emergency_contact_name", "emergency_contact_number", "emergency_contact_relationship"]],
  ["Kept in the web app", ["part_time_share", "room_charge", "uber_name"]],
];
// A Part Time driver is paid this per cent of his Trip Fare in the MIS; 35 unless set otherwise.
const DM_SHARE_CHOICES = Array.from({ length: 31 }, (_, i) => String(20 + i));
const DM_CHOICES = { status: ["Active", "Deactive"], part_time_share: DM_SHARE_CHOICES };
const DM_DUE_DAYS = 30;
// attendance is today's clock-in per Truein ID; photos the id of each driver's picture in HR -> Driver Hiring;
// locations where his phone last was, sent by his own login.
let _dm = { rows: [], fromTruein: false, attendance: {}, photos: {}, rental: {}, locations: {}, vehicles: null,
  meta: "", chip: "active", group: "", filters: {}, sort: null, wired: false };
const DM_TRUEIN_FIELDS = ["name", "truein_id", "mobile", "father_name", "email", "status", "department", "designation", "date_of_joining", "gender", "shift", "category", "staff_type", "contractor", "date_of_birth", "blood_group", "marital_status", "qualification", "id_type", "id_number", "id_valid_until", "deactive_reason", "last_working_day"];
const DM_TRUEIN_SECTIONS = [
  ["From Truein (change these in Truein)", DM_TRUEIN_FIELDS],
  ["Kept in the web app", ["alternate_mobile", "availability", "branch", "dl_number", "dl_expiry", "part_time_share", "room_charge", "uber_name"]],
  ["Emergency contact", ["emergency_contact_name", "emergency_contact_number", "emergency_contact_relationship"]],
];
const DM_SECTIONS = [
  ["Personal details", ["name", "father_name", "mobile", "alternate_mobile", "email", "date_of_birth", "blood_group", "marital_status", "qualification"]],
  ["Work details", ["truein_id", "status", "availability", "branch", "department", "designation", "date_of_joining", "gender", "shift", "category", "staff_type", "contractor", "part_time_share", "room_charge", "uber_name"]],
  ["Licence and ID", ["dl_number", "dl_expiry", "id_type", "id_number", "id_valid_until"]],
  ["Left", ["deactive_reason", "last_working_day"]],
  ["Emergency contact", ["emergency_contact_name", "emergency_contact_number", "emergency_contact_relationship"]],
];

function dmEsc(value) { return esc(value); }
function dmCan(act) { return eeeCan(DM_PAGE, act); }
function dmMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function dmActive(row) { return row.status !== "Deactive"; }
function dmPunch(row) { return _dm.attendance[row.truein_id] || null; }
function dmOnDuty(row) { const p = dmPunch(row); return !!(p && p.in && !p.out); }
function dmClockedOut(row) { const p = dmPunch(row); return !!(p && p.in && p.out); }
function dmDutyText(row) {
  const p = dmPunch(row);
  if (!p || !p.in) return dmActive(row) ? "Not in" : "";
  return p.out ? `Out ${p.out}` : `In since ${p.in}`;
}
function dmToday(row) {
  const p = dmPunch(row);
  if (!p || !p.in) return dmActive(row) ? '<span class="meta">Not in</span>' : "";
  return p.out ? `<span class="meta">Out ${dmEsc(p.out)}</span>` : `<span class="badge generated">In since ${dmEsc(p.in)}</span>`;
}
// The licence's validity against today, the same reading as a cab's papers (vmExpiry).
function dmLicence(row) { return vmExpiry(row.dl_expiry); }
function dmIso(text) { return dmyIso(text || "") || ""; }

// ---- the table's columns (Excel-like filter and sort, eee_hr_filter.js; one array draws the heading,
// the filter popup, the desktop row and the phone card) ----
const DM_COLUMNS = [
  { key: "name", name: "Driver", values: r => [r.name || ""], card: "main",
    cell: r => `<div class="dm-who">${driverFace(r.name, _dm.photos[r.truein_id], "sm")}<span>${dmEsc(r.name || "")}</span></div>`,
    cardCell: r => dmEsc(r.name || "") },
  { key: "truein_id", name: "Truein ID", values: r => [r.truein_id || ""], cell: r => dmEsc(r.truein_id || ""), card: "meta" },
  { key: "mobile", name: "Mobile", values: r => [r.mobile || ""], cell: r => dmEsc(r.mobile || ""), card: "meta" },
  { key: "status", name: "Status", values: r => [r.status || ""], card: "side",
    cell: r => `<span class="pg-pill ${dmActive(r) ? "ok" : "off"}">${dmEsc(r.status || "–")}</span>` },
  { key: "today", name: "Today", values: r => [dmDutyText(r)], cell: dmToday, card: "note" },
  { key: "department", name: "Department", values: r => [r.department || ""], cell: r => dmEsc(r.department || ""), card: "meta" },
  { key: "designation", name: "Designation", values: r => [r.designation || ""], cell: r => dmEsc(r.designation || "") },
  { key: "branch", name: "Branch", values: r => [r.branch || ""], cell: r => dmEsc(r.branch || ""), card: "meta" },
  { key: "category", name: "Hours", values: r => [r.category || ""], cell: r => dmEsc(r.category || "") },
  { key: "shift", name: "Shift", values: r => [r.shift || ""], cell: r => dmEsc(r.shift || "") },
  { key: "date_of_joining", name: "Joined", values: r => [r.date_of_joining || ""], order: r => dmIso(r.date_of_joining),
    cell: r => dmEsc(r.date_of_joining || "") },
  { key: "dl_expiry", name: "Licence", values: r => [dmLicence(r).iso], dates: true, order: r => dmLicence(r).iso,
    text: iso => (iso ? iso.split("-").reverse().join("/") : ""),
    cell: r => { const e = dmLicence(r); return `<span class="pg-pill ${e.state === "ok" ? "ok" : e.state === "none" ? "off" : e.state === "due" ? "warn" : "bad"}">${dmEsc(e.state === "ok" ? "Valid" : e.state === "none" ? "No date" : e.state === "due" ? e.label : "Expired")}</span>`; } },
  { key: "email", name: "Email", values: r => [r.email || ""], cell: r => dmEsc(r.email || "") },
  { key: "rental_vehicle", name: "Rental cab", values: r => [dmRentalPlate(r)], cell: r => dmEsc(dmRentalPlate(r)) },
];

// ---- which drivers are shown: the card picked, the department chip, the search ----
function dmPass(row) {
  const c = _dm.chip, active = dmActive(row), rental = dmIsRental(row);
  if (c === "active" && !active) return false;
  if (c === "deactive" && active) return false;
  if (c === "duty" && !dmOnDuty(row)) return false;
  if (c === "out" && !dmClockedOut(row)) return false;
  if (c === "notin" && !(active && !dmPunch(row))) return false;
  if (c === "licence" && !(active && dmLicence(row).state === "expired")) return false;
  if (c === "licence_due" && !(active && dmLicence(row).state === "due")) return false;
  if (c === "no_dl" && !(active && !(row.dl_number || "").trim())) return false;
  if (c === "no_id" && !(active && !(row.truein_id || "").trim())) return false;
  if (c === "no_mobile" && !(active && !(row.mobile || "").trim())) return false;
  if (c === "no_email" && !(active && !(row.email || "").trim())) return false;
  if (c === "no_dob" && !(active && !(row.date_of_birth || "").trim())) return false;
  if (c === "rental" && !rental) return false;
  if (c === "rental_free" && !(rental && active && !dmRentalPlate(row))) return false;
  if (_dm.group && (row.department || "").trim() !== _dm.group) return false;
  return true;
}
function dmShown() {
  const q = ($("#dmSearch").value || "").trim().toLowerCase();
  return _dm.rows.filter(r => dmPass(r)
    && (!q || `${r.name} ${r.truein_id} ${r.mobile} ${r.email} ${r.department} ${r.branch}`.toLowerCase().includes(q)));
}

// ---- the cards, each a filter of one click, and the department chips ----
function dmChip(chip) { _dm.chip = _dm.chip === chip ? "" : chip; dmRender(); }
function dmGroup(group) { _dm.group = _dm.group === group ? "" : group; dmRender(); }
function dmCounts() {
  const rows = _dm.rows, active = rows.filter(dmActive), rental = rows.filter(dmIsRental);
  const licence = state => active.filter(r => dmLicence(r).state === state).length;
  return {
    n: rows.length, active: active.length, deactive: rows.length - active.length,
    duty: rows.filter(dmOnDuty).length, out: rows.filter(dmClockedOut).length,
    notin: active.filter(r => !dmPunch(r)).length,
    expired: licence("expired"), due: licence("due"), noDate: licence("none"),
    noDl: active.filter(r => !(r.dl_number || "").trim()).length,
    noId: active.filter(r => !(r.truein_id || "").trim()).length,
    noMobile: active.filter(r => !(r.mobile || "").trim()).length,
    noEmail: active.filter(r => !(r.email || "").trim()).length,
    noDob: active.filter(r => !(r.date_of_birth || "").trim()).length,
    rental: rental.length, rentalWith: rental.filter(dmRentalPlate).length,
    rentalFree: rental.filter(r => dmActive(r) && !dmRentalPlate(r)).length,
    activeRows: active,
  };
}
function dmCards(f) {
  pgCards("#dmCards", [
    { key: "", label: "Drivers", value: f.n, tone: "lead", note: `${f.active} active · ${f.deactive} deactive` },
    { key: "active", label: "Active", value: f.active },
    _dm.fromTruein
      ? { key: "duty", label: "On duty now", value: f.duty, note: `${f.out} clocked out today · ${f.notin} not in` }
      : { key: "", label: "Available", value: _dm.rows.filter(r => r.availability === "Available").length },
    { key: "deactive", label: "Deactive", value: f.deactive },
    { key: "licence", label: "Licence expired", value: f.expired, tone: f.expired ? "bad" : "",
      note: `${f.due} more expire within ${DM_DUE_DAYS} days` },
    { key: "rental", label: "Daily Rental", value: f.rental,
      note: f.rental ? `${f.rentalWith} with a cab · ${f.rentalFree} active without one` : "No rental drivers" },
  ].map(card => ({ ...card, on: _dm.chip === card.key && card.key !== "", onClick: dmChip })));

  // The chips count what the card picked above them shows, or they disagree with the list under them.
  const was = _dm.group;
  _dm.group = "";
  const scope = _dm.rows.filter(dmPass);
  _dm.group = was;
  const count = test => scope.filter(test).length;
  const departments = [...new Set(scope.map(r => (r.department || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const chips = [["", "All departments", scope.length],
    ...departments.map(name => [name, name, count(r => (r.department || "").trim() === name)])];
  $("#dmChips").innerHTML = chips.map(([key, label, total]) =>
    `<button type="button" class="mis-chip${_dm.group === key ? " on" : ""}" onclick="dmGroup(this.dataset.key)" data-key="${dmEsc(key)}">${dmEsc(label)}<b>${total}</b></button>`).join("");
}

// ---- Overview: the team as it stands (a master has no date filters; it is not a report of a period) ----

// A bar or a row opens Data with those drivers shown, so a figure is never a dead end.
function dmDrill(group) { _dm.group = group; _dm.chip = "active"; pgTab("dm", "data"); dmRender(); }
function dmDrillCard(chip) { _dm.group = ""; _dm.chip = chip; pgTab("dm", "data"); dmRender(); }

function dmBars(sel, key, rows, label) {
  const counts = new Map();
  for (const row of rows) {
    const value = (row[key] || "").trim() || "Not set";
    counts.set(value, (counts.get(value) || 0) + 1);
  }
  const items = [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([name, n]) => ({
    key: name === "Not set" ? "" : name, label: name, value: n,
    note: `${Math.round((n / Math.max(rows.length, 1)) * 100)}%`,
  }));
  // Only the department bars drill: it is the one group the Data chips filter by.
  pgBreakdown(sel, { title: label, items, onPick: key === "department" ? dmDrill : null });
}
function dmRow(one) {
  return `<button type="button" class="dash-row ${one.tone}" ${onAttr("dmDrillCard", one.key)}>`
    + `<i></i><span class="t">${dmEsc(one.t)}${one.s ? `<small>${dmEsc(one.s)}</small>` : ""}</span><b>${one.n}</b></button>`;
}
function dmOverview(f) {
  const active = f.activeRows;
  dmBars("#dmByDepartment", "department", active, "By department");
  dmBars("#dmByBranch", "branch", active, "By branch");
  dmBars("#dmByCategory", "category", active, "By hours category");
  dmBars("#dmByShift", "shift", active, "By shift");

  // What needs someone, worst first. Each row opens those drivers.
  const list = [
    f.expired && { tone: "red", key: "licence", t: "Licence expired", s: `${f.noDate} more have no expiry typed in`, n: f.expired },
    f.due && { tone: "amber", key: "licence_due", t: "Licence expires soon", s: `within ${DM_DUE_DAYS} days`, n: f.due },
    f.rentalFree && { tone: "amber", key: "rental_free", t: "Rental driver with no cab", s: "", n: f.rentalFree },
    f.noDl && { tone: "amber", key: "no_dl", t: "No licence number", s: "", n: f.noDl },
    f.noId && { tone: "amber", key: "no_id", t: "No Truein ID", s: "", n: f.noId },
    f.noMobile && { tone: "blue", key: "no_mobile", t: "No mobile", s: "", n: f.noMobile },
    f.noEmail && { tone: "blue", key: "no_email", t: "No e-mail in Truein", s: "", n: f.noEmail },
    f.noDob && { tone: "blue", key: "no_dob", t: "No date of birth", s: "", n: f.noDob },
  ].filter(Boolean);
  $("#dmFixList").innerHTML = list.length ? list.map(dmRow).join("")
    : '<p class="dash-none">Nothing to put right.</p>';

  // Today, from Truein.
  $("#dmDutySub").textContent = _dm.fromTruein ? "" : "Truein is not connected";
  $("#dmDutyList").innerHTML = _dm.fromTruein ? [
    { tone: "green", key: "duty", t: "On duty now", s: "", n: f.duty },
    { tone: "blue", key: "out", t: "Clocked out today", s: "", n: f.out },
    { tone: "amber", key: "notin", t: "Not in today", s: "", n: f.notin },
  ].map(dmRow).join("") : '<p class="dash-none">Set the Truein keys to see who is on duty.</p>';
}

// ---- the list: a table on a computer, cards on a phone ----
function dmRender() {
  const table = FILTER_TABLES.dm;
  if (!table) return;
  const f = dmCounts();
  dmCards(f);
  dmOverview(f);
  pgRender({
    name: "dm", body: "#dmBody", table: "#dmRows", list: "#dmList", count: "#dmCount", noun: "drivers",
    rows: dmShown, total: () => _dm.rows.length, empty: "No driver matches.",
    key: row => _dm.rows.indexOf(row), click: row => dmDetails(_dm.rows.indexOf(row)),
    acts: dmActs,
  });
  const checked = _dm.meta;
  $("#dmSub").textContent = `${f.n} drivers · ${f.active} active${_dm.fromTruein ? ` · ${f.duty} on duty now` : ""}${checked}`;
  dmButtons();
  abDraw("driver");   // the strip counts the drivers, and the one picked is drawn from their own row
}
// A list copied from Truein has no Delete: the next sync would bring the driver back.
function dmActs(row) {
  const index = _dm.rows.indexOf(row);
  return pgAct("View", onAttr("dmDetails", index))
    + (dmCan("e") ? pgAct("Edit", onAttr("dmEditRow", index)) : "")
    + (dmCan("d") && !_dm.fromTruein ? pgAct("Delete", onAttr("dmDeleteRow", index), "del") : "");
}
function dmButtons() {
  const primary = $("#dmPrimary");
  // With Truein the list keeps itself up to date and nobody is added here, so the one action is the sync.
  if (_dm.fromTruein) {
    primary.textContent = "Sync from Truein now";
    primary.onclick = dmSync;
    primary.title = "The list is also refreshed by itself when this page or the MIS is opened and the last check is more than 30 minutes old";
    primary.classList.toggle("hidden", !dmCan("e"));
  } else {
    primary.textContent = "Add driver";
    primary.onclick = dmAddRow;
    primary.title = "";
    primary.classList.toggle("hidden", !dmCan("a"));
  }
}

// ---- every detail of one driver: his photo (the hiring file's, else Truein's own), then the sections ----
function dmDetails(index) {
  const row = _dm.rows[index];
  if (!row) return;
  const photo = _dm.photos[row.truein_id];
  const face = photo ? driverFace(row.name, photo, "lg") : row.truein_photo ? `<span class="drv-face lg has" style="background-image:url('${dmEsc(row.truein_photo)}')" aria-hidden="true"></span>` : driverFace(row.name, "", "lg");
  const value = key => key === "part_time_share" ? `${row.part_time_share ?? 35}%` : key === "room_charge" ? (row.room_charge ? `Rs ${row.room_charge} a month` : "Not in the driver room") : (row[key] || "");
  const sections = DM_DETAIL_SECTIONS.filter(([heading]) => heading !== "Left" || row.status === "Deactive").map(([heading, keys]) =>
    `<fieldset><legend>${dmEsc(heading)}</legend><dl class="dm-facts">${keys.map(key => `<div><dt>${dmEsc(DM_FIELDS[key].replace(/ \(.*\)$/, ""))}</dt><dd>${dmEsc(value(key)) || '<span class="meta">–</span>'}</dd></div>`).join("")}</dl></fieldset>`).join("");
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<div class="modal mis-form dm-details" role="dialog" aria-modal="true" aria-labelledby="dmDetailsTitle">
      <div class="dm-head">${face}<div><h3 id="dmDetailsTitle">${dmEsc(row.name)}</h3><p class="modal-sub">${dmEsc(row.truein_id || "No Truein ID")} · ${dmEsc(row.status || "")}${_dm.fromTruein ? ` · ${dmDutyText(row) || "No punch today"}` : ""}</p></div></div>
      ${dmIsRental(row) ? dmRentalSection(row) : ""}
      ${dmLocationSection(row)}
      ${isAdmin() ? dmLoginSection(row) : ""}
      ${sections}
      <div class="modal-actions">${idKey(row.truein_id) && !abIs("driver", row.truein_id) ? `<button type="button" class="btn secondary" ${onAttr("abDriverOpen", row.truein_id, row.name)}>Dashboard</button>` : ""}${dmCan("e") ? '<button type="button" class="btn secondary" data-edit>Edit</button>' : ""}<button type="button" class="btn" data-close>Close</button></div>
    </div>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.querySelector("[data-close]").onclick = close;
  wrap.addEventListener("click", event => { if (event.target === wrap) close(); });
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  const edit = wrap.querySelector("[data-edit]");
  if (edit) edit.onclick = () => { close(); dmEditRow(index); };
  const rentalButton = wrap.querySelector("[data-rental]");
  if (rentalButton) rentalButton.onclick = () => { close(); dmRentalEdit(index); };
  const loginButton = wrap.querySelector("[data-login]");
  if (loginButton) loginButton.onclick = () => { close(); dmLoginEdit(index); };
  facesWatch(wrap);
  wrap.querySelector("[data-close]").focus({ preventScroll: true });   // Close is at the foot: the pop-up opens at its top
  if (isAdmin()) dmLoginFill(row);
}

// Where the driver's phone last was, sent by his own login when he opens the app (eee_driver.js).
function dmLocationSection(row) {
  const spot = _dm.locations[row.truein_id];
  if (!spot) return "";
  const when = new Date(spot.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  return `<fieldset><legend>Last location</legend><div class="meta">From his phone, ${dmEsc(when)}${spot.accuracy_m ? ` · within ${spot.accuracy_m} m` : ""} · <a href="${dmEsc(spot.map_url)}" target="_blank" rel="noopener">Open in Google Maps</a></div></fieldset>`;
}

// ---- Daily Rental: the security deposit and the cab assigned (app/services/eee_taxi_rental.py) ----
// A Daily Rental driver (his department in Truein) gives a deposit and is assigned one cab; the cab comes back
// by itself when Truein deactivates him. Kept apart from the master's rows, so no masters password: Edit on the
// Driver master page is the right.
function dmIsRental(row) { return /daily\s*rental/i.test(row.department || ""); }
function dmRentalOf(row) { return _dm.rental[row.truein_id] || null; }
function dmRentalPlate(row) { const r = dmIsRental(row) ? dmRentalOf(row) : null; return (r && r.vehicle_no) || ""; }
function dmDate(iso) { return iso ? dayText(iso) : ""; }
function dmRentalSection(row) {
  const r = dmRentalOf(row);
  const facts = [
    ["Security deposit", r && r.deposit_amount ? `Rs ${Number(r.deposit_amount).toLocaleString("en-IN")}` : ""],
    ["Paid on", r ? dmDate(r.deposit_paid_on) : ""],
    ["Proof of payment", r && r.has_proof ? `<button type="button" class="ch-quick" ${onAttr("dmRentalProof", row.driver_id)} data-el>Open ${dmEsc(r.proof_name)}</button>` : ""],
    ["Cab assigned", r && r.vehicle_no ? `<b>${dmEsc(r.vehicle_no)}</b>` : row.status === "Deactive" ? "None (Deactive)" : "None"],
    ["Since", r ? dmDate(r.assigned_on) : ""],
    ["Note", r ? dmEsc(r.deposit_note) : ""],
    ["Refunded", r && r.refund_amount ? `Rs ${Number(r.refund_amount).toLocaleString("en-IN")} on ${dmDate(r.refunded_on)}${r.refund_note ? ` (${dmEsc(r.refund_note)})` : ""}` : ""],
    ["Deposit held", r && r.deposit_amount ? `Rs ${Number(r.held).toLocaleString("en-IN")}` : ""],
  ];
  return `<fieldset><legend>Daily Rental</legend><dl class="dm-facts">${facts.map(([name, html]) => `<div><dt>${name}</dt><dd>${html || '<span class="meta">–</span>'}</dd></div>`).join("")}</dl>
    ${dmCan("e") ? '<div class="row-actions"><button type="button" class="btn secondary sm" data-rental>Deposit and cab…</button></div>' : ""}</fieldset>`;
}
async function dmRentalEdit(index) {
  const row = _dm.rows[index];
  let current;
  try {
    current = await api(`${DM_API}/${encodeURIComponent(row.driver_id)}/rental`);
    if (!_dm.vehicles) _dm.vehicles = (await api("/api/eee-taxi/vehicles")).rows.map(vehicle => ({ vehicle_no: vehicle.vehicle_no, make: vehicle.make }));
  } catch (error) { dmMessage(error.message); return; }
  const taken = {};
  Object.entries(_dm.rental).forEach(([id, r]) => { if (r.vehicle_no && id !== row.truein_id) taken[r.vehicle_no] = id; });
  const history = current.history.length ? `<h4>Cabs so far</h4><table class="data-table"><thead><tr><th>Cab</th><th>From</th><th>To</th><th>Why it ended</th></tr></thead><tbody>${
    current.history.map(spell => `<tr><td>${dmEsc(spell.vehicle_no)}</td><td>${dmDate(spell.from_date)}</td><td>${spell.to_date ? dmDate(spell.to_date) : "<b>Now</b>"}</td><td>${dmEsc(spell.reason || "")}</td></tr>`).join("")}</tbody></table>` : "";
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="dmRentalTitle" novalidate style="max-width:640px;">
      <h3 id="dmRentalTitle">Daily Rental: ${dmEsc(row.name)}</h3>
      <p class="modal-sub">${dmEsc(row.truein_id)} · ${dmEsc(row.status)}. A cab is with one rental driver at a time and comes back by itself when Truein deactivates the driver.</p>
      <fieldset><legend>Security deposit</legend><div class="mis-grid">
        <label>Amount (Rs)<input type="number" data-f="deposit_amount" min="0" step="1" inputmode="numeric" value="${current.deposit_amount || ""}"></label>
        <label>Paid on<input type="date" data-f="deposit_paid_on" value="${current.deposit_paid_on || ""}"></label>
        <label class="wide">Note<input type="text" data-f="deposit_note" maxlength="200" value="${dmEsc(current.deposit_note || "")}"></label>
        <label class="wide">Proof of payment (photo or PDF)<input type="file" data-proof accept=".pdf,application/pdf,image/*"><span class="meta">${current.has_proof ? `Attached: ${dmEsc(current.proof_name)}. Choose another to replace it.` : "Nothing attached yet."}</span></label>
      </div></fieldset>
      <fieldset><legend>Refund (when the driver leaves)</legend><div class="mis-grid">
        <label>Refunded (Rs)<input type="number" data-f="refund_amount" min="0" step="1" inputmode="numeric" value="${current.refund_amount || ""}"></label>
        <label>Refunded on<input type="date" data-f="refunded_on" value="${current.refunded_on || ""}"></label>
        <label class="wide">Refund note<input type="text" data-f="refund_note" maxlength="200" value="${dmEsc(current.refund_note || "")}"></label>
      </div><p class="meta">The deposit goes into the khata book as cash in, and the refund comes out of it.</p></fieldset>
      <fieldset><legend>Cab</legend><div class="mis-grid">
        <label>Cab assigned${cabPickMarkup(`<input type="text" data-f="vehicle_no" value="${dmEsc(current.vehicle_no || "")}" placeholder="Type the number, e.g. 3509" />`, "dmRentalCabList")}</label>
        <label>Model<input type="text" data-model readonly tabindex="-1" placeholder="Comes with the cab"></label>
        <label>Since<input type="date" data-f="assigned_on" value="${current.assigned_on || ""}"></label>
      </div>${history}</fieldset>
      <div class="text-err" data-err style="min-height:18px;margin-top:10px;" aria-live="assertive"></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">Save</button></div>
    </form>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.querySelector("[data-cancel]").onclick = close;
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  const cabBox = wrap.querySelector('[data-f="vehicle_no"]');
  cabPick(cabBox, { model: wrap.querySelector("[data-model]"),
    cabs: () => _dm.vehicles.map(c => ({ ...c, taken: taken[c.vehicle_no] ? `with ${taken[c.vehicle_no]}` : "" })) });
  wrap.querySelector("form").addEventListener("submit", async event => {
    event.preventDefault();
    const err = wrap.querySelector("[data-err]"), button = wrap.querySelector("[type=submit]");
    const values = Object.fromEntries([...wrap.querySelectorAll("[data-f]")].map(input => [input.dataset.f, input.value.trim()]));
    if (values.vehicle_no && !cabPicked(cabBox)) { err.textContent = "Choose the cab from the list, or leave it empty."; return; }
    values.vehicle_no = values.vehicle_no ? cabPicked(cabBox).vehicle_no : "";
    const body = { deposit_amount: Number(values.deposit_amount || 0), deposit_paid_on: values.deposit_paid_on || null, deposit_note: values.deposit_note,
      vehicle_no: values.vehicle_no, assigned_on: values.assigned_on || null,
      refund_amount: Number(values.refund_amount || 0), refunded_on: values.refunded_on || null, refund_note: values.refund_note };
    button.disabled = true;
    err.textContent = "";
    try {
      await api(`${DM_API}/${encodeURIComponent(row.driver_id)}/rental`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const picked = wrap.querySelector("[data-proof]").files[0];
      if (picked) {
        const file = picked.type.startsWith("image/") ? await dcShrink(picked) : picked;
        const form = new FormData();
        form.append("proof", file, file.name || picked.name);
        await api(`${DM_API}/${encodeURIComponent(row.driver_id)}/rental/proof`, { method: "POST", body: form });
      }
      close();
      await dmLoad();
      dmMessage(`Daily Rental details of ${row.name} saved.`, true);
      const again = _dm.rows.findIndex(found => found.truein_id === row.truein_id);
      if (again >= 0) dmDetails(again);
    } catch (error) { err.textContent = error.message; button.disabled = false; }
  });
  wrap.querySelector("[data-f]").focus();
}

// ---- a driver's own login (the user, 15 Dec 2026): an admin makes it, sets the password and can always see it ----
function dmLoginSection() {
  return `<fieldset><legend>Driver's login</legend><p class="meta" id="dmLoginText">Checking…</p>
    <div class="row-actions"><button type="button" class="btn secondary sm" data-login>Login…</button></div></fieldset>`;
}
async function dmLoginFill(row) {
  const text = $("#dmLoginText");
  if (!text) return;
  try {
    const login = await api(`${DM_API}/${encodeURIComponent(row.driver_id)}/login`);
    text.innerHTML = login.exists ? `<b>${dmEsc(login.email)}</b> · password <code>${dmEsc(login.password || "(not kept)")}</code> · ${login.is_active ? "on" : "switched off"}${login.last_login ? ` · last signed in ${dmEsc(dmDate(login.last_login.slice(0, 10)))}` : " · never signed in"}`
      : "No login yet. The driver signs in with his e-mail and the password you set; he sees his cash collections, debits and credits, salary slips, kit and cash pending, and nothing else.";
  } catch (error) { text.textContent = error.message; }
}
async function dmLoginEdit(index) {
  const row = _dm.rows[index];
  let login;
  try { login = await api(`${DM_API}/${encodeURIComponent(row.driver_id)}/login`); } catch (error) { dmMessage(error.message); return; }
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="dmLoginTitle" novalidate style="max-width:520px;">
      <h3 id="dmLoginTitle">Login of ${dmEsc(row.name)}</h3>
      <p class="modal-sub">${login.exists ? "Change the e-mail or the password, or switch the login off." : "A login of the Driver type: his own pages only."} The password stays readable here.</p>
      <fieldset><legend>Login</legend><div class="mis-grid">
        <label class="wide">E-mail<input type="email" data-f="email" value="${dmEsc(login.email || "")}" autocomplete="off"></label>
        <label class="wide">Password (6 or more characters)<input type="text" data-f="password" value="${dmEsc(login.password || login.suggested || "")}" autocomplete="off" minlength="6">
          <span class="hr-sub">${login.suggested ? `By the rule (first three letters of the name in capitals, @, date of birth as ddmmyy): ${dmEsc(login.suggested)}` : "No date of birth in Truein, so the rule gives no password: type one."}</span></label>
        <label class="mis-tick"><input type="checkbox" data-f="is_active"${login.is_active ? " checked" : ""}> Login is on</label>
      </div></fieldset>
      <div class="text-err" data-err style="min-height:18px;margin-top:10px;" aria-live="assertive"></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-cancel>Cancel</button><button type="submit" class="btn">${login.exists ? "Save" : "Create login"}</button></div>
    </form>`;
  document.body.appendChild(wrap);
  const close = () => wrap.remove();
  wrap.querySelector("[data-cancel]").onclick = close;
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  wrap.querySelector("form").addEventListener("submit", async event => {
    event.preventDefault();
    const err = wrap.querySelector("[data-err]"), button = wrap.querySelector("[type=submit]");
    const body = { email: wrap.querySelector("[data-f=email]").value.trim(), password: wrap.querySelector("[data-f=password]").value, is_active: wrap.querySelector("[data-f=is_active]").checked };
    if (!body.email) { err.textContent = "Enter the e-mail."; return; }
    if (body.password.length < 6) { err.textContent = "The password needs 6 or more characters."; return; }
    button.disabled = true;
    try {
      await api(`${DM_API}/${encodeURIComponent(row.driver_id)}/login`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      close();
      dmMessage(`Login of ${row.name} saved: ${body.email}.`, true);
      dmDetails(index);
    } catch (error) { err.textContent = error.message; button.disabled = false; }
  });
  wrap.querySelector("[data-f=email]").focus();
}
// The proof is fetched with the sign-in token, then shown in a new tab (opened first, so no pop-up blocker stops it).
async function dmRentalProof(driverId, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await waitFetch("Opening the file…", `${DM_API}/${encodeURIComponent(driverId)}/rental/proof?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the proof. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); dmMessage(error.message); }
  finally { button.disabled = false; }
}

// ---- Add, Edit and Delete on the row, by right, each kept at once (UI-11; no edit mode) ----
// The rent a month of a driver living in the driver room (1,500); empty for one who does not.
function dmRoomCharge(text) {
  const amount = Number(String(text || "").replace(/[^0-9.]/g, ""));
  if (!Number.isInteger(amount) || amount < 0 || amount > 100000) throw new Error("Driver Room Charge is a whole amount in rupees, like 1500. Leave it empty for a driver not living in the room.");
  return amount;
}
function dmEditRow(index) {
  if (!dmCan("e")) return;
  const row = _dm.rows[index];
  const current = { ...row, part_time_share: String(row.part_time_share ?? 35), room_charge: String(row.room_charge || "") };
  mstRowForm("Edit driver", DM_FIELDS, current, async values => {
    if (!values.name) throw new Error("Name is required.");
    const kept = { ...row, ...values, part_time_share: Number(values.part_time_share) || 35, room_charge: dmRoomCharge(values.room_charge) };
    // "seen" is the driver as this page showed them: the server writes only what differs from it (see vmEditRow).
    await dmSaveRow("PUT", { was: row.driver_id, seen: row, row: kept }, `${kept.name} saved.`);
  }, DM_CHOICES, _dm.fromTruein ? DM_TRUEIN_SECTIONS : DM_SECTIONS, _dm.fromTruein ? DM_TRUEIN_FIELDS : []);
}
function dmAddRow() {
  if (!dmCan("a")) return;
  mstRowForm("Add driver", DM_FIELDS, { part_time_share: "35" }, async values => {
    if (!values.name) throw new Error("Name is required.");
    const added = { driver_id: "", ...values, part_time_share: Number(values.part_time_share) || 35, room_charge: dmRoomCharge(values.room_charge) };
    await dmSaveRow("POST", { row: added }, `${added.name} added.`);
  }, DM_CHOICES, DM_SECTIONS);
}
function dmDeleteRow(index) {
  if (!dmCan("d")) return;
  const gone = _dm.rows[index];
  mstConfirmDelete(`Delete driver ${gone.name}?`, () => dmSaveRow("DELETE", gone.driver_id, `${gone.name} deleted.`));
}
// A driver is a row of their own since Q-18 (25 Dec 2026), and Add, Edit and Delete send that driver alone (see
// vmSaveRow). A room charge saved here no longer puts back what the copy from Truein, or somebody else, changed in
// another driver since this page was opened.
async function dmSaveRow(method, what, said) {
  if (method === "DELETE") await api(`${DM_API}/rows/${encodeURIComponent(what)}`, { method });
  else await api(`${DM_API}/rows`, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(what) });
  misLookupsDrop();   // the trip form offers these drivers: it reads them again at its next opening
  await dmLoad();
  dmMessage(said, true);
}

// ---- loading ----
function dmInit() {
  if (!_dm.wired) {
    _dm.wired = true;
    filterTable({ name: "dm", state: _dm, columns: DM_COLUMNS, searched: dmShown, render: dmRender, head: "#dmHead",
      clear: "#dmClear", search: "#dmSearch", ready: () => _dm.rows.length > 0 });
    filterListen();
    // Overview is the team as it stands; Data is the master itself. A master has no date filters: it is who
    // the drivers are now, not a report of a period (the user, 19 Dec 2026).
    pgTabs({ key: "dm", nav: "#dmTabs", start: "overview",
             views: { overview: "#dmOverview", data: "#dmData" },
             labels: { overview: "Overview", data: "Data" },
             on: () => abDraw("driver") });   // the box that picks one driver, and their dashboard, are the Overview's
    // A click on a row opens the driver (pgOn on #dmBody fires on any click inside the row, its buttons
    // included). The buttons' old inline handlers began with event.stopPropagation(), which ran before the
    // row's listener; data-stop runs at the document, after the row has fired. So a data-stop button on a row
    // is fired here in the capture phase, and onFire's stopPropagation keeps the click off the row and off
    // the document's own listener (it never fires twice).
    $("#dmHelp").innerHTML = "<p>Every driver and member of staff, as the MIS, the salary sheet and Driver Hiring know them. "
      + "<b>Overview</b> is the team as it stands &mdash; what it is made of, whose licence or details need putting right, and who is on duty "
      + "&mdash; and every figure on it opens those drivers under <b>Data</b>, which is the list itself. "
      + "<b>Pick a driver</b> in the dark strip over it and Overview is that driver's own dashboard: what stands now, the year month by month, "
      + "and what every page holds on them, each figure opening its page on that driver alone. <b>All drivers</b> brings the team back. "
      + "With Truein connected <b>the list is a copy of Truein's staff and keeps itself up to date</b>: a driver added or made inactive there shows "
      + "here by itself, nobody is added or deleted here, and Edit changes only what is kept here and not in Truein (licence number and expiry, alternate mobile, "
      + "availability, branch, part time share, driver room charge, emergency contact). A click on a row opens everything about him, "
      + "with his <b>Daily Rental</b> deposit and cab, his phone's last position and, for an admin, his own login. "
      + "<b>Needs someone</b> counts the active drivers, worst first: a Truein ID is how the MIS knows a driver, a mobile how Uber's file and the "
      + "sheets do, and an e-mail and a date of birth are what a driver's own login is made from. "
      + "<b>Add</b>, <b>Edit</b> and <b>Delete</b> show only to someone with that right on the page, and each is kept as soon as it is done.</p>";
  }
  abShow("driver", pgWanted("driver"));   // opened on one driver: the Overview is their own dashboard (eee_about.js)
  dmLoad();
}
async function dmLoad() {
  try {
    const data = await api(DM_API);
    const checked = data.synced_at ? new Date(data.synced_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "not yet";
    Object.assign(_dm, { rows: data.rows, fromTruein: !!data.from_truein, attendance: data.attendance || {},
      photos: data.photos || {}, rental: data.rental || {}, locations: data.locations || {}, vehicles: null,
      meta: data.from_truein ? ` · copied from Truein, last checked ${checked}` : data.updated_by ? ` · last saved by ${data.updated_by}` : "" });
    // A read that worked clears nobody's message: the driver's dashboard beside it may just have said it could not be read.
    if (data.sync_error) dmMessage("The last check with Truein did not work, so the list is as it was before: " + data.sync_error);
    dmRender();
  } catch (error) { dmMessage("Could not load the driver master: " + error.message, false, () => dmLoad()); }
}
async function dmSync() {
  const button = $("#dmPrimary");
  button.disabled = true;
  button.textContent = "Asking Truein…";
  try {
    const data = await api(`${DM_API}/sync`, { method: "POST" });
    misLookupsDrop();
    await dmLoad();
    const s = data.sync;
    dmMessage(s.added || s.removed || s.changed ? `Copied from Truein: ${s.drivers} drivers. ${s.added} added, ${s.changed} updated, ${s.removed} removed.` : `Checked with Truein: all ${s.drivers} drivers are already up to date.`, true);
  } catch (error) { dmMessage(error.message); }
  finally { button.disabled = false; dmButtons(); }
}
