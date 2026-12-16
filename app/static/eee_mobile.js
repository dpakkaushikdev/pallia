// The app on a phone: a bar with Back on every page, entries as cards, a + button for a new entry and a pencil
// and a bin on each card, each shown only with its right (See, Add, Edit, Delete: eeeCan). The home screen of
// tiles is the shell's (shell.js), shared with the computer. It is switched on for a phone-width screen only
// (body.m-on, styled by eee_mobile.css); a computer is untouched. Cash Collection and the Driver Debit Credit
// pages are rebuilt as cards; every other page keeps its own layout, with the bars stacked and the tables
// scrolling sideways (eee_mobile.css).
//
// Photos, kept cheap: a list shows a small picture (a few KB, made once on the server) only for the cards on
// screen, and the phone keeps it (Cache Storage), so it is fetched once ever. The full photo is fetched only
// when it is opened, once a visit.
// Uses $, $$, api, authHeaders, currentUser, eeeCan, canAccessEee, canAccessHr from index.html, shellSvg, _shell,
// homeOpen from shell.js, hrEsc, hrMoney from the salary script, and the cx and dc functions of eee_cash.js and
// eee_ops.js.

const M_PHONE = "(max-width: 760px)";
const M_STEP = 30;                 // cards shown at a time
const M_THUMBS = "eee-thumbs-v1";  // the phone's own store of small pictures
const M_FULL_KEPT = 12;            // full photos kept in memory for the visit
const _m = { on: false, home: false, kind: "", shown: { cx: M_STEP, dc: M_STEP }, rows: { cx: [], dc: [] },
  pick: { cx: { client: "", branch: "" }, dc: { type: "", state: "" } }, viewer: null, watch: null };
const _mPictures = new Map();      // address -> promise of an object URL
const _mFull = [];                 // addresses of the full photos kept, oldest first

function mSvg(name) { return shellSvg(name); }

// ---- switching the phone view on and off ----

function mWanted() { return window.matchMedia(M_PHONE).matches && !!currentUser; }

// Called when the app opens after sign-in. True when the phone view is on.
function mStart() {
  mBuild();
  if (!_m.watch) {
    _m.watch = window.matchMedia(M_PHONE);
    _m.watch.addEventListener("change", mResized);
    window.addEventListener("popstate", mBackPressed);
  }
  _m.on = mWanted();
  document.body.classList.toggle("m-on", _m.on);
  if (!_m.on) document.body.classList.remove("m-home", "m-searching", "m-listpage", "m-canadd");
  return _m.on;
}

function mResized() {
  if (!currentUser) return;
  const was = _m.on;
  mStart();
  if (_m.on && !was) { if (_shell.home) mHomeOpened(); else mSync(); }
  if (!_m.on && was && !_shell.home) { if ($("#cxRows") && _cx.lookups) cxRender(); if ($("#dcRows") && _dc.lookups) dcRender(); }
}

function mSignedOut() {
  document.body.classList.remove("m-on", "m-home", "m-searching", "m-listpage", "m-canadd");
  _m.on = false;
  _mPictures.forEach(promise => promise.then(url => URL.revokeObjectURL(url)).catch(() => {}));
  _mPictures.clear();
  _mFull.length = 0;
  if (window.caches) caches.delete(M_THUMBS).catch(() => {});   // the next person on this phone starts clean
}

// The bar, the + button, the filter sheet and the photo viewer: built once.
function mBuild() {
  if ($("#mBar")) return;
  const bar = document.createElement("header");
  bar.id = "mBar";
  bar.innerHTML = `<button type="button" class="m-ic" id="mNav" onclick="homeOpen()" aria-label="Back to the home screen">${mSvg("back")}</button>
    <h1 id="mTitle">Home</h1>
    <button type="button" class="m-ic m-listonly" id="mSearchBtn" onclick="mSearchToggle()" aria-label="Search">${mSvg("search")}</button>
    <button type="button" class="m-ic m-listonly m-dot" id="mFilterBtn" onclick="mSheetOpen()" aria-label="Filter">${mSvg("filter")}</button>
    <button type="button" class="m-ic m-listonly" onclick="mRefresh()" aria-label="Refresh">${mSvg("refresh")}</button>`;
  document.body.appendChild(bar);
  document.body.insertAdjacentHTML("beforeend", `
    <div id="mSearchBox"><input type="search" id="mSearch" placeholder="Search" aria-label="Search the list" oninput="mSearchTyped()" /></div>
    <button type="button" id="mFab" onclick="mAdd()" aria-label="New entry">${mSvg("plus")}</button>
    <div id="mSheet" onclick="mSheetClose()"><div class="m-sheet" role="dialog" aria-modal="true" aria-label="Filter" onclick="event.stopPropagation()"></div></div>
    <div id="mViewer" role="dialog" aria-modal="true" aria-label="Photo">
      <div class="m-vbar"><button type="button" class="m-ic" onclick="mViewerClose()" aria-label="Close the photo">${mSvg("close")}</button><span id="mViewerName"></span></div>
      <div class="m-vbody" id="mViewerBody"></div><div class="m-vtabs" id="mViewerTabs"></div></div>
    <div id="mToast" role="status" aria-live="polite"></div>`);
  [["#cxPane", "cxMobile"], ["#dcPane", "dcMobile"]].forEach(([pane, id]) => {
    const list = document.createElement("div");
    list.id = id;
    list.className = "m-list";
    $(pane).insertBefore(list, $(`${pane} .mis-tablebox`));
  });
}

