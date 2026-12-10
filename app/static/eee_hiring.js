// EEE-Taxi -> HR -> Driver Hiring (prefix dh): each driver's supporting documents and the details Truein does
// not hold. The drivers are the driver master's (a copy of Truein); a driver with a required document missing is
// counted, so one new in Truein shows at once. Active drivers by default; those who left keep their file.
const DH_API = "/api/eee-taxi/hr/hiring";
const DH_PAGE = "hr.hiring";
const DH_DETAILS = [["aadhaar_no", "Aadhaar number", "12 digits"], ["dl_issue_date", "Licence issue date", ""],
  ["pan_no", "PAN", "ABCDE1234F"], ["bank_name", "Bank name", ""], ["bank_branch", "Bank branch", ""],
  ["account_no", "Account number", ""], ["ifsc", "IFSC", "HDFC0001234"], ["account_holder", "Account holder name", ""],
  ["emergency_aadhaar", "Emergency contact's Aadhaar", "12 digits"]];
const DH_TRUEIN = [["mobile", "Mobile"], ["alternate_mobile", "Alternate mobile"], ["father_name", "Father's name"],
  ["date_of_joining", "Date of joining"], ["branch", "Branch"], ["department", "Department"], ["shift", "Shift"],
  ["dl_number", "Licence number"], ["dl_expiry", "Licence expiry"], ["emergency_contact_name", "Emergency contact"],
  ["emergency_contact_number", "Emergency number"], ["emergency_contact_relationship", "Relationship"]];
const _dh = { started: false, rows: [], docs: [], status: "Active", show: "all", doc: "", file: null, target: null, busy: false,
  filters: {}, sort: null };
const DH_COMPLETE = "Complete";
const _dhFaces = new Map();   // the driver photo's id -> its small picture, for this visit only (never kept by the browser)

// "28/11/2025" (or "2025-11-28") as 2025-11-28, so the Joined column sorts and filters by date.
function dhIso(text) {
  const value = String(text || "").trim(), dmy = value.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  return dmy ? `${dmy[3]}-${dmy[2].padStart(2, "0")}-${dmy[1].padStart(2, "0")}` : value.slice(0, 10);
}
function dhDayText(iso) { const [y, m, d] = String(iso).split("-"); return d ? `${d}/${m}/${y}` : iso; }

// Excel-like filter and sort on each heading (eee_hr_filter.js). Documents filters by what is missing.
const DH_COLUMNS = [
  { key: "name", name: "Driver", values: row => [row.name] },
  { key: "mobile", name: "Mobile", values: row => [row.mobile] },
  { key: "department", name: "Department", values: row => [row.department] },
  { key: "joined", name: "Joined", dates: true, values: row => [dhIso(row.date_of_joining)], text: dhDayText },
  { key: "status", name: "Status", values: row => [row.status] },
  // Every document on the file, the optional ones and each additional one included.
  { key: "attached", name: "Documents attached", head: "Documents<br>attached", number: true, values: row => [row.docs.length] },
  { key: "docs", name: "Required documents", head: "Required documents (7)", values: row => (row.missing.length ? row.missing.map(key => `Missing ${dhNames()[key] || key}`) : [DH_COMPLETE]),
    order: row => -row.missing.length },
  { key: "details", name: "Details", values: row => [`${row.details_filled} of ${row.details_total}`], order: row => row.details_filled },
];

function dhNames() { return Object.fromEntries(_dh.docs.map(doc => [doc.key, doc.name])); }
function dhSay(text, ok = false) {
  const box = $("#dhMessage");
  box.textContent = text || "";
  box.classList.toggle("ch-ok", !!ok);
}

