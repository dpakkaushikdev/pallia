// EEE-Taxi -> HR -> Driver Hiring (prefix dh): each driver's supporting documents and the details Truein does
// not hold. The drivers are the driver master's (a copy of Truein); a driver with a required document missing is
// counted, so one new in Truein shows at once. Active drivers by default; those who left keep their file.
const DH_API = "/api/eee-taxi/hr/hiring";
const DH_PAGE = "hr.hiring";
const DH_DETAILS = [["aadhaar_no", "Aadhaar number", "12 digits"], ["dl_issue_date", "Licence issue date", ""],
  ["pan_no", "PAN", "ABCDE1234F"], ["bank_name", "Bank name", ""], ["bank_branch", "Bank branch", ""],
  ["account_no", "Account number", ""], ["ifsc", "IFSC", "HDFC0001234"], ["account_holder", "Account holder name", ""],
  ["emergency_aadhaar", "Emergency contact's Aadhaar", "12 digits"], ["proposal_date", "Proposal date", ""]];
const DH_DATE_KEYS = ["dl_issue_date", "proposal_date"];   // typed as dates, never still to come
const DH_TRUEIN =[["mobile", "Mobile"], ["alternate_mobile", "Alternate mobile"], ["father_name", "Father's name"],
  ["date_of_joining", "Date of joining"], ["branch", "Branch"], ["department", "Department"], ["shift", "Shift"],
  ["date_of_birth", "Date of birth"], ["id_type", "Govt ID type in Truein"], ["id_number", "Govt ID number in Truein"],
  ["id_valid_until", "Govt ID valid until"]];
// Boxes that hold digits alone, and how many: nothing else can be typed, and a save with another count is refused.
const DH_DIGITS = { emergency_contact_number: 10, aadhaar_no: 12, emergency_aadhaar: 12 };
const DH_DIGIT_NAMES = { emergency_contact_number: "The emergency number", aadhaar_no: "The Aadhaar number", emergency_aadhaar: "The emergency contact's Aadhaar" };
// Kept here and not in Truein (the user, 26 Dec 2026), on the driver's own row of the master: Truein holds one
// government ID a person and no emergency contact. Only a box that was changed is sent.
const DH_OURS = [["dl_number", "Licence number", "DL0420110012345"], ["dl_expiry", "Licence expiry", ""],
  ["emergency_contact_name", "Emergency contact", ""], ["emergency_contact_number", "Emergency number", "10 digits"],
  ["emergency_contact_relationship", "Relationship", ""]];
const _dh = { started: false, rows: [], docs: [], status: "Active", show: "all", doc: "", file: null, target: null, busy: false,
  filters: {}, sort: null };
const DH_COMPLETE = "Complete";

// "28/11/2025" (or "2025-11-28") as 2025-11-28, so the Joined column sorts and filters by date.
function dhIso(text) {
  const value = String(text || "").trim(), dmy = value.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  return dmy ? `${dmy[3]}-${dmy[2].padStart(2, "0")}-${dmy[1].padStart(2, "0")}` : value.slice(0, 10);
}
function dhDayText(iso) { return dmyText(iso); }

