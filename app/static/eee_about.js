// One driver or one cab on the Overview of its master (25 Dec 2026). The user: "what if ... the driver and vehicle master
// overview behaves like that user pics a driver and dashboard gives a details related to driver at all pages analysis".
//
// The Overview opens on the whole team or fleet, as it always did, under a dark strip with a box in it. A driver or a cab is
// picked there, and the Overview is that one's own dashboard: what stands now, the twelve months as bars, and the month that
// is pressed in full. "All drivers" brings the team back. Every tile, box and card opens the page behind its figure on that
// one alone (pg_band.js). The one picked is in the address, so Back, a refresh and a link sent to somebody keep to them.
// Nothing is asked of the server until somebody is picked.
//
// Here: who is picked, what is read and where it is drawn. What a tile or a card says is eee_about_cards.js.
// Three reads at most: what stands now with the year and the running month (one request); another month when it is pressed;
// and the attendance and the pay of the month, which ask Truein and so come by themselves, seconds later.
//
// LOAD ORDER: this file only declares; $ does not exist yet when it is read.

const AB_API = "/api/eee-taxi/about";
const AB_KINDS = {
  driver: { box: "#dmOne", tabs: "dm", pane: "#mstDrivers", master: "drivers", all: "All drivers", noun: "driver", nouns: "drivers", hint: "name, Truein ID or mobile" },
  cab: { box: "#vmOne", tabs: "vm", pane: "#mstVehicles", master: "vehicles", all: "All cabs", noun: "cab", nouns: "cabs", hint: "number, make or driver" },
};
// who: { driver, name } or { cab }, null for everyone; month: the one pressed; now: the one still running; parts: what was
// read, by "main", "month:2026-10" and "pay:2026-10", each {} while it is on its way, then { data } or { error }.
const _ab = { driver: abNobody(), cab: abNobody() };
const _abDrawn = { driver: {}, cab: {} };   // what each part of the two boxes holds: a part is written only when it changes
function abNobody() { return { who: null, name: "", month: "", now: "", parts: new Map(), shown: null, view: null, failed: false, placed: "" }; }

// ---- who is picked ----

function abWhose(who) { return who.cab ? { cab: who.cab } : { driver: who.driver, ...(who.name ? { name: who.name } : {}) }; }
// The master's own row of the one picked, once its page has read the master.
function abMasterRow(kind, who) {
  if (!who) return null;
  const key = idKey(who.cab || who.driver);
  return (kind === "cab" ? _vm.rows.find(row => idKey(row.vehicle_no) === key) : _dm.rows.find(row => idKey(row.truein_id) === key)) || null;
}
// True while the Overview is this one's dashboard: their details then offer no button to it.
function abIs(kind, id) {
  const one = _ab[kind], tabs = _pgTabs[AB_KINDS[kind].tabs];
  return !!one.who && idKey(one.who.cab || one.who.driver) === idKey(id) && (!tabs || tabs.now === "overview");
}

// The master is being opened (dmInit, vmInit): on one of them, from a tile, an address or Back, or on everyone from the menu.
function abShow(kind, who) {
  const was = _ab[kind], now = istToday().slice(0, 7), month = who && who.month && who.month <= now ? who.month : now;
  if (who && was.who && _navPopping && pgWhoKey(who) === pgWhoKey(was.who)) was.month = month;   // Back to them: what was read is still here
  else _ab[kind] = { ...abNobody(), who: who ? abWhose(who) : null, name: (who && who.name) || "", now, month };
  if (who) {
    pgTab(AB_KINDS[kind].tabs, "overview");
    if (!_navPopping) scrollTo(0, 0);
  }
  abDraw(kind);
  abRead(kind);
}
// Picked in the box, or "Dashboard" pressed in somebody's details: a step of the history, so Back shows who was there before.
function abPick(kind, who) {
  const whose = abWhose(who), base = _navAddress.split("?")[0];
  pgOpenFor(whose, () => pageAddress(base));
  abShow(kind, whose);
}
function abEveryone(kind) {
  pageAddress(_navAddress.split("?")[0]);
  abShow(kind, null);
}
function abDriverOpen(id, name) { abFrom("driver", { driver: id, name }); }
function abCabOpen(plate) { abFrom("cab", { cab: plate }); }
function abFrom(kind, who) {
  $$(".modal-backdrop:not([id])").forEach(popup => { const close = popup.querySelector("[data-close]"); if (close) close.click(); else popup.remove(); });
  abPick(kind, who);
}
// A month of the strip is pressed: that is the asking. The address takes the month and is no new step of the history.
function abMonth(kind, month) {
  const one = _ab[kind];
  if (!one.who || month === one.month || month > one.now) return;
  abMonthSet(kind, month);
  abRead(kind);
  abDraw(kind);
  const lit = $(AB_KINDS[kind].box).querySelector(".bz-month.on");   // the strip was drawn again: the keyboard stays on the month pressed
  if (lit) lit.focus({ preventScroll: true });
}
function abMonthSet(kind, month) {
  const one = _ab[kind];
  one.month = month;
  pgOpenFor(month === one.now ? one.who : { ...one.who, month }, () => pageAddress(_navAddress.split("?")[0], true));
}

