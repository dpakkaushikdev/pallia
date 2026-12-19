// Excel-like filter and sort on each column heading of a table: the HR salary sheet and the challan register.
// A filter is the set of values left ticked in a column; a row shows when every filtered column has one of
// its values ticked. A table registers itself with filterTable({ name, state, columns, searched, render, head,
// clear, search, ready }): state holds its filters and sort, searched() gives the rows before the column
// filters, render() draws it again. A table whose rows are on the server (the MIS) gives loadValues(col), which
// returns the column's values with their counts, and does its own filtering and sorting in render(). Uses $, $$ from index.html and _hr, hrEsc, hrMoney, hrRender from eee_hr.js.

const HR_BLANK = "(Blank)";
const HR_NOTHING = "Nothing to check";
const HR_MISSED = "Missed punch-out";
const HR_FILTER_ICON = '<svg viewBox="0 0 12 12" width="10" height="10" aria-hidden="true"><path d="M2 4l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';

// The dates in a missed punch-out note differ from driver to driver, so they are filtered as one kind.
function hrNoteKind(note) {
  return note.startsWith("No punch-out") ? HR_MISSED : note;
}

// values: what the column can be filtered by (a row can have several). order: what it is sorted by.
const HR_COLUMNS = [
  { key: "name", name: "Driver", values: row => [row.name] },
  // The driver master's mobile, beside the name and the Truein ID (the user, 18 Dec 2026).
  { key: "mobile", name: "Mobile", values: row => [row.mobile || HR_BLANK] },
  { key: "group", name: "Group", values: row => [row.group] },
  { key: "shift", name: "Hours", values: row => [`${row.shift_hours} hours`], order: row => row.shift_hours },
  { key: "present", name: "Days present", head: "Days<br>present", number: true, values: row => [row.present_days] },
  { key: "hours", name: "Hours worked", head: "Hours<br>worked", values: row => [row.worked_hours || "0"], order: row => hrHoursNumber(row.worked_hours) },
  { key: "rate", name: "Pay per hour", head: "Pay per<br>hour", number: true, money: true, values: row => [row.hour_rate] },
  { key: "pay", name: "Pay for hours", head: "Pay for<br>hours", number: true, money: true, values: row => [row.attendance_pay] },
  { key: "ot", name: "OT", number: true, money: true, values: row => [row.ot_pay] },
  { key: "incentive", name: "Attendance incentive", head: "Attendance<br>incentive", values: row => [row.incentive_status] },
  { key: "quality", name: "Quality incentive", head: "Quality<br>incentive", values: row => [row.quality_status] },
  { key: "senior", name: "Senior driver incentive", head: "Senior<br>incentive", values: row => [row.senior_status] },
  // The three ETS and ADHOC drivers with the most revenue in the month. Sorted by the place, so the winners come first.
  { key: "top", name: "Top revenue incentive", head: "Top revenue<br>incentive", values: row => [row.top_status || "Not in the ranking"],
    order: row => (row.top_status ? -(row.trip_fare || 0) : Infinity) },
  { key: "share", name: "Share of Trip Fare", head: "Share of<br>Trip Fare", number: true, money: true, values: row => [row.revenue_share] },
  { key: "total", name: "Total", number: true, money: true, values: row => [row.total] },
  { key: "debit", name: "Challan debit", head: "Challan<br>debit", number: true, money: true, values: row => [row.challan_debit] },
  // The month's entries of Operations -> Driver Debit Credit. A sheet kept before these columns has neither.
  { key: "dcdebit", name: "Debit", number: true, money: true, values: row => [row.debit || 0] },
  // HR's salary advances and the debits of Maintenance -> Maintenance Debit have columns of their own.
  { key: "dcadvance", name: "Salary advance", head: "Salary<br>advance", number: true, money: true, values: row => [row.salary_advance || 0] },
  { key: "dcmaint", name: "Maintenance debit", head: "Maintenance<br>debit", number: true, money: true, values: row => [row.maintenance_debit || 0] },
  { key: "dcuniform", name: "Uniform and kit debit", head: "Uniform<br>and kit", number: true, money: true, values: row => [row.uniform_debit || 0] },
  { key: "dccredit", name: "Credit", number: true, money: true, values: row => [row.credit || 0] },
  { key: "dcarrear", name: "Arrear", number: true, money: true, values: row => [row.arrear || 0] },
  // The rent of a driver living in the driver room, for the days present. A sheet kept before this column has none.
  { key: "room", name: "Room charge", head: "Room<br>charge", number: true, money: true, values: row => [row.room_charge || 0] },
  // Cash the driver collected on a platform and has not handed in (Operations -> Cash Pending), by its debit month.
  { key: "cashmmt", name: "MMT cash pending", head: "MMT cash<br>pending", number: true, money: true, values: row => [row.cash_mmt || 0] },
  { key: "cashuber", name: "Uber cash pending", head: "Uber cash<br>pending", number: true, money: true, values: row => [row.cash_uber || 0] },
  { key: "cashrapido", name: "Rapido cash pending", head: "Rapido cash<br>pending", number: true, money: true, values: row => [row.cash_rapido || 0] },
  // HR's adjustment of the final salary (the user, 9 Dec 2026): plus or minus on the Net pay, with a remark.
  { key: "adjust", name: "Adjustment", number: true, money: true, values: row => [row.adjustment || 0] },
  { key: "net", name: "Net pay", head: "Net<br>pay", number: true, money: true, values: row => [row.net_pay] },
  { key: "check", name: "To check", values: row => (row.notes.length ? [...new Set(row.notes.map(hrNoteKind))] : [HR_NOTHING]), order: row => row.notes.length },
];