// Excel-like filter and sort on each heading (eee_hr_filter.js). Documents filters by what is missing.
// One array drives the heading, the filter popup, the row on a computer and the card on a phone (pg.js):
// values() is what the filter offers, cell() is the cell, card says where it lands on the phone card.
const DH_COLUMNS = [
  { key: "name", name: "Driver", card: "main", values: row => [row.name], cell: row => dhNameCell(row),
    cardCell: row => `${hrEsc(row.name)} <small class="hr-sub">${hrEsc(row.truein_id)}</small>` },
  { key: "mobile", name: "Mobile", card: "meta", values: row => [row.mobile], cell: row => hrEsc(row.mobile || "–"),
    cardCell: row => hrEsc(row.mobile || "") },
  { key: "department", name: "Department", card: "meta", values: row => [row.department],
    cell: row => hrEsc(row.department || "–"), cardCell: row => hrEsc(row.department || "") },
  { key: "joined", name: "Joined", dates: true, values: row => [dhIso(row.date_of_joining)], text: dhDayText,
    cell: row => hrEsc(row.date_of_joining || "–") },
  // The user, 24 Dec 2026: the licence number and the proposal date (both typed on the file) as columns.
  { key: "dl_number", name: "DL number", card: "meta", values: row => [row.dl_number],
    cell: row => hrEsc(row.dl_number || "–"), cardCell: row => row.dl_number ? `DL ${hrEsc(row.dl_number)}` : "" },
  { key: "proposal", name: "Proposal date", dates: true, card: "meta", values: row => [dhIso(row.proposal_date)], text: dhDayText,
    cell: row => hrEsc(dhDayText(row.proposal_date) || "–"), cardCell: row => row.proposal_date ? `Proposed ${hrEsc(dhDayText(row.proposal_date))}` : "" },
  { key: "status", name: "Status", card: "meta", values: row => [row.status], cell: row => hrEsc(row.status || "–"),
    cardCell: row => hrEsc(row.status || "") },
  // Every document on the file, the optional ones and each additional one included.
  { key: "attached", name: "Documents attached", head: "Documents<br>attached", number: true,
    values: row => [row.docs.length], cell: row => `<b>${row.docs.length}</b>` },
  { key: "docs", name: "Required documents", head: "Required documents (7)", card: "side",
    values: row => (row.missing.length ? row.missing.map(key => `Missing ${dhNames()[key] || key}`) : [DH_COMPLETE]),
    order: row => -row.missing.length, cell: row => dhDocsCell(row),
    // A card has no room for every missing document: the side is the figure, dhRender gives the note.
    cardCell: row => {
      const required = _dh.docs.filter(doc => doc.required).length;
      return row.missing.length
        ? `<span class="ch-no">${required - row.missing.length} of ${required}</span>`
        : '<span class="ch-yes">Complete</span>';
    } },
  { key: "details", name: "Details", values: row => [`${row.details_filled} of ${row.details_total}`],
    order: row => row.details_filled, cell: row => `${row.details_filled} of ${row.details_total}` },
];

// The driver's photo and name, his Truein ID under it; the name opens him in the driver master.
function dhNameCell(row) {
  const name = eeeCan("masters.drivers")
    ? `<a href="#" class="dh-master" ${onAttr("dhToMaster", row.truein_id)} title="Open in the driver master">${hrEsc(row.name)}</a>`
    : hrEsc(row.name);
  return `<div class="dh-who">${dhFace(row)}<div><b>${name}</b><span class="hr-sub">${hrEsc(row.truein_id)}</span></div></div>`;
}

function dhDocsCell(row) {
  const required = _dh.docs.filter(doc => doc.required).length;
  if (!row.missing.length) return '<b class="ch-yes">Complete</b>';
  const names = dhNames();
  return `<b class="ch-no">${required - row.missing.length} of ${required}</b>`
    + `<span class="hr-sub dh-missing">Missing: ${hrEsc(row.missing.map(key => names[key]).join(", "))}</span>`;
}

function dhNames() { return Object.fromEntries(_dh.docs.map(doc => [doc.key, doc.name])); }
function dhSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

