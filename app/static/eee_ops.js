// EEE-Taxi -> Operations -> Driver Debit Credit: penalties, salary advances and credits against a driver.
// It takes over the AppSheet form: the driver is picked from the driver master and what it is for from the
// debit credit master (a Fixed line carries its amount). A new entry needs its evidence, a photo taken on the
// phone or a photo or PDF uploaded. Each column heading filters and sorts
// as in Excel (eee_hr_filter.js).
// The same page is Maintenance -> Maintenance Debit (_dc.section "maintenance"): the accident and maintenance lines
// of the master, each entry with a debit month, the salary it is taken from, as a challan has.
// Uses $, $$, api, authHeaders, isAdmin from index.html and hrEsc, hrMoney from the salary script.

const DC_API = "/api/eee-taxi/driver-entries";
// The page of each kind of entry, for its rights (app/services/eee_rights.py SECTION_PAGES).
const DC_RIGHTS = { "": "ops.debit_credit", maintenance: "maint.debit", uniform: "ops.uniform_kit", cash: "ops.cash_pending" };
const DC_PAGE_SIZE = 50;
const DC_MONTHS = MONTHS_SHORT;   // util.js
const DC_MAX_BYTES = 4 * 1024 * 1024;   // the server's limit: Vercel refuses a request over about 4.5 MB
const DC_PHOTO_SIDE = 1600;        // a phone photo is scaled to this before it is sent
const DC_PHOTO_QUALITY = 0.75;   // sharp enough to read a receipt, about a quarter lighter than 0.82
// The two advances: HR gives the salary advance, a dispatcher the operation advance. Both come off the salary.
const DC_SALARY_ADVANCE = "Salary Advance", DC_OPERATION_ADVANCE = "Operation Advance";
const DC_ADVANCES = [DC_SALARY_ADVANCE, DC_OPERATION_ADVANCE];
// editing: the row in the form (null for a new entry). file: the evidence chosen in the form.
// line: the master line in the master's own form (null for a new one).
// section: "" for Driver Debit Credit, "maintenance" for Maintenance Debit.
// rows: the entries dated in the From and To dates last asked for (from, to). openRows: the entries outside those
// dates still open or Recoverable, for the figures that are a position and not a period (Outstanding by driver,
// Cash pending now, Recoverable); they are never in the list.
const _dc = { section: "", rows: [], openRows: [], lookups: null, started: false, editing: null, file: null, line: null, page: 1, filters: {}, sort: null,
  from: "", to: "" };

const DC_COLUMNS = [
  { key: "date", name: "Date", dates: true, values: row => [row.entry_at.slice(0, 10)], text: dcDayText, order: row => row.entry_at },
  { key: "driver", name: "Driver", values: row => [row.driver_name || row.driver_id] },
  { key: "branch", name: "Branch", values: row => [row.branch] },
  { key: "type", name: "Type", values: row => [row.amount_type] },
  { key: "reason", name: "For", values: row => [row.reason] },
  { key: "amount", name: "Amount", number: true, money: true, values: row => [row.amount] },
  { key: "remarks", name: "Remarks", values: row => [row.remarks] },
  { key: "evidence", name: "Evidence", values: row => [row.evidence ? "Kept here" : row.in_appsheet ? "In AppSheet" : "None"] },
  { key: "salary", name: "In the salary", head: "In the<br>salary", values: row => [dcSalaryText(row)] },
  { key: "by", name: "Entered by", head: "Entered<br>by", values: row => [row.entered_by] },
];

// The words of each page. "" is Driver Debit Credit; the others have entries of their own, each with a debit month.
const DC_TAIL = " A new debit needs its evidence: a photo or a PDF. It is taken from the salary of its debit month, as a challan is, and is marked Debited when HR submits that salary; with no debit month it is taken from no salary yet. If the driver has no pay on that salary, or has left, it is Recoverable.";
const DC_PAGES = {
  "": { add: "Add debit or credit", master: "Debit credit master", loading: "Getting the debits and credits…",
    none: "No debits or credits yet. Press Add debit or credit.", fresh: "New debit or credit" },
  maintenance: { add: "Add maintenance debit", master: "Maintenance debit master", loading: "Getting the maintenance debits…",
    none: "No maintenance debits yet. Press Add maintenance debit.", fresh: "New maintenance debit", total: "Maintenance debits",
    about: "Accident and maintenance debits against a driver. The driver comes from the driver master and what it is for from the maintenance debit master." + DC_TAIL,
    masterSub: "The accident and maintenance debits. A Fixed line carries its amount; a Not Fixed one is typed on the entry. Quality incentive Yes: a debit under the line costs the driver the quality incentive of its debit month." },
  uniform: { add: "Add uniform or kit debit", master: "Uniform and kit master", loading: "Getting the uniform and kit debits…",
    none: "No uniform or kit debits yet. Press Add uniform or kit debit.", fresh: "New uniform or kit debit", total: "Uniform and kit debits",
    about: "What a driver is charged for the uniform and kit given to him (shirts, pants, medical box, jacket), such as on leaving within six months. Write the items in the remarks; Debit this kit above fills them in from what he was issued." + DC_TAIL,
    masterSub: "What a driver can be charged for under uniform and kit. A Fixed line carries its amount; a Not Fixed one is typed on the entry." },
  cash: { add: "Add cash pending", master: "Cash pending master", loading: "Getting the cash pending…",
    none: "No cash pending yet. Press Add cash pending.", fresh: "New cash pending", total: "Cash pending",
    about: "Cash a driver collected from customers on MMT, Uber or Rapido and has not handed in (+), or handed in beyond what he collected (-, credited back). One entry a driver a platform a salary month. Up to 6 Dec 2026 it is the ops team's cash report. From the December 2026 salary (7 Dec to 6 Jan) on, the app works it out itself, from the 7th to the 6th: Cash to be Collected in the MIS less the cash, online and expenses handed in on the Cash Collection page." + DC_TAIL,
    masterSub: "One line a platform. Each has its own column on the salary sheet; a line added here later goes into the Debit column." },
};
function dcMaintenance() { return _dc.section === "maintenance"; }
function dcOwn() { return _dc.section !== ""; }
function dcWords() { return DC_PAGES[_dc.section] || DC_PAGES[""]; }
function dcApi(path = "") { return `${DC_API}${path}${_dc.section ? `?section=${_dc.section}` : ""}`; }
// The master's lines of this page: the maintenance lines on Maintenance Debit, the others on Driver Debit Credit.
function dcLines() { return _dc.lookups.types.filter(line => (line.section || "") === _dc.section); }
function dcMonthText(month) { return monthText(month, true); }

// The words and boxes that differ between the two pages.
function dcMode() {
  const own = dcOwn(), words = dcWords();
  $("#dcAddBtn").textContent = words.add;
  $("#dcMasterBtn").textContent = words.master;
  $("#dcMasterTitle").textContent = words.master;
  $("#dcTypeBox").classList.toggle("hidden", own);
  $("#dcDebitMonthBox").classList.toggle("hidden", !own);
  $("#dcmAmountType").disabled = own;
  $("#dcAmount").min = _dc.section === "cash" ? "" : "1";   // Cash Pending takes + and -
}