function hrHoursNumber(text) {   // "371:30" -> 371.5, so the column sorts by time and not by spelling
  const [hours, minutes] = String(text || "0").split(":").map(Number);
  return (hours || 0) + (minutes || 0) / 60;
}

const FILTER_TABLES = {};

// A table keeps every column it declares in table.all, and table.columns is what is drawn: the user's own
// order with the hidden ones left out (hrViewLoad). A page passes its *_COLUMNS as before and need do
// nothing; the chooser is one line in its Manage menu, hrColumnsOpen("<name>").
function filterTable(table) {
  table.all = table.columns;
  FILTER_TABLES[table.name] = table;
  hrViewLoad(table);
}

// The open popup: its table and column, the heading button it hangs under and where that button was, its
// search text and the values on offer.
const _hrf = { table: null, key: "", button: null, left: 0, top: 0, q: "", values: [] };

function hrColumn(key, table = _hrf.table) { return table.columns.find(col => col.key === key); }

function hrIsBlank(value) { return value == null || value === ""; }

function hrColumnValues(col, row) {
  return col.values(row).map(value => (hrIsBlank(value) ? HR_BLANK : String(value)));
}

function hrValueText(col, value) {   // col.text shows a value kept in sortable form (a date as 2026-12-04)
  if (value === HR_BLANK) return value;
  return col.text ? col.text(value) : col.money ? hrMoney(Number(value)) : value;
}

// Every column the page declares, not only the ones on show: hiding a column must not quietly drop its
// filter and bring back rows the user had filtered away.
function hrPassesColumns(row, exceptKey, table = FILTER_TABLES.hr) {
  return (table.all || table.columns).every(col => {
    const allowed = table.state.filters[col.key];
    return !allowed || col.key === exceptKey || hrColumnValues(col, row).some(value => allowed.has(value));
  });
}

function hrCompare(a, b) {   // blanks last, numbers by size, words by the alphabet
  if (hrIsBlank(a) || hrIsBlank(b)) return hrIsBlank(a) - hrIsBlank(b);
  return typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "en", { sensitivity: "base", numeric: true });
}

function hrSorted(rows, table = FILTER_TABLES.hr) {
  const sort = table.state.sort, col = sort && hrColumn(sort.key, table);
  if (!col) return rows;
  const by = col.order || (row => col.values(row)[0]);
  // A blank stays at the bottom whichever way the column is sorted.
  return [...rows].sort((a, b) => (hrIsBlank(by(a)) || hrIsBlank(by(b)) ? hrCompare(by(a), by(b)) : sort.dir * hrCompare(by(a), by(b))));
}

