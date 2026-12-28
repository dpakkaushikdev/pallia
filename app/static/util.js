// The one copy of the small helpers every page used to carry its own of (Q-2, 24 Dec 2026): escaping, numbers and
// money, India's day and the words for a date. Before this there were 15 escape functions, 12 money formatters, 20
// date formatters and 5 copies of "today in India" (and one in UTC, a day behind before 05:30), each a little
// different, so "7 Dec 2026" on one page was "07/12/2026" on the next and "Thu, 19 Nov" on a third.
//
// The page-prefixed names (hrMoney, misDay, vmWhen, rcEsc, ...) still exist as one-line aliases of these, so no call
// site had to change; a new page calls these directly. tests/test_util_js.py holds the rules: this file declares
// and never runs anything at load ($ and $$ are declared in index.html after every <script src>), it is loaded before
// every other script, no other file may define an escaper, a money formatter or a date formatter of its own, and
// the words these give are the words (they are checked in Node, not in a browser's locale tables, which is why no
// function here calls toLocaleDateString: Chrome's en-GB says "Sept" and en-IN puts a comma after the weekday).

// ---- Text ----

// HTML-escape a value for a text node or an attribute value. null and undefined read as "". It is NOT an escape for
// a JavaScript string inside an inline onclick="fn('...')" -- the browser decodes the entities before the JS parser
// sees them -- which is why data-* attributes and a delegated listener (pgOn) are the rule for a handler that carries
// a value (Q-3).
function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
}

// ---- A handler that carries a value (Q-3) ----

// `<button ${onAttr("vmPapers", plate)}>` in place of an inline onclick that interpolates the plate. One listener on the document
// (wired in index.html, onFire) calls window[fn](...args) on a click, or on a change when the element carries
// data-on="change". The values travel as JSON in the attribute, so an apostrophe, a quote or a backslash in a
// driver's or a vendor's name never reaches a parser, which is what the inline string let through (HTML-escaping
// inside onclick="fn('...')" is no protection: the browser decodes the entities before the JS parser sees them).
// Add data-el to receive the element as the last argument, data-stop to keep the click off the row behind.
function onAttr(fn, ...args) {
  return `data-fn="${esc(fn)}" data-args="${esc(JSON.stringify(args))}"`;
}

function onFire(event, kind) {
  const hit = event.target.closest("[data-fn]");
  if (!hit || (hit.dataset.on || "click") !== kind) return;
  const fn = window[hit.dataset.fn];
  if (typeof fn !== "function") { console.warn("data-fn names no function:", hit.dataset.fn); return; }
  let args = [];
  try { args = JSON.parse(hit.dataset.args || "[]"); } catch { args = []; }
  if ("stop" in hit.dataset) event.stopPropagation();
  if (hit.tagName === "A") event.preventDefault();
  if ("el" in hit.dataset) args.push(hit);
  fn(...args);
}

// ---- The one message and the one question (Q-5) ----

const SAY_MS = { ok: 4000, info: 5000, err: 9000 };

// appSay("Saved.", { tone: "ok" }): the app's one message, a strip at the foot of the window (above the phone's bar on
// a phone) -- ok green, err red, info dark -- that goes by itself, unless it carries an action ({ label, fn }, a
// Retry on a failed load) or `stay`, when it waits to be pressed or dismissed. Three at most; the oldest makes room.
// appSay("") clears whatever is showing: the pages used to blank their own strip before an action, and still may.
// Before this (24 Dec 2026) there were 21 page strips, 4 ways of showing a message and 45 native alert/confirm boxes.
function appSay(text, { tone = "info", action = null, stay = false } = {}) {
  let box = document.getElementById("appToasts");
  if (!box) {
    box = document.createElement("div");
    box.id = "appToasts";
    document.body.appendChild(box);
  }
  if (!text) { box.replaceChildren(); return null; }
  const note = document.createElement("div");
  note.className = `toast toast-${SAY_MS[tone] ? tone : "info"}`;
  note.setAttribute("role", tone === "err" ? "alert" : "status");
  const words = document.createElement("span");
  words.className = "toast-text";
  words.textContent = text;
  note.append(words);
  if (action) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "toast-act";
    button.textContent = action.label || "Retry";
    button.onclick = () => { note.remove(); action.fn(); };
    note.append(button);
  }
  const close = document.createElement("button");
  close.type = "button";
  close.className = "toast-x";
  close.setAttribute("aria-label", "Dismiss");
  close.textContent = "×";
  close.onclick = () => note.remove();
  note.append(close);
  while (box.children.length >= 3) box.firstChild.remove();
  box.append(note);
  if (!action && !stay) setTimeout(() => note.remove(), SAY_MS[tone] || SAY_MS.info);
  return note;
}