function dcInit(section = "") {
  const other = _dc.section !== section;
  _dc.section = section;
  if (_dc.started) {
    if (!other) return;
    // The other page's entries: start from a clean list, with no filter left from the page before, on the month so far.
    _dc.rows = []; _dc.openRows = []; _dc.filters = {}; _dc.sort = null; _dc.page = 1;
    $("#dcSearch").value = "";
    dcThisMonth();
    dcMode();
    if (_dc.lookups) dcRender();
    dcLoad();
    return;
  }
  _dc.started = true;
  dcMode();
  filterTable({ name: "dc", state: _dc, columns: DC_COLUMNS, searched: dcSearched, render: dcFilterRender, head: "#dcHead",
    clear: "#dcClear", search: "#dcSearch", ready: () => !!_dc.lookups, tail: '<th><span class="ch-hide">Edit</span></th>' });
  hrHead(FILTER_TABLES.dc);
  filterListen();
  dcListen();
  // The page opens on the month so far; From, To and Get data ask for any other dates (the user, 23 Dec 2026: the
  // list loaded whole was 826 KB an open and grows). The search and the column filters work on what is in.
  $("#dcMonth").innerHTML = '<option value="">Whole year</option>' +
    DC_MONTHS.map((name, i) => `<option value="${String(i + 1).padStart(2, "0")}">${name}</option>`).join("");
  dcYears(Number(dcToday().slice(0, 4)) - 3);
  dcThisMonth();
  dcLoad();
}

// The phone picks a period as a year and a month (its chips and its filter sheet, eee_mobile.js); the hidden year
// and month boxes hold it, and this puts the same period in the From and To boxes, which are what the page asks for.
function dcYears(first) {
  const now = Number(dcToday().slice(0, 4)), picked = $("#dcYear").value;
  const years = [];
  for (let year = now; year >= Math.min(first || now, now); year -= 1) years.push(String(year));
  $("#dcYear").innerHTML = years.map(year => `<option>${year}</option>`).join("") + '<option value="">Every year</option>';
  if (picked === "" || years.includes(picked)) $("#dcYear").value = picked;
}
function dcThisMonth() {
  const today = dcToday();
  $("#dcYear").value = today.slice(0, 4);
  $("#dcMonth").value = today.slice(5, 7);
  dcExportDates();
}
function dcExportDates() {
  const year = $("#dcYear").value, month = $("#dcMonth").value;
  if (!year) { $("#dcFrom").value = ""; $("#dcTo").value = ""; return; }
  const first = month ? `${year}-${month}-01` : `${year}-01-01`;
  const last = month ? new Date(Number(year), Number(month), 0) : new Date(Number(year), 11, 31);
  const today = dcToday();
  $("#dcFrom").value = first;
  $("#dcTo").value = [last.getFullYear(), String(last.getMonth() + 1).padStart(2, "0"), String(last.getDate()).padStart(2, "0")].join("-");
  if ($("#dcTo").value > today && first <= today) $("#dcTo").value = today;
}
// The phone's year and month boxes: the dates follow them and the list is asked for at once (a chip is itself the
// press). On a computer the dates are typed and Get data asks.
function dcPeriodChanged() { dcExportDates(); return dcLoad(); }
// Get data: the one thing that asks the server for other dates. A changed box only lights it.
function dcGetData() {
  const from = $("#dcFrom").value, to = $("#dcTo").value;
  if (from && to && to < from) { dcSay("The To date is before the From date."); return; }
  _dc.page = 1;
  return dcLoad();
}
function dcDatesPending() { return $("#dcFrom").value !== _dc.from || $("#dcTo").value !== _dc.to; }
function dcShowDates() {
  const pending = dcDatesPending();
  $("#dcGet").classList.toggle("secondary", !pending);
  $("#dcGet").title = pending ? "The dates were changed. Press to get the entries of the new dates." : "Get the latest entries of these dates";
}
function dcPeriodText() {
  const from = _dc.from, to = _dc.to;
  if (!from && !to) return "Every date";
  if (from && to) return from === to ? dcDayText(from) : `${dcDayText(from)} to ${dcDayText(to)}`;
  return from ? `${dcDayText(from)} onward` : `up to ${dcDayText(to)}`;
}

function dcSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

function dcDayText(iso) { return iso ? dayText(iso) : ""; }

function dcToday() { return istToday(); }   // India's day (the PC's own until 24 Dec 2026)

// The entries dated in the From and To boxes, and apart from them what is still open or Recoverable outside those dates.
async function dcLoad() {
  $("#dcPane").classList.add("mis-loading");
  $("#dcLoaderText").textContent = dcWords().loading;
  const section = _dc.section, from = $("#dcFrom").value, to = $("#dcTo").value;
  const params = new URLSearchParams();
  if (section) params.set("section", section);
  if (from) params.set("date_from", from);
  if (to) params.set("date_to", to);
  try {
    const body = await api(`${DC_API}?${params}`);
    // The other page was opened, or other dates picked, meanwhile: that load fills the list.
    if (section !== _dc.section || from !== $("#dcFrom").value || to !== $("#dcTo").value) return;
    _dc.rows = body.rows;
    _dc.openRows = body.open_rows || [];
    _dc.lookups = body.lookups;
    _dc.from = from;
    _dc.to = to;
    dcShowDates();
    dcFillLists();
    dcRender();
    dcSay("");
  } catch (error) { dcSay("Could not load the entries: " + error.message, false, () => dcLoad()); }
  finally { $("#dcPane").classList.remove("mis-loading"); }
}

// Download Excel (the user, 24 Dec 2026: "download the Drivers Debit Report filter based"): the rows the page
// shows -- its dates, search, column filters and sort, every page of them -- posted by id in that order, and the
// server sends them back as a workbook with an About sheet naming the period and the filters.
function dcFilterWords() {
  const words = [];
  const q = $("#dcSearch").value.trim();
  if (q) words.push(`Search "${q}"`);
  for (const [key, picked] of Object.entries(_dc.filters || {})) {
    const column = DC_COLUMNS.find(c => c.key === key);
    const values = picked instanceof Set ? [...picked] : Array.isArray(picked) ? picked : Object.values(picked || {}).flat();
    words.push(`${column ? column.name : key}: ${values.map(v => String(v)).join(", ") || "filtered"}`);
  }
  if (_dc.sort) words.push(`Sorted by ${(DC_COLUMNS.find(c => c.key === _dc.sort.key) || { name: _dc.sort.key }).name}${_dc.sort.dir === "desc" ? " (descending)" : ""}`);
  return words.join(" · ");
}