// ---- the bar ----

function mToast(text, ok = true) {
  const toast = $("#mToast");
  toast.textContent = text;
  toast.className = "show" + (ok ? "" : " err");
  clearTimeout(mToast.timer);
  mToast.timer = setTimeout(() => { toast.className = ""; }, ok ? 2600 : 5200);
}

// Which list page is on the screen: "cx" Cash Collection, "dc" a Debit Credit page, "" any other.
function mKindNow() {
  if (_m.home || !$("#pane-eee-operations").classList.contains("active")) return "";
  if ($("#cxPane").offsetParent) return "cx";
  return $("#dcPane").offsetParent ? "dc" : "";
}

function mAddRight() {
  if (_m.kind === "cx") return eeeCan("ops.cash_collection", "a");
  return _m.kind === "dc" && eeeCan(DC_RIGHTS[_dc.section] || "ops.debit_credit", "a");
}

// The bar and the + button follow the page on the screen.
function mSync() {
  if (!_m.on) return;
  _m.kind = mKindNow();
  const business = canAccessEee() || canAccessHr() || isDriverUser() ? "EEE-Taxi" : "Pallia Trans";
  $("#mTitle").textContent = _m.home ? business : ($("#contentTitle").textContent.split(" — ").pop() || business);
  document.body.classList.toggle("m-home", _m.home);
  document.body.classList.toggle("m-listpage", !!_m.kind);
  document.body.classList.toggle("m-canadd", !!_m.kind && mAddRight());
  if (!_m.kind) document.body.classList.remove("m-searching");
  $("#dcPane").classList.toggle("m-plain", _dc.section === "cash");
  if (_m.kind) {
    $("#mSearch").value = $(_m.kind === "cx" ? "#cxSearch" : "#dcSearch").value;
    $("#mFilterBtn").classList.toggle("has", mFiltered());
    $("#mFab").setAttribute("aria-label", _m.kind === "cx" ? "New cash collection" : "New entry");
  }
}

// switchTab ends here: a page was opened (from a tile, the rail or the address).
function mPageOpened() {
  if (!_m.on) return;
  _m.home = false;
  mSync();
  window.scrollTo(0, 0);
}

// homeOpen (shell.js) ends here: the home screen of tiles is on the screen.
function mHomeOpened() {
  if (!_m.on) return;
  _m.home = true;
  mSync();
}

// The phone's Back button: closes what is open on top, else goes home.
function mBackPressed() {
  if (!_m.on) return;
  const stay = () => history.pushState({ m: "page" }, "", location.href);
  if ($("#mViewer").classList.contains("open")) { mViewerClose(); stay(); return; }
  if ($("#mSheet").classList.contains("open")) { mSheetClose(); stay(); return; }
  if (!$("#cxModal").classList.contains("hidden")) { cxClose(); stay(); return; }
  if (!$("#dcModal").classList.contains("hidden")) { dcClose(); stay(); return; }
  const open = $$(".modal-backdrop:not(.hidden)");   // any other pop-up: closed as its backdrop closes it
  if (open.length) { open.forEach(modal => modal.classList.add("hidden")); stay(); return; }
  if (!_shell.home) homeOpen();
}

function mSearchToggle() {
  const on = document.body.classList.toggle("m-searching");
  if (on) $("#mSearch").focus();
  else if ($("#mSearch").value) { $("#mSearch").value = ""; mSearchTyped(); }
  $("#mSearchBtn").classList.toggle("on", on);
}