function dhInit() {
  if (!_dh.started) {
    _dh.started = true;
    // The page standard (pg-*): the title and its one line of state, the cards, one filter row, one body.
    // A driver is never added here (HR creates him in Truein), so the page has no primary button.
    $("#hrHiring").innerHTML = `
      <div class="pg-head">
        <div class="pg-title"><h1>Driver Hiring</h1><span class="pg-sub" id="dhSub">The drivers' files</span></div>
        <div class="pg-acts">
          <button type="button" class="pg-ic" onclick="pgHelp('dhHelp', this)" aria-label="About this page" aria-expanded="false">i</button>
          <div class="pg-menu" id="dhMenu">
            <button type="button" class="pg-ic" onclick="pgMenu('dhMenu')" aria-label="Manage" aria-haspopup="menu">&#8943;</button>
            <div class="pg-menu-list" role="menu">
              <button type="button" role="menuitem" onclick="pgMenu('dhMenu'); dhLoad()">Refresh</button>
              <button type="button" role="menuitem" onclick="pgMenu('dhMenu'); hrColumnsOpen('dh')">Columns…</button>
              <button type="button" role="menuitem" onclick="pgMenu('dhMenu'); dhClearAll()">Clear filters</button>
            </div>
          </div>
        </div>
      </div>
      <div class="pg-help" id="dhHelp">The drivers come from Truein: a driver new there shows here at once, with his
        documents missing until they are added, and one who has left keeps his file. Open a driver to fill in the
        details Truein does not hold and to attach his documents. A card, or a document chip under the cards, lists
        those drivers; the arrow beside a column heading filters and sorts as in Excel, and a driver's name opens him
        in the driver master.</div>
      <div class="pg-stats" id="dhCards"></div>
      <div class="pg-filters">
        <label class="pg-pick">Drivers <select id="dhStatus">${["Active", "Deactive", "All"].map(s => `<option>${s}</option>`).join("")}</select></label>
        <div class="pg-chips" id="dhByDoc"></div>
        <input type="search" class="pg-search" id="dhFind" placeholder="Name, Truein ID or mobile" aria-label="Search a driver" />
        <button class="mis-chip" id="dhClear" type="button" onclick="dhClearAll()" hidden>Clear filters</button>
        <span class="pg-count" id="dhCount"></span>
      </div>
      <div class="pg-body" id="dhBody">
        <table class="data-table"><thead><tr id="dhHead"></tr></thead><tbody id="dhRows"></tbody></table>
        <div class="pg-list" id="dhList"></div>
      </div>`;
    $("#dhFind").oninput = dhRender;
    $("#dhStatus").onchange = () => { _dh.status = $("#dhStatus").value; dhRender(); };
    filterTable({ name: "dh", state: _dh, columns: DH_COLUMNS, searched: dhShown, render: dhRender, head: "#dhHead",
      clear: "#dhClear", search: "#dhFind", ready: () => _dh.rows.length > 0 });
    filterListen();
    dhBuildModal();
  }
  // Opened on one driver: alone in the list, whether or not they still work here, and their file once it is read.
  const who = pgWanted("driver"), fresh = pgFindFor("#dhFind", who);
  if (fresh) {
    Object.assign(_dh, { status: who ? "All" : "Active", show: "all", doc: "", filters: {} });
    $("#dhStatus").value = _dh.status;
  }
  dhLoad(fresh ? who : null);
}

async function dhLoad(who = null) {
  $("#dhRows").innerHTML = `<tr><td colspan="${DH_COLUMNS.length + 1}" class="hr-empty">Reading the drivers…</td></tr>`;
  dhSay("");
  try {
    const body = await api(DH_API);
    _dh.rows = body.rows; _dh.docs = body.docs;
    dhRender();
    if (who) dhOpen(who.driver);
  } catch (error) {
    $("#dhRows").innerHTML = "";
    dhSay("Could not read the drivers: " + (error.message || "no reason given."), false, () => dhLoad(who));
  }
}

function dhShown() {   // the rows before the column filters
  const find = $("#dhFind").value.trim().toLowerCase();
  return _dh.rows.filter(row => (_dh.status === "All" || (_dh.status === "Active") === row.active)
    && (_dh.show === "all" || (_dh.show === "missing") === row.missing.length > 0)
    && (!_dh.doc || row.missing.includes(_dh.doc))
    && (!find || [row.name, row.truein_id, row.mobile].some(v => (v || "").toLowerCase().includes(find))));
}

function dhRender() {
  const names = dhNames(), required = _dh.docs.filter(doc => doc.required);
  const scope = _dh.rows.filter(row => _dh.status === "All" || (_dh.status === "Active") === row.active);
  const short = scope.filter(row => row.missing.length), none = scope.filter(row => !row.docs.length);
  const label = _dh.status === "All" ? "All drivers" : `${_dh.status} drivers`;
  const cards = [
    ["all", "lead", label, scope.length.toLocaleString("en-IN"), "", ""],
    ["missing", short.length ? "bad" : "", "Documents missing", short.length.toLocaleString("en-IN"),
      none.length ? `${none.length} with no document at all` : "", ""],
    ["complete", "ok", "Documents complete", (scope.length - short.length).toLocaleString("en-IN"), "", ""],
  ];
  // Each card a filter of one click: the same card again goes back to everyone (pg.js wires them).
  pgCards("#dhCards", cards.map(([show, tone, label, value, line, note]) => ({
    key: show, tone, label, value, line, note,
    on: _dh.show === show && !_dh.doc && show !== "all",
    title: show === "all" ? "Show every driver" : "Show only these drivers",
    onClick: key => dhPick(key, ""),
  })));
  const counts = required.map(doc => [doc, scope.filter(row => row.missing.includes(doc.key)).length]).filter(([, n]) => n);
  pgChips("#dhByDoc", counts.map(([doc, n]) => ({
    key: doc.key, label: doc.name, count: n, title: `Show the drivers without ${doc.name}`,
  })), _dh.doc, key => dhPick("missing", key));
  $("#dhSub").textContent = `${scope.length} ${label.toLowerCase()} · ${short.length} with a document missing`;
  const rows = pgRender({
    name: "dh", body: "#dhBody", table: "#dhRows", list: "#dhList",
    rows: dhShown, key: row => row.truein_id, empty: "No driver fits.", click: row => dhOpen(row.truein_id), face: dhFace,
    // The row says what this user may do: Edit with the right, else Open to read the file. No Delete
    // here — the file is the driver's, who comes from Truein; one document is removed inside it.
    acts: row => pgAct(eeeCan(DH_PAGE, "e") ? "Edit" : "Open", onAttr("dhOpen", row.truein_id)),
  });
  $("#dhCount").textContent = `${rows.length} of ${scope.length} drivers`;
  if (_dh.show !== "all") $("#dhClear").hidden = false;
}