// ask("Delete this entry? This cannot be undone.", { okText: "Delete", danger: true }) -> a Promise of true or
// false: the app's one question, drawn by rcModal (index.html) with the app's own buttons, never window.confirm,
// so a phone sees the same dialog as a computer and Escape or the backdrop says no.
function ask(text, { title = "Are you sure?", okText = "OK", cancelText = "Cancel", danger = false } = {}) {
  return new Promise(resolve => {
    rcModal({ title, sub: text, okText, cancelText, danger, onOk: () => resolve(true), onCancel: () => resolve(false) });
  });
}

// askText("Why is the salary reopened?", { okText: "Reopen" }) -> a Promise of the words typed, or null on Cancel:
// the app's one question that needs an answer, never window.prompt.
function askText(text, { title = "A word, please", okText = "OK", label = "Reason", minLength = 3 } = {}) {
  return new Promise(resolve => {
    rcModal({
      title, sub: text, okText, fields: [{ id: "answer", label, type: "text" }],
      onOk: values => {
        const answer = (values.answer || "").trim();
        if (answer.length < minLength) throw new Error(`Give at least ${minLength} characters.`);
        resolve(answer);
      },
      onCancel: () => resolve(null),
    });
  });
}

// ---- Numbers and money (India's grouping: 12,34,567) ----

// "12,34,567" or "1,234.5". places is the most decimals shown; exact shows exactly that many ("1,234.50").
// null, "" and a value that is not a number read as blank (an en dash by default), never as 0 or NaN: a caller
// that wants 0 for a missing value passes `value || 0`.
function fmtNum(value, { places = 0, exact = false, blank = "–" } = {}) {
  if (value == null || value === "") return blank;
  const n = Number(value);
  if (!Number.isFinite(n)) return blank;
  return n.toLocaleString("en-IN", { maximumFractionDigits: places, minimumFractionDigits: exact ? places : 0 });
}

// "₹1,234.5" -- fmtNum with the rupee sign in front (symbol "" for a bare figure). A minus stands before the sign: -₹110.
function fmtMoney(value, { places = 0, exact = false, blank = "–", symbol = "₹" } = {}) {
  const text = fmtNum(value, { places, exact, blank });
  return text === blank ? blank : text.startsWith("-") ? "-" + symbol + text.slice(1) : symbol + text;
}

// ---- Driver IDs ----