function dhInit() {
  if (!_dh.started) {
    _dh.started = true;
    $("#hrHiring").innerHTML = `
      <div class="card" style="padding:18px 20px;">
        <div class="hr-bar">
          <label>Drivers <select id="dhStatus" style="width:130px">${["Active", "Deactive", "All"].map(s => `<option>${s}</option>`).join("")}</select></label>
          <span class="hr-grow"></span>
          <label>Search <input type="search" id="dhFind" style="width:230px" placeholder="Name, Truein ID or mobile"></label>
          <button class="mis-chip" id="dhClear" type="button" onclick="dhClearAll()" hidden>Clear filters</button>
          <button class="btn secondary" id="dhRefresh" type="button">Refresh</button>
        </div>
        <p class="meta" style="margin:8px 0 0">The drivers come from Truein. A driver new in Truein shows here with his documents missing until they are added. Use the arrow beside a column heading to filter or sort, as in Excel; a driver's name opens him in the driver master. Click a card, or a document under the cards, to list those drivers.</p>
      </div>
      <div class="mis-cards ch-cards" id="dhCards" style="margin:14px 0 6px;"></div>
      <div class="dh-bydoc" id="dhByDoc"></div>
      <p class="ch-error" id="dhMessage" role="alert"></p>
      <div class="ed-list-toolbar"><div class="meta" id="dhCount"></div></div>
      <div class="ed-table-wrap"><table class="data-table"><thead><tr id="dhHead"></tr></thead><tbody id="dhRows"></tbody></table></div>`;
    $("#dhStatus").onchange = () => { _dh.status = $("#dhStatus").value; dhRender(); };
    $("#dhCards").onclick = event => { const card = event.target.closest("[data-show]"); if (card) dhPick(card.dataset.show, ""); };
    $("#dhCards").onkeydown = event => {
      const card = event.target.closest("[data-show]");
      if (card && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); dhPick(card.dataset.show, ""); }
    };
    $("#dhByDoc").onclick = event => { const chip = event.target.closest("[data-doc]"); if (chip) dhPick("missing", chip.dataset.doc); };
    $("#dhFind").oninput = dhRender;
    $("#dhRefresh").onclick = dhLoad;
    $("#dhRows").onclick = event => {
      const master = event.target.closest(".dh-master");
      if (master) { event.preventDefault(); dhToMaster(master.dataset.id); return; }
      const row = event.target.closest("tr[data-id]");
      if (row) dhOpen(row.dataset.id);
    };
    filterTable({ name: "dh", state: _dh, columns: DH_COLUMNS, searched: dhShown, render: dhRender, head: "#dhHead",
      clear: "#dhClear", search: "#dhFind", ready: () => _dh.rows.length > 0, tail: "<th></th>" });
    hrHead(FILTER_TABLES.dh);
    filterListen();
    dhBuildModal();
  }
  dhLoad();
}

