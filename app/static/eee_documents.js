// EEE-Taxi -> Billing -> Documents and Document History: the slips an invoice goes out with (app/api/eee_taxi_documents.py).
const ed = {entry: null, entriesById: {}, busy: false, previewUrl: null, password: ""};
// The two lists, on the page standard (Q-11, 24 Dec 2026): the saved entries under the form, and the history. Each is read a
// page at a time; asked holds the filters it was read with, so typing in a box reads nothing until Get data.
const ED_LISTS = {
  ed: {size: 10, page: 1, total: 0, all: 0, version: 0, entries: [], asked: null},
  eh: {size: 30, page: 1, total: 0, all: 0, version: 0, entries: [], asked: null, picked: new Set()},
};
const edNames = {invoice: "Previously uploaded invoice (delete)", ds: "DS", parking: "Parking", toll_mcd: "Toll / MCD", gps: "GPS", email_screenshot: "Email Screenshot"};
const edBase = "/api/eee-taxi/documents";
const edEl = id => document.getElementById(id);
const edEscape = value => esc(value);

function edToday() { return istToday(); }

function edReset() {
  for (const [prefix, list] of Object.entries(ED_LISTS)) {   // a read still on its way is dropped with its version
    Object.assign(list, {version: list.version + 1, page: 1, total: 0, all: 0, entries: [], asked: null});
    edEl(prefix + "Entries").replaceChildren(); edEl(prefix + "List").replaceChildren(); edEl(prefix + "Count").textContent = "";
  }
  ed.entry = null; ed.password = "";
  edClosePreview();
  edRender();
  edEl("edRoute").value = "";
  edEl("edDocumentDate").value = edToday();
  edStatus("");
}

