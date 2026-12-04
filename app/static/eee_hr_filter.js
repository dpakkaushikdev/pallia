// EEE-Taxi -> HR: Excel-like filter and sort on each column heading of the salary table.
// A filter is the set of values left ticked in a column; a row shows when every filtered column has one of
// its values ticked. Uses $, $$ from index.html and _hr, hrEsc, hrMoney, hrRender from eee_hr.js.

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
  { key: "share", name: "35% of Trip Fare", head: "35% of<br>Trip Fare", number: true, money: true, values: row => [row.revenue_share] },
  { key: "total", name: "Total", number: true, money: true, values: row => [row.total] },
  { key: "check", name: "To check", values: row => (row.notes.length ? [...new Set(row.notes.map(hrNoteKind))] : [HR_NOTHING]), order: row => row.notes.length },
];

// The open popup: its column, the heading button it hangs under and where that button was, its search text
// and the values on offer.
function hrHoursNumber(text) {   // "371:30" -> 371.5, so the column sorts by time and not by spelling
  const [hours, minutes] = String(text || "0").split(":").map(Number);
  return (hours || 0) + (minutes || 0) / 60;
}

const _hrf = { key: "", button: null, left: 0, top: 0, q: "", values: [] };

function hrColumn(key) { return HR_COLUMNS.find(col => col.key === key); }

function hrIsBlank(value) { return value == null || value === ""; }

function hrColumnValues(col, row) {
  return col.values(row).map(value => (hrIsBlank(value) ? HR_BLANK : String(value)));
}

function hrValueText(col, value) {
  return col.money && value !== HR_BLANK ? hrMoney(Number(value)) : value;
}

function hrPassesColumns(row, exceptKey) {
  return HR_COLUMNS.every(col => {
    const allowed = _hr.filters[col.key];
    return !allowed || col.key === exceptKey || hrColumnValues(col, row).some(value => allowed.has(value));
  });
}

function hrCompare(a, b) {   // blanks last, numbers by size, words by the alphabet
  if (hrIsBlank(a) || hrIsBlank(b)) return hrIsBlank(a) - hrIsBlank(b);
  return typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), "en", { sensitivity: "base", numeric: true });
}

function hrSorted(rows) {
  const col = _hr.sort && hrColumn(_hr.sort.key);
  if (!col) return rows;
  const by = col.order || (row => col.values(row)[0]);
  // A blank stays at the bottom whichever way the column is sorted.
  return [...rows].sort((a, b) => (hrIsBlank(by(a)) || hrIsBlank(by(b)) ? hrCompare(by(a), by(b)) : _hr.sort.dir * hrCompare(by(a), by(b))));
}

function hrHead() {
  $("#hrHead").innerHTML = HR_COLUMNS.map(col => `<th${col.number ? ' class="num"' : ""}><span class="hr-th">${col.head || col.name}
    <button type="button" class="hr-fbtn" data-col="${col.key}" onclick="hrFilterOpen('${col.key}', this)" aria-haspopup="dialog" aria-expanded="false" aria-label="Filter or sort ${col.name}">${HR_FILTER_ICON}</button></span></th>`).join("");
}

// The heading buttons show which columns are filtered or sorted; the Clear filters button shows when any is.
function hrFilterMarks() {
  $$("#hrHead .hr-fbtn").forEach(button => {
    const key = button.dataset.col, sorted = _hr.sort && _hr.sort.key === key;
    button.classList.toggle("on", !!_hr.filters[key]);
    button.classList.toggle("asc", !!sorted && _hr.sort.dir === 1);
    button.classList.toggle("desc", !!sorted && _hr.sort.dir === -1);
    const state = [_hr.filters[key] ? "filtered" : "", sorted ? "sorted" : ""].filter(Boolean).join(" and ");
    button.setAttribute("aria-label", `Filter or sort ${hrColumn(key).name}${state ? ": " + state : ""}`);
  });
  $("#hrClear").hidden = !Object.keys(_hr.filters).length && !_hr.sort && !$("#hrSearch").value.trim();
}

function hrFilterClear() {
  _hr.filters = {};
  _hr.sort = null;
  $("#hrSearch").value = "";
  hrFilterClose();
  hrRender();
}

// The values on offer are those of the rows the other columns and the search box still let through, as in Excel.
function hrFilterValues(col) {
  const counts = new Map();
  hrSearched().filter(row => hrPassesColumns(row, col.key)).forEach(row => {
    hrColumnValues(col, row).forEach(value => counts.set(value, (counts.get(value) || 0) + 1));
  });
  const asSortable = value => (value === HR_BLANK ? null : col.number ? Number(value) : value);
  return [...counts].map(([value, count]) => ({ value, count })).sort((a, b) => hrCompare(asSortable(a.value), asSortable(b.value)));
}

function hrFilterOpen(key, button) {
  if (!_hr.sheet) return;
  const again = _hrf.key === key;
  hrFilterClose();
  if (again) return;
  const col = hrColumn(key), box = $("#hrFilter");
  Object.assign(_hrf, { key, button, q: "", values: hrFilterValues(col) });
  box.setAttribute("aria-label", `Filter or sort ${col.name}`);
  box.innerHTML = `
    <button type="button" class="hr-fsort" onclick="hrFilterSort(1)">Sort ${col.number ? "smallest to largest" : "A to Z"}</button>
    <button type="button" class="hr-fsort" onclick="hrFilterSort(-1)">Sort ${col.number ? "largest to smallest" : "Z to A"}</button>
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
  Object.assign(_hrf, { key: "", button: null, q: "", values: [] });
}

function hrFilterVisible() {   // the values the popup's own search box leaves on show
  const q = _hrf.q.trim().toLowerCase(), col = hrColumn(_hrf.key);
  return _hrf.values.filter(item => !q || hrValueText(col, item.value).toLowerCase().includes(q) || item.value.toLowerCase().includes(q));
}

function hrFilterTicked(value) {
  const allowed = _hr.filters[_hrf.key];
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
  const { [_hrf.key]: old, ...others } = _hr.filters;
  _hr.filters = _hrf.values.every(item => allowed.has(item.value)) ? others : { ...others, [_hrf.key]: allowed };
  hrRender();
}

function hrFilterAllowed() {
  return new Set(_hr.filters[_hrf.key] || _hrf.values.map(item => item.value));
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
  const { [_hrf.key]: old, ...others } = _hr.filters;
  _hr.filters = others;
  if (_hr.sort && _hr.sort.key === _hrf.key) _hr.sort = null;
  hrRender();
  hrFilterClose(true);
}

function hrFilterSort(dir) {
  _hr.sort = { key: _hrf.key, dir };
  hrRender();
  hrFilterClose(true);
}

function hrFilterStart() {   // once, from hrInit
  hrHead();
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