async function dcExport() {
  const rows = dcShown();
  if (!rows.length) { dcSay("Nothing to download: no entry is shown."); return; }
  const button = $("#dcExport");
  if (button) button.disabled = true;
  try {
    const resp = await fetch(dcApi("/export"), { method: "POST", headers: { Authorization: `Bearer ${authToken}`, "Content-Type": "application/json" },
      body: JSON.stringify({ ids: rows.map(row => row.id), period: dcPeriodText(), filters: dcFilterWords() }) });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    const url = URL.createObjectURL(await resp.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = ((resp.headers.get("content-disposition") || "").match(/filename="([^"]+)"/) || [])[1] || "Debit_Credit.xlsx";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    dcSay(`${rows.length} ${rows.length === 1 ? "entry" : "entries"} downloaded.`, true);
  } catch (error) { dcSay("Download failed: " + error.message); }
  finally { if (button) button.disabled = false; }
}

// What typing in a driver box searches: the name and the Truein ID. The box itself holds the name alone
// (the user, 17 Dec 2026); the id and mobile are shown under it, worked out (eee_driver_pick.js).
function dcDriverText(driver) { return `${driver.name} (${driver.id})`; }

function dcFillLists() {
  driverPick($("#dcDriver"), { drivers: () => _dc.lookups.drivers, label: dcDriverText });   // the shared list with photos (eee_driver_pick.js)
  $("#dcBranch").innerHTML = _dc.lookups.branches.map(branch => `<option>${hrEsc(branch)}</option>`).join("");
  $("#dcAbout").textContent = dcOwn() ? dcWords().about
    : "Penalties, salary advances and credits against a driver. The driver comes from the driver master and "
    + "what it is for from the debit credit master. A new entry needs its evidence: a photo or a PDF. An entry comes off or goes on the salary of the month it is dated in, and is marked Debited or Credited when HR submits that salary. If the driver has no pay on that salary (Daily Rental, left, not on the sheet) it becomes Recoverable.";
}

// The rows the search box lets through, before the column filters. The dates were the server's: the list holds
// the entries of the dates asked for and nothing else.
function dcSearched(rows = _dc.rows) {
  const q = $("#dcSearch").value.trim().toLowerCase();
  return rows.filter(row => !q || [row.driver_name, row.driver_id, row.reason, row.remarks, row.entered_by].some(text => text.toLowerCase().includes(q)));
}

// Every filter on: the cards add these up. With no column sorted, the newest date comes first.
function dcShown() {
  const rows = dcSearched().filter(row => hrPassesColumns(row, "", FILTER_TABLES.dc));
  return _dc.sort ? hrSorted(rows, FILTER_TABLES.dc) : rows;
}
// The entries still open or Recoverable outside the dates, through the same search and column filters, for the
// figures that are a position (what is owed now) and not a period. Never in the list.
function dcOpenShown() { return dcSearched(_dc.openRows).filter(row => hrPassesColumns(row, "", FILTER_TABLES.dc)); }
// " · 3 from other dates": says on a position card how many of its entries are not in the list.
function dcOutsideNote(rows) { const n = rows.filter(row => _dc.openRows.includes(row)).length; return n ? ` · ${n} from other dates` : ""; }

// Debited or Credited once the salary of the entry's month is submitted (HR -> Salary), and for the months paid
// before the web app. Recoverable: that salary is submitted and the driver had no pay on it (no salary from us,
// or not on the sheet), or the driver has left, so it is still to be recovered from him. Else it is neither.
function dcSalaryText(row) {
  const credit = row.amount_type === "Credit";
  if (row.status === "recoverable") return credit ? "Payable" : "Recoverable";
  const done = credit ? "Credited" : "Debited";
  return row.status === "settled" ? done : `Not ${done.toLowerCase()}`;
}

function dcSalaryCell(row) {
  const month = `${dcMonthText(row.salary_month || row.entry_at.slice(0, 7))} salary`;
  if (row.section && row.status === "open") {
    return `<span class="ch-no">${dcSalaryText(row)}</span>` + (row.debit_month ? `<span class="hr-sub">Debit month ${hrEsc(dcMonthText(row.debit_month))}</span>`
      : '<span class="hr-sub hr-nosalary">No debit month yet</span>');
  }
  if (row.status === "settled") return `<span class="ch-yes">${dcSalaryText(row)}</span><span class="hr-sub">${hrEsc(month)}</span>`;
  if (row.status === "recoverable") return `<span class="dc-recover">${dcSalaryText(row)}</span><span class="hr-sub">Not on the ${hrEsc(month)}</span>`;
  return `<span class="ch-no">${dcSalaryText(row)}</span>`;
}

// Whether the entry's line of the master costs the driver the month's quality incentive.
function dcCostsQuality(row) {
  const line = dcLine(row.reason_code);
  return row.amount_type === "Debit" && !!line && line.affects_quality;
}

function dcEvidenceCell(row) {
  if (row.evidence) {
    return `<button type="button" class="ch-quick" onclick="dcEvidence(this.dataset.id, this)" data-id="${hrEsc(row.id)}" title="${hrEsc(row.evidence.name)}">Open evidence</button>`;
  }
  return `<span class="ch-no">${row.in_appsheet ? "In AppSheet" : "None"}</span>`;
}

function dcRow(row) {
  const clock = row.entry_at.slice(11, 16);
  const advance = row.advance_date ? `<span class="hr-sub">Advance given ${hrEsc(dcDayText(row.advance_date))}</span>` : "";
  return `<tr class="${row.issues.length ? "hr-flag" : ""}">
    <td class="ch-when">${hrEsc(dcDayText(row.entry_at))}<span class="hr-sub">${hrEsc(clock)}</span></td>
    <td><b>${hrEsc(row.driver_name || row.driver_id)}</b><span class="hr-sub">${hrEsc(row.driver_id || "not in the driver master")}</span></td>
    <td>${hrEsc(row.branch)}</td>
    <td><span class="dc-type ${row.amount_type === "Credit" ? "dc-credit" : "dc-debit"}">${hrEsc(row.amount_type)}</span><span class="hr-sub">${hrEsc(row.sub_type)}</span></td>
    <td>${hrEsc(row.reason)}${advance}${dcCostsQuality(row) ? '<span class="hr-sub hr-nosalary">Costs the quality incentive</span>' : ""}</td>
    <td class="num"><b>${hrMoney(dcSigned(row))}</b></td>
    <td class="dc-remarks">${hrEsc(row.remarks)}</td>
    <td>${dcEvidenceCell(row)}</td>
    <td>${dcSalaryCell(row)}</td>
    <td>${hrEsc(row.entered_by)}${row.source === "appsheet" ? '<span class="hr-sub">from AppSheet</span>' : ""}</td>
    <td class="dc-acts">${row.status !== "open" && !isAdmin() ? '<span class="hr-sub" title="The salary of its month is closed. Only an admin can change or remove it.">Locked</span>'
      : `<button type="button" class="btn secondary xs" onclick="dcOpen(this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Edit the entry of ${hrEsc(row.driver_name)}">Edit</button>${
        eeeCan(DC_RIGHTS[_dc.section] || "ops.debit_credit", "d") ? ` <button type="button" class="btn secondary xs dc-del" onclick="dcRemoveRow(this.dataset.id)" data-id="${hrEsc(row.id)}" aria-label="Delete the entry of ${hrEsc(row.driver_name)}">Delete</button>` : ""
      }${row.status !== "open" ? '<span class="hr-sub">Locked: admin only</span>' : ""}`}</td>
  </tr>`;
}

// The cards add up the entries every filter lets through.
function dcCard([tone, label, value, line, note]) {
  return `<div class="mis-card ${tone}"><span>${label}</span><b>${value}</b>${line ? `<em>${line}</em>` : ""}<small>${hrEsc(note)}</small></div>`;
}

// On Cash Pending a credit is minus: cash handed in beyond what was collected, owed to the driver.
function dcSigned(row) { return row.section === "cash" && row.amount_type === "Credit" ? -row.amount : row.amount; }

// Cash Pending: what each driver still owes (+) or is owed (-), by platform. Debited by a submitted salary, it is 0.
const DC_CASH_PLATFORMS = [["MMT Cash Pending", "MMT"], ["Uber Cash Pending", "Uber"], ["Rapido Cash Pending", "Rapido"]];
// Cash report (the user, 8 Dec 2026): for the dates and client chosen, cards a platform and a table a driver (or a
// day) with the cash to be collected (MIS), collected (Cash Collection) and pending. Daily Rental drivers are not in it: they pay rent.
const CXD = { from: "", to: "", client: "", find: "", view: "driver", rows: [] };
const CXD_CLIENTS = ["MMT", "Uber", "Rapido"];
const CXD_PERIOD_END = 6;   // the 6th ends a salary month's cash (7 Dec to 6 Jan is December)
function cxdToday() { return istToday(); }
function cxdPeriodMonth(iso) {   // the salary month whose cash a day belongs to: "2026-12"
  const [y, m, d] = iso.split("-").map(Number);
  if (d > CXD_PERIOD_END) return `${y}-${String(m).padStart(2, "0")}`;
  return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, "0")}`;
}
function cxdBox() {
  let box = $("#cxdCash");
  if (!box) {
    box = document.createElement("div");
    box.id = "cxdCash";
    box.className = "card";
    box.style.cssText = "padding:16px 18px;margin-bottom:14px;";
    $("#dcOutstanding").insertAdjacentElement("beforebegin", box);
  }
  return box;
}
function cxdShow() {
  const box = cxdBox();
  if (_dc.section !== "cash") { box.classList.add("hidden"); return; }
  box.classList.remove("hidden");
  if ($("#cxdTable")) return;   // already built: keep what is shown
  if (!CXD.from) {
    CXD.to = cxdToday();
    CXD.from = `${cxdPeriodMonth(CXD.to)}-0${CXD_PERIOD_END + 1}`;
  }
  const label = 'style="display:flex;flex-direction:column;gap:3px;font-size:12px;color:var(--muted);"';
  box.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin-bottom:12px;">
      <div><div class="card-title" style="margin:0;">Cash report</div>
        <div class="meta">To collect: the MIS's Cash to be Collected, by the day the trip ran. Collected: cash, online and expenses handed in on Cash Collection. Pending = To collect - Collected (- we owe the driver). Daily Rental drivers are left out: they pay us rent.</div></div>
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;">
        <label ${label}>From <input type="date" id="cxdFrom" style="width:150px" value="${hrEsc(CXD.from)}"></label>
        <label ${label}>To <input type="date" id="cxdTo" style="width:150px" value="${hrEsc(CXD.to)}"></label>
        <label ${label}>Client <select id="cxdClient" style="width:110px">${["", ...CXD_CLIENTS].map(c => `<option value="${c}" ${c === CXD.client ? "selected" : ""}>${c || "All"}</option>`).join("")}</select></label>
        <label ${label}>Driver <input type="search" id="cxdFind" style="width:190px" placeholder="Name, ID or mobile" value="${hrEsc(CXD.find)}"></label>
      </div></div>
    <div class="mis-cards ch-cards" id="cxdCards" style="margin-bottom:12px;"></div>
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
      <div class="seg" id="cxdView">${[["driver", "By driver"], ["day", "By day"]].map(([v, t]) => `<button type="button" class="btn ${v === CXD.view ? "" : "secondary"} sm" data-v="${v}">${t}</button>`).join(" ")}</div>
      <span class="meta" id="cxdCount"></span></div>
    <div id="cxdTable"></div>`;
  ["cxdFrom", "cxdTo", "cxdClient"].forEach(id => { $("#" + id).onchange = cxdLoad; });
  $("#cxdFind").oninput = () => { CXD.find = $("#cxdFind").value; cxdTable(); };
  $$("#cxdView button").forEach(b => { b.onclick = () => { CXD.view = b.dataset.v; $$("#cxdView button").forEach(x => x.classList.toggle("secondary", x !== b)); cxdTable(); }; });
  cxdLoad();
}
async function cxdLoad() {
  CXD.from = $("#cxdFrom").value; CXD.to = $("#cxdTo").value; CXD.client = $("#cxdClient").value;
  $("#cxdTable").innerHTML = '<p class="meta">Loading…</p>';
  try {
    const query = new URLSearchParams({ date_from: CXD.from, date_to: CXD.to, client: CXD.client });
    CXD.rows = (await api(`/api/eee-taxi/driver-entries/cash-by-day?${query}`)).rows;
    cxdTable();
  } catch (err) {
    $("#cxdCards").innerHTML = "";
    $("#cxdTable").innerHTML = `<p class="meta" style="color:var(--danger)">${hrEsc(err.message || "Could not load the cash.")}</p>`;
  }
}
// Whole rupees on the page; the sums are of the exact figures, so a total agrees with Uber's own.
function cxdMoney(n) { return hrMoney(Math.round(n)); }
function cxdSums(rows) {
  return rows.reduce((t, r) => ({ to_collect: t.to_collect + r.to_collect, collected: t.collected + r.collected, pending: t.pending + r.pending }),
    { to_collect: 0, collected: 0, pending: 0 });
}
function cxdCards(rows) {
  const clients = CXD.client ? [CXD.client] : CXD_CLIENTS;
  const days = `${CXD.from.split("-").reverse().join("-")} to ${CXD.to.split("-").reverse().join("-")}`;
  const card = (cls, title, t, note) => dcCard([cls, title, cxdMoney(t.pending), `To collect ${cxdMoney(t.to_collect)} · Collected ${cxdMoney(t.collected)}`, note]);
  $("#cxdCards").innerHTML = card("lead", `Pending, ${CXD.client || "all clients"}`, cxdSums(rows), days)
    + (clients.length > 1 ? clients.map((c, i) => card(["fare", "avg", "rate"][i], `${c} pending`, cxdSums(rows.filter(r => r.client === c)), "To collect - collected")).join("") : "");
}
function cxdPendingCell(n) { n = Math.round(n); return `<b class="${n > 0 ? "ch-no" : n < 0 ? "dc-recover" : "ch-yes"}">${cxdMoney(n)}</b>`; }
function cxdTable() {
  const find = CXD.find.trim().toLowerCase();
  const rows = CXD.rows.filter(r => !find || [r.driver_name, r.driver_id, r.mobile].some(v => (v || "").toLowerCase().includes(find)));
  cxdCards(rows);
  const all = cxdSums(rows), split = !CXD.client;
  const foot = (span, extra = "") => `<tfoot><tr><td colspan="${span}"><b>Total</b></td>${extra}<td class="num ${extra ? "cxd-g" : ""}"><b>${cxdMoney(all.to_collect)}</b></td>
    <td class="num"><b>${cxdMoney(all.collected)}</b></td><td class="num">${cxdPendingCell(all.pending)}</td></tr></tfoot>`;
  const who = r => `<b>${hrEsc(r.driver_name || "–")}</b><span class="hr-sub">${hrEsc(r.driver_id || "No Driver ID in the MIS")}</span>`;
  const trio = (t, cls = "") => `<td class="num ${cls}">${t.to_collect ? cxdMoney(t.to_collect) : "–"}</td><td class="num">${t.collected ? cxdMoney(t.collected) : "–"}</td>
    <td class="num">${t.to_collect || t.collected ? cxdPendingCell(t.pending) : "–"}</td>`;
  const trioHead = cls => `<th class="num ${cls}">To collect</th><th class="num">Collected</th><th class="num">Pending</th>`;
  let head, body, footer, count, grouped = false;
  if (CXD.view === "day") {
    const day = iso => iso.split("-").reverse().join("-");
    head = "<th>Date</th><th>Driver</th><th>Mobile</th><th>Client</th>";
    body = rows.map(r => `<tr><td>${day(r.date)}</td><td>${who(r)}</td><td>${hrEsc(r.mobile || "–")}</td><td>${hrEsc(r.client)}</td>
      <td class="num">${cxdMoney(r.to_collect)}</td><td class="num">${cxdMoney(r.collected)}</td><td class="num">${cxdPendingCell(r.pending)}</td></tr>`);
    footer = foot(4);
    count = `${rows.length} lines`;
  } else {
    const drivers = new Map();
    rows.forEach(r => {
      const key = r.driver_id || `${r.driver_name}|${r.mobile}`;
      const d = drivers.get(key) || { ...r, to_collect: 0, collected: 0, pending: 0, by: {}, days: new Set() };
      d.to_collect += r.to_collect; d.collected += r.collected; d.pending += r.pending;
      d.by[r.client] = cxdSums([d.by[r.client] || { to_collect: 0, collected: 0, pending: 0 }, r]);
      d.days.add(r.date);
      drivers.set(key, d);
    });
    const list = [...drivers.values()].sort((a, b) => b.pending - a.pending);
    // All clients (the user, 9 Dec 2026): each client's to collect, collected and pending, then the three together.
    grouped = split;
    const none = { to_collect: 0, collected: 0, pending: 0 };
    const parts = d => split ? CXD_CLIENTS.map(c => trio(d.by[c] || none, "cxd-g")).join("") : "";
    const names = "<th>Driver</th><th>Mobile</th><th class=\"num\">Days</th>";
    head = split
      ? `<tr class="cxd-groups">${names.replace(/<th/g, '<th rowspan="2"')}${[...CXD_CLIENTS, "All clients"].map(c => `<th colspan="3" class="cxd-g cxd-name">${c}</th>`).join("")}</tr>
         <tr class="cxd-sub">${[...CXD_CLIENTS, ""].map(() => trioHead("cxd-g")).join("")}</tr>`
      : names;
    body = list.map(d => `<tr><td>${who(d)}</td><td>${hrEsc(d.mobile || "–")}</td><td class="num">${d.days.size}</td>${parts(d)}
      <td class="num ${split ? "cxd-g" : ""}">${cxdMoney(d.to_collect)}</td><td class="num">${cxdMoney(d.collected)}</td><td class="num">${cxdPendingCell(d.pending)}</td></tr>`);
    const byClient = split ? CXD_CLIENTS.map(c => { const t = cxdSums(rows.filter(r => r.client === c));
      return `<td class="num cxd-g"><b>${cxdMoney(t.to_collect)}</b></td><td class="num"><b>${cxdMoney(t.collected)}</b></td><td class="num">${cxdPendingCell(t.pending)}</td>`; }).join("") : "";
    footer = foot(3, byClient);
    count = `${list.length} drivers`;
  }
  $("#cxdCount").textContent = count;
  const top = grouped ? head : `<tr>${head}${trioHead("")}</tr>`;
  $("#cxdTable").innerHTML = `<div class="ed-table-wrap" style="max-height:420px;min-height:0;"><table class="data-table"><thead>${top}</thead>
    <tbody>${body.join("") || '<tr><td colspan="15" class="hr-empty">No cash to collect or collected on these dates.</td></tr>'}</tbody>${footer}</table></div>`;
}