// ---- what is read ----

function abRead(kind) {
  const one = _ab[kind];
  if (!one.who) return;
  const id = one.who.cab ? `no=${encodeURIComponent(one.who.cab)}` : `id=${encodeURIComponent(one.who.driver)}`, base = `${AB_API}/${kind}`;
  abAsk(kind, "main", `${base}?${id}`);
  if (one.month !== one.now) abAsk(kind, `month:${one.month}`, `${base}/month?${id}&month=${one.month}`);
  // The attendance and the pay are of a driver of the master: by the master's own word until the server's is here.
  const main = one.parts.get("main"), known = main && main.data ? main.data.known : !!abMasterRow(kind, one.who);
  if (kind === "driver" && known && (eeeCan("hr.attendance") || eeeCan("hr.salary"))) abAsk(kind, `pay:${one.month}`, `${base}/attendance?${id}&month=${one.month}`);
}
async function abAsk(kind, key, path) {
  const one = _ab[kind];
  if (one.parts.has(key)) return;
  const part = {};
  one.parts.set(key, part);
  try { part.data = await api(path); }
  catch (error) { part.error = error.message || "no answer"; }
  if (_ab[kind] !== one || one.parts.get(key) !== part) return;   // somebody else was picked, or it was asked for again, meanwhile
  abLanded(kind, key, part);
}
function abLanded(kind, key, part) {
  const one = _ab[kind], still = fn => () => { if (_ab[kind] === one) fn(); };
  if (key === "main" && part.error) {
    one.parts.delete(key);
    one.failed = true;
    appSay(`Could not load the ${AB_KINDS[kind].noun}'s dashboard: ${part.error}`, { tone: "err", action: { label: "Retry", fn: still(() => abAgain(kind)) } });
  } else if (key === "main") {
    one.failed = false;
    const running = part.data.month.month;   // the server's own word for the month still running
    if (one.month === one.now || one.month > running) one.month = running;
    one.now = running;
    abRead(kind);   // what waited for it: the pay of a driver whose master was not read yet
  } else if (key.startsWith("month:") && part.error) {
    const month = key.slice(6);
    one.parts.delete(key);
    appSay(`Could not load ${monthText(month)}: ${part.error}`, { tone: "err", action: { label: "Retry", fn: still(() => abMonth(kind, month)) } });
    if (one.month === month) abMonthSet(kind, one.shown ? one.shown.month : one.now);   // the month on the page is the one that is lit again
  }
  abDraw(kind);
}
// Read again: all of the one picked (Refresh in the page's menu, Try again), or the attendance and the pay alone.
function abAgain(kind, pay = false) {
  const one = _ab[kind];
  if (!one.who) return;
  if (pay) one.parts.delete(`pay:${one.shown ? one.shown.month : one.month}`);
  else { one.parts.clear(); one.failed = false; }
  abRead(kind);
  if (pay && one.shown && one.shown.month !== one.month) abAsk(kind, `pay:${one.shown.month}`, `${AB_API}/driver/attendance?id=${encodeURIComponent(one.who.driver)}&month=${one.shown.month}`);
  abDraw(kind);
}

// ---- where it is drawn ----