function mSearchTyped() {
  if (!_m.kind) return;
  $(_m.kind === "cx" ? "#cxSearch" : "#dcSearch").value = $("#mSearch").value;
  if (_m.kind === "cx") cxFilter(); else dcFilter();
}

function mRefresh() { if (_m.kind === "cx") cxLoad(); else if (_m.kind === "dc") dcLoad(); }
function mAdd() { if (_m.kind === "cx") cxOpen(); else if (_m.kind === "dc") dcOpen(); }

// ---- the filter sheet: the period (the page's own year and month) and one tap choices ----

function mFiltered() {
  const pick = _m.pick[_m.kind] || {};
  return Object.values(pick).some(Boolean) || (_m.kind === "dc" && !!($("#dcYear").value || $("#dcMonth").value));
}

function mPickRow(title, key, values) {
  const now = _m.pick[_m.kind][key];
  return `<h3>${title}</h3><div class="m-pick">${[["", "All"], ...values].map(([value, label]) =>
    `<button type="button" class="${value === now ? "on" : ""}" aria-pressed="${value === now}" onclick="mPick('${key}', this.dataset.v)" data-v="${hrEsc(value)}">${hrEsc(label)}</button>`).join("")}</div>`;
}

function mSheetOpen() {
  if (!_m.kind) return;
  const cx = _m.kind === "cx", year = $(cx ? "#cxYear" : "#dcYear"), month = $(cx ? "#cxMonth" : "#dcMonth");
  const same = values => values.map(value => [value, value]);
  const picks = cx ? mPickRow("Client", "client", same(_cx.lookups ? _cx.lookups.clients : [])) + mPickRow("Branch", "branch", same(_cx.lookups ? _cx.lookups.branches : []))
    : (_dc.section ? "" : mPickRow("Debit or credit", "type", same(["Debit", "Credit"]))) +
      mPickRow("In the salary", "state", [["open", "Not taken yet"], ["settled", "Taken"], ["recoverable", "Recoverable"]]);
  $("#mSheet .m-sheet").innerHTML = `<h2>Filter</h2><h3>Period</h3><div class="m-two">
      <select id="mYear" aria-label="Year" onchange="mPeriod()">${year.innerHTML}</select>
      <select id="mMonth" aria-label="Month" onchange="mPeriod()">${month.innerHTML}</select></div>${picks}
    <div class="m-sheet-acts"><button type="button" class="btn secondary" onclick="mFilterClear()">Clear</button>
      <button type="button" class="btn" onclick="mSheetClose()">Show the list</button></div>`;
  $("#mYear").value = year.value;
  $("#mMonth").value = month.value;
  $("#mMonth").disabled = month.disabled;
  $("#mSheet").classList.add("open");
}

function mSheetClose() { $("#mSheet").classList.remove("open"); }

function mPeriod() {
  const cx = _m.kind === "cx";
  $(cx ? "#cxYear" : "#dcYear").value = $("#mYear").value;
  $(cx ? "#cxMonth" : "#dcMonth").value = $("#mMonth").value;
  if (cx) { cxLoad(); $("#mMonth").disabled = !$("#mYear").value; } else dcFilter();
}

function mPick(key, value) {
  _m.pick[_m.kind][key] = value;
  mSheetOpen();
  mAgain();
}

function mFilterClear() {
  Object.keys(_m.pick[_m.kind]).forEach(key => { _m.pick[_m.kind][key] = ""; });
  if (_m.kind === "dc") { $("#dcYear").value = ""; $("#dcMonth").value = ""; dcFilter(); }
  mSheetClose();
  mAgain();
}

function mAgain() { if (_m.kind) mCards(_m.kind, _m.rows[_m.kind], true); }

// ---- the cards ----

function mPasses(kind, row) {
  const pick = _m.pick[kind];
  if (kind === "cx") return (!pick.client || row.client === pick.client || !!(row.money[pick.client] && (row.money[pick.client].cash || row.money[pick.client].online))) && (!pick.branch || row.branch === pick.branch);
  return (!pick.type || row.amount_type === pick.type) && (!pick.state || row.status === pick.state);
}