// The position of cash pending (the user, 8 Dec 2026): what is on a salary not yet submitted (up to the 6th), and
// what has built up since the 7th. Submitting that salary debits the first part, so only the second stays.
// The position is whatever is still open, in the dates or outside them (``standing``); Debited is of the dates alone.
function dcCashCards(rows, period) {
  const sum = list => list.reduce((total, row) => total + dcSigned(row), 0), count = n => `${n.toLocaleString("en-IN")} entries`;
  const current = cxdPeriodMonth(cxdToday());
  const [cy, cm] = current.split("-").map(Number);
  const startText = `7 ${DC_MONTHS[cm - 1]}`, endText = `6 ${DC_MONTHS[cm - 1]}`;
  const standing = rows.concat(dcOpenShown());
  const open = standing.filter(row => row.status === "open");
  const before = open.filter(row => row.debit_month && row.debit_month < current), since = open.filter(row => row.debit_month === current);
  const later = open.filter(row => !row.debit_month || row.debit_month > current);
  const recover = standing.filter(row => row.status === "recoverable"), debited = rows.filter(row => row.status === "settled");
  const months = [...new Set(before.map(row => dcMonthText(row.debit_month)))].join(", ");
  return [
    ["lead", "Cash pending now", hrMoney(sum(open) + sum(recover)), count(open.length + recover.length), `Not yet taken from a salary${dcOutsideNote(open.concat(recover))}`],
    ["rate", `Till ${endText}`, hrMoney(sum(before)), count(before.length), (months ? `On the ${months} salary: cleared when HR submits it` : "Nothing waiting on an earlier salary") + dcOutsideNote(before)],
    ["fare", `Since ${startText}`, hrMoney(sum(since)), count(since.length), `${dcMonthText(current)} so far${later.length ? `; ${later.length} entries with no or a later month (${hrMoney(sum(later))})` : ""}${dcOutsideNote(since)}`],
    ["billed", "Recoverable", hrMoney(sum(recover)), count(recover.length), `The driver has left or had no pay: to be recovered${dcOutsideNote(recover)}`],
    ["km", "Debited", hrMoney(sum(debited)), count(debited.length), `${period}: already taken from a submitted salary`],
  ].map(dcCard).join("");
}