async function dhLoad() {
  $("#dhRows").innerHTML = '<tr><td colspan="9" class="hr-empty">Reading the drivers…</td></tr>';
  dhSay("");
  try {
    const body = await api(DH_API);
    _dh.rows = body.rows; _dh.docs = body.docs;
    dhRender();
  } catch (error) {
    $("#dhRows").innerHTML = "";
    dhSay(error.message || "The drivers could not be read.");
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
    ["all", "lead", label, scope.length.toLocaleString("en-IN"), "", "From the driver master (Truein)"],
    ["missing", "rate", "Documents missing", short.length.toLocaleString("en-IN"), `${none.length} with no document at all`,
      `One of the ${required.length} required documents is not on the file`],
    ["complete", "fare", "Documents complete", (scope.length - short.length).toLocaleString("en-IN"), "", `All ${required.length} required documents are there`],
  ];
  // Each card is a filter: click it to list those drivers, click it again for everyone.
  $("#dhCards").innerHTML = cards.map(([show, ...card]) => {
    const on = _dh.show === show && !_dh.doc && show !== "all";
    return dcCard(card).replace('<div class="mis-card', `<div role="button" tabindex="0" data-show="${show}" aria-pressed="${on}"
      title="${show === "all" ? "Show every driver" : "Show only these drivers"}" class="dh-pick${on ? " on" : ""} mis-card`);
  }).join("");
  const counts = required.map(doc => [doc, scope.filter(row => row.missing.includes(doc.key)).length]).filter(([, n]) => n);
  $("#dhByDoc").innerHTML = counts.length ? '<span class="meta">Missing:</span>' + counts.map(([doc, n]) => `<button type="button"
    class="mis-chip${_dh.doc === doc.key ? " on" : ""}" data-doc="${hrEsc(doc.key)}" aria-pressed="${_dh.doc === doc.key}"
    title="Show the drivers without ${hrEsc(doc.name)}">${hrEsc(doc.name)} <b>${n}</b></button>`).join("") : "";
  const rows = hrSorted(dhShown().filter(row => hrPassesColumns(row, "", FILTER_TABLES.dh)), FILTER_TABLES.dh);
  $("#dhCount").textContent = `${rows.length} of ${scope.length} drivers`;
  const toMaster = eeeCan("masters.drivers");
  $("#dhRows").innerHTML = rows.map(row => {
    const have = required.length - row.missing.length;
    const docs = row.missing.length
      ? `<b class="ch-no">${have} of ${required.length}</b><span class="hr-sub dh-missing">Missing: ${hrEsc(row.missing.map(key => names[key]).join(", "))}</span>`
      : '<b class="ch-yes">Complete</b>';
    const name = toMaster
      ? `<a href="#" class="dh-master" data-id="${hrEsc(row.truein_id)}" title="Open in the driver master">${hrEsc(row.name)}</a>` : hrEsc(row.name);
    return `<tr data-id="${hrEsc(row.truein_id)}" class="dh-row"><td><div class="dh-who">${dhFace(row)}<div><b>${name}</b>
      <span class="hr-sub">${hrEsc(row.truein_id)}</span></div></div></td>
      <td>${hrEsc(row.mobile || "–")}</td><td>${hrEsc(row.department || "–")}</td><td>${hrEsc(row.date_of_joining || "–")}</td>
      <td>${hrEsc(row.status || "–")}</td><td class="num"><b>${row.docs.length}</b></td><td>${docs}</td><td>${row.details_filled} of ${row.details_total}</td>
      <td><button type="button" class="btn secondary xs">Open</button></td></tr>`;
  }).join("") || '<tr><td colspan="9" class="hr-empty">No driver fits.</td></tr>';
  hrFilterMarks(FILTER_TABLES.dh);
  if (_dh.show !== "all") $("#dhClear").hidden = false;
  dhFacesWatch();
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

// The driver's own photo in a circle beside his name, or his initials when his file has none.
function dhFace(row) {
  const photo = row.docs.find(doc => doc.kind === "photo" && doc.image);
  const words = String(row.name || "").split(/\s+/).filter(word => /^[a-z]/i.test(word));
  const initials = hrEsc(words.slice(0, 2).map(word => word[0].toUpperCase()).join("") || "?");
  return photo ? `<span class="dh-face" data-photo="${hrEsc(photo.id)}" aria-hidden="true">${initials}</span>`
    : `<span class="dh-face none" aria-hidden="true">${initials}</span>`;
}

// A small picture is fetched only when its row comes near the screen, once a visit.
let _dhFaceWatch = null;
function dhFacesWatch() {
  if (!_dhFaceWatch) {
    _dhFaceWatch = new IntersectionObserver(entries => entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      _dhFaceWatch.unobserve(entry.target);
      dhFaceShow(entry.target);
    }), { rootMargin: "300px 0px" });
  }
  _dhFaceWatch.disconnect();
  $$("#dhRows .dh-face[data-photo]").forEach(face => _dhFaceWatch.observe(face));
}

async function dhFaceShow(face) {
  const id = face.dataset.photo;
  if (!_dhFaces.has(id)) {
    const promise = fetch(`${DH_API}/docs/${encodeURIComponent(id)}/thumb`, { headers: authHeaders() })
      .then(response => { if (!response.ok) throw new Error("no picture"); return response.blob(); })
      .then(blob => URL.createObjectURL(blob));
    _dhFaces.set(id, promise);
    promise.catch(() => _dhFaces.delete(id));
  }
  try {
    const address = await _dhFaces.get(id);
    face.style.backgroundImage = `url("${address}")`;
    face.classList.add("has");
  } catch (error) { /* the initials stay */ }
}

// The driver's name opens him in Masters -> Driver master, found by his Truein ID.
function dhToMaster(trueinId) {
  if (!eeeCan("masters.drivers")) return;
  $("#dmSearch").value = trueinId;
  ["#dmFilterStatus", "#dmFilterDepartment", "#dmFilterBranch"].forEach(id => { if ($(id)) $(id).value = ""; });
  switchTab("eee-rates");
  mstShow("drivers");
  if (_dm && _dm.rows) dmRender();
}