// The Overview is on screen: the strip always, and under it the one picked in place of the team's own cards.
function abDraw(kind) {
  const spec = AB_KINDS[kind], one = _ab[kind], box = $(spec.box), tabs = _pgTabs[spec.tabs];
  if (!box) return;
  const over = !tabs || tabs.now === "overview";
  box.classList.toggle("hidden", !over);
  $(spec.pane).classList.toggle("ab-picked", over && !!one.who);
  if (!over) return;
  if (!box.firstElementChild) abFrame(kind, box);
  one.wide = box.clientWidth;
  const main = (one.parts.get("main") || {}).data || null;
  const asked = !main ? null : one.month === one.now ? main.month : (one.parts.get(`month:${one.month}`) || {}).data || null;
  if (asked) one.shown = asked;
  // Another month is on its way: the one on the page stays, dimmed, till it lands.
  const reading = one.who && main && !asked ? one.month : "", view = one.view = abView(kind, box, main);
  abBand(kind, box, view);
  abFill(kind, box, "strip", one.who && main && main.year.length ? abStrip(view) : "");
  abFill(kind, box, "now", !one.who ? "" : main ? abNowHtml(view) : abWaiting(kind, view));
  box.querySelector('[data-ab="month"]').classList.toggle("ab-wait", !!reading && !!view.month);
  abFill(kind, box, "month", !one.who || !main ? "" : view.month ? abMonthHtml(view, reading) : `<h4 class="ab-h">Reading ${esc(monthText(one.month))}…</h4>`);
  abChart(kind);
  facesWatch(box);
  if (kind === "cab") abPlace(view);
}
function abFill(kind, box, part, html) {
  if (_abDrawn[kind][part] === html) return;
  _abDrawn[kind][part] = html;
  box.querySelector(`[data-ab="${part}"]`).innerHTML = html;
}
function abWaiting(kind, view) {
  return _ab[kind].failed ? `<p class="ab-say">Not read yet. <button type="button" class="ab-go" ${onAttr("abAgain", kind)}>Try again</button></p>`
    : `<p class="ab-say">Reading what the app holds on ${esc(view.name)}…</p>`;
}

// What the cards are made from: the replies, and what the master's own page has read of the one picked.
function abView(kind, box, main) {
  const one = _ab[kind], row = abMasterRow(kind, one.who), cab = kind === "cab", month = one.who && main ? one.shown : null;
  const live = cab && row ? vmLive(row) : null, need = cab && row ? _vm.kinds.filter(paper => paper.required) : [], missing = cab && row ? vmMissing(row) : [];
  return { kind, whose: one.who, row, live, seen: live && live.seen_at ? vmAgo(live.seen_at) : "",
    name: !one.who ? "" : cab ? (row ? row.vehicle_no : main ? main.id : one.who.cab) : (row && row.name) || one.who.name || one.name || one.who.driver,
    licence: !cab && row ? dmLicence(row) : null,
    papers: cab && row ? VM_PAPERS.map(([key, name]) => ({ name, ...vmExpiry(row[key]) })) : null,
    copies: cab && row ? { have: need.length - missing.length, of: need.length, missing } : null,
    main, month, pay: month ? one.parts.get(`pay:${month.month}`) : undefined,
    can: page => { const found = shellPage(page); return !!found && found.can(); },
    today: istToday(), clock: new Date(Date.now() + IST_OFFSET_MS).toISOString().slice(11, 16),
    wide: box.clientWidth || 900, narrow: matchMedia("(max-width:1180px)").matches, lit: one.month, current: one.now };
}