function dcOutstanding(rows) {
  const box = $("#dcOutstanding");
  cxdShow();
  if (_dc.section !== "cash") { box.classList.add("hidden"); return; }
  const drivers = new Map();
  rows.forEach(row => {
    const key = row.driver_id || row.driver_name;
    const found = drivers.get(key) || { name: row.driver_name, id: row.driver_id, sums: {}, open: 0, recover: false, months: new Set() };
    const owed = row.status === "settled" ? 0 : dcSigned(row);
    found.sums[row.reason] = (found.sums[row.reason] || 0) + owed;
    found.open += owed;
    if (row.status === "recoverable") found.recover = true;
    if (row.status === "open" && row.debit_month) found.months.add(dcMonthText(row.debit_month));
    drivers.set(key, found);
  });
  const list = [...drivers.values()].sort((a, b) => b.open - a.open);
  const total = list.reduce((sum, d) => sum + d.open, 0);
  const state = d => d.open === 0 ? '<span class="ch-yes">Paid</span>' : d.recover ? '<span class="dc-recover">Recoverable</span>'
    : `<span class="ch-no">On the ${hrEsc([...d.months].join(", ") || "–")} salary</span>`;
  box.innerHTML = `<div class="card-title">Outstanding by driver</div>
    <p class="meta">+ the driver owes us, - we owe the driver. Once taken from a submitted salary it is 0.</p>
    <div class="ed-table-wrap" style="max-height:340px;min-height:0;"><table class="data-table"><thead><tr><th>Driver</th>
    ${DC_CASH_PLATFORMS.map(([, label]) => `<th class="num">${label}</th>`).join("")}<th class="num">Outstanding</th><th>Status</th></tr></thead>
    <tbody>${list.map(d => `<tr><td><b>${hrEsc(d.name)}</b><span class="hr-sub">${hrEsc(d.id || "not in the driver master")}</span></td>
      ${DC_CASH_PLATFORMS.map(([name]) => `<td class="num">${d.sums[name] ? hrMoney(d.sums[name]) : "–"}</td>`).join("")}
      <td class="num"><b>${hrMoney(d.open)}</b></td><td>${state(d)}</td></tr>`).join("")
      || '<tr><td colspan="6" class="hr-empty">No cash pending.</td></tr>'}</tbody>
    <tfoot><tr><td><b>Total</b></td>${DC_CASH_PLATFORMS.map(([name]) => `<td class="num"><b>${hrMoney(list.reduce((s, d) => s + (d.sums[name] || 0), 0))}</b></td>`).join("")}
      <td class="num"><b>${hrMoney(total)}</b></td><td></td></tr></tfoot></table></div>`;
  box.classList.remove("hidden");
}