// ── One driver's file ──
function dhBuildModal() {
  if ($("#dhModal")) return;
  document.body.insertAdjacentHTML("beforeend", `
    <div id="dhModal" class="modal-backdrop hidden" onclick="dhClose()">
      <div class="modal mis-form ch-modal" role="dialog" aria-modal="true" aria-labelledby="dhTitle" onclick="event.stopPropagation()">
        <h3 id="dhTitle">Driver</h3>
        <p class="modal-sub" id="dhSub"></p>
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
  } catch (error) { dhSay(error.message || "The driver's file could not be opened."); return; }
  dhFormSay("");
  dhForm();
  $("#dhModal").classList.remove("hidden");
}

function dhClose() { $("#dhModal").classList.add("hidden"); _dh.file = null; dhRender(); }

function dhForm() {
  const file = _dh.file, driver = file.driver, canEdit = eeeCan(DH_PAGE, "e");
  $("#dhTitle").textContent = driver.name;
  $("#dhSub").textContent = `${driver.truein_id} · ${driver.status || "No status"}` + (file.missing.length ? ` · ${file.missing.length} required document${file.missing.length > 1 ? "s" : ""} missing` : " · documents complete");
  $("#dhFacts").innerHTML = DH_TRUEIN.map(([key, label]) => `<div class="dh-fact"><span>${label}</span><b>${hrEsc(driver[key] || "–")}</b></div>`).join("");
  $("#dhDetails").innerHTML = DH_DETAILS.map(([key, label, hint]) => `<label>${label}<input type="${key === "dl_issue_date" ? "date" : "text"}" id="dh_${key}"
    value="${hrEsc(file.details[key] || "")}" placeholder="${hint}" autocomplete="off" ${key === "dl_issue_date" ? `max="${hrToday()}"` : ""} ${canEdit ? "" : "disabled"}></label>`).join("");
  $("#dhSave").classList.toggle("hidden", !canEdit);
  $("#dhEdited").textContent = file.updated_by ? `Last saved by ${file.updated_by}` : "";
  dhDocs();
}

function dhDocs() {
  const file = _dh.file, canAdd = eeeCan(DH_PAGE, "a"), canEdit = eeeCan(DH_PAGE, "e"), canDelete = eeeCan(DH_PAGE, "d");
  const tile = (kind, doc) => {
    const picture = !doc ? `<div class="dh-pic dh-none">${kind.required ? "Missing" : "Not added"}</div>`
      : doc.image ? `<button type="button" class="dh-pic" onclick="dhView('${doc.id}')" title="Open"><img data-thumb="${doc.id}" alt=""></button>`
        : `<button type="button" class="dh-pic dh-pdf" onclick="dhView('${doc.id}')" title="Open">PDF</button>`;
    const note = doc ? `<span class="hr-sub">${doc.from_appsheet ? "From AppSheet" : hrEsc(doc.by.split("@")[0])}${doc.added ? " · " + doc.added.split("-").reverse().join("-") : ""}</span>` : "";
    const acts = doc
      ? `<button type="button" class="btn secondary xs" onclick="dhView('${doc.id}')">View</button>`
        + (canEdit ? `<button type="button" class="btn secondary xs" onclick="dhChoose('${kind.key}', '${doc.id}')">Change</button>` : "")
        + (canDelete ? `<button type="button" class="btn secondary xs dh-remove" onclick="dhRemove('${doc.id}')">Remove</button>` : "")
      : (canAdd ? `<button type="button" class="btn xs" onclick="dhChoose('${kind.key}', '')">Add</button>` : "");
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
  const details = Object.fromEntries(DH_DETAILS.map(([key]) => [key, $("#dh_" + key).value.trim()]));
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
    if (small.size > 4 * 1024 * 1024) throw new Error("The document must be 4 MB or smaller.");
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
  if (!doc || !confirm(`Remove ${dhNames()[doc.kind]} from ${_dh.file.driver.name}'s file? This cannot be undone.`)) return;
  try {
    await api(`${DH_API}/docs/${docId}`, { method: "DELETE" });
    await dhAgain();
  } catch (error) { dhFormSay(error.message || "The document could not be removed."); }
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