function edStatus(text, error = false, retry = null) { appSay(text, { tone: error ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }

// One array for the heading, the row and the phone's card, as every list of the app (pgRender in pg.js).
function edDocColumn(category) {
  const files = entry => entry.files.filter(file => file.category === category);
  const view = (entry, file) => `<button type="button" class="ch-quick" ${onAttr("edFile", file.id, true, entry.id)} title="${edEscape(file.filename)}">View</button>`;
  return { key: category, name: edNames[category], card: "line",
    cell: entry => entry.client_profile === "pwc" && category === "email_screenshot" ? '<span class="meta">Not needed</span>'
      : files(entry).map(file => `<div class="ed-record-doc"><span title="${edEscape(file.filename)}">${edEscape(file.filename)}</span>${view(entry, file)}</div>`).join("") || '<span class="meta">None</span>',
    cardCell: entry => files(entry).length ? `${edNames[category]}: ${files(entry).map(file => view(entry, file)).join(" ")}` : "" };
}
function edPickBox(entry) { return `<input type="checkbox" ${ED_LISTS.eh.picked.has(entry.id) ? "checked" : ""} aria-label="Select ${edEscape(entry.route_no)}" ${onAttr("edPick", entry.id)} data-on="change" data-el>`; }
const ED_PICK_COLUMN = { key: "pick", name: "Select", head: `<input type="checkbox" id="ehAll" aria-label="Select all visible entries" ${onAttr("edPickAll")} data-on="change" data-el>`, cell: edPickBox };
const ED_COLUMNS = [
  { key: "route", name: "DS no/Route No", card: "main", cell: entry => `<button type="button" class="btn secondary sm" ${onAttr("edOpen", entry.id)}>${edEscape(entry.route_no)}</button>`, cardCell: entry => edEscape(entry.route_no) },
  { key: "client", name: "Client", card: "meta", cell: entry => entry.client_profile.toUpperCase() },
  { key: "date", name: "Document date", card: "meta", cell: entry => dayText(entry.document_date) || "No date" },
  ...["ds", "parking", "toll_mcd", "gps", "email_screenshot"].map(edDocColumn),
  { key: "status", name: "Status", card: "side", cell: entry => `<span class="ed-status-badge ${entry.status}">${entry.status === "used" ? "Used" : "Ready"}</span>`
    + (entry.used_invoice_no && entry.status === "used" ? `<br><small>${edEscape(entry.used_invoice_no)}</small>` : "") },
  { key: "updated", name: "Updated", cell: entry => whenText(entry.updated_at, {year: true}) },
  { key: "edited", name: "Edited by", cell: entry => entry.edited_by ? `${edEscape(entry.edited_by)}<span class="hr-sub">${whenText(entry.edited_at, {year: true})}</span>` : "–" },
];

function edAsked(prefix) {   // what the boxes say now
  const asked = {search: edEl(prefix + "Search").value.trim(), client_profile: edEl(prefix + "FilterClient").value,
    document_date_from: edEl(prefix + "From").value, document_date_to: edEl(prefix + "To").value};
  if (prefix === "eh") asked.used = edEl("ehFilterStatus").value;
  return asked;
}
function edBand(prefix) {   // drawn with the list's first read
  const list = ED_LISTS[prefix], boxes = ["#" + prefix + "From", "#" + prefix + "To"], words = {ey: "EY", pwc: "PWC", false: "Ready", true: "Used"};
  const beside = asked => ({...asked, document_date_from: "", document_date_to: ""});
  pgBand("#" + prefix + "Band", { boxes, quick: ["all", "month", "last"], blank: true, future: true, load: () => edList(prefix),
    shown: () => list.read && [list.read.document_date_from, list.read.document_date_to],
    also: () => list.read ? [words[list.read.client_profile], words[list.read.used], list.read.search && `“${list.read.search}”`].filter(Boolean).join(" · ") : "",
    waiting: () => JSON.stringify(beside(edAsked(prefix))) === JSON.stringify(beside(list.read)) ? "" : "the client, the status or the number" });
}
function edClear(prefix) {
  for (const box of ["Search", "FilterClient", ...(prefix === "eh" ? ["FilterStatus"] : [])]) edEl(prefix + box).value = "";
  pgBandSet("#" + prefix + "Band", "");
  edList(prefix);
}

async function edList(prefix, reset = true) {
  const list = ED_LISTS[prefix], version = ++list.version, band = "#" + prefix + "Band";
  edBand(prefix);
  if (reset || !list.asked) Object.assign(list, {page: 1, asked: edAsked(prefix)});
  const turn = pgBandStart(band);
  try {
    const params = new URLSearchParams({offset: (list.page - 1) * list.size, limit: list.size, search: list.asked.search});
    for (const [key, value] of Object.entries(list.asked)) if (value) params.set(key, value);
    const data = await api(`${edBase}?${params}`);
    if (version !== list.version) return;
    Object.assign(ed.entriesById, Object.fromEntries(data.entries.map(entry => [entry.id, entry])));
    Object.assign(list, {entries: data.entries, total: data.total, all: data.total_all, read: list.asked});
    if (list.picked) list.picked.clear();
    edListRender(prefix);
  } catch (error) { edStatus("Could not load the document entries: " + error.message, true, () => edList(prefix, false)); }
  finally { pgBandEnd(band, turn); }
}
function edListRender(prefix) {
  const list = ED_LISTS[prefix], history = prefix === "eh";
  pgRender({ body: `#${prefix}Body`, head: `#${prefix}Head`, table: `#${prefix}Entries`, list: `#${prefix}List`,
    columns: history ? [ED_PICK_COLUMN, ...ED_COLUMNS] : ED_COLUMNS, key: entry => entry.id, rows: () => list.entries,
    face: history ? edPickBox : null, empty: "No matching saved entries.",
    acts: entry => pgAct("Edit", onAttr("edOpen", entry.id, true)) + pgAct("Delete", onAttr("edDelete", [entry.id], history), "del") });
  edEl(prefix + "Count").textContent = `${fmtNum(list.total)} of ${fmtNum(list.all)} records`;
  pgPager(edEl(prefix + "Pager"), {page: list.page, size: list.size, total: list.total, noun: "records", go: page => { list.page = page; edList(prefix, false); }});
  if (history) edUpdateSelection();
}
function edLoad(reset = true) { return edList("ed", reset); }
function edHistoryLoad(reset = true) { return edList("eh", reset); }
function edPick(id, box) { ED_LISTS.eh.picked[box.checked ? "add" : "delete"](id); edUpdateSelection(); }
function edPickAll(box) { const list = ED_LISTS.eh; list.picked = new Set(box.checked ? list.entries.map(entry => entry.id) : []); edListRender("eh"); }
function edUpdateSelection() {
  const list = ED_LISTS.eh, picked = list.picked.size, all = edEl("ehAll");
  edEl("ehSelected").textContent = picked ? `${picked} selected` : "";
  edEl("ehDelete").disabled = ed.busy || !picked;
  if (!all) return;   // the heading is drawn with the first read
  all.disabled = !list.entries.length;
  all.checked = !!list.entries.length && picked === list.entries.length;
  all.indeterminate = picked > 0 && picked < list.entries.length;
}
function edLocked() { return !!(ed.entry?.edit_protected && !ed.password); }
function edAskPassword(message) {
  return new Promise(resolve => {
    const modal=document.createElement('div'); modal.className='modal-backdrop';
    modal.innerHTML=`<div class="modal"><h3>${edEscape(message)}</h3><label>Masters edit password<input type="password" autocomplete="off" maxlength="128"></label><div style="margin-top:16px"><button class="btn" data-ok>Continue</button> <button class="btn secondary" data-cancel>Cancel</button></div></div>`;
    document.body.append(modal);
    const input=modal.querySelector('input');
    const finish=value=>{modal.remove();resolve(value);};
    modal.querySelector('[data-ok]').onclick=()=>finish(input.value);
    modal.querySelector('[data-cancel]').onclick=()=>finish(null);
    input.onkeydown=event=>{if(event.key==='Enter')finish(input.value);if(event.key==='Escape')finish(null);};
    input.focus();
  });
}
async function edUnlock() {
  const password = await edAskPassword("Unlock document editing");
  if (!password) return false;
  await api("/api/eee-taxi/rates/unlock", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({password})});
  ed.password=password; edRender(); return true;
}
async function edFinish() {
  if(ed.busy || !ed.entry || edLocked()) return;
  edSetBusy(true);
  try {
    const route=edEl("edRoute").value.trim(), profile=edEl("edClient").value, documentDate=edEl("edDocumentDate").value;
    if(route.toUpperCase() !== ed.entry.route_no || profile !== ed.entry.client_profile || documentDate !== ed.entry.document_date)
      ed.entry=await api(`${edBase}/${ed.entry.id}`,{method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({route_no:route,client_profile:profile,document_date:documentDate,edit_password:ed.password})});
    await api(`${edBase}/${ed.entry.id}/save`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({edit_password:ed.password})});
    ed.entry=null; ed.password=""; edEl("edRoute").value=""; edEl("edDocumentDate").value=edToday(); edRender();
    edStatus("Saved. Enter the next DS no/Route No."); await edLoad(); await edHistoryLoad();
  } catch(error) { edStatus(error.message,true); }
  finally { edSetBusy(false); edEl("edRoute").focus(); }
}
async function edDelete(ids, history=false) {
  if(ed.busy || !ids.length) return;
  if(!(await ask(`Delete ${ids.length} document entry/entries and their uploaded files? Invoice copies will remain.`, { title: "Delete document entries", okText: "Delete", danger: true }))) return;
  const password=await edAskPassword("Delete document entries"); if(!password) return;
  edSetBusy(true);
  try {
    const result=await api(`${edBase}/bulk-delete`,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ids,used_only:history && edEl("ehFilterStatus").value === "true",edit_password:password})});
    if(ed.entry && ids.includes(ed.entry.id)) { ed.entry=null; ed.password=""; edEl("edRoute").value=""; edEl("edDocumentDate").value=edToday(); edRender(); }
    edStatus(`Deleted ${result.deleted} entries; freed ${Math.ceil(result.freed_bytes/1024)} KB of source uploads.`);
    await edLoad(); await edHistoryLoad();
  } catch(error) { edStatus(error.message,true); }
  finally { edSetBusy(false); }
}