// The strip and the two places under it, made once a box, so that the box that picks keeps the keyboard while the rest is drawn.
function abFrame(kind, box) {
  const spec = AB_KINDS[kind], list = `${spec.box.slice(1)}List`;
  box.innerHTML = `<div class="ab-top">
      <div class="pg-band bz-when ab-band">
        <div class="band-now" data-ab="who"></div>
        <div class="ab-find">${shellSvg("search")}<input type="text" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${list}" autocomplete="off" spellcheck="false" data-ab="find">
          <ul class="drv-list hidden" id="${list}" role="listbox"></ul></div>
        <button type="button" class="ab-all hidden" data-ab="all" ${onAttr("abEveryone", kind)}>${esc(spec.all)}</button>
      </div>
      <div class="ab-strip" data-ab="strip"></div>
    </div>
    <div class="ab-body" data-ab="now"></div>
    <div class="ab-body" data-ab="month"></div>`;
  const input = box.querySelector('[data-ab="find"]'), found = box.querySelector(".drv-list");
  let offered = [];
  listPick(input, found, {
    find: () => {
      const rows = abChoices(kind, input.value);
      if (!rows) return { lines: [], note: `Reading the ${spec.nouns}…` };
      offered = rows.slice(0, DRIVER_PICK_SHOWN);
      return { lines: offered.map(row => abChoice(kind, row)),
        note: !rows.length ? `No ${spec.noun} matches.` : rows.length > offered.length ? `${fmtNum(rows.length - offered.length)} more: type a few letters of the one you want.` : "" };
    },
    pick: at => {
      const row = offered[at];
      if (!row) return false;
      input.value = "";
      input.blur();
      abPick(kind, kind === "cab" ? { cab: row.vehicle_no } : { driver: row.truein_id, name: row.name });
      return true;
    },
    opened: () => facesWatch(found),
  });
  box.addEventListener("click", abClicked);
  ["pointermove", "focusin"].forEach(name => box.addEventListener(name, bzTipShow));
  ["pointerleave", "focusout"].forEach(name => box.addEventListener(name, bzTipHide));
  if (typeof ResizeObserver === "function") new ResizeObserver(() => requestAnimationFrame(() => abSized(kind))).observe(box);
}
// The box has another width: a window made narrower, a phone turned, or its page only now on screen. What was drawn to the
// old width (the running total, the day chart) is drawn again.
function abSized(kind) {
  const box = $(AB_KINDS[kind].box);
  if (box.clientWidth && box.clientWidth !== _ab[kind].wide) abDraw(kind);
}
// Whom the box offers: every word typed must be in the name, the ID or the mobile (a cab: its number, make, customer or the
// driver of today). The drivers still working first. null while the master itself is not read.
function abChoices(kind, typed) {
  const words = String(typed || "").toLowerCase().split(/\s+/).filter(Boolean), has = text => words.every(word => text.toLowerCase().includes(word));
  if (kind === "cab") return _vm.rows.length ? _vm.rows.filter(row => idKey(row.vehicle_no) && has([row.vehicle_no, row.make, row.customer, vmDriver(row)].join(" "))) : null;
  if (!_dm.rows.length) return null;
  return _dm.rows.filter(row => idKey(row.truein_id) && has([row.name, row.truein_id, row.mobile].join(" ")))
    .sort((a, b) => dmActive(b) - dmActive(a) || String(a.name || "").localeCompare(String(b.name || "")));
}
function abChoice(kind, row) {
  if (kind === "cab") return `<span class="ab-pic">${shellSvg("car")}</span><span>${esc(row.vehicle_no)}<br><span class="meta">${esc([row.make, row.customer, vmDriver(row)].filter(Boolean).join(" · "))}</span></span>`;
  return `${driverFace(row.name, _dm.photos[row.truein_id], "lg")}<span>${esc(row.name)}<br><span class="meta">${esc([row.truein_id, row.department, row.mobile, dmActive(row) ? "" : "Deactive"].filter(Boolean).join(" · "))}</span></span>`;
}