// A card or a document chip picks the drivers listed; the same one again goes back to everyone.
function dhPick(show, doc) {
  const again = _dh.show === show && _dh.doc === doc;
  _dh.show = again || show === "all" ? "all" : show;
  _dh.doc = again ? "" : doc;
  dhRender();
}

function dhClearAll() {
  _dh.show = "all"; _dh.doc = "";
  hrFilterClear("dh");
}

// The driver's own photo in a circle beside his name, or his initials when his file has none (eee_faces.js).
function dhFace(row) {
  const photo = row.docs.find(doc => doc.kind === "photo" && doc.image);
  return driverFace(row.name, photo && photo.id);
}

// The driver's name opens him in Masters -> Driver master, found by his Truein ID.
function dhToMaster(trueinId) {
  pgOpenFor({ driver: trueinId }, () => shellOpen("masters.drivers"));
}

// ── One driver's file ──
function dhBuildModal() {
  if ($("#dhModal")) return;
  document.body.insertAdjacentHTML("beforeend", `
    <div id="dhModal" class="modal-backdrop hidden" onclick="if (event.target === this) dhClose()">
      <div class="modal mis-form ch-modal" role="dialog" aria-modal="true" aria-labelledby="dhTitle">
        <h3 id="dhTitle">Driver</h3>
        <p class="modal-sub" id="dhFileSub"></p>
        <fieldset><legend>From Truein</legend><div class="mis-grid dh-facts" id="dhFacts"></div></fieldset>
        <fieldset><legend>Details kept here</legend><div class="mis-grid" id="dhDetails"></div>
          <div class="dh-save"><span class="meta" id="dhEdited"></span><button class="btn" type="button" id="dhSave" onclick="dhSaveDetails()">Save details</button></div></fieldset>
        <fieldset><legend>Documents</legend><p class="meta" style="margin:0 0 10px">A photo or a PDF, up to 4 MB. Photos are made smaller before they are sent.</p>
          <div class="dh-docs" id="dhDocs"></div></fieldset>
        <p class="ch-error" id="dhFormMessage" role="alert"></p>
        <input type="file" id="dhPick" accept="image/*,application/pdf" class="hidden" onchange="dhPicked(this)">
        <div class="modal-actions"><button class="btn secondary" type="button" onclick="dhClose()">Close</button></div>
      </div>
    </div>`);
}

function dhFormSay(text) { $("#dhFormMessage").textContent = text || ""; }

async function dhOpen(trueinId) {
  dhSay("");
  try {
    _dh.file = await api(`${DH_API}/driver?driver=${encodeURIComponent(trueinId)}`);
  } catch (error) { dhSay("Could not open the driver's file: " + (error.message || "no reason given."), false, () => dhOpen(trueinId)); return; }
  dhFormSay("");
  dhForm();
  $("#dhModal").classList.remove("hidden");
}

function dhClose() { $("#dhModal").classList.add("hidden"); _dh.file = null; dhRender(); }