function edRender() {
  const entry = ed.entry;
  edEl("edEditor").hidden = !entry;
  edEl("edRoute").disabled = ed.busy || edLocked();
  edEl("edClient").disabled = ed.busy || edLocked();
  edEl("edDocumentDate").disabled = ed.busy || edLocked();
  if (!entry) return;
  edEl("edFinish").disabled = ed.busy || edLocked();
  edEl("edFinish").hidden = edLocked();
  edEl("edCancel").hidden = ed.entry.is_saved || ed.entry.edit_protected;
  edEl("edEdit").hidden = !edLocked();
  edEl("edRoute").disabled = ed.busy || edLocked();
  edEl("edClient").disabled = ed.busy || edLocked();
  edEl("edEntryTitle").textContent = `${entry.client_profile.toUpperCase()} · ${entry.route_no}`;
  edEl("edCompleteness").textContent = entry.missing.length
    ? `Missing: ${entry.missing.map(category => edNames[category]).join(", ")}`
    : "All document categories have attachments.";
  edEl("edCards").innerHTML = entry.categories.map(category => {
    const files = entry.files.filter(file => file.category === category);
    return `<section class="ed-doc-card"><div class="ed-card-title"><strong>${edNames[category]}</strong><span class="meta">${files.length} attached</span></div>
      ${category === "invoice" ? '<div class="meta">Invoices are generated in Billing. Delete this previously uploaded invoice if it is no longer needed.</div>' : `<div class="ed-paste" tabindex="0" role="textbox" aria-label="Paste screenshot for ${edNames[category]}" data-doc-paste="${category}">Click here and press Ctrl+V to paste a screenshot</div>
      <label class="btn secondary sm ed-upload-label">Upload from PC<input type="file" data-doc-upload="${category}" accept="application/pdf,image/png,image/jpeg,image/webp" multiple ${ed.busy || edLocked() ? "disabled" : ""}></label>`}
      <ul class="ed-file-list">${files.map(file => `<li><span title="${edEscape(file.filename)}">${edEscape(file.filename)} <small class="meta">(${Math.ceil(file.size / 1024)} KB)</small></span><div><button class="btn sm" data-doc-view="${file.id}">View</button> <button class="btn secondary sm" data-doc-download="${file.id}">Download</button> <button class="btn danger sm" data-doc-remove="${file.id}" ${ed.busy || edLocked() ? "disabled" : ""}>Delete</button></div></li>`).join("") || '<li class="meta">No files added.</li>'}</ul></section>`;
  }).join("");
}