// The dark strip: who the Overview is showing, the box that picks another, and the way back to everyone.
function abBand(kind, box, view) {
  const spec = AB_KINDS[kind], picked = !!_ab[kind].who, input = box.querySelector('[data-ab="find"]');
  const asks = picked ? `Pick another ${spec.noun}` : `Pick a ${spec.noun}: ${spec.hint}`;
  box.firstElementChild.classList.toggle("bz-card", picked);
  box.querySelector(".ab-find").classList.toggle("wide", !picked);
  box.querySelector('[data-ab="all"]').classList.toggle("hidden", !picked);
  if (input.placeholder !== asks) { input.placeholder = asks; input.setAttribute("aria-label", asks); }
  abFill(kind, box, "who", picked ? abWhoHtml(kind, view) : abAllHtml(kind));
}
function abAllHtml(kind) {
  const cab = kind === "cab", rows = cab ? _vm.rows : _dm.rows, out = cab ? rows.filter(row => vmInOut(row) === "OUT").length : 0, active = cab ? 0 : rows.filter(dmActive).length;
  const line = !rows.length ? "Reading…" : cab ? `${fmtNum(rows.length - out)} IN · ${fmtNum(out)} OUT` : `${fmtNum(active)} active · ${fmtNum(rows.length - active)} deactive`;
  return `<span class="ab-pic">${shellSvg(cab ? "car" : "users")}</span><span class="band-what"><i>You are seeing</i>`
    + `<b>${esc(rows.length ? `All ${fmtNum(rows.length)} ${AB_KINDS[kind].nouns}` : AB_KINDS[kind].all)}<small>${esc(line)}</small></b></span>`;
}
function abWhoHtml(kind, view) {
  const cab = kind === "cab", row = view.row, main = view.main, who = _ab[kind].who;
  const since = text => { const iso = dmyIso(text || "") || (isoParts(text) ? text : ""); return iso ? monthText(iso) : ""; };
  const unknown = main && !main.known ? `not in the ${cab ? "vehicle" : "driver"} master` : "";
  const line = cab ? [row && row.make, row && row.customer, row && since(row.registration_date) && `registered ${since(row.registration_date)}`, unknown]
    : [row ? row.truein_id : who.driver, row && row.status, row && row.department, row && /hour/i.test(row.category || "") && row.category,
      row && since(row.date_of_joining) && `with us since ${since(row.date_of_joining)}`, unknown];
  const details = !row ? "" : `<button type="button" class="ab-more" ${cab ? onAttr("vmDetails", row.vehicle_no) : onAttr("dmDetails", _dm.rows.indexOf(row))}>Details</button>`;
  return `${cab ? `<span class="ab-pic">${shellSvg("car")}</span>` : abFace(row, view.name)}<span class="band-what"><i>You are seeing</i>`
    + `<b>${esc(view.name)}<small>${esc(line.filter(Boolean).join(" · "))}${details}</small></b></span>`;
}
// The hiring file's photo, else Truein's own, else the initials (as the driver's details have it).
function abFace(row, name) {
  const photo = row ? _dm.photos[row.truein_id] : "", own = row && /^https:\/\/[^\s'"()\\]+$/.test(row.truein_photo || "") ? row.truein_photo : "";
  return !photo && own ? `<span class="drv-face lg has" style="background-image:url('${esc(own)}')" aria-hidden="true"></span>` : driverFace(name, photo, "lg");
}

// The day chart is drawn to the room its card has.
function abChart(kind) {
  const box = $(AB_KINDS[kind].box), at = box && box.querySelector('[data-ab="days"]'), view = _ab[kind].view;
  if (!at || !view || !view.month || !at.clientWidth || at.dataset.wide === String(at.clientWidth)) return;
  at.dataset.wide = String(at.clientWidth);
  at.innerHTML = abDaysChart(view.month, { wide: at.clientWidth, ...abChartSpec(view) });
}
// Where the cab is, in words: looked up once a spot, as when its details are opened (vmPlace), and drawn when it is here.
function abPlace(view) {
  const one = _ab.cab, live = view.live, plate = view.row && view.row.vehicle_no;
  if (!one.who || !live || live.lat == null || live.place || one.placed === plate) return;
  one.placed = plate;
  vmPlace(plate).then(() => { if (_ab.cab === one) abDraw("cab"); });
}

// ---- what a tile, a box or a card's link opens ----

function abClicked(event) {
  const link = event.target.closest("a[data-page]");
  if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;   // a new tab is the browser's to open
  event.preventDefault();
  abGo(link.dataset.page, JSON.parse(link.dataset.who));
}
// Its page on this one's own records. The other master's dashboard opens in place while the masters are on screen, which
// reads none of them again.
function abGo(page, who) {
  const kind = { "masters.drivers": "driver", "masters.vehicles": "cab" }[page];
  if (kind && !_maintPage && $("#pane-eee-rates").classList.contains("active") && (kind === "cab" ? _vm.rows : _dm.rows).length) {
    pgOpenFor(who, () => mstShow(AB_KINDS[kind].master));
    abShow(kind, who);
    return;
  }
  pgOpenFor(who, () => shellOpen(page));
}