function mInitials(name) { return (name || "?").trim().split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase(); }
function mWhen(stamp) { return `${dcDayText(stamp).replace(/ \d{4}$/, "")}, ${stamp.slice(11, 16)}`; }
function mDetail(pairs) { return pairs.filter(([, value]) => value).map(([name, value]) => `<dt>${name}</dt><dd>${hrEsc(String(value))}</dd>`).join(""); }
function mActs(kind, row, canEdit, canDelete) {
  const what = `${row.driver_name || "this entry"}`;
  return `<div class="m-acts">${canEdit ? `<button type="button" class="m-act" onclick="mEdit('${kind}', this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Edit the entry of ${hrEsc(what)}">${mSvg("edit")}</button>` : ""}${
    canDelete ? `<button type="button" class="m-act del" onclick="mDelete('${kind}', this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Delete the entry of ${hrEsc(what)}">${mSvg("bin")}</button>` : ""}</div>`;
}

// The picture box of a card: the small picture of its first photo, "PDF" for a document, the driver's
// initials when nothing is kept here. Tapping it opens the photos.
function mPicture(kind, row, files) {
  const shown = files.find(file => file.thumb);
  if (!files.length) return `<span class="m-pic" aria-hidden="true">${hrEsc(mInitials(row.driver_name))}</span>`;
  const inner = shown ? `<img alt="" data-thumb="${hrEsc(shown.thumb)}" />` : "PDF";
  return `<button type="button" class="m-pic${shown ? "" : " doc"}" onclick="mView('${kind}', this.dataset.id)" data-id="${hrEsc(row.id)}"
    aria-label="Open the ${files.length > 1 ? "photos" : "photo"} of ${hrEsc(row.driver_name)}">${inner}${files.length > 1 ? `<small>${files.length}</small>` : ""}</button>`;
}

// The photos of a row as { name, label, thumb (address of the small picture, "" for a PDF), full (address) }.
function mFiles(kind, row) {
  if (kind === "cx") {
    return row.files.map(file => ({ name: file.name, label: file.kind === "online" ? "Payment" : "Expense",
      thumb: file.image ? `${CX_API}/${row.id}/files/${file.id}/thumb` : "", full: `${CX_API}/${row.id}/files/${file.id}?inline=true` }));
  }
  if (!row.evidence) return [];
  return [{ name: row.evidence.name, label: "Evidence", thumb: row.thumb ? `${DC_API}/${row.id}/thumb?v=${row.thumb}` : "",
    full: `${DC_API}/${row.id}/evidence?inline=true` }];
}

function mCashCard(row) {
  const files = mFiles("cx", row), expenses = row.parking_toll + row.misc_expense;
  const parts = [row.cash ? `Cash ${hrMoney(row.cash)}` : "", row.online ? `Online ${hrMoney(row.online)}` : "", expenses ? `Expenses ${hrMoney(expenses)}` : ""].filter(Boolean);
  const tags = [row.issues.length ? '<span class="m-tag warn">Not in the driver master</span>' : "",
    !files.length && row.in_appsheet ? '<span class="m-tag">Photos in AppSheet</span>' : ""].join("");
  return `<article class="m-card${row.issues.length ? " flag" : ""}">${mPicture("cx", row, files)}
    <div class="m-main" onclick="this.parentNode.classList.toggle('open')">
      <div class="m-top"><span class="m-name">${hrEsc(row.driver_name || row.driver_id)}</span><span class="m-amt">${hrMoney(row.cash + row.online)}</span></div>
      <div class="m-line">${hrEsc([row.client || "–", mWhen(row.collected_at), row.branch].filter(Boolean).join(" · "))}</div>
      <div class="m-line">${hrEsc(parts.join(" · ") || "–")}</div></div>
    <div class="m-foot"><div class="m-tags">${tags}</div>${mActs("cx", row, (row.editable || isAdmin()) && eeeCan("ops.cash_collection", "e"), eeeCan("ops.cash_collection", "d"))}</div>
    <dl class="m-more">${mDetail([["Driver ID", row.driver_id], ["Order ID", row.order_ids], ["Vehicle", row.vehicle_no], ["Parking/Toll", row.parking_toll ? hrMoney(row.parking_toll) : ""],
      ["Misc. expense", row.misc_expense ? hrMoney(row.misc_expense) : ""], ["Remarks", row.remarks], ["Entered by", row.entered_by + (row.source === "appsheet" ? " (AppSheet)" : "")]])}</dl></article>`;
}