// A column marked `plain` is drawn with no filter arrow: it holds a summary rather than a value worth
// filtering by (the Users page's Rights). hrPassesColumns never looks at it, because it never has a filter.
function hrHead(table = FILTER_TABLES.hr) {
  $(table.head).innerHTML = table.columns.map(col => `<th${col.number ? ' class="num"' : ""}><span class="hr-th">${col.head || col.name}
    ${col.plain ? "" : `<button type="button" class="hr-fbtn" data-col="${col.key}" onclick="hrFilterOpen('${table.name}', '${col.key}', this)" aria-haspopup="dialog" aria-expanded="false" aria-label="Filter or sort ${col.name}">${HR_FILTER_ICON}</button>`}</span></th>`).join("")
    + (table.tail || "");
}

// The heading buttons show which columns are filtered or sorted; the Clear filters button shows when any is.
function hrFilterMarks(table = FILTER_TABLES.hr) {
  const { filters, sort } = table.state;
  $$(`${table.head} .hr-fbtn`).forEach(button => {
    const key = button.dataset.col, sorted = sort && sort.key === key;
    button.classList.toggle("on", !!filters[key]);
    button.classList.toggle("asc", !!sorted && sort.dir === 1);
    button.classList.toggle("desc", !!sorted && sort.dir === -1);
    const state = [filters[key] ? "filtered" : "", sorted ? "sorted" : ""].filter(Boolean).join(" and ");
    button.setAttribute("aria-label", `Filter or sort ${hrColumn(key, table).name}${state ? ": " + state : ""}`);
  });
  $(table.clear).hidden = !Object.keys(filters).length && !sort && !$(table.search).value.trim();
}

function hrFilterClear(name = "hr") {
  const table = FILTER_TABLES[name];
  table.state.filters = {};
  table.state.sort = null;
  $(table.search).value = "";
  hrFilterClose();
  table.render();
}

// The values on offer are those of the rows the other columns and the search box still let through, as in Excel.
function hrFilterValues(table, col) {
  const counts = new Map();
  table.searched().filter(row => hrPassesColumns(row, col.key, table)).forEach(row => {
    hrColumnValues(col, row).forEach(value => counts.set(value, (counts.get(value) || 0) + 1));
  });
  const asSortable = value => (value === HR_BLANK ? null : col.number ? Number(value) : value);
  // Dates are listed newest first, as a register is read; everything else from the smallest or A.
  const sign = col.dates ? -1 : 1;
  return [...counts].map(([value, count]) => ({ value, count }))
    .sort((a, b) => (a.value === HR_BLANK || b.value === HR_BLANK ? hrCompare(asSortable(a.value), asSortable(b.value))
      : sign * hrCompare(asSortable(a.value), asSortable(b.value))));
}

let _hrfOpening = 0;
async function hrFilterOpen(name, key, button) {
  const table = FILTER_TABLES[name];
  if (!table || !table.ready()) return;
  const again = _hrf.table === table && _hrf.key === key;
  hrFilterClose();
  if (again) return;
  const col = hrColumn(key, table), box = $("#hrFilter");
  const opening = ++_hrfOpening;
  const values = table.loadValues ? await table.loadValues(col) : hrFilterValues(table, col);
  if (!values || opening !== _hrfOpening) return;   // the values could not be read, or another heading was clicked
  Object.assign(_hrf, { table, key, button, q: "", values });
  box.setAttribute("aria-label", `Filter or sort ${col.name}`);
  box.innerHTML = `
    <button type="button" class="hr-fsort" onclick="hrFilterSort(1)">Sort ${col.number ? "smallest to largest" : col.dates ? "oldest to newest" : "A to Z"}</button>
    <button type="button" class="hr-fsort" onclick="hrFilterSort(-1)">Sort ${col.number ? "largest to smallest" : col.dates ? "newest to oldest" : "Z to A"}</button>
    <input type="search" id="hrFilterSearch" placeholder="Search these values" aria-label="Search the values of ${col.name}" oninput="hrFilterSearch(this.value)" />
    <label class="hr-fall"><input type="checkbox" id="hrFilterAll" onchange="hrFilterAll(this.checked)" /> <span id="hrFilterAllText">Select all</span></label>
    <div class="hr-flist" id="hrFilterList"></div>
    <div class="hr-ffoot">
      <button type="button" class="btn secondary" onclick="hrFilterReset()">Clear this filter</button>
      <button type="button" class="btn" onclick="hrFilterClose(true)">Done</button>
    </div>`;
  box.hidden = false;
  button.setAttribute("aria-expanded", "true");
  hrFilterList();
  const at = button.getBoundingClientRect();
  Object.assign(_hrf, { left: at.left, top: at.top });
  box.style.left = Math.max(8, Math.min(at.left, window.innerWidth - box.offsetWidth - 8)) + "px";
  box.style.top = Math.max(8, Math.min(at.bottom + 6, window.innerHeight - box.offsetHeight - 8)) + "px";
  $("#hrFilterSearch").focus();
}

