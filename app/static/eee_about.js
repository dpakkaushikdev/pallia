// One driver, one cab (Q-14, 25 Dec 2026): a driver's name and a cab's number are links wherever they stand, and open one
// small card: who the driver is or what the cab is, which of them has the other now, and a line for each page that has
// something on them. The step the user said "go" to: "from a trip to its driver, from a driver to their debits and cash, and
// from a cab to its challans and job cards". Until then each page was opened by itself and the driver typed in again.
//
// A line opens its page on this driver or cab and nobody else (pg_band.js, "One driver or one cab alone"), and its figure is
// of the very rows that page will list (app/services/eee_taxi_about.py). A page the user may not see is not in the reply, so
// it has no line here. Nothing is asked for until a name is pressed.
//
// LOAD ORDER: this file only declares; $ does not exist yet when it is read.

const AB_API = "/api/eee-taxi/about";
const _ab = { wrap: null, who: null, turn: 0, from: null };   // the card on screen, whose it is, the last read, the link pressed

// The pages with a line of their own, in the order they are read, and the ones that have no figure to show here (a salary on
// purpose: it is read on its own page).
const AB_LINES = {
  driver: ["mis.trips", "ops.debit_credit", "maint.debit", "ops.uniform_kit", "ops.cash_pending", "ops.cash_collection", "maint.challan", "maint.jobs", "hr.hiring"],
  cab: ["mis.trips", "maint.challan", "maint.jobs", "masters.vehicles", "maint.master", "ops.fleet"],
};
const AB_ALSO = { driver: ["ops.in_out", "hr.salary", "hr.attendance", "mis.revenue", "masters.drivers"], cab: ["ops.in_out"] };
// These know only the drivers and cabs of the masters. A cab sold since still has its old trips and challans.
const AB_MASTERS = ["hr.salary", "hr.attendance", "hr.hiring", "masters.drivers", "masters.vehicles", "maint.master", "ops.fleet"];

// ---- the links ----

// In a list's cell: a link where there is an ID or a plate to ask for, and the plain words where there is none (a hired cab's
// driver, a row from before the IDs).
function abDriver(id, name, title = "") { return idKey(id) ? abLink("abDriverOpen", [id, name || ""], name || id, title) : esc(name || id || ""); }
function abCab(plate) { return idKey(plate) ? abLink("abCabOpen", [plate], plate) : esc(plate || ""); }
function abLink(fn, args, text, title = "") { return `<button type="button" class="ab-link" title="${esc(title || `Open ${text}`)}" ${onAttr(fn, ...args)}>${esc(text)}</button>`; }
function abDriverOpen(id, name) { abOpen({ driver: id, name }); }
function abCabOpen(plate) { abOpen({ cab: plate }); }

// ---- the card ----

async function abOpen(who) {
  const turn = ++_ab.turn;
  _ab.who = who;
  abWindow(`<div class="ab-head"><div><h3 id="abName">${esc(who.cab || who.name || who.driver)}</h3><p>Reading…</p></div></div>`);
  try {
    const body = await api(who.cab ? `${AB_API}/cab?no=${encodeURIComponent(who.cab)}` : `${AB_API}/driver?id=${encodeURIComponent(who.driver)}`);
    if (turn !== _ab.turn) return;   // another was opened, or this one closed, meanwhile
    _ab.who = who.cab ? { cab: body.id } : { driver: body.id, name: body.name || who.name };
    abWindow((who.cab ? abCabHead(body) : abDriverHead(body)) + abBody(who.cab ? "cab" : "driver", body));
  } catch (error) {
    if (turn !== _ab.turn) return;
    abWindow(`<div class="ab-head"><div><h3 id="abName">${esc(who.cab || who.name || who.driver)}</h3><p>Could not be read: ${esc(error.message)}</p></div></div>
      <button type="button" class="btn secondary" ${onAttr("abAgain")}>Try again</button>`);
  }
}
function abAgain() { abOpen(_ab.who); }