function dcOwnCards(rows, period) {
  const sum = list => list.reduce((total, row) => total + dcSigned(row), 0), count = n => `${n.toLocaleString("en-IN")} entries`;
  const upkeep = rows.filter(row => row.reason === "Maintenance"), accidents = rows.filter(row => row.reason !== "Maintenance");
  const standing = rows.concat(dcOpenShown());   // what is still to be taken is a position, in the dates or outside them
  const debited = rows.filter(row => row.status === "settled"), recover = standing.filter(row => row.status === "recoverable");
  const waiting = standing.filter(row => row.status === "open" && row.debit_month), unset = standing.filter(row => row.status === "open" && !row.debit_month);
  return [
    ["lead", dcWords().total, hrMoney(sum(rows)), count(rows.length), period],
    ...(dcMaintenance() ? [
      ["fare", "Accidents", hrMoney(sum(accidents)), count(accidents.length), "First, second, third accident and accident or incident"],
      ["avg", "Maintenance", hrMoney(sum(upkeep)), count(upkeep.length), "Damage and repairs charged to the driver"]] : []),
    ["km", "Debited", hrMoney(sum(debited)), count(debited.length), "Taken from a submitted salary"],
    ["rate", "Not debited yet", hrMoney(sum(waiting)), count(waiting.length), (unset.length ? `And ${unset.length} with no debit month (${hrMoney(sum(unset))})` : "Waiting for the salary of their debit month") + dcOutsideNote(waiting.concat(unset))],
    ["billed", "Recoverable", hrMoney(sum(recover)), count(recover.length), `The driver had no pay to take it from, or has left: to be recovered${dcOutsideNote(recover)}`],
  ].map(dcCard).join("");
}

function dcCards(rows) {
  const sum = list => list.reduce((total, row) => total + row.amount, 0), count = n => n.toLocaleString("en-IN");
  const debits = rows.filter(row => row.amount_type === "Debit"), credits = rows.filter(row => row.amount_type === "Credit");
  const advances = debits.filter(row => DC_ADVANCES.includes(row.reason)), penalties = debits.filter(row => !DC_ADVANCES.includes(row.reason));
  const fromHr = advances.filter(row => row.reason === DC_SALARY_ADVANCE), fromOps = advances.filter(row => row.reason === DC_OPERATION_ADVANCE);
  const recover = rows.concat(dcOpenShown()).filter(row => row.status === "recoverable");   // a position: in the dates or outside them
  const period = dcPeriodText();
  const filtered = Object.keys(_dc.filters).length || $("#dcSearch").value.trim() ? ", filtered" : "";
  if (_dc.section === "cash") return dcCashCards(rows, `${period}${filtered}`);
  if (dcOwn()) return dcOwnCards(rows, `${period}${filtered}`);
  return [
    ["lead", "Entries", count(rows.length), "", `${period}${filtered}`],
    ["fare", "Debits", hrMoney(sum(debits)), `${count(debits.length)} entries`, "Penalties and advances together"],
    ["avg", "Penalties", hrMoney(sum(penalties)), `${count(penalties.length)} entries`, "Debits other than advances"],
    ["rate", "Advances", hrMoney(sum(advances)), `${count(advances.length)} entries`,
      `Salary (HR) ${hrMoney(sum(fromHr))}, Operation (dispatcher) ${hrMoney(sum(fromOps))}`],
    ["km", "Credits", hrMoney(sum(credits)), `${count(credits.length)} entries`, "Arrears and corrections"],
    ["billed", "Recoverable", hrMoney(sum(recover.filter(row => row.amount_type === "Debit")) - sum(recover.filter(row => row.amount_type === "Credit"))),
      `${count(recover.length)} entries`, `The driver had no pay to take it from, or has left: to be recovered${dcOutsideNote(recover)}`],
  ].map(dcCard).join("");
}

function dcFilter() { _dc.page = 1; dcRender(); }
function dcFilterRender() { _dc.page = 1; dcRender(); }

function dcRender() {
  const rows = dcShown();
  $("#dcCards").innerHTML = dcCards(rows);
  dcOutstanding(rows.concat(dcOpenShown()));   // what each driver owes now, whatever the dates of the list
  const pages = Math.max(1, Math.ceil(rows.length / DC_PAGE_SIZE));
  _dc.page = Math.min(Math.max(1, _dc.page), pages);
  const first = (_dc.page - 1) * DC_PAGE_SIZE, shown = rows.slice(first, first + DC_PAGE_SIZE);
  $("#dcCount").textContent = rows.length
    ? `${first + 1}–${first + shown.length} of ${rows.length} entries${rows.length === _dc.rows.length ? "" : ` (${_dc.rows.length} in all)`}` : "";
  $("#dcRows").innerHTML = shown.map(dcRow).join("") || `<tr><td colspan="11" class="hr-empty">${_dc.rows.length
    ? "No entry matches. Press Clear filters to see them all." : dcWords().none}</td></tr>`;
  dcPager(pages);
  hrFilterMarks(FILTER_TABLES.dc);
  mCards("dc", rows);   // on a phone the entries are cards (eee_mobile.js)
}

function dcPager(pages) {
  const page = _dc.page;
  const go = (to, text, label, off) => `<button type="button" class="btn secondary sm" ${onAttr("dcGoPage", to)} aria-label="${label}"${off ? " disabled" : ""}>${text}</button>`;
  const html = go(1, "« First", "First page", page <= 1) + go(page - 1, "‹ Previous", "Previous page", page <= 1) +
    `<span>Page <b>${page}</b> of <b>${pages}</b></span>` + go(page + 1, "Next ›", "Next page", page >= pages) + go(pages, "Last »", "Last page", page >= pages);
  $$(".dc-pager").forEach(pager => { pager.innerHTML = html; });
}

function dcGoPage(page) {
  _dc.page = page;
  dcRender();
  $("#dcPane .ed-table-wrap").scrollTop = 0;
}

// ---- adding and changing an entry ----

function dcLine(code) { return _dc.lookups.types.find(line => line.code === code) || null; }