function hrFilterClose(backToButton) {
  if (!_hrf.key) return;
  $("#hrFilter").hidden = true;
  _hrf.button.setAttribute("aria-expanded", "false");
  if (backToButton) _hrf.button.focus();
  Object.assign(_hrf, { table: null, key: "", button: null, q: "", values: [] });
}

function hrFilterVisible() {   // the values the popup's own search box leaves on show
  const q = _hrf.q.trim().toLowerCase(), col = hrColumn(_hrf.key);
  return _hrf.values.filter(item => !q || hrValueText(col, item.value).toLowerCase().includes(q) || item.value.toLowerCase().includes(q));
}

function hrFilterTicked(value) {
  const allowed = _hrf.table.state.filters[_hrf.key];
  return !allowed || allowed.has(value);
}

function hrFilterList() {
  const col = hrColumn(_hrf.key), shown = hrFilterVisible();
  $("#hrFilterList").innerHTML = shown.map(item => `<label><input type="checkbox" data-i="${_hrf.values.indexOf(item)}"
    onchange="hrFilterTick(Number(this.dataset.i), this.checked)"${hrFilterTicked(item.value) ? " checked" : ""} />
    <span>${hrEsc(hrValueText(col, item.value))}</span><i>${item.count}</i></label>`).join("") || '<p class="hr-fnone">No value matches.</p>';
  $("#hrFilterAllText").textContent = _hrf.q.trim() ? "Select all found" : "Select all";
  hrFilterAllMark();
}

function hrFilterAllMark() {
  const shown = hrFilterVisible(), ticked = shown.filter(item => hrFilterTicked(item.value)).length;
  $("#hrFilterAll").checked = shown.length > 0 && ticked === shown.length;
  $("#hrFilterAll").indeterminate = ticked > 0 && ticked < shown.length;
}

// Ticking everything on offer is the same as no filter on the column.
function hrFilterSet(allowed) {
  const state = _hrf.table.state, { [_hrf.key]: old, ...others } = state.filters;
  state.filters = _hrf.values.every(item => allowed.has(item.value)) ? others : { ...others, [_hrf.key]: allowed };
  _hrf.table.render();
}

function hrFilterAllowed() {
  return new Set(_hrf.table.state.filters[_hrf.key] || _hrf.values.map(item => item.value));
}

function hrFilterTick(index, on) {
  const allowed = hrFilterAllowed(), value = _hrf.values[index].value;
  if (on) allowed.add(value); else allowed.delete(value);
  hrFilterSet(allowed);
  hrFilterAllMark();
}

function hrFilterAll(on) {
  const allowed = hrFilterAllowed();
  hrFilterVisible().forEach(item => { if (on) allowed.add(item.value); else allowed.delete(item.value); });
  hrFilterSet(allowed);
  hrFilterList();
}

function hrFilterSearch(text) {
  _hrf.q = text;
  hrFilterList();
}

function hrFilterReset() {
  const table = _hrf.table, state = table.state, { [_hrf.key]: old, ...others } = state.filters;
  state.filters = others;
  if (state.sort && state.sort.key === _hrf.key) state.sort = null;
  table.render();
  hrFilterClose(true);
}