// One window, whatever is in it: a cab pressed on a driver's card takes the driver's place.
function abWindow(html) {
  if (!_ab.wrap) {
    const wrap = document.createElement("div");
    wrap.className = "modal-backdrop ab-back";
    wrap.innerHTML = `<div class="modal ab-card" role="dialog" aria-modal="true" aria-labelledby="abName" tabindex="-1"><div data-ab></div>
      <div class="modal-actions"><button type="button" class="btn secondary" data-close>Close</button></div></div>`;
    wrap.addEventListener("click", abClick);
    wrap.addEventListener("keydown", event => { if (event.key === "Escape") { event.stopPropagation(); abClose(true); } });
    _ab.from = document.activeElement;
    _ab.wrap = document.body.appendChild(wrap);
  }
  const box = _ab.wrap.querySelector("[data-ab]");
  box.innerHTML = html;
  if (!_ab.wrap.contains(document.activeElement)) _ab.wrap.firstElementChild.focus();   // what had the keyboard is gone: Escape is still heard
  facesWatch(box);
}
function abClick(event) {
  if (event.target === _ab.wrap || event.target.closest("[data-close]")) { abClose(true); return; }
  const line = event.target.closest("a[data-page]");
  if (!line || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;   // a new tab is the browser's to open
  event.preventDefault();
  abGo(line.dataset.page);
}
// True when there was a card to close. back: the keyboard returns to the name it was opened from.
function abClose(back = false) {
  if (!_ab.wrap) return false;
  _ab.wrap.remove();
  _ab.wrap = null;
  _ab.turn += 1;   // a reply still on its way is nobody's now
  if (back && _ab.from && _ab.from.isConnected) _ab.from.focus({ preventScroll: true });
  return true;
}
// A line pressed: the card goes, and the pop-up or the phone's page it was opened over, and the page opens on this one alone.
function abGo(page) {
  const { who } = _ab;
  abClose();
  if (_m.detail) mDetailClose();
  $$(".modal-backdrop:not([id])").forEach(popup => popup.remove());
  pgOpenFor(who, () => shellOpen(page));
}

// ---- who it is ----

function abDriverHead(d) {
  const about = [d.id, d.known ? d.status : "not in the driver master", d.department, d.branch].filter(Boolean).join(" · ");
  const punch = [d.punch.in && `In ${d.punch.in}`, d.punch.out && `Out ${d.punch.out}`].filter(Boolean).join(" · ");
  const now = [d.mobile && (_m.on ? `<a href="tel:${esc(d.mobile.replace(/[^\d+]/g, ""))}">${esc(d.mobile)}</a>` : esc(d.mobile)), punch && `${esc(punch)} today`,
    d.with && `With ${abCab(d.with.cab)}, ${abWith(d.with)}`].filter(Boolean);
  return `<div class="ab-head">${driverFace(d.name || _ab.who.name || "", d.photo, "lg")}<div><h3 id="abName">${esc(d.name || _ab.who.name || d.id)}</h3>
    <p>${esc(about)}</p>${now.length ? `<p>${now.join(" · ")}</p>` : ""}</div></div>`;
}
function abCabHead(c) {
  const about = [c.known ? c.make : "Not in the vehicle master", c.customer, c.dispatcher && `Dispatcher ${c.dispatcher}`].filter(Boolean).join(" · ");
  return `<div class="ab-head"><div><h3 id="abName">${esc(c.id)}</h3><p>${esc(about)}</p>
    ${c.with ? `<p>With ${abDriver(c.with.driver_id, c.with.driver_name)}, ${abWith(c.with)}</p>` : ""}</div></div>`;
}
// The guard's gate first, else today's trips, else the cab a Daily Rental driver has: the best word there is.
function abWith({ why, since }) { return why === "out" ? `out of the hub since ${esc(whenText(since))}` : why === "trip" ? "on today's trips" : "on daily rent"; }

// ---- the lines ----

function abMany(n, one, many = `${one}s`) { return `${fmtNum(n)} ${n === 1 ? one : many}`; }

function abBody(kind, body) {
  const known = page => body.known || !AB_MASTERS.includes(page), asked = AB_LINES[kind].filter(page => body.pages[page] && known(page)), nothing = [], lines = [];
  for (const page of asked) {
    const says = body.pages[page].failed ? ["Could not be read", "The page itself still opens"] : AB_SAYS[page](body.pages[page], kind);
    if (says) lines.push(abLine(page, ...says)); else nothing.push(page);
  }
  const also = AB_ALSO[kind].filter(page => known(page) && shellPage(page).can());
  return `${lines.length ? `<div class="ab-lines">${lines.join("")}</div>` : ""}
    ${nothing.length ? `<p class="ab-more">Nothing in ${nothing.map(abQuiet).join(", ")}</p>` : ""}
    ${also.length ? `<p class="ab-more">Open also ${also.map(abQuiet).join(", ")}</p>` : ""}`;
}
function abTo(page) { return `href="#${esc(shellPage(page).address + pgWhoQuery(_ab.who))}" data-page="${esc(page)}"`; }
function abQuiet(page) { return `<a ${abTo(page)}>${esc(shellPage(page).label)}</a>`; }
function abLine(page, figure, note = "", tone = "") {
  const { label, icon } = shellPage(page), group = SHELL_GROUPS.find(found => found.pages.some(one => one.id === page));
  return `<a class="ab-line" ${abTo(page)}><span class="ab-icon" style="${shellTone(group)}">${shellSvg(icon)}</span><span class="ab-page">${esc(label)}</span>
    <span class="ab-says"><b${tone ? ` class="${tone}"` : ""}>${esc(figure)}</b>${note ? `<small>${esc(note)}</small>` : ""}</span></a>`;
}

// What each line says of its page: [the figure, the words under it, its colour], or null when there is nothing there.
const AB_SAYS = {
  "mis.trips": f => (f.n ? [`${abMany(f.n, "trip")} · ${hrMoney(f.fare)}`,
    ["this month", f.open && `${fmtNum(f.open)} still open`, f.runs && `${fmtNum(f.runs)} to the workshop (${hrMoney(f.run_fare)} more)`].filter(Boolean).join(" · ")] : null),
  "ops.debit_credit": f => abOwed(f),
  "maint.debit": f => abOwed(f),
  "ops.uniform_kit": f => {
    const kit = f.pieces ? `${abMany(f.pieces, "piece")} of kit given` : "", owed = abOwed(f);
    return owed ? [owed[0], [owed[1], kit].filter(Boolean).join(" · "), owed[2]] : kit ? [kit, "no debit for it"] : null;
  },
  "ops.cash_pending": ({ platforms }) => {
    const each = [["mmt", "MMT"], ["uber", "Uber"], ["rapido", "Rapido"], ["other", "Other"]].filter(([key]) => platforms[key]);
    if (!each.length) return null;
    const total = each.reduce((sum, [key]) => sum + platforms[key], 0), note = each.map(([key, name]) => `${name} ${hrMoney(platforms[key])}`).join(" · ");
    return total > 0 ? [`${hrMoney(total)} not handed in`, note, "bad"] : [total ? `${hrMoney(-total)} handed in beyond the cash to collect` : "Nothing pending in all", note];
  },
  "ops.cash_collection": f => (f.n ? [`${hrMoney(f.amount)} handed in`, `this month · ${abMany(f.n, "collection")}`] : null),
  "maint.challan": (f, kind) => {
    if (!f.n) return null;
    const [left, amount, not, all] = kind === "cab" ? [f.unpaid, f.unpaid_amount, "not paid", "all paid"] : [f.not_debited, f.not_debited_amount, "not debited yet", "all debited"];
    return left ? [`${hrMoney(amount)} ${not}`, `${fmtNum(left)} of ${abMany(f.n, "challan")}`, "bad"] : [abMany(f.n, "challan"), all];
  },
  "maint.jobs": f => {
    const cards = f.n ? abMany(f.n, "job card") : "", waiting = f.waiting ? `${abMany(f.waiting, "issue")} to decide` : "";
    if (f.open) return [f.open === 1 ? `${f.number} not closed` : `${fmtNum(f.open)} not closed`, [cards, waiting].filter(Boolean).join(" · "), "warn"];
    if (waiting) return [waiting, cards && `${cards}, all closed`, "warn"];
    return cards ? [cards, "all closed"] : f.issues ? [abMany(f.issues, "issue"), "none to decide"] : null;
  },
  "hr.hiring": f => (f.missing.length ? [`${abMany(f.missing.length, "document")} missing`, f.missing.join(" · "), "bad"] : ["Documents complete"]),
  "masters.vehicles": f => abPapers(f),
  "maint.master": f => abPapers(f),
  "ops.fleet": f => (f.status ? [`${FL_STATUS[f.status][0]}${f.km_today == null ? "" : ` · ${fmtNum(f.km_today, { places: 1 })} km today`}`,
    f.soc == null ? "" : `Charge ${fmtNum(f.soc)}%${f.charging ? ", charging" : ""}`] : null),
};
// The debits and credits no salary has taken yet. Recoverable is owed by a driver with no pay to take it from; a credit so left
// is payable to them.
function abOwed({ n, debit, credit, recoverable: left }) {
  if (!n) return null;
  const owed = [debit && `${hrMoney(debit)} not debited yet`, credit && `${hrMoney(credit)} not credited yet`, left && (left > 0 ? `${hrMoney(left)} recoverable` : `${hrMoney(-left)} payable`)].filter(Boolean);
  return [owed[0] || "Nothing waiting", [...owed.slice(1), abMany(n, "entry", "entries")].join(" · "), debit || left > 0 ? "bad" : ""];
}
// The cab's documents: what has run out, then what is about to, then what cannot be told of them: no date typed, no copy on file.
function abPapers({ dates, missing }) {
  if (!dates) return null;
  const papers = VM_PAPERS.map(([key, name]) => ({ name, ...vmExpiry(dates[key]) })), of = state => papers.filter(paper => paper.state === state);
  const names = list => list.map(paper => paper.name).join(", "), out = of("expired"), undated = of("none"), due = of("due").map(paper => `${paper.name}: ${paper.label.toLowerCase()}`);
  const unknown = [undated.length && `no date for ${names(undated)}`, missing.length && `no copy of ${missing.join(", ")}`].filter(Boolean);
  if (out.length) return [`${names(out)} expired`, [...due, ...unknown].join(" · "), "bad"];
  if (due.length) return [due[0], [...due.slice(1), ...unknown].join(" · "), "warn"];
  if (undated.length === papers.length) return ["No dates typed", unknown.slice(1).join("")];
  return unknown.length ? ["None expired", unknown.join(" · ")] : ["Documents in order"];
}