// The names on offer: the master's lines of the amount type and sub type picked, and the line an old entry has.
function dcFillReasons(keep) {
  const amountType = $("#dcAmountType").value, subType = $("#dcSubType").value, row = _dc.editing;
  const lines = dcLines().filter(line => line.active && line.amount_type === amountType && (!subType || line.sub_type === subType));
  let options = '<option value="">Pick what it is for</option>' + lines.map(line =>
    `<option value="${hrEsc(line.code)}">${hrEsc(line.name)}${line.sub_type === "Fixed" ? ` (${hrMoney(line.amount)})` : ""}</option>`).join("");
  if (row && row.reason_code && row.amount_type === amountType && !lines.some(line => line.code === row.reason_code)) {
    options += `<option value="${hrEsc(row.reason_code)}">${hrEsc(row.reason)} (as entered)</option>`;
  }
  $("#dcReason").innerHTML = options;
  if (keep && [...$("#dcReason").options].some(option => option.value === keep)) $("#dcReason").value = keep;
}

function dcTypePicked() {
  dcFillReasons($("#dcReason").value);
  dcReasonPicked();
}

// A Fixed line fills its own amount and locks it; an entry kept as it was keeps the amount it has.
function dcReasonPicked() {
  const code = $("#dcReason").value, line = dcLine(code), row = _dc.editing;
  const asEntered = !!row && code === row.reason_code;
  const fixed = line ? line.sub_type === "Fixed" : asEntered && row.sub_type === "Fixed";
  if (asEntered) $("#dcAmount").value = row.amount;
  else if (line && line.sub_type === "Fixed") $("#dcAmount").value = line.amount;
  else if ($("#dcAmount").readOnly) $("#dcAmount").value = "";
  $("#dcAmount").readOnly = fixed;
  const name = line ? line.name : asEntered ? row.reason : "";
  $("#dcAdvanceBox").classList.toggle("hidden", !DC_ADVANCES.includes(name));
}

function dcDriverFound() { return driverPicked($("#dcDriver")); }

function dcEvidenceText() {
  const row = _dc.editing, file = _dc.file;
  $("#dcEvidenceText").textContent = file ? `${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`
    : row && row.evidence ? `Kept: ${row.evidence.name}. Choose another to replace it.`
    : row && row.in_appsheet ? "This entry's photo is still in AppSheet. You can add one here." : "Nothing chosen yet.";
}

function dcOpen(id) {
  const row = id ? _dc.rows.find(found => found.id === id) : null;
  _dc.editing = row || null;
  _dc.file = null;
  $("#dcModalTitle").textContent = row ? `${dcOwn() ? row.reason : row.amount_type}: ${row.driver_name}` : dcWords().fresh;
  $("#dcDebitMonth").value = row ? row.debit_month : dcToday().slice(0, 7);
  $("#dcDate").value = row ? row.entry_at.slice(0, 10) : dcToday();
  $("#dcDate").max = dcToday();
  $("#dcBranch").value = row && _dc.lookups.branches.includes(row.branch) ? row.branch : _dc.lookups.branches[0];
  const driver = row ? _dc.lookups.drivers.find(found => found.id === row.driver_id) : null;
  driverPickSet($("#dcDriver"), driver, row ? row.driver_name : "");
  $("#dcAmountType").value = row ? row.amount_type : "Debit";
  $("#dcSubType").value = "";
  $("#dcAmount").readOnly = false;
  $("#dcAmount").value = row ? row.amount : "";
  dcFillReasons(row ? row.reason_code : "");
  dcReasonPicked();
  $("#dcAdvance").value = row ? row.advance_date : "";
  $("#dcRemarks").value = row ? row.remarks : "";
  ["#dcCamera", "#dcUpload"].forEach(input => { $(input).value = ""; });
  $("#dcPreview").classList.add("hidden");
  dcEvidenceText();
  // No Remove in the form (the user, 16 Dec 2026): Delete is on the row and the card. Cancel keeps the entry as it was.
  // A Debited, Credited or Recoverable entry opens for an admin only (the user, 16 Dec 2026): say what that means.
  $("#dcFormMessage").textContent = row && row.status !== "open"
    ? `This entry is ${dcSalaryText(row).toLowerCase()}${row.status === "settled" ? " in a submitted salary" : ""}. As an admin you can still change or remove it; the salary sheet already kept does not change.` : "";
  $("#dcModal").classList.remove("hidden");
  $("#dcDriver").focus();
}

function dcClose() {
  ["#dcModal", "#dcMasterModal"].forEach(id => $(id).classList.add("hidden"));
  _dc.editing = null;
  _dc.file = null;
  _dc.line = null;
}

// A phone photo is several MB: it is scaled down in the browser, so it is quick to send and within the limit.
// A file for a page that sends it as picked: only one over the limit is made smaller first, so a phone photo of 6 MB is taken.
async function dcFit(file) { return file.size > DC_MAX_BYTES ? dcShrink(file) : file; }
async function dcShrink(file) {
  if (!file.type.startsWith("image/")) return file;
  try {
    const image = await createImageBitmap(file);
    const scale = Math.min(1, DC_PHOTO_SIDE / Math.max(image.width, image.height));
    // A screenshot is left to the server, which keeps its letters sharp in a third of the size (Q-8).
    if (scale === 1 && file.type === "image/png" && file.size < 1024 * 1024) return file;
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(image.width * scale);
    canvas.height = Math.round(image.height * scale);
    const context = canvas.getContext("2d");
    context.fillStyle = "#fff";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(done => canvas.toBlob(done, "image/jpeg", DC_PHOTO_QUALITY));
    if (!blob || blob.size >= file.size) return file;
    return new File([blob], file.name.replace(/\.[^.]*$/, "") + ".jpg", { type: "image/jpeg" });
  } catch (error) { console.warn("Photo not shrunk; sent as it is", error); return file; }   // a photo the browser cannot draw is sent as it is
}

async function dcPicked(input) {
  const picked = input.files[0], say = text => { $("#dcFormMessage").textContent = text || ""; };
  if (!picked) return;
  const file = await dcShrink(picked);
  if (file.size > DC_MAX_BYTES) { say("The evidence must be 4 MB or smaller."); input.value = ""; return; }
  _dc.file = file;
  say("");
  dcEvidenceText();
  const preview = $("#dcPreview");
  if (preview.src) URL.revokeObjectURL(preview.src);
  preview.classList.toggle("hidden", !file.type.startsWith("image/"));
  if (file.type.startsWith("image/")) preview.src = URL.createObjectURL(file);
}

function dcFormData() {
  const row = _dc.editing, driver = dcDriverFound(), code = $("#dcReason").value, line = dcLine(code);
  if (!$("#dcDate").value) throw new Error("Enter the date.");
  // An old entry whose driver has left the master keeps the driver it has.
  const sameDriver = row && !driver && $("#dcDriver").value.trim() === row.driver_name;
  if (!driver && !sameDriver) throw new Error("Pick the driver from the list: drivers come from the driver master.");
  if (!code) throw new Error("Pick what it is for.");
  const amount = Number($("#dcAmount").value || 0);
  const cash = _dc.section === "cash";   // Cash Pending takes + and -: minus is cash owed to the driver
  if (amount < 0 && !cash) throw new Error("A minus amount is not taken. To undo a wrong entry, an admin removes it.");
  const asEntered = row && code === row.reason_code && amount === dcSigned(row);
  if (!asEntered && !(line && line.sub_type === "Fixed") && (!Number.isInteger(amount) || (cash ? amount === 0 : amount <= 0))) {
    throw new Error("Enter the amount: a whole number of rupees, more than 0.");
  }
  if (!row && !_dc.file) throw new Error("Attach the evidence: take a photo, or upload a photo or PDF.");
  return { entry_date: $("#dcDate").value, branch: $("#dcBranch").value, driver_id: driver ? driver.id : row.driver_id,
    reason_code: code, amount: Number.isInteger(amount) ? amount : 0, advance_date: $("#dcAdvance").value || null,
    debit_month: dcOwn() ? $("#dcDebitMonth").value || null : null, remarks: $("#dcRemarks").value };
}