function hrFilterSort(dir) {
  const table = _hrf.table;
  table.state.sort = { key: _hrf.key, dir };
  hrViewSave(table);   // how a sheet is read is a preference; what it is narrowed to is not (hrViewLoad)
  table.render();
  hrFilterClose(true);
}

let _hrfListening = false;
// Once for the whole page, whichever table starts first. The popup is moved to the page's body so that it
// shows on any page, not only inside the HR one.
function filterListen() {
  if (_hrfListening) return;
  _hrfListening = true;
  document.body.appendChild($("#hrFilter"));
  document.addEventListener("mousedown", event => {
    if (_hrf.key && !event.target.closest("#hrFilter") && !event.target.closest(".hr-fbtn")) hrFilterClose();
  });
  document.addEventListener("keydown", event => { if (event.key === "Escape" && _hrf.key) hrFilterClose(true); });
  // A phone's keyboard opening changes only the window's height, and must not close the popup it types into.
  let width = window.innerWidth;
  window.addEventListener("resize", () => {
    if (window.innerWidth !== width) hrFilterClose();
    width = window.innerWidth;
  });
  // Tabbing out of the popup closes it. A click on its own heading button is left to that button.
  document.addEventListener("focusin", event => {
    if (_hrf.key && event.target !== _hrf.button && !event.target.closest("#hrFilter")) hrFilterClose();
  });
  // The popup hangs under its heading, so it closes when a scroll moves the heading away from it. The
  // headings stay put while the table's rows scroll, and then the popup stays too.
  document.addEventListener("scroll", () => {
    if (!_hrf.key) return;
    const at = _hrf.button.getBoundingClientRect();
    if (Math.abs(at.left - _hrf.left) > 1 || Math.abs(at.top - _hrf.top) > 1) hrFilterClose();
  }, true);
}

function hrFilterStart() {   // once, from hrInit
  filterTable({ name: "hr", state: _hr, columns: HR_COLUMNS, searched: hrSearched, render: hrRender, head: "#hrHead",
    clear: "#hrClear", search: "#hrSearch", ready: () => !!_hr.sheet });
  hrHead();
  filterListen();
}

// ── The columns a user keeps (19 Dec 2026) ───────────────────────────────────
//
// Which columns show, in which order, and how the sheet is sorted, kept per user on this device.
// What the sheet is NARROWED to is deliberately not kept: a filter remembered from Friday is read on
// Monday as a wrong total. The same reason a page waits for Get data — it must open in a state you can
// trust at a glance. Clear filters stays the one escape hatch, and now never fights a stored state.
//
// localStorage, not the user's row: this is chrome for one device, it would otherwise cost a read on
// every page open (Supabase egress), and losing it only brings back the default order.

function hrViewKey(table) {
  const who = (typeof currentUser !== "undefined" && currentUser && currentUser.id) || "x";
  return `pg.view.${table.name}.${who}`;
}

function hrViewLoad(table) {
  let held = null;
  try { held = JSON.parse(pgStore(hrViewKey(table)) || "null"); } catch (_) { held = null; }
  if (!held || held.v !== 1) return;
  const known = new Set(table.all.map(col => col.key));
  const hidden = new Set((held.hide || []).filter(key => known.has(key)));
  const named = (held.cols || []).filter(key => known.has(key));
  // A column added to the page since the layout was saved keeps its place at the end rather than vanishing.
  const rest = table.all.filter(col => !named.includes(col.key)).map(col => col.key);
  table.columns = [...named, ...rest].filter(key => !hidden.has(key)).map(key => table.all.find(col => col.key === key));
  if (held.sort && known.has(held.sort.key)) table.state.sort = { key: held.sort.key, dir: held.sort.dir };
}

function hrViewSave(table) {
  if (!table.all) return;
  const shown = table.columns.map(col => col.key);
  pgStore(hrViewKey(table), JSON.stringify({
    v: 1, cols: shown, sort: table.state.sort || null,
    hide: table.all.map(col => col.key).filter(key => !shown.includes(key)),
  }));
}