function mEntryCard(row) {
  const files = mFiles("dc", row), page = DC_RIGHTS[_dc.section] || "ops.debit_credit", open = row.status === "open";
  const credit = row.amount_type === "Credit", state = dcSalaryText(row);
  const tags = [`<span class="m-tag ${row.status === "settled" ? "ok" : row.status === "recoverable" ? "bad" : ""}">${hrEsc(state)}</span>`,
    row.issues.length ? '<span class="m-tag warn">Not in the driver master</span>' : "",
    !files.length && row.in_appsheet ? '<span class="m-tag">Photo in AppSheet</span>' : ""].join("");
  return `<article class="m-card${row.issues.length ? " flag" : ""}">${mPicture("dc", row, files)}
    <div class="m-main" onclick="this.parentNode.classList.toggle('open')">
      <div class="m-top"><span class="m-name">${hrEsc(row.driver_name || row.driver_id)}</span><span class="m-amt ${credit ? "credit" : "debit"}">${hrMoney(dcSigned(row))}</span></div>
      <div class="m-line">${hrEsc(row.reason)}</div>
      <div class="m-line">${hrEsc([row.amount_type, mWhen(row.entry_at), row.branch].filter(Boolean).join(" · "))}</div></div>
    <div class="m-foot"><div class="m-tags">${tags}</div>${mActs("dc", row, (open || isAdmin()) && eeeCan(page, "e"), (open || isAdmin()) && eeeCan(page, "d"))}</div>
    <dl class="m-more">${mDetail([["Driver ID", row.driver_id], ["Sub type", row.sub_type], ["Debit month", row.debit_month ? dcMonthText(row.debit_month) : ""],
      ["Advance given", row.advance_date ? dcDayText(row.advance_date) : ""], ["Remarks", row.remarks], ["Entered by", row.entered_by + (row.source === "appsheet" ? " (AppSheet)" : "")]])}</dl></article>`;
}

// cxRender and dcRender end here with the rows every filter of the page lets through, the newest first.
// ``more``: the same list again (Show more, a choice in the filter sheet), so the count shown is kept.
function mCards(kind, rows, more = false) {
  if (!_m.on) return;
  _m.rows[kind] = rows;
  if (!more) _m.shown[kind] = M_STEP;
  mSync();
  const list = rows.filter(row => mPasses(kind, row)), shown = list.slice(0, _m.shown[kind]);
  // Collections add up; debits and credits are two sums, never one (Cash Pending shows its balance: + owed, - handed in beyond).
  const add = pick => list.reduce((sum, row) => sum + pick(row), 0);
  const plain = kind === "dc" && _dc.section !== "cash";
  const credits = plain ? add(row => row.amount_type === "Credit" ? row.amount : 0) : 0;
  const total = kind === "cx" ? add(row => row.cash + row.online) : plain ? add(row => row.amount_type === "Credit" ? 0 : row.amount) : add(dcSigned);
  const sums = `${plain && !_dc.section ? "Debits " : ""}${hrMoney(total)}${credits ? `<small>Credits ${hrMoney(credits)}</small>` : ""}`;
  const word = kind === "cx" ? "collection" : "entr";
  const count = `${list.length.toLocaleString("en-IN")} ${word}${kind === "cx" ? (list.length === 1 ? "" : "s") : (list.length === 1 ? "y" : "ies")}`;
  const period = kind === "cx" ? cxPeriodText() : "";
  const chips = Object.entries(_m.pick[kind]).filter(([, value]) => value).map(([key, value]) =>
    `<span class="m-chip">${hrEsc(value === "open" ? "Not taken yet" : value === "settled" ? "Taken" : value === "recoverable" ? "Recoverable" : value)}<button type="button" onclick="mPick('${key}', ''); mSheetClose()" aria-label="Remove this filter">✕</button></span>`).join("");
  const empty = kind === "cx" ? `No cash collection ${period ? "in " + period : ""} matches. Tap + to add one.` : "No entry matches.";
  $(`#${kind}Mobile`).innerHTML = `<div class="m-sum"><span>${count}${period ? " · " + hrEsc(period) : ""}</span><b>${sums}</b></div>
    ${chips ? `<div class="m-chips">${chips}</div>` : ""}
    ${shown.map(kind === "cx" ? mCashCard : mEntryCard).join("") || `<div class="m-empty">${hrEsc(empty)}</div>`}
    ${list.length > shown.length ? `<button type="button" class="m-morebtn" onclick="mMore('${kind}')">Show ${Math.min(M_STEP, list.length - shown.length)} more of ${(list.length - shown.length).toLocaleString("en-IN")}</button>` : ""}`;
  mWatchPictures($(`#${kind}Mobile`));
}

function mMore(kind) { _m.shown[kind] += M_STEP; mCards(kind, _m.rows[kind], true); }

function mEdit(kind, id) { if (kind === "cx") cxOpen(id); else dcOpen(id); }