async function dcSave() {
  const say = text => { $("#dcFormMessage").textContent = text || ""; }, row = _dc.editing;
  const form = new FormData();
  try { form.append("data", JSON.stringify(dcFormData())); } catch (error) { say(error.message); return; }
  if (_dc.file) form.append("evidence", _dc.file, _dc.file.name);
  $("#dcSaveBtn").disabled = true;
  $("#dcSaveBtn").textContent = "Saving…";
  try {
    const saved = await api(row ? dcApi(`/${row.id}`) : dcApi(), { method: row ? "PUT" : "POST", body: form });
    dcClose();
    await dcLoad();
    if (!row) dcSay(`Saved: ${saved.amount_type.toLowerCase()} of ${hrMoney(saved.amount)} against ${saved.driver_name}.`, true);
  } catch (error) { say(error.message); }
  finally { $("#dcSaveBtn").disabled = false; $("#dcSaveBtn").textContent = "Save"; }
}

async function dcRemove() {
  const row = _dc.editing;
  if (!row || !(await ask(`Remove this ${row.amount_type.toLowerCase()} of ${hrMoney(row.amount)} against ${row.driver_name}? This cannot be undone.`, { okText: "Remove", danger: true }))) return;
  try {
    await api(`${DC_API}/${row.id}`, { method: "DELETE" });
    dcClose();
    await dcLoad();
  } catch (error) { $("#dcFormMessage").textContent = error.message; }
}

// Delete from the row itself, as the phone's bin does (the user, 16 Dec 2026: the web view had no Delete outside the form).
async function dcRemoveRow(id) {
  const row = _dc.rows.find(found => found.id === id);
  if (!row || !(await ask(`Remove this ${row.amount_type.toLowerCase()} of ${hrMoney(row.amount)} against ${row.driver_name}? This cannot be undone.`, { okText: "Remove", danger: true }))) return;
  try {
    await api(`${DC_API}/${id}`, { method: "DELETE" });
    await dcLoad();
  } catch (error) { appSay(error.message, { tone: "err" }); }
}

async function dcEvidence(id, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await fetch(`${DC_API}/${id}/evidence?inline=true`, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the evidence. Refresh and try again.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); dcSay(error.message); }
  finally { button.disabled = false; }
}

// ---- the debit credit master: everyone reads it, an admin changes it ----

function dcMasterOpen() {
  if (!_dc.lookups) return;
  $("#dcMasterSub").textContent = dcOwn() ? dcWords().masterSub + (isAdmin() ? "" : " Only an admin can change this list.")
    : isAdmin() ? "What a driver can be debited or credited for. A Fixed line carries its amount; a Not Fixed one is typed on the entry. Quality incentive Yes: a debit under the line costs the driver that month's quality incentive."
    : "What a driver can be debited or credited for. Only an admin can change this list.";
  $("#dcMasterAdd").classList.toggle("hidden", !isAdmin());
  $("#dcMasterMessage").textContent = "";
  dcMasterForm(false);
  dcMasterRender();
  $("#dcMasterModal").classList.remove("hidden");
}

function dcMasterRender() {
  $("#dcMasterRows").innerHTML = dcLines().map(line => `<tr class="${line.active ? "" : "dc-off"}">
    <td>${hrEsc(line.code)}</td><td>${hrEsc(line.amount_type)}</td><td>${hrEsc(line.sub_type)}</td><td><b>${hrEsc(line.name)}</b></td>
    <td class="num">${line.amount == null ? '<span class="ch-no">Typed</span>' : hrMoney(line.amount)}</td>
    <td>${line.amount_type !== "Debit" ? "–" : line.affects_quality ? "<b>Yes</b>" : "No"}</td>
    <td>${line.active ? "Yes" : '<span class="ch-no">No</span>'}</td>
    <td>${isAdmin() ? `<button type="button" class="btn secondary xs" onclick="dcMasterEdit(this.dataset.code)" data-code="${hrEsc(line.code)}" aria-label="Edit ${hrEsc(line.name)}">Edit</button>` : ""}</td>
  </tr>`).join("");
}

function dcMasterForm(open) {
  $("#dcMasterForm").classList.toggle("hidden", !open);
  $("#dcMasterSave").classList.toggle("hidden", !open);
}

function dcMasterSubPicked() {
  const fixed = $("#dcmSubType").value === "Fixed";
  $("#dcmAmount").disabled = !fixed;
  if (!fixed) $("#dcmAmount").value = "";
}

function dcMasterEdit(code) {
  const line = code ? dcLine(code) : null;
  _dc.line = line;
  $("#dcMasterLegend").textContent = line ? `Line ${line.code}` : "New line";
  $("#dcmAmountType").value = line ? line.amount_type : "Debit";
  $("#dcmSubType").value = line ? line.sub_type : "Fixed";
  $("#dcmName").value = line ? line.name : "";
  $("#dcmAmount").value = line && line.amount != null ? line.amount : "";
  $("#dcmActive").value = !line || line.active ? "yes" : "no";
  $("#dcmQuality").value = line ? (line.affects_quality ? "yes" : "no") : "yes";
  dcMasterSubPicked();
  $("#dcMasterMessage").textContent = "";
  dcMasterForm(true);
  $("#dcmName").focus();
}

async function dcMasterSave() {
  const say = text => { $("#dcMasterMessage").textContent = text || ""; }, line = _dc.line;
  const fixed = $("#dcmSubType").value === "Fixed", amount = Number($("#dcmAmount").value || 0);
  if ($("#dcmName").value.trim().length < 2) { say("Enter the name."); return; }
  if (fixed && (!Number.isInteger(amount) || amount <= 0)) { say("A Fixed line needs its amount: a whole number of rupees."); return; }
  const body = { amount_type: $("#dcmAmountType").value, sub_type: $("#dcmSubType").value, name: $("#dcmName").value,
    amount: fixed ? amount : null, active: $("#dcmActive").value === "yes",
    affects_quality: $("#dcmAmountType").value === "Debit" && $("#dcmQuality").value === "yes", section: _dc.section };
  $("#dcMasterSave").disabled = true;
  try {
    const saved = await api(line ? `${DC_API}/types/${encodeURIComponent(line.code)}` : `${DC_API}/types`,
      { method: line ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    _dc.lookups.types = saved.types;
    _dc.line = null;
    dcMasterForm(false);
    dcMasterRender();
  } catch (error) { say(error.message); }
  finally { $("#dcMasterSave").disabled = false; }
}

function dcListen() {
  // A message about what was wrong goes as soon as the form is being corrected.
  $("#dcModal").addEventListener("input", () => { $("#dcFormMessage").textContent = ""; });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && ["#dcModal", "#dcMasterModal"].some(id => !$(id).classList.contains("hidden"))) dcClose();
  });
}