function hrViewReset(table) {
  table.columns = table.all;
  table.state.sort = null;
  pgStore(hrViewKey(table), null);
  hrHead(table);
  table.render();
}

// The chooser: a tick and a place for every column. Dragging is offered on a computer; the Up and Down
// buttons are the keyboard's way and the phone's, where a grip cannot be dragged inside a scrolling sheet.
function hrColumnsOpen(name) {
  const table = FILTER_TABLES[name];
  if (!table) return;
  const shown = new Set(table.columns.map(col => col.key));
  const order = [...table.columns.map(col => col.key), ...table.all.map(col => col.key).filter(key => !shown.has(key))];
  const box = document.createElement("div");
  box.className = "modal-backdrop";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.innerHTML = `<div class="modal pg-cols" onclick="event.stopPropagation()">
    <h3>Columns</h3>
    <p class="modal-sub">Which columns show, and in what order. Kept for you on this device.</p>
    <ol></ol>
    <div class="modal-actions">
      <button type="button" class="btn secondary" data-act="reset">Reset to default</button>
      <button type="button" class="btn secondary" data-act="cancel">Cancel</button>
      <button type="button" class="btn" data-act="apply">Apply</button>
    </div></div>`;
  const list = box.querySelector("ol");
  const draw = () => {
    list.innerHTML = order.map((key, at) => {
      const col = table.all.find(one => one.key === key);
      return `<li draggable="true" data-key="${key}">
        <span class="pg-grip" aria-hidden="true">⠿</span>
        <label><input type="checkbox"${shown.has(key) ? " checked" : ""} /> ${hrEsc(col.name)}</label>
        <button type="button" class="pg-move" data-up="${at}" aria-label="Move ${hrEsc(col.name)} up"${at ? "" : " disabled"}>↑</button>
        <button type="button" class="pg-move" data-down="${at}" aria-label="Move ${hrEsc(col.name)} down"${at === order.length - 1 ? " disabled" : ""}>↓</button></li>`;
    }).join("");
  };
  const move = (from, to) => {
    if (to < 0 || to >= order.length) return;
    order.splice(to, 0, order.splice(from, 1)[0]);
    draw();
  };
  draw();
  list.addEventListener("click", event => {
    const up = event.target.closest("[data-up]"), down = event.target.closest("[data-down]");
    if (up) move(Number(up.dataset.up), Number(up.dataset.up) - 1);
    if (down) move(Number(down.dataset.down), Number(down.dataset.down) + 1);
  });
  list.addEventListener("change", event => {
    const row = event.target.closest("li");
    if (row) { if (event.target.checked) shown.add(row.dataset.key); else shown.delete(row.dataset.key); }
  });
  let dragging = "";
  list.addEventListener("dragstart", event => {
    const row = event.target.closest("li");
    if (row) { dragging = row.dataset.key; row.classList.add("drag"); }
  });
  list.addEventListener("dragover", event => {
    event.preventDefault();
    const over = event.target.closest("li");
    if (over && dragging && over.dataset.key !== dragging) move(order.indexOf(dragging), order.indexOf(over.dataset.key));
  });
  list.addEventListener("dragend", () => { dragging = ""; draw(); });
  const shut = () => box.remove();
  box.addEventListener("click", event => { if (event.target === box) shut(); });
  box.querySelector('[data-act="cancel"]').addEventListener("click", shut);
  box.querySelector('[data-act="reset"]').addEventListener("click", () => { hrViewReset(table); shut(); });
  box.querySelector('[data-act="apply"]').addEventListener("click", () => {
    const picked = order.filter(key => shown.has(key));
    if (!picked.length) return;   // a sheet with no column at all is not a state to leave anyone in
    table.columns = picked.map(key => table.all.find(col => col.key === key));
    hrViewSave(table);
    hrHead(table);
    table.render();
    shut();
  });
  document.addEventListener("keydown", function away(event) {
    if (event.key === "Escape") { shut(); document.removeEventListener("keydown", away); }
  });
  document.body.appendChild(box);
}