function dhForm() {
  const file = _dh.file, driver = file.driver, canEdit = eeeCan(DH_PAGE, "e");
  $("#dhTitle").textContent = driver.name;
  $("#dhFileSub").textContent = `${driver.truein_id} · ${driver.status || "No status"}` + (file.missing.length ? ` · ${file.missing.length} required document${file.missing.length > 1 ? "s" : ""} missing` : " · documents complete");
  $("#dhFacts").innerHTML = DH_TRUEIN.map(([key, label]) => `<div class="dh-fact"><span>${label}</span><b>${hrEsc(driver[key] || "–")}</b></div>`).join("");
  // What the five boxes of the driver's row showed when the form opened: a save sends only those that differ.
  _dh.ours = Object.fromEntries(DH_OURS.map(([key]) => [key, key === "dl_expiry" ? dhExpiryIso(driver[key]) : (driver[key] || "")]));
  $("#dhDetails").innerHTML = DH_OURS.map(([key, label, hint]) => `<label>${label}<input type="${key === "dl_expiry" ? "date" : "text"}" id="dh_${key}"
      value="${hrEsc(_dh.ours[key])}" placeholder="${hint}" autocomplete="off" ${canEdit ? "" : "disabled"}></label>`).join("")
    + DH_DETAILS.map(([key, label, hint]) => `<label>${label}<input type="${DH_DATE_KEYS.includes(key) ? "date" : "text"}" id="dh_${key}"
    value="${hrEsc(file.details[key] || "")}" placeholder="${hint}" autocomplete="off" ${DH_DATE_KEYS.includes(key) ? `max="${hrToday()}"` : ""} ${canEdit ? "" : "disabled"}></label>`).join("");
  Object.entries(DH_DIGITS).forEach(([key, count]) => {
    const box = $("#dh_" + key);
    Object.assign(box, { inputMode: "numeric", placeholder: `${count} digits` });   // no maxlength: it would cut a pasted +91 number short
    box.insertAdjacentHTML("afterend", `<span class="field-hint" id="dh_${key}_hint"></span>`);
    box.addEventListener("input", event => dhDigits(key, event.inputType === "insertFromPaste"));
  });
  $("#dhSave").classList.toggle("hidden", !canEdit);
  $("#dhEdited").textContent = file.updated_by ? `Last saved by ${file.updated_by}` : "";
  dhDocs();
}

// A digits box keeps digits alone as they are typed or pasted (a pasted +91 98... loses its +91) and says how many are still short.
function dhDigits(key, pasted = false) {
  const box = $("#dh_" + key), count = DH_DIGITS[key];
  let digits = box.value.replace(/\D/g, "");
  if (pasted && count === 10 && /^(0\d{10}|91\d{10})$/.test(digits)) digits = digits.slice(-10);
  digits = digits.slice(0, count);
  if (box.value !== digits) box.value = digits;
  const short = digits.length > 0 && digits.length < count, hint = $(`#dh_${key}_hint`);
  hint.textContent = short ? `${digits.length} of ${count} digits` : "";
  hint.classList.toggle("alert", short);
  return !short;
}

// The master keeps the licence's expiry as 05/11/2027; a date box wants 2027-11-05, and nothing when it is not a date.
function dhExpiryIso(text) {
  const iso = dhIso(text);
  return /^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso : "";
}

function dhDocs() {
  const file = _dh.file, canAdd = eeeCan(DH_PAGE, "a"), canEdit = eeeCan(DH_PAGE, "e"), canDelete = eeeCan(DH_PAGE, "d");
  const tile = (kind, doc) => {
    const picture = !doc ? `<div class="dh-pic dh-none">${kind.required ? "Missing" : "Not added"}</div>`
      : doc.image ? `<button type="button" class="dh-pic" ${onAttr("dhView", doc.id)} title="Open"><img data-thumb="${doc.id}" alt=""></button>`
        : `<button type="button" class="dh-pic dh-pdf" ${onAttr("dhView", doc.id)} title="Open">PDF</button>`;
    const note = doc ? `<span class="hr-sub">${doc.from_appsheet ? "From AppSheet" : hrEsc(doc.by.split("@")[0])}${doc.added ? " · " + doc.added.split("-").reverse().join("-") : ""}</span>` : "";
    const acts = doc
      ? `<button type="button" class="btn secondary xs" ${onAttr("dhView", doc.id)}>View</button>`
        + (canEdit ? `<button type="button" class="btn secondary xs" ${onAttr("dhChoose", kind.key, doc.id)}>Change</button>` : "")
        + (canDelete ? `<button type="button" class="btn secondary xs dh-remove" ${onAttr("dhRemove", doc.id)}>Delete</button>` : "")
      : (canAdd ? `<button type="button" class="btn xs" ${onAttr("dhChoose", kind.key, "")}>Add</button>` : "");
    return `<div class="dh-doc ${doc ? "" : kind.required ? "dh-short" : ""}">${picture}<div class="dh-doc-text"><b>${hrEsc(kind.name)}${kind.required ? ' <i title="Required">*</i>' : ""}</b>${note}<div class="dh-acts">${acts}</div></div></div>`;
  };
  $("#dhDocs").innerHTML = _dh.docs.map(kind => {
    const mine = file.docs.filter(doc => doc.kind === kind.key);
    if (kind.key !== "additional") return tile(kind, mine[0]);
    return mine.map(doc => tile(kind, doc)).join("") + (canAdd || !mine.length ? tile({ ...kind, name: mine.length ? "Another document" : kind.name }, null) : "");
  }).join("");
  $$("#dhDocs img[data-thumb]").forEach(img => {
    mPictureUrl(`${DH_API}/docs/${img.dataset.thumb}/thumb`, false).then(url => { img.src = url; }).catch(() => { img.replaceWith(document.createTextNode("Photo")); });
  });
}