// A Truein ID without its case and marks, so that "EEED/VK-0044" and "eeed vk 0044" are one driver (the server's id_key).
// "N/A" is no ID.
function idKey(id) {
  const key = String(id || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
  return key === "NA" ? "" : key;
}

// ---- India's day ----

const IST_OFFSET_MS = 330 * 60000;

// A Date as the day it is in India, "2026-12-24".
function istDate(date) {
  return new Date(date.getTime() + IST_OFFSET_MS).toISOString().slice(0, 10);
}

// Today in India, whatever the PC's clock zone.
function istToday() {
  return istDate(new Date());
}

// "2026-12-24" moved by so many days, in the calendar and not in anyone's zone.
function shiftDay(iso, days) {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

// ---- The words for a date ----

const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const WEEKDAYS_SHORT = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const WEEKDAYS_LONG = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

// "2026-12-07" (or anything starting with it) -> [2026, 12, 7]; null when it is not a date.
function isoParts(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null;
}

// "2026-12-07" -> "7 Dec 2026". Anything that is not a date comes back as it was.
function dayText(iso) {
  const p = isoParts(iso);
  return p ? `${p[2]} ${MONTHS_SHORT[p[1] - 1]} ${p[0]}` : String(iso || "");
}

// "2026-12-07" -> "7 Dec".
function dayShort(iso) {
  const p = isoParts(iso);
  return p ? `${p[2]} ${MONTHS_SHORT[p[1] - 1]}` : String(iso || "");
}

// "2026-11-19" -> "Thu 19 Nov"; long -> "Thursday, 19 November".
function dayWeek(iso, long = false) {
  const p = isoParts(iso);
  if (!p) return String(iso || "");
  const weekday = new Date(Date.UTC(p[0], p[1] - 1, p[2])).getUTCDay();
  return long ? `${WEEKDAYS_LONG[weekday]}, ${p[2]} ${MONTHS_LONG[p[1] - 1]}` : `${WEEKDAYS_SHORT[weekday]} ${p[2]} ${MONTHS_SHORT[p[1] - 1]}`;
}

// "2026-12-07" -> "07/12/2026", the digits as they are.
function dmyText(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
  return m ? `${m[3]}/${m[2]}/${m[1]}` : String(iso || "");
}

// The other way: "5/11/26", "05-11-2026" and "05112026" -> "2026-11-05"; "" stays "" (no date); anything else is null.
function dmyIso(text) {
  const raw = String(text || "").trim();
  if (!raw) return "";
  const parts = raw.match(/^(\d{1,2})[/.\- ](\d{1,2})[/.\- ](\d{2}|\d{4})$/) || raw.match(/^(\d{2})(\d{2})(\d{4})$/);
  if (!parts) return null;
  const day = Number(parts[1]), month = Number(parts[2]), year = Number(parts[3].length === 2 ? "20" + parts[3] : parts[3]);
  const date = new Date(Date.UTC(year, month - 1, day));
  const real = date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  return real ? date.toISOString().slice(0, 10) : null;
}

// "2026-12" (or a day in it) -> "December 2026"; short -> "Dec 2026". "" when there is no month.
function monthText(month, short = false) {
  const m = /^(\d{4})-(\d{2})/.exec(String(month || ""));
  return m ? `${(short ? MONTHS_SHORT : MONTHS_LONG)[Number(m[2]) - 1]} ${m[1]}` : "";
}

// A timestamp -> "7 Dec, 14:30" (year: "7 Dec 2026, 14:30"; seconds: "7 Dec, 14:30:05"), 24-hour, in India's time.
// "2026-12-07T14:30" with no zone is a wall-clock time and is printed as it is; "...Z" or "...+00:00" is an instant
// and is moved to India. Not a timestamp -> "".
function whenText(iso, { year = false, seconds = false } = {}) {
  const text = String(iso || "");
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$/.exec(text);
  if (!m) return "";
  let [y, mo, d, h, mi, s] = [m[1], m[2], m[3], m[4], m[5], m[6] || "00"].map(Number);
  if (m[7]) {   // an instant: move it to India
    const at = new Date(new Date(text).getTime() + IST_OFFSET_MS);
    [y, mo, d, h, mi, s] = [at.getUTCFullYear(), at.getUTCMonth() + 1, at.getUTCDate(), at.getUTCHours(), at.getUTCMinutes(), at.getUTCSeconds()];
  }
  const two = n => String(n).padStart(2, "0");
  const day = year ? `${d} ${MONTHS_SHORT[mo - 1]} ${y}` : `${d} ${MONTHS_SHORT[mo - 1]}`;
  return `${day}, ${two(h)}:${two(mi)}${seconds ? `:${two(s)}` : ""}`;
}

// ---- the one wait: a taxi on the road until the answer is here (28 Dec 2026) ----
// The user: "better show a taxi animation until we get the dashboard ready ... at all places where ever there is a delay".
// Every read of the app goes through api() (index.html), which calls appWaitFor, so no page draws or clears a loader of its
// own. It stands over the page after a quarter of a second, never blocks a click, and stays away while a pop-up is open.
// api(path, { wait: "Getting attendance from Truein…" }) gives it words; { wait: false } is a read nobody is waiting for.
const APP_CAB = '<svg class="taxi-cab" viewBox="0 0 56 28" aria-hidden="true"><rect x="23" y="0.5" width="10" height="4" rx="1.2" fill="#1f2937"/><path d="M3 20.5v-5.2c0-1.4.9-2.3 2.3-2.6l7.4-1.5 5.2-6c.8-.9 1.8-1.4 3-1.4h13.6c1.3 0 2.4.5 3.2 1.5l4.9 6.1 7.6 1.7c1.7.4 2.8 1.6 2.8 3.3v4.1c0 1-.6 1.5-1.5 1.5h-47c-.9 0-1.5-.6-1.5-1.5z" fill="#f5b301"/><path d="M19.6 6.3h7.2v5.2H15.2z M29.6 6.3h5.3l4.2 5.2h-9.5z" fill="#fff" opacity=".92"/><rect x="3" y="15.6" width="50" height="2.2" fill="#1f2937" opacity=".85"/><circle cx="15" cy="22" r="4.6" fill="#1f2937"/><circle cx="15" cy="22" r="1.7" fill="#e5e7eb"/><circle cx="42" cy="22" r="4.6" fill="#1f2937"/><circle cx="42" cy="22" r="1.7" fill="#e5e7eb"/></svg>';
const WAIT_SHOW_MS = 250, WAIT_LEAST_MS = 450, WAIT_GAP_MS = 120;   // before it comes; how long it stays at least; between two reads in a row
const _wait = { open: new Set(), want: false, timer: null, since: 0 };
function appTaxi(text = "Getting the data…") { return `<div class="taxi" role="status"><div class="taxi-road">${APP_CAB}</div><span>${esc(text)}</span></div>`; }
// Starts a wait and gives back the function that ends it.
function appWait(text = "Getting the data…") {
  const one = { text };
  _wait.open.add(one);
  appWaitTurn();
  return () => { if (_wait.open.delete(one)) appWaitTurn(); };
}
function appWaitFor(opts) {
  const reads = (opts.method || "GET").toUpperCase() === "GET";
  return opts.wait === false || (!reads && !opts.wait) ? () => {} : appWait(opts.wait || undefined);
}
function appWaitClear() { _wait.open.clear(); appWaitTurn(); }   // another page is opening: what the last one still reads is nobody's wait
function appWaitTurn() {
  const want = _wait.open.size > 0;
  if (want === _wait.want) return;
  _wait.want = want;
  clearTimeout(_wait.timer);
  _wait.timer = setTimeout(appWaitDraw, want ? WAIT_SHOW_MS : Math.max(WAIT_GAP_MS, WAIT_LEAST_MS - (Date.now() - _wait.since)));
}
function appWaitDraw() {
  let box = document.getElementById("appWait");
  const popup = [...document.querySelectorAll(".modal-backdrop")].some(one => one.getClientRects().length);
  if (!_wait.want || popup) { if (box) box.remove(); return; }
  if (!box) { box = document.createElement("div"); box.id = "appWait"; document.body.appendChild(box); _wait.since = Date.now(); }
  box.innerHTML = appTaxi([..._wait.open].pop().text);
}
// A file or an Excel is fetched and not read through api(): the same taxi until the server has made it.
function waitFetch(text, url, opts) {
  const done = appWait(text);
  return fetch(url, opts).finally(done);
}