function edSetBusy(busy) {
  ed.busy = busy;
  edUpdateSelection();
  for (const id of ["edClient", "edRoute", "edDocumentDate", "edSave", "edSearch", "edGet", "edEdit"]) edEl(id).disabled = busy;
  edEl("edRoute").disabled = busy || edLocked();
  edEl("edClient").disabled = busy || edLocked();
  edEl("edDocumentDate").disabled = busy || edLocked();
  edEl("edFinish").disabled = busy || edLocked();
  edEl("edCards").querySelectorAll('input,button[data-doc-remove]').forEach(input => input.disabled = busy || edLocked());
}

async function edCreate(event) {
  event.preventDefault();
  if (ed.busy) return;
  if (ed.entry) { edStatus("Finish or cancel the current entry before starting another.", true); return; }
  const route = edEl("edRoute").value.trim();
  if (!route) { edStatus("Enter the DS no/Route No first.", true); return; }
  edSetBusy(true);
  try {
    ed.password = "";
    ed.entry = await api(edBase, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({client_profile: edEl("edClient").value, route_no: route, document_date: edEl("edDocumentDate").value})});
    edEl("edRoute").value = ed.entry.route_no;
    edEl("edDocumentDate").value = ed.entry.document_date || edToday();
    edRender();
    edStatus("Attach documents, then click Save to finish. Past entries require Edit with password.");
    await edLoad();
  } catch (error) { edStatus(error.message, true); }
  finally { edSetBusy(false); }
}

async function edCancel() {
  if(ed.busy || !ed.entry || ed.entry.is_saved || ed.entry.edit_protected) return;
  if(!(await ask("Cancel this new entry and discard its uploaded documents?", { title: "Discard the new entry", okText: "Discard", cancelText: "Keep it", danger: true }))) return;
  const id=ed.entry.id;
  edSetBusy(true);
  try {
    await api(`${edBase}/${id}/cancel`,{method:"POST"});
    ed.entry=null; ed.password=""; edEl("edRoute").value=""; edEl("edDocumentDate").value=edToday(); edRender();
    edStatus("New entry canceled."); await edLoad();
  } catch(error) { edStatus(error.message,true); }
  finally { edSetBusy(false); edEl("edRoute").focus(); }
}

async function edOpen(id, edit=false) {
  if (ed.busy) return;
  edSetBusy(true);
  try {
    ed.password="";
    ed.entry = await api(`${edBase}/${id}`);
    edEl("edRoute").value = ed.entry.route_no;
    edEl("edClient").value = ed.entry.client_profile;
    edEl("edDocumentDate").value = ed.entry.document_date || edToday();
    edRender(); edStatus("Saved entry opened. Use Edit with password to make changes.");
    if(edit && edLocked()) await edUnlock();
    switchTab("eee-documents");
    edEl("edEditor").scrollIntoView({behavior: "smooth", block: "start"});
  } catch (error) { edStatus(error.message, true); }
  finally { edSetBusy(false); }
}