async function mDelete(kind, id) {
  const cx = kind === "cx", row = (cx ? _cx.rows : _dc.rows).find(found => found.id === id);
  if (!row) return;
  const what = cx ? `collection of ${hrMoney(row.cash + row.online)} from ${row.driver_name}` : `${row.amount_type.toLowerCase()} of ${hrMoney(row.amount)} against ${row.driver_name}`;
  if (!window.confirm(`Remove this ${what}? This cannot be undone.`)) return;
  try {
    await api(`${cx ? CX_API : DC_API}/${id}`, { method: "DELETE" });
    await (cx ? cxLoad() : dcLoad());
    mToast("Removed.");
  } catch (error) { mToast(error.message, false); }
}

// ---- photos ----

// The picture at an address as an object URL. ``keep``: a small picture, kept on the phone for good (its
// address changes when the photo does). A full photo is kept in memory for the visit only.
function mPictureUrl(address, keep) {
  if (_mPictures.has(address)) return _mPictures.get(address);
  const promise = (async () => {
    let cache = null, response = null;
    if (keep && window.caches) {
      try { cache = await caches.open(M_THUMBS); response = await cache.match(address); } catch (error) { cache = null; }
    }
    if (!response) {
      response = await fetch(address, { headers: authHeaders() });
      if (!response.ok) throw new Error("The photo could not be opened. Refresh and try again.");
      if (cache) cache.put(address, response.clone()).catch(() => {});
    }
    return URL.createObjectURL(await response.blob());
  })();
  _mPictures.set(address, promise);
  promise.catch(() => _mPictures.delete(address));
  if (!keep) {
    _mFull.push(address);
    if (_mFull.length > M_FULL_KEPT) {
      const old = _mFull.shift(), gone = _mPictures.get(old);
      _mPictures.delete(old);
      if (gone) gone.then(url => URL.revokeObjectURL(url)).catch(() => {});
    }
  }
  return promise;
}

// A small picture is fetched when its card comes near the screen, not before.
function mWatchPictures(box) {
  const load = image => mPictureUrl(image.dataset.thumb, true).then(url => { image.src = url; image.classList.add("in"); })
    .catch(() => { const pic = image.parentNode; if (pic) { image.remove(); pic.insertAdjacentText("afterbegin", "Photo"); pic.style.fontSize = "11px"; } });
  const images = [...box.querySelectorAll("img[data-thumb]")];
  if (!("IntersectionObserver" in window)) { images.forEach(load); return; }
  if (!mWatchPictures.observer) {
    mWatchPictures.observer = new IntersectionObserver(entries => entries.filter(entry => entry.isIntersecting).forEach(entry => {
      mWatchPictures.observer.unobserve(entry.target);
      load(entry.target);
    }), { rootMargin: "300px 0px" });
  }
  images.forEach(image => mWatchPictures.observer.observe(image));
}

function mView(kind, id) {
  const row = (kind === "cx" ? _cx.rows : _dc.rows).find(found => found.id === id);
  if (!row) return;
  _m.viewer = { files: mFiles(kind, row), at: 0, who: row.driver_name };
  $("#mViewer").classList.add("open");
  mViewerShow(0);
}

async function mViewerShow(at) {
  const viewer = _m.viewer, file = viewer.files[at];
  viewer.at = at;
  $("#mViewerName").textContent = `${viewer.who} · ${file.label}`;
  $("#mViewerTabs").innerHTML = viewer.files.length > 1 ? viewer.files.map((one, i) =>
    `<button type="button" class="${i === at ? "on" : ""}" onclick="mViewerShow(${i})">${hrEsc(one.label)}</button>`).join("") : "";
  const body = $("#mViewerBody");
  body.innerHTML = "<p>Opening…</p>";
  try {
    const url = await mPictureUrl(file.full, false);
    if (_m.viewer !== viewer || viewer.at !== at) return;   // closed, or another photo picked meanwhile
    if (file.thumb) { body.innerHTML = `<img alt="${hrEsc(file.label)} of ${hrEsc(viewer.who)}" />`; body.firstChild.src = url; return; }
    body.innerHTML = `<p>${hrEsc(file.name)} is a PDF.<br><br><a class="btn" target="_blank" rel="noopener">Open the PDF</a></p>`;
    body.querySelector("a").href = url;
  } catch (error) { if (_m.viewer === viewer) body.innerHTML = `<p>${hrEsc(error.message)}</p>`; }
}

function mViewerClose() {
  _m.viewer = null;
  $("#mViewer").classList.remove("open");
  $("#mViewerBody").innerHTML = "";
}