async function dhSaveDetails() {
  if (_dh.busy) return;
  const wrong = Object.keys(DH_DIGITS).filter(key => !dhDigits(key));
  if (wrong.length) { dhFormSay(`${DH_DIGIT_NAMES[wrong[0]]} has ${DH_DIGITS[wrong[0]]} digits.`); $("#dh_" + wrong[0]).focus(); return; }
  const details = Object.fromEntries(DH_DETAILS.map(([key]) => [key, $("#dh_" + key).value.trim()]));
  DH_OURS.forEach(([key]) => {
    const now = $("#dh_" + key).value.trim();
    if (now !== (_dh.ours || {})[key]) details[key] = now;
  });
  _dh.busy = true; dhFormSay("");
  try {
    _dh.file = await api(`${DH_API}/details?driver=${encodeURIComponent(_dh.file.driver.truein_id)}`,
      { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(details) });
    dhKeep();
    dhForm();
    $("#dhEdited").textContent = "Saved";
  } catch (error) { dhFormSay((error.message || "The details could not be saved.").replace(/^Value error, /, "")); }
  finally { _dh.busy = false; }
}

function dhChoose(kind, docId) { _dh.target = { kind, docId }; $("#dhPick").click(); }

async function dhPicked(input) {
  const picked = input.files[0], target = _dh.target;
  input.value = "";
  if (!picked || !target || _dh.busy) return;
  _dh.busy = true; dhFormSay("Sending the document…");
  try {
    const small = await dcShrink(picked);
    if (small.size > DC_MAX_BYTES) throw new Error("The document must be 4 MB or smaller.");
    const form = new FormData();
    form.append("file", small, small.name);
    if (target.docId) {
      await api(`${DH_API}/docs/${target.docId}`, { method: "PUT", body: form });
    } else {
      form.append("driver", _dh.file.driver.truein_id);
      form.append("kind", target.kind);
      await api(`${DH_API}/docs`, { method: "POST", body: form });
    }
    await dhAgain();
    dhFormSay("");
  } catch (error) { dhFormSay(error.message || "The document could not be saved."); }
  finally { _dh.busy = false; }
}

async function dhRemove(docId) {
  const doc = _dh.file.docs.find(d => d.id === docId);
  if (!doc) return;
  if (!(await ask(`Delete ${dhNames()[doc.kind]} from ${_dh.file.driver.name}'s file? This cannot be undone.`, { title: "Delete the document", okText: "Delete", danger: true }))) return;
  try {
    await api(`${DH_API}/docs/${docId}`, { method: "DELETE" });
    await dhAgain();
  } catch (error) { dhFormSay(error.message || "The document could not be deleted."); }
}

async function dhAgain() {   // the file as it now is, in the pop-up and in the list behind it
  _dh.file = await api(`${DH_API}/driver?driver=${encodeURIComponent(_dh.file.driver.truein_id)}`);
  dhKeep();
  dhForm();
}

function dhKeep() {   // the open file's documents and details, put on its row of the list
  const file = _dh.file, row = _dh.rows.find(r => r.truein_id === file.driver.truein_id);
  if (!row) return;
  row.docs = file.docs; row.missing = file.missing;
  row.proposal_date = file.details.proposal_date || "";
  row.dl_number = file.driver.dl_number || "";
  row.details_filled = Object.values(file.details).filter(Boolean).length;
}

async function dhView(docId) {
  const tab = window.open("", "_blank");
  try {
    const response = await fetch(`${DH_API}/docs/${docId}?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("The document could not be opened. Try again.");
    const address = URL.createObjectURL(await response.blob());
    if (tab) tab.location = address; else window.location = address;
    setTimeout(() => URL.revokeObjectURL(address), 60000);
  } catch (error) {
    if (tab) tab.close();
    dhFormSay(error.message);
  }
}