async function edUpload(category, files) {
  if (ed.busy || !ed.entry || edLocked() || !files.length) return;
  const entryId = ed.entry.id;
  edSetBusy(true);
  let saved = 0;
  try {
    for (const picked of files) {
      const file = await dcFit(picked);
      if (file.size > DC_MAX_BYTES) throw new Error(`${file.name}: each document must be 4 MB or smaller.`);
      const data = new FormData(); data.append("edit_password",ed.password); data.append("category", category); data.append("file", file, file.name);
      edStatus(`Saving ${edNames[category]}: ${file.name}…`);
      ed.entry = await api(`${edBase}/${entryId}/files`, {method: "POST", body: data});
      saved++;
    }
    edStatus(`${saved} ${edNames[category]} file${saved === 1 ? "" : "s"} saved.`);
  } catch (error) { edStatus(`${saved ? `${saved} file(s) saved. ` : ""}${error.message}`, true); }
  finally {
    edRender(); edSetBusy(false);
    edEl("edCards").querySelector(`[data-doc-paste="${category}"]`)?.focus();
    await edLoad(false);
  }
}

async function edRemove(fileId) {
  if (ed.busy || !ed.entry || edLocked()) return;
  if (!(await ask("Delete this attachment from the document entry?", { title: "Delete the attachment", okText: "Delete", danger: true }))) return;
  edSetBusy(true);
  try {
    ed.entry = await api(`${edBase}/${ed.entry.id}/files/${fileId}`, {method: "DELETE",headers:{"Content-Type":"application/json"},body:JSON.stringify({edit_password:ed.password})});
    edRender(); edStatus("Attachment deleted."); await edLoad(false);
  } catch (error) { edStatus(error.message, true); }
  finally { edSetBusy(false); }
}

function edClosePreview() {
  edEl("edPreview").classList.add("hidden");
  edEl("edPreviewBody").replaceChildren();
  if (ed.previewUrl) URL.revokeObjectURL(ed.previewUrl);
  ed.previewUrl = null;
}

async function edFile(fileId, preview, entryIdOverride = null) {
  const entryId = entryIdOverride || ed.entry?.id;
  const source = entryIdOverride ? ed.entriesById[entryIdOverride] : ed.entry;
  const file = source?.files.find(file => file.id === fileId);
  if (!entryId || !file) return;
  try {
    const response = await waitFetch("Opening the file…", `${edBase}/${entryId}/files/${fileId}?inline=${preview}`, {headers: authHeaders()});
    if (!response.ok) throw new Error("Could not read document. Refresh the entry and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (!preview) {
      const link = document.createElement("a"); link.href = url; link.download = file.filename;
      link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); return;
    }
    edClosePreview(); ed.previewUrl = url;
    edEl("edPreviewTitle").textContent = file.filename;
    const element = document.createElement(file.content_type === "application/pdf" ? "iframe" : "img");
    element.src = url;
    element.title = file.filename;
    if (element.tagName === "IMG") element.alt = file.filename;
    edEl("edPreviewBody").append(element);
    edEl("edPreview").classList.remove("hidden");
    edEl("edPreviewClose").focus();
  } catch (error) { edStatus(error.message, true); }
}

edEl("edForm").addEventListener("submit", edCreate);
edEl("edFinish").addEventListener("click",edFinish);
edEl("edCancel").addEventListener("click",edCancel);
edEl("edEdit").addEventListener("click",async()=>{try {await edUnlock(); edSetBusy(false);} catch(error){edStatus(error.message,true);}});
edEl("ehDelete").addEventListener("click", () => edDelete([...ED_LISTS.eh.picked], true));
edEl("edCards").addEventListener("change", event => {
  if (event.target.matches("[data-doc-upload]")) edUpload(event.target.dataset.docUpload, Array.from(event.target.files));
});
edEl("edCards").addEventListener("paste", event => {
  const target = event.target.closest("[data-doc-paste]");
  if (!target) return;
  const files = Array.from(event.clipboardData?.items || []).filter(item => item.kind === "file").map(item => item.getAsFile()).filter(Boolean);
  event.preventDefault();
  if (ed.busy) { edStatus("Wait for the current upload to finish before pasting another screenshot."); return; }
  if (!files.length) { edStatus("Copy an image or take a screenshot, then paste it here with Ctrl+V.", true); return; }
  edUpload(target.dataset.docPaste, files.map((file, index) => new File([file], `screenshot-${Date.now()}-${index}.png`, {type: file.type})));
});
edEl("edCards").addEventListener("click", event => {
  const button = event.target.closest("button"); if (!button) return;
  if (button.dataset.docView) edFile(button.dataset.docView, true);
  if (button.dataset.docDownload) edFile(button.dataset.docDownload, false);
  if (button.dataset.docRemove) edRemove(button.dataset.docRemove);
});
edEl("edPreviewClose").addEventListener("click", edClosePreview);
edEl("edPreview").addEventListener("click", event => { if (event.target === edEl("edPreview")) edClosePreview(); });
document.addEventListener("keydown", event => { if (event.key === "Escape") edClosePreview(); });
