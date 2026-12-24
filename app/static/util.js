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

// "₹1,234.5" -- fmtNum with the rupee sign in front (symbol "" for a bare figure, "Rs " for the older pages).
function fmtMoney(value, { places = 0, exact = false, blank = "–", symbol = "₹" } = {}) {
  const text = fmtNum(value, { places, exact, blank });
  return text === blank ? blank : symbol + text;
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
