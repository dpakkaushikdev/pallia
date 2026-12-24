// EEE-Taxi MIS: the corporate trip log. Dispatchers book trips (open), closers fill in
// fare, drop time and kms (closed). Uses $, $$, api, rcEsc, rcModal from index.html.
// Uber and Rapido are in it too, with one row for a driver's whole day: Trip Fare is the day's
// earnings, the driver's cash is in Cash to be Collected, and the last column (No of Trips) is filled for them only.

// [key, label, kind]; kind is date, time, num, wide, company, auto, driverpick (the Driver Name list with photos), or list:<datalist id>.
const MIS_SECTIONS = [
  ["dispatch", "Booking", [["date", "Date (pick-up date) *", "date"], ["company_name", "Company Name *", "company"], ["company_other", "Client name (for Others) *"], ["route_no", "DS no/Route No *"], ["dispatcher_name", "Dispatcher Name *", "locked"], ["guest_name", "Guest Name *", "wide"], ["guard_route", "Guard route (adds the guard's fare)", "check"]]],
  ["dispatch", "Driver and cab", [["hired", "Cab and driver from *", "hired"], ["driver_name", "Driver Name *", "driverpick"], ["driver_id", "Driver ID (Truein) *", "list:misDriverIds"], ["driver_contact", "Driver Cont No *", "phone"], ["cab_no", "Cab No *", "list:misCabs"], ["vehicle_model", "Model Name *", "vehmodel"]]],
  ["dispatch", "Route", [["pickup_address", "Pickup Address *", "wide"], ["pickup_zone", "Pickup Zone *", "list:misZones"], ["pickup_time", "Pick up Time *", "time"], ["drop_location", "Drop Location *", "wide"], ["drop_zone", "Drop Zone *", "list:misZones"], ["dalmia_location", "Dalmia location (the end that is not the Airport)", "dalmialoc"]]],
  ["closing", "Timing and distance", [["hub_out", "Hub Out", "list:misHubs"], ["drop_time", "Drop Time *", "time"], ["trip_end_date", "Trip End Date *", "date"], ["trip_duration", "Trip Duration", "auto"], ["driver_hours", "Driver Hours *", "num"], ["no_of_trips", "No of Trips (rides in the day)", "num"], ["tracker_km", "Odometer and km from the cab's tracker", "tracker"], ["start_odometer", "Start Odometer", "num"], ["end_odometer", "End Odometer", "num"], ["total_kms", "Total kms *", "num"], ["dead_run_kms", "Dead Run Kms (* for Decathlon)", "num"], ["hub_in", "Hub In", "list:misHubIns"]]],
  ["closing", "Charges", [["trip_type", "Trip Type", "triptype"], ["package", "Package (name or base price)", "list:misPackages"], ["extra_km_charges", "Km/Extra/Km Charges", "num"], ["extra_time_charges", "Time Extra/Time Charges", "num"], ["night_charge", "Night Charge 11pm to 5am", "num"], ["trip_fare", "Trip Fare *", "num"], ["gst", "GST", "num"], ["mcd", "MCD", "num"], ["parking", "Parking", "num"], ["toll", "Toll", "num"], ["total_trip_fare", "Total Trip Fare", "auto"], ["cash_to_receive", "Cash to be Collected", "num"], ["mmt_base_cost", "MMT Base Cost", "num"], ["mmt_prepaid_amount", "MMT Prepaid Amt", "num"]]],
  ["closing", "Wrap-up", [["remarks", "Remarks", "wide list:misRemarks"], ["duty_closed_by", "Duty closed by"], ["b2c_payment_status", "B2C payment Status", "list:misPayments"]]],
];
// Every column of the team's month sheet, in the sheet's order (Full sheet layout).
const MIS_SHEET = [["date", "Date", "date"], ["dispatcher_name", "Dispatcher Name"], ["driver_id", "Driver ID"], ["driver_name", "Driver Name"], ["driver_contact", "Driver Cont No"], ["cab_no", "Cab No"], ["route_no", "DS no/Route No"], ["company_name", "Company Name"], ["guest_name", "Guest Name", "long"], ["pickup_address", "Pickup Address", "long"], ["pickup_zone", "Pickup Zone"], ["pickup_time", "Pick up Time"], ["drop_location", "Drop Location", "long"], ["drop_zone", "Drop Zone"], ["drop_time", "Drop Time"], ["trip_end_date", "Trip End Date", "date"], ["trip_duration", "Trip Duration"], ["hub_out", "Hub Out"], ["hub_in", "Hub In"], ["start_odometer", "Start Odometer", "num"], ["end_odometer", "End Odometer", "num"], ["total_kms", "Total kms", "num"], ["dead_run_kms", "Dead Run Kms", "num"], ["package", "Package"], ["extra_km_charges", "Km/Extra/Km Charges", "num"], ["extra_time_charges", "Time Extra/Time Charges", "num"], ["night_charge", "Night Charge 11pm to 5am", "num"], ["trip_fare", "Trip Fare", "num"], ["gst", "GST", "num"], ["mcd", "MCD", "num"], ["parking", "Parking", "num"], ["toll", "Toll", "num"], ["total_trip_fare", "Total Trip Fare", "num"], ["driver_hours", "Driver Hours", "num"], ["cash_to_receive", "Cash to be Collected", "num"], ["remarks", "Remarks", "long"], ["mmt_base_cost", "MMT Base Cost", "num"], ["mmt_prepaid_amount", "MMT Peripaid Amt", "num"], ["duty_closed_by", "Duty closed by"], ["b2c_payment_status", "B2C payment Status"], ["no_of_trips", "No of Trips", "num"]];
// Uber and Rapido: a row is a driver's whole day on the platform. These are the only fields such a row has;
// the last two are shown for them alone.
const MIS_PLATFORMS = ["Uber", "Rapido"];
const MIS_PLATFORM_KEYS = ["date", "company_name", "dispatcher_name", "driver_name", "driver_id", "driver_contact", "cab_no", "driver_hours", "no_of_trips", "trip_fare", "total_trip_fare", "cash_to_receive", "remarks", "duty_closed_by"];
const MIS_PLATFORM_ONLY = ["no_of_trips"];
// Docs to file: the closed EY and PWC trips whose invoice documents are not all filed (the user, 23 Dec 2026:
// "show count of doc incomplete trip next to pipeline").
const MIS_VIEWS = [["all", "All"], ["open", "Open"], ["closed", "Closed"], ["fix", "Needs fixing"], ["pipeline", "Pipeline"], ["docs", "Docs to file"]];
const MIS_VIEW_TITLES = { docs: "Closed EY and PWC trips in these dates whose invoice documents are not all filed" };
// [endpoint, button, button text, client] for each client file the page can read.
const MIS_UPLOADS = { mmt: ["/upload-mmt", "MMT"], mongodb: ["/upload-mongodb", "MongoDB"] };
const MIS_GROUPS = [["company_name", "Client"], ["date", "Date"], ["dispatcher_name", "Dispatcher"], ["driver_name", "Driver"], ["cab_no", "Cab"], ["pickup_zone", "Pickup zone"]];
const MIS_FARE_PARTS = ["package", "extra_km_charges", "extra_time_charges", "night_charge"];
const MIS_TOTAL_PARTS = ["trip_fare", "gst", "mcd", "parking", "toll"];
// Every one of these is needed to open a trip from the New trip form (the user, 8 Dec 2026); Uber and Rapido have their own
// short form, and a hired driver has no Truein ID. The server checks the same (BOOKING_KEYS).
const MIS_BOOKING = [["date", "Date"], ["company_name", "Company Name"], ["route_no", "DS no/Route No"], ["dispatcher_name", "Dispatcher Name"],
  ["guest_name", "Guest Name"], ["driver_name", "Driver Name"], ["driver_id", "Driver ID"], ["driver_contact", "Driver Cont No"], ["cab_no", "Cab No"],
  ["pickup_address", "Pickup Address"], ["pickup_zone", "Pickup Zone"], ["pickup_time", "Pick up Time"], ["drop_location", "Drop Location"], ["drop_zone", "Drop Zone"]];
// The cab and driver: a pipeline booking may be saved without them and given them later (CREW_KEYS on the server).
const MIS_CREW = ["driver_name", "driver_id", "driver_contact", "cab_no"];
// From this trip date on a duty also needs Trip End Date to close, and a Decathlon duty Dead Run Kms (CLOSING_RULES_FROM on the server).
const MIS_DEAD_RUN = { client: "Decathlon", from: "2026-12-08" };
const MIS_CAPGEMINI = "Capgemini";
// PWC and EY trips are priced from their rate cards (Masters) by the invoice code, through /quote (the user, 8 Dec 2026);
// Dalmia from its own card the same way (10 Dec 2026), by the cab's Model Name and, on an airport transfer, its location.
// Decathlon from its own card (10 Dec 2026): Km to Km, Airport Transfer and Rental, by Sedan or SUV.
const MIS_DALMIA = "Dalmia", MIS_DECATHLON = "Decathlon";
const MIS_RATE_CLIENTS = ["PWC", "EY", MIS_DALMIA, MIS_DECATHLON];
// The clients whose card is priced by the cab's Model Name: an own cab's comes from the vehicle master's make.
const MIS_MODEL_CLIENTS = [MIS_DALMIA, MIS_DECATHLON];
const MIS_QUOTE_PARTS = ["extra_km_charges", "extra_time_charges", "night_charge"];
const MIS_DISPATCH_KEYS = MIS_SECTIONS.filter(s => s[0] === "dispatch").flatMap(s => s[2].map(f => f[0]));
// Kept for "Save & add another": the next booking is usually the same day and client.
const MIS_KEEP = ["date", "company_name", "dispatcher_name", "drop_location", "drop_zone"];
const MIS_PAGE_SIZES = [50, 100, 200];
const MIS_MONTHS = MONTHS_LONG;   // util.js
// Nothing is read from the server while the dates, clients, column filters or search are still being chosen (the user,
// 17 and 23 Dec 2026): a change lights Get data, and one press sends everything chosen together. What the table
// shows is `_mis.asked`, a snapshot taken at that press; the boxes and the ticks are what is chosen.
const MIS_CALENDAR_ICON = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>';

// trips is one page of the chosen tab; sum is the counts and totals of the dates on screen.
let _mis = { trips: [], total: 0, sum: {}, groups: [], lookups: null, selected: new Set(), started: false, from: "", to: "",
  view: "all", layout: "desk", summary: false, groupBy: "company_name", page: 1, pageSize: MIS_PAGE_SIZES[0], dashYear: "", dashMonth: "",
  filters: {}, sort: null, asked: { filters: {}, sort: null, search: "" } };

// Excel-like filter and sort on every column (the user, 10 Dec 2026), done by the server since the list comes a
// page at a time. Desk columns, in the order of the desk table; the sheet's are its own columns.
// key is the column the server filters by; the location columns filter by their zone.
// One status on the row, in the pinned column on the far right beside Close duty (the user, 18 Dec 2026): the desk
// has 18 columns and scrolls sideways, so a Status column among them was never on screen. MIS_STATUS_COL is that
// column; it is not in MIS_DESK_COLS, which are the ones that scroll.
const MIS_STATUS_COL = { key: "status", name: "Status" };
const MIS_DESK_COLS = [
  { key: "date", name: "Date", dates: true, text: misDay }, { key: "pickup_time", name: "Time" },
  { key: "driver_name", name: "Driver name / ID", head: "Driver name / ID" },
  { key: "department", name: "Department" }, { key: "cab_no", name: "Cab No" }, { key: "route_no", name: "DS no/Route No" },
  { key: "company_name", name: "Company" }, { key: "guest_name", name: "Client name" },
  { key: "pickup_zone", name: "Pickup zone", head: "Pickup location" }, { key: "drop_zone", name: "Drop zone", head: "Drop location" },
  { key: "drop_time", name: "Drop" },
  { key: "total_kms", name: "Kms", number: true }, { key: "fare", name: "Fare", number: true, money: true }, { key: "check", name: "Check" },
  // What the invoice expects against what is filed, "4/5"; a summary, so no filter arrow (plain).
  { key: "docs", name: "Documents", plain: true },
];
const MIS_SHEET_COLS = [{ key: "status", name: "Status" },
  ...MIS_SHEET.map(([key, name, kind]) => ({ key, name, number: kind === "num", dates: kind === "date", text: kind === "date" ? misDmy : undefined })),
  { key: "check", name: "Check" }, { key: "docs", name: "Documents", plain: true }];
// The server's refusal when the same client, route, date and pick-up time are already on another trip
// (DUPLICATE in app/api/eee_taxi_mis.py). On an edit the page offers to save it anyway.
const MIS_DUPLICATE = "Another trip is already entered";
function misAskAnyway(message) {
  return new Promise(resolve => rcModal({
    title: "Save anyway?", sub: message + " Save this one as well only if the two are really different trips.",
    okText: "Save anyway", onOk: () => resolve(true), onCancel: () => resolve(false),
  }));
}

// ── small helpers ──
function misMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function misIso(d) { return istDate(d); }
function misIstToday() { return istToday(); }
function misShift(iso, days) { return shiftDay(iso, days); }
function misDmy(iso) { return dmyText(iso); }
function misDay(iso) { return iso ? dayWeek(iso) : ""; }
function misNum(v) { const n = Number(v); return Number.isFinite(n) ? n : 0; }
function misCount(n) { return fmtNum(Math.round(misNum(n))); }
function misMoney(n) { return fmtMoney(misNum(n)); }
function misPlural(n, word) { return `${n} ${word}${n === 1 ? "" : "s"}`; }
function misDigits(s) { return (s || "").replace(/\D/g, "").slice(-10); }
function misTrim(n) { return String(Math.round(n * 100) / 100); }
function misStore(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key) || "";
    localStorage.setItem(key, value);
  } catch (error) { console.warn("MIS preferences not kept (a private window?)", error); }
  return "";
}
// "5/11/26", "05-11-2026" and "05112026" as "2026-11-05"; "" stays "" (no date); anything else is null.
function misParseDmy(value) {
  const raw = value.trim();
  if (!raw) return "";
  const parts = raw.match(/^(\d{1,2})[\/.\- ](\d{1,2})[\/.\- ](\d{2}|\d{4})$/) || raw.match(/^(\d{2})(\d{2})(\d{4})$/);
  if (!parts) return null;
  const day = Number(parts[1]), month = Number(parts[2]), year = Number(parts[3].length === 2 ? "20" + parts[3] : parts[3]);
  const date = new Date(Date.UTC(year, month - 1, day));
  const real = date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  return real ? date.toISOString().slice(0, 10) : null;
}
// A browser's own date box shows MM/DD/YYYY when the browser is set to US English. So each date
// gets a typed DD/MM/YYYY box in front; the browser's box stays behind it, holding the value
// (YYYY-MM-DD) and supplying the calendar.
function misWrapDate(input) {
  const box = document.createElement("span"), text = document.createElement("input"), button = document.createElement("button");
  box.className = "mis-date";
  input.replaceWith(box);
  Object.assign(text, { type: "text", className: "mis-date-text", maxLength: 10, placeholder: "DD/MM/YYYY", autocomplete: "off", inputMode: "numeric", value: misDmy(input.value) });
  text.setAttribute("aria-label", (input.getAttribute("aria-label") || "Date") + ", day/month/year");
  Object.assign(button, { type: "button", className: "mis-date-btn", tabIndex: -1, innerHTML: MIS_CALENDAR_ICON });
  button.setAttribute("aria-label", "Open calendar");
  input.tabIndex = -1;
  input.setAttribute("aria-hidden", "true");
  box.append(text, button, input);
  button.addEventListener("click", () => { try { input.showPicker(); } catch (_) { text.focus(); } });
  input.addEventListener("change", () => { text.value = misDmy(input.value); text.classList.remove("bad"); });
  text.addEventListener("change", () => {
    const iso = misParseDmy(text.value);
    text.classList.toggle("bad", iso === null);
    if (iso === null) return;
    text.value = misDmy(iso);
    if (iso === input.value) return;
    input.value = iso;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
}
// After the page itself changes a date (Today, the arrows, an upload), show it in the typed box.
// The box being typed in is left alone, unless the page has just changed that date itself (all).
function misSyncDates(root, all = false) {
  root.querySelectorAll(".mis-date").forEach(box => {
    const text = box.querySelector(".mis-date-text");
    if (!all && document.activeElement === text) return;
    text.value = misDmy(box.querySelector('input[type="date"]').value);
    text.classList.remove("bad");
  });
}
// Whoever is signed in (the user, 10 Dec 2026: the dispatcher is the user who creates the trip); the e-mail only for
// an account with no full name on the Users page.
function misAccountName() { return ((currentUser && currentUser.full_name) || "").trim(); }
function misMe() { return misAccountName() || (currentUser && currentUser.email) || ""; }

// ── loading ──
async function misInit() {
  const first = !_mis.started, wanted = _mis.openFor;
  _mis.openFor = null;
  if (first) {
    _mis.started = true;
    try { Object.assign(_mis, JSON.parse(misStore("misPrefs") || "{}")); } catch (error) { console.warn("Bad saved MIS preferences ignored", error); }
    if (!MIS_PAGE_SIZES.includes(_mis.pageSize)) _mis.pageSize = MIS_PAGE_SIZES[0];
    // A column filter or sort changes what is chosen and redraws the page as it is; the server is asked on Get data.
    filterTable({ name: "mis", state: _mis, columns: [...MIS_DESK_COLS, ...MIS_SHEET_COLS], searched: () => [], render: misRender,
      head: "#misHead", clear: "#misClearFilters", search: "#misSearch", ready: () => true, loadValues: misColumnValues });
    filterListen();
    // The dashboard opens on the month we are in.
    const today = misIstToday();
    _mis.dashYear = today.slice(0, 4);
    _mis.dashMonth = String(Number(today.slice(5, 7)));
    $("#misDashMonth").innerHTML = '<option value="">All months</option>' + MIS_MONTHS.map((month, i) => `<option value="${i + 1}">${month}</option>`).join("");
    misUseDates(today, today);
    [$("#misFrom"), $("#misTo")].forEach(misWrapDate);
    // Enter in a date box or the search box is the same as pressing Get data (keyup: the box has taken the typed text by then).
    $("#misFrom").closest(".mis-dates").addEventListener("keyup", event => { if (event.key === "Enter" && event.target.classList.contains("mis-date-text")) misGetData(); });
    $("#misSearch").addEventListener("keyup", event => { if (event.key === "Enter") misGetData(); });
    $("#misRows").addEventListener("click", misRowClick);
    $("#misSummaryBody").addEventListener("click", misSummaryClick);
    document.addEventListener("keydown", misShortcut);
  }
  $$("#pane-eee-mis .mis-add").forEach(button => button.classList.toggle("hidden", !eeeCan("mis.trips", "a")));
  _mis.have = {};   // both tabs are read afresh when the page is opened again
  if (wanted) misWant(wanted);
  // The desk opens on the trips; whoever only reads the MIS opens on the Overview. The tab last open is kept.
  const tab = wanted ? "trips" : ["overview", "trips"].includes(_mis.tab) ? _mis.tab : eeeCan("mis.trips", "a") ? "trips" : "overview";
  if (first) pgTabs({ key: "mis", nav: "#misTabs", start: tab, views: { overview: "#misOverview", trips: "#misTrips" },
    labels: { overview: "Overview", trips: "Trips" }, on: misTab });
  else if (tab !== _mis.tab) pgTab("mis", tab);
  else misLoadTab();
  await misLoadLookups();
}
// The two tabs (24 Dec 2026, Q-10). Each reads its own figures and only while it is on screen: opening the page, or
// booking a trip, used to add up the whole month's dashboard as well, which nobody booking a trip was looking at.
function misTab(view) {
  _mis.tab = view;
  misSavePrefs();
  misShowSub();
  if (!_mis.have[view]) misLoadTab();
}
function misLoadTab() { return _mis.tab === "overview" ? misLoadDash() : misLoad(); }
function misToTrips() { pgTab("mis", "trips"); }
// The line under the title: the days or the month whose figures are on screen.
function misShowSub() {
  $("#misSub").textContent = _mis.tab === "overview" ? misDashLabel() : (misDatesPending() ? "Showing " : "") + misRangeLabel();
}
function misNew() { misToTrips(); misOpenForm(); }
// The menu's uploads, download and layouts are all about the trips, so they open that tab.
function misMenuPick(act) { pgMenu("misMenu"); misToTrips(); act(); }
// A client's card on the Masters page or a Top clients row on the home: that client's trips, all of them, in the
// dates the card counted. The click is the asking. (From 23 to 24 Dec 2026 it only ticked the client and showed all.)
function misOpenFor(client, from, to) {
  _mis.openFor = { client, from, to };
  shellOpen("mis.trips");
}
function misWant({ client, from, to }) {
  Object.assign(_mis, { filters: { company_name: new Set([client]) }, sort: null, view: "all", page: 1 });
  $("#misSearch").value = "";
  if (from && to) misUseDates(from, to);
  misAsk();
}
function misSavePrefs() {
  misStore("misPrefs", JSON.stringify({ tab: _mis.tab, layout: _mis.layout, summary: _mis.summary, groupBy: _mis.groupBy, pageSize: _mis.pageSize }));
}
function misOptions(sel, values) {
  $(sel).innerHTML = [...new Set(values.map(v => (v || "").trim()).filter(Boolean))].slice(0, 400).map(v => `<option value="${rcEsc(v)}">`).join("");
}
// A page is 50 trips, so the suggestions in the form build up from every page viewed.
function misRemember(sel, values) { misOptions(sel, [...values, ...[...$(sel).options].map(o => o.value)]); }
async function misLoadLookups() {
  try {
    _mis.lookups = await api("/api/eee-taxi/mis/lookups");
    const mine = ((document.querySelector('script[src*="eee_mis.js"]') || {}).src || "").match(/v=([\w-]+)/);
    $("#misStale").classList.toggle("hidden", !(mine && _mis.lookups.page_version && mine[1] !== _mis.lookups.page_version));
    $("#misDriverIds").innerHTML = _mis.lookups.drivers.filter(d => d.truein_id).map(d => `<option value="${rcEsc(d.truein_id)}">${rcEsc(d.name)}</option>`).join("");
    // The Driver Name list is drawn by misDriverPick from _mis.lookups.drivers, with each driver's photo.
    // Zones come from the fixed list only: the old sheets hold mistyped zones such as "8/80".
    _mis.zoneListFor = null;   // the zone list is set again for the client of the form that is open
    misOptions("#misZones", _mis.lookups.zones);
    misOptions("#misCabs", _mis.lookups.cabs);
    misOptions("#misDecathlonStores", (_mis.lookups.decathlon || {}).stores || []);
    misClientMenuRender();
  } catch (error) { misMessage("Could not load the driver and vehicle masters: " + error.message, false, () => misLoadLookups()); }
}
// What is chosen on the page -- the column filters (the Client ticks among them), the sort and the search box -- in
// the shape the server takes, so that what the table shows and what is chosen can be compared.
function misChosen() {
  return { filters: Object.fromEntries(Object.entries(_mis.filters).map(([key, values]) => [key, [...values].sort()])),
           sort: _mis.sort ? { key: _mis.sort.key, dir: _mis.sort.dir } : null, search: $("#misSearch").value.trim() };
}
// Get data takes a snapshot of what is chosen: from then on it is what the table, the summary and the download show.
function misAsk() { _mis.asked = misChosen(); }
function misFiltersPending() { return JSON.stringify(misChosen()) !== JSON.stringify(_mis.asked); }
// The one client asked for, for the server's `company` (one ticked); "" with none or several.
function misAskedClient() { const names = _mis.asked.filters.company_name || []; return names.length === 1 ? names[0] : ""; }
// Dates, clients, column filters and search text as last asked for with Get data: what every tab, the summary and
// the Excel download share. Never what is typed or ticked and not yet asked for.
function misQuery() {
  const params = new URLSearchParams(), asked = _mis.asked;
  [["date_from", _mis.from], ["date_to", _mis.to], ["company", misAskedClient()]].forEach(([key, value]) => { if (value) params.set(key, value); });
  if (asked.search) params.set("q", asked.search);
  if (Object.keys(asked.filters).length) params.set("filters", JSON.stringify(asked.filters));
  if (asked.sort) { params.set("sort", asked.sort.key); params.set("sort_dir", asked.sort.dir); }
  return params;
}
// Reads one page of the chosen tab. The server does the filtering, so a month is never loaded whole.
async function misLoad() {
  // A slow reply to an earlier request must not replace a newer one.
  const request = _mis.loadSeq = (_mis.loadSeq || 0) + 1;
  misBusy(true);
  try {
    const params = misQuery();
    params.set("view", _mis.view);
    params.set("page", _mis.page);
    params.set("page_size", _mis.pageSize);
    const data = await api("/api/eee-taxi/mis?" + params);
    if (request !== _mis.loadSeq) return;
    const pages = Math.max(1, Math.ceil(data.total / _mis.pageSize));
    // The last trip of the last page was deleted or closed: show the page that is left.
    if (_mis.page > pages) { _mis.page = pages; await misLoad(); return; }
    Object.assign(_mis, { trips: data.trips, total: data.total, sum: data.summary });
    _mis.have.trips = true;
    misBinCount(data.bin_waiting);      // the bin's number rides with the list, so it is never stale
    const t = data.trips;
    misRemember("#misPackages", ["City to Airport", "Airport to City", ...t.map(x => x.package)]);
    misRemember("#misDispatchers", [misMe(), ...t.map(x => x.dispatcher_name)]);
    misRemember("#misHubs", ["Vasant Kunj", "Mall Of India", "Select City", "Decathlon", "Huda City Center", ...t.map(x => x.hub_out)]);
    misRemember("#misHubIns", ["20km hub to hub", ...t.map(x => x.hub_in)]);
    misRender();
    if (_mis.summary) misLoadSummary();
  } catch (error) { misMessage("Could not load the trips: " + error.message, false, () => misLoad()); }
  finally { if (request === _mis.loadSeq) misBusy(false); }
}
// Shows the driving cab over the table and fades the old numbers until the new ones are in.
function misBusy(on) {
  $("#pane-eee-mis").classList.toggle("mis-loading", on);
  $("#misTableBox").setAttribute("aria-busy", on ? "true" : "false");
  $("#misLoaderText").textContent = on ? "Getting trips…" : "";
}
// The latest open duty of the dates, client and search chosen, wherever in the pages it is.
async function misNextOpen() {
  if (!_mis.sum.open) return null;
  const params = misQuery();
  params.set("view", "open");
  params.set("page_size", 1);
  try { return (await api("/api/eee-taxi/mis?" + params)).trips[0] || null; }
  catch (error) { console.warn("Could not read the open trip", error); return null; }
}
// A changed filter starts again from the first page.
function misRefilter() { _mis.page = 1; return misLoad(); }
// After trips are added, changed or deleted: the tab on screen now, the other when it is next opened.
function misReload() { _mis.have = {}; return misLoadTab(); }

// ── dashboard: totals of the year and month chosen ──
// A changed Year or Month lights the dashboard's own Get data; nothing is added up until it is pressed.
function misDashPending() { return $("#misDashYear").value !== _mis.dashYear || $("#misDashMonth").value !== _mis.dashMonth; }
function misDashShow() {
  const pending = misDashPending();
  $("#misDashGet").classList.toggle("secondary", !pending);
  $("#misDashGet").title = pending ? "The year or month was changed. Press to add up the new period." : "Add up these figures again";
}
function misDashGet() {
  _mis.dashYear = $("#misDashYear").value;
  _mis.dashMonth = $("#misDashMonth").value;
  misDashShow();
  return misLoadDash();
}
function misDashLabel() {
  const month = _mis.dashMonth ? MIS_MONTHS[_mis.dashMonth - 1] : "";
  if (month) return _mis.dashYear ? `${month} ${_mis.dashYear}` : `Every ${month}`;
  return _mis.dashYear ? `Year ${_mis.dashYear}` : "All trips so far";
}
// Uber's or Rapido's trips. No of Trips is not a required field (the user, 3 Dec 2026): a day without one adds
// nothing to the count and is not pointed out.
function misPlatformTrips(p) {
  return {
    count: misCount(p.trips),
    line: p.trips ? `${misCount(p.trips)} trips` : "",
    note: p.entries ? `From ${misCount(p.entries)} driver-days` : "Nothing entered for these dates",
  };
}
function misDashCards(d) {
  const none = { earnings: 0, trips: 0, entries: 0, no_trip_count: 0 };
  const uber = d.uber || none, rapido = d.rapido || none;
  const uberTrips = misPlatformTrips(uber), rapidoTrips = misPlatformTrips(rapido);
  const allTrips = misCount(d.trips + uber.trips + rapido.trips);
  // A fixed monthly contract (Tata Play ETS) is corporate revenue that is no trip, so it has a card of
  // its own (the user, 22 Dec 2026: "dont mix tata-play on same card need separate card for tata play").
  // The month in progress is counted by its days, which is what the card's line says.
  const contracts = (d.contracts || []).filter(one => one.months);
  const fixed = contracts.reduce((sum, one) => sum + one.revenue, 0);
  const fixedBilled = contracts.reduce((sum, one) => sum + one.billing, 0);
  const perKm = d.total_kms ? "₹" + (d.trip_fare / d.total_kms).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "–";
  const top = [
    ["lead", "Total trips", allTrips, "", `Corp ${misCount(d.trips)} · Uber ${uberTrips.count} · Rapido ${rapidoTrips.count}`],
    ["fare", "Corp revenue", misMoney(d.trip_fare), `${misCount(d.trips)} trips`,
      `${misCount(d.closed)} closed · ${misCount(d.open)} open` + (d.pipeline ? ` · ${misCount(d.pipeline)} pipeline` : "")],
  ];
  contracts.forEach(one => top.push(["tata", one.name, misMoney(one.revenue), misContractLine(one),
                                     `${misMoney(one.monthly)} a month`]));
  top.push(["uber", "Uber", misMoney(uber.earnings), uberTrips.line, uberTrips.note],
           ["rapido", "Rapido", misMoney(rapido.earnings), rapidoTrips.line, rapidoTrips.note],
           ["total", "Total revenue", misMoney(d.trip_fare + fixed + uber.earnings + rapido.earnings),
            `${allTrips} trips`, contracts.length ? "Corp + Tata Play + Uber + Rapido" : "Corp + Uber + Rapido"]);
  const rest = [
    ["km", "Corp kms", misCount(d.total_kms), "", d.closed ? `${misCount(d.total_kms / d.closed)} km a closed trip` : "No closed trips yet"],
    ["rate", "Corp fare per km", perKm, "", "Corp trips"],
    ["avg", "Average corp fare", d.closed ? misMoney(d.trip_fare / d.closed) : "–", "", "A closed corp trip"],
    ["billed", "Corp billing", misMoney(d.total_trip_fare + fixedBilled), "", "With GST, MCD, parking and toll"],
  ];
  // Two rows, each sharing its width between whatever it holds: the top row grows a card when a
  // contract runs in the period, and a flex row needs no column count to stay even (a grid would --
  // and `repeat(var(--n), ...)` is not valid CSS, which is how that was found out).
  const card = ([tone, label, value, line, note]) =>
    `<div class="mis-card ${tone}"><span>${rcEsc(label)}</span><b>${value}</b>${line ? `<em>${line}</em>` : ""}<small>${note}</small></div>`;
  return `<div class="mis-row">${top.map(one => card([one[0] + " top", ...one.slice(1)])).join("")}</div>`
    + `<div class="mis-row">${rest.map(card).join("")}</div>`;
}
// "22 of 31 days" while the month runs, "3 months" over a longer stretch, nothing for one whole month.
function misContractLine(one) {
  if (one.days && one.days_in_month && one.months < 1.001) return `${one.days} of ${one.days_in_month} days`;
  if (one.months > 1.001) return `${Math.round(one.months * 10) / 10} months`;
  return "Full month";
}
async function misLoadDash() {
  const request = _mis.dashSeq = (_mis.dashSeq || 0) + 1;
  misShowSub();
  $("#misCards").classList.add("loading");
  if (!$("#misCards").children.length) $("#misCards").innerHTML = '<div class="mis-row"><div class="mis-card lead"><span>Total trips</span><b>…</b><small>Adding up</small></div></div>';
  try {
    const params = new URLSearchParams();
    if (_mis.dashYear) params.set("year", _mis.dashYear);
    if (_mis.dashMonth) params.set("month", _mis.dashMonth);
    const data = await api("/api/eee-taxi/mis/dashboard?" + params);
    if (request !== _mis.dashSeq) return;
    const years = [...new Set([...data.years, Number(_mis.dashYear)].filter(Boolean))].sort((a, b) => b - a);
    $("#misDashYear").innerHTML = '<option value="">All years</option>' + years.map(year => `<option>${year}</option>`).join("");
    $("#misDashYear").value = _mis.dashYear;
    $("#misDashMonth").value = _mis.dashMonth;
    misDashShow();
    $("#misCards").innerHTML = misDashCards(data);
    _mis.have.overview = true;
  } catch (error) { misMessage("Could not load the dashboard numbers: " + error.message, false, () => misLoadDash()); }
  finally { if (request === _mis.dashSeq) $("#misCards").classList.remove("loading"); }
}

// ── date range ──
// The dates on screen (_mis.from, _mis.to) change only here; the boxes can hold dates not asked for yet.
function misUseDates(from, to) {
  $("#misFrom").value = _mis.from = from;
  $("#misTo").value = _mis.to = to;
  // The boxes the user reads are the text overlays (misWrapDate), which only a typed change kept in step:
  // a chip or an arrow moved the hidden date and left yesterday's text on screen (found 21 Dec 2026).
  misSyncDates($("#misFrom").closest(".mis-dates"), true);
}
// A chip, an arrow or a summary date is itself the deliberate press: it asks at once, with whatever else is chosen.
function misSetRange(from, to) { misUseDates(from, to); misAsk(); misShowDates(); misRefilter(); }
function misDatesPending() { return $("#misFrom").value !== _mis.from || $("#misTo").value !== _mis.to; }
// Says which dates the table is showing, and lights up Get data when the boxes hold other dates, or a client, a
// column filter, a sort or a search is chosen that the table does not show yet.
function misShowDates() {
  const dates = misDatesPending(), filters = misFiltersPending(), pending = dates || filters;
  misMarkPresets();
  misShowSub();
  $("#misGet").classList.toggle("secondary", !pending);
  $("#misGet").title = pending
    ? `The ${[dates ? "dates" : "", filters ? "filters" : ""].filter(Boolean).join(" and ")} changed. Press to get those trips.`
    : "Get the latest trips of these dates";
}
// Get data: the one thing that asks the server for what is chosen. Nothing is read while it is still being chosen.
function misGetData() {
  if ($("#misFrom").closest(".mis-dates").querySelector(".mis-date-text.bad")) { misMessage("Type the date as DD/MM/YYYY, then press Get data."); return; }
  const from = $("#misFrom").value, to = $("#misTo").value;
  misMessage("");
  // A range typed backwards is read the right way round.
  if (from && to && from > to) misSetRange(to, from);
  else misSetRange(from, to);
  misSyncDates($("#misFrom").closest(".mis-dates"), true);
}
// The quick periods, each as [from, to] of today, so a chip and the dates it stands for are one thing.
function misPresetRanges() {
  const today = misIstToday(), monthStart = today.slice(0, 8) + "01", lastEnd = misShift(monthStart, -1);
  return { yesterday: [misShift(today, -1), misShift(today, -1)], today: [today, today], tomorrow: [misShift(today, 1), misShift(today, 1)],
           month: [monthStart, today], lastMonth: [lastEnd.slice(0, 8) + "01", lastEnd] };
}
function misPreset(name) {
  const range = misPresetRanges()[name];
  if (range) misSetRange(range[0], range[1]);
}
// The chip whose range the boxes hold is lit (the user, 21 Dec 2026: "how user will know he has chosen the
// yesterday filter"). From the boxes, so the arrows and a typed range light the right one too.
function misMarkPresets() {
  const from = $("#misFrom").value, to = $("#misTo").value;
  const key = Object.entries(misPresetRanges()).find(([, range]) => range[0] === from && range[1] === to);
  pgMarkChips("#misPresets", key ? key[0] : null);
}
// Step the whole range back or forward by its own length (one day when it is a single day).
function misStep(direction) {
  const from = _mis.from || misIstToday(), to = _mis.to || from;
  const days = Math.round((new Date(to) - new Date(from)) / 86400000) + 1;
  misSetRange(misShift(from, direction * days), misShift(to, direction * days));
}
function misRangeLabel() {
  const from = _mis.from, to = _mis.to, today = misIstToday();
  if (from && from === to) return (from === today ? "Today, " : "") + misDay(from);
  return `${from ? misDay(from) : "Start"} to ${to ? misDay(to) : "latest"}`;
}

// ── rendering ──
function misFare(trip) { return misNum(trip.total_trip_fare || trip.trip_fare); }

function misRender() {
  const trips = _mis.trips, sum = _mis.sum;
  const shown = new Set(trips.map(t => t.id));
  _mis.selected = new Set([..._mis.selected].filter(id => shown.has(id)));
  const counts = { all: sum.trips, open: sum.open, closed: sum.closed, fix: sum.need_fixing, pipeline: sum.pipeline, docs: sum.docs_missing || 0 };
  misShowDates();
  misSyncDates($("#pane-eee-mis"));
  $("#misViews").innerHTML = MIS_VIEWS.map(([id, label]) => `<button class="mis-tab${_mis.view === id ? " active" : ""}${(id === "open" || id === "fix" || id === "docs") && counts[id] ? " warn" : ""}" role="tab" data-view="${id}" aria-selected="${_mis.view === id}"${MIS_VIEW_TITLES[id] ? ` title="${MIS_VIEW_TITLES[id]}"` : ""} ${onAttr("misSetView", id)}><span>${label}</span><b>${misCount(counts[id])}</b></button>`).join("");
  // Money of every trip in the dates, client and search chosen, whichever tab is open.
  const apart = " Daily Rental and Part time drivers' trips are shown apart: their fares are not the company's own revenue.";
  $("#misMoney").innerHTML = `<div class="mis-sum fare" title="Trip Fare of every trip in these dates, before GST, MCD, parking and toll.${apart}"><span>Fare</span> <b>${misMoney(sum.trip_fare)}</b>${misSumSplit(sum, "fare")}</div>
    <div class="mis-sum revenue" title="Total Trip Fare of every trip in these dates: fare with GST, MCD, parking and toll.${apart}"><span>Revenue</span> <b>${misMoney(sum.total_trip_fare)}</b>${misSumSplit(sum, "total")}</div>`;
  $$("#misMenu [data-layout]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.layout === _mis.layout)));
  misRenderSummary();
  const first = (_mis.page - 1) * _mis.pageSize + 1;
  $("#misCount").textContent = (_mis.total ? `Showing ${misCount(first)} to ${misCount(first + trips.length - 1)} of ${misCount(_mis.total)} ${_mis.total === 1 ? "trip" : "trips"}` : "No trips to show") +
    (_mis.view === "pipeline" || !sum.trips ? "" : ` · all ${misCount(sum.trips)} in these dates ran ${misCount(sum.total_kms)} km`);
  const piped = _mis.view === "pipeline", desk = _mis.layout === "desk" || piped;
  const pick = `<th><input type="checkbox" id="misAll" aria-label="Select all trips on this page" onchange="misSelectAll(this.checked)"></th>`;
  // Desk order asked for by the team: Sr no, date, time, driver, cab, DS no/Route No, company, guest, pick-up, then the rest.
  // map() hands the index along, so the column is passed on its own: the second argument is the cell's class.
  $("#misHead").innerHTML = `<th class="num">Sr</th>${pick}` + (desk ? MIS_DESK_COLS : MIS_SHEET_COLS).map(col => misHeadCell(col)).join("") +
    (desk ? misHeadCell(MIS_STATUS_COL, "mis-act") : "");
  hrFilterMarks(FILTER_TABLES.mis);
  misClientMenuRender();
  // The serial number runs on across the pages: page 2 of 50-a-page starts at 51.
  const firstSr = (_mis.page - 1) * _mis.pageSize + 1;
  $("#misRows").innerHTML = trips.map((t, i) => desk ? misDeskRow(t, firstSr + i) : misSheetRow(t, firstSr + i)).join("") ||
    `<tr><td colspan="${desk ? MIS_DESK_COLS.length + 3 : MIS_SHEET_COLS.length + 2}" class="mis-empty">${misEmptyText()}</td></tr>`;
  misRenderPager();
  misUpdateSelection();
}
function misHeadCell(col, cls = "") {
  const classes = [cls, col.number ? "num" : ""].filter(Boolean).join(" ");
  // A plain column holds a summary (Documents), not a value worth filtering by: no arrow.
  const button = col.plain ? "" : `<button type="button" class="hr-fbtn" data-col="${col.key}" ${onAttr("hrFilterOpen", "mis", col.key)} data-el aria-haspopup="dialog" aria-expanded="false" aria-label="Filter or sort ${rcEsc(col.name)}">${HR_FILTER_ICON}</button>`;
  return `<th${classes ? ` class="${classes}"` : ""}><span class="hr-th">${rcEsc(col.head || col.name)}
    ${button}</span></th>`;
}
// The values of a column in the tab, dates, client and search chosen, and the other columns' filters.
async function misColumnValues(col) {
  const params = misQuery();
  params.set("view", _mis.view);
  params.set("column", col.key);
  try {
    const data = await api("/api/eee-taxi/mis/values?" + params);
    if (data.more) misMessage(`${col.name} has more values than the filter can list; the first ${misCount(data.values.length)} are shown. Narrow the dates or search first.`);
    return data.values.map(item => ({ value: String(item.value), count: item.count }));
  } catch (error) { misMessage("Could not read the values of " + col.name + ": " + error.message); return null; }
}
// ── the Client box: one client, several, or all (the user, 17 Dec 2026: "give multi select option for clients") ──
// The ticks are the Company column's filter (_mis.filters.company_name, a Set), so the column's own filter button,
// Clear filters, the summary table's click and the Excel download all see one and the same choice.
function misClientsChosen() { return _mis.filters.company_name || null; }
// The one client chosen, for the New trip form and the download's name; "" with none or several.
function misOneClient() { const chosen = misClientsChosen(); return chosen && chosen.size === 1 ? [...chosen][0] : ""; }
// A tick changes what is chosen and lights Get data; it asks the server for nothing (the user, 23 Dec 2026: ticking
// three clients used to be three requests, and the third the only one wanted).
function misClientsSet(names) {
  const { company_name: dropped, ...others } = _mis.filters;
  _mis.filters = names && names.length ? { ...others, company_name: new Set(names) } : others;
  misClientMenuRender();
  hrFilterMarks(FILTER_TABLES.mis);
  misShowDates();
}
// After an upload for one client, a choice that would hide the uploaded trips is dropped, and the reload that
// follows shows them.
function misClientsKeep(client) { const chosen = misClientsChosen(); if (chosen && !chosen.has(client)) { misClientsSet([]); misAsk(); } }
function misClientMenuRender() {
  const button = $("#misCompanyBtn"), pop = $("#misCompanyPop");
  if (!button || !pop) return;
  const chosen = misClientsChosen(), names = chosen ? [...chosen] : [];
  const all = (_mis.lookups && _mis.lookups.companies) || [];
  button.textContent = !names.length ? "All clients" : names.length === 1 ? names[0] : `${names.length} clients`;
  button.title = names.join(", ");
  button.classList.toggle("on", names.length > 0);
  const listed = [...all, ...names.filter(name => !all.includes(name))];
  pop.innerHTML = `<label class="mis-multi-item all"><input type="checkbox"${names.length ? "" : " checked"} onchange="misClientsSet([])">All clients</label>` +
    listed.map(name => `<label class="mis-multi-item"><input type="checkbox" value="${rcEsc(name)}"${chosen && chosen.has(name) ? " checked" : ""} onchange="misClientTick(this)">${rcEsc(name)}</label>`).join("");
}
function misClientTick(box) {
  const names = new Set(misClientsChosen() || []);
  box.checked ? names.add(box.value) : names.delete(box.value);
  misClientsSet([...names]);
}
function misClientMenuToggle(open) {
  const pop = $("#misCompanyPop"), button = $("#misCompanyBtn");
  if (!pop || !button) return;
  const show = open === undefined ? pop.classList.contains("hidden") : open;
  if (show) misClientMenuRender();
  pop.classList.toggle("hidden", !show);
  button.setAttribute("aria-expanded", String(show));
}
document.addEventListener("click", event => { if (!event.target.closest("#misCompany")) misClientMenuToggle(false); });
document.addEventListener("keydown", event => { if (event.key === "Escape") misClientMenuToggle(false); });
// The part of the Fare (suffix "fare") or Revenue ("total") driven by Daily Rental and Part Time drivers, which is not
// the company's own revenue (the user, 17 Dec 2026); nothing is shown when there is none.
function misSumSplit(sum, suffix) {
  const rental = sum["rental_" + suffix] || 0, part = sum["part_time_" + suffix] || 0;
  if (!rental && !part) return "";
  const own = (suffix === "fare" ? sum.trip_fare : sum.total_trip_fare) - rental - part;
  return `<small>Ours <b>${misMoney(own)}</b>${rental ? ` · Daily Rental <b>${misMoney(rental)}</b>` : ""}${part ? ` · Part time <b>${misMoney(part)}</b>` : ""}</small>`;
}
function misEmptyText() {
  if (_mis.view === "pipeline") return "Nothing in the pipeline from today onward. For a future booking, open New trip and choose Add to pipeline.";
  if ($("#misSearch").value.trim()) return "No trips match the search.";
  if (!_mis.sum.trips) return "No trips booked for these dates. Add a trip, or upload the MMT file.";
  if (_mis.view === "open") return "Nothing open here. Every duty in these dates is closed.";
  if (_mis.view === "fix") return "Every driver and cab here matches the masters.";
  if (_mis.view === "docs") return "Every closed EY and PWC trip in these dates has its invoice documents filed.";
  return "No trips to show.";
}
function misRenderPager() {
  const pages = Math.max(1, Math.ceil(_mis.total / _mis.pageSize)), page = _mis.page;
  const go = (to, text, label, off) => `<button class="btn secondary sm" ${onAttr("misGoPage", to)} aria-label="${label}"${off ? " disabled" : ""}>${text}</button>`;
  const html = go(1, "« First", "First page", page <= 1) + go(page - 1, "‹ Previous", "Previous page", page <= 1) +
    `<span>Page <b>${misCount(page)}</b> of <b>${misCount(pages)}</b></span>` +
    go(page + 1, "Next ›", "Next page", page >= pages) + go(pages, "Last »", "Last page", page >= pages) +
    `<label>Trips per page <select onchange="misSetPageSize(this.value)">${MIS_PAGE_SIZES.map(size => `<option${size === _mis.pageSize ? " selected" : ""}>${size}</option>`).join("")}</select></label>`;
  $("#misPagerBottom").innerHTML = html;
  // Above the table only the two that turn the page, and only when there is a page to turn to.
  $("#misPagerTop").innerHTML = pages < 2 ? "" : go(page - 1, "‹", "Previous page", page <= 1) +
    `<span>Page <b>${misCount(page)}</b> of <b>${misCount(pages)}</b></span>` + go(page + 1, "›", "Next page", page >= pages);
}
async function misGoPage(page) {
  _mis.page = Math.max(1, page);
  await misLoad();
  $("#pane-eee-mis .ed-table-wrap").scrollTop = 0;
}
function misSetPageSize(size) { _mis.pageSize = Number(size); misSavePrefs(); misRefilter(); }
function misStatus(t) {
  if (t.status === "Closed") return '<span class="badge generated">Closed</span>';
  // Short words: the column is pinned beside Close duty, so the list of what is still missing has to stay narrow.
  const short = { "Trip Fare": "fare", "Drop Time": "drop time", "Total kms": "km", "Trip End Date": "end date",
                  "Driver Hours": "hours", "Dead Run Kms": "dead run" };
  return `<span class="badge draft">Open</span><div class="mis-miss" title="Still to fill in: ${rcEsc(t.missing.join(", "))}">needs ${rcEsc(t.missing.map(m => short[m] || m).join(" · "))}</div>${t.in_pipeline && _mis.view !== "pipeline" ? '<div class="meta">In pipeline</div>' : ""}`;
}
function misStatusCell(t) { return `<td>${misStatus(t)}</td>`; }
// The desk's pinned last column: the trip's status, and the one button it takes next (Close duty, or out of the
// pipeline). It stays on screen however far the table is scrolled sideways.
function misActCell(t) {
  const button = _mis.view === "pipeline"
    ? `<button class="btn secondary sm" data-unpipe="${rcEsc(t.id)}" title="The trip stays in the MIS">Remove from pipeline</button>`
    : t.status === "Open" ? `<button class="btn sm" data-close="${rcEsc(t.id)}">Close duty</button>` : "";
  return `<td class="mis-act">${misStatus(t)}${button ? `<div class="mis-actbtn">${button}</div>` : ""}</td>`;
}
function misCheckCell(t) {
  const hired = t.hired ? '<span class="mis-zone" title="Cab and driver hired from outside; not checked against the masters">Hired</span> ' : "";
  return `<td>${hired}${t.issues.length ? t.issues.map(i => `<span class="mis-issue">${rcEsc(i)}</span>`).join("") : t.hired ? "" : '<span class="mis-ok">OK</span>'}</td>`;
}
// The Documents column: what the invoice expects of the trip against what is filed, as "4/5" (the user, 23 Dec 2026:
// "lets say 5 is required doc only 4 are attached"). Empty for a trip whose invoice carries no documents.
function misDocsCell(t) {
  const d = t.docs;
  if (!d) return "<td></td>";
  const short = d.have < d.need;
  const title = short ? `${d.have} of ${d.need} filed · still to file: ${d.missing.join(", ")}` : `All ${d.need} filed`;
  return `<td class="mis-docs-cell"><span class="mis-docn ${short ? "short" : "ok"}" title="${rcEsc(title)}">${d.have}/${d.need}</span></td>`;
}
function misPick(t) { return `<td class="mis-pickcell"><input type="checkbox" data-pick="${rcEsc(t.id)}" ${_mis.selected.has(t.id) ? "checked" : ""} aria-label="Select trip of ${rcEsc(t.guest_name || t.route_no)}"></td>`; }
// A pipeline booking still waiting for its cab or driver: said plainly, not flagged as a mistake.
function misToAssign(what) { return `<span class="mis-zone" title="A pipeline booking can wait for its ${what}. Open Edit to assign it before the duty is closed.">To assign</span>`; }
function misDeskRow(t, sr) {
  const place = (address, zone) => `<div class="mis-leg"><span class="mis-place" title="${rcEsc(address)}">${rcEsc(address || "–")}</span>${zone ? `<span class="mis-zone">${rcEsc(zone)}</span>` : ""}</div>`;
  const today = _mis.view === "pipeline" && t.date === misIstToday() ? "Today, " : "";
  return `<tr data-id="${rcEsc(t.id)}" class="${t.issues.length ? "mis-flag" : ""}"><td class="num mis-sr">${sr}</td>${misPick(t)}
    <td>${rcEsc(today + misDay(t.date))}</td><td class="mis-time">${rcEsc(t.pickup_time || "–")}</td>
    <td>${t.driver_name || !t.in_pipeline ? misDriverNameCell(t, t.driver_name || "–") : misToAssign("driver")}<div class="meta">${rcEsc(t.driver_id || (t.hired ? "Hired" : ""))}</div></td>
    <td>${rcEsc(t.department || "–")}</td>
    <td>${t.cab_no || !t.in_pipeline ? rcEsc(t.cab_no || "–") : misToAssign("cab")}</td><td>${rcEsc(t.route_no || "–")}</td>
    <td><b>${rcEsc(t.company_name)}</b>${t.company_other ? `<div class="meta">${rcEsc(t.company_other)}</div>` : ""}</td>
    <td><div class="cut" title="${rcEsc(t.guest_name)}">${rcEsc(t.guest_name || (MIS_PLATFORMS.includes(t.company_name) ? (t.no_of_trips ? `${t.no_of_trips} trips in the day` : "The day's total") : "–"))}</div></td>
    <td>${place(t.pickup_address, t.pickup_zone)}</td><td>${place(t.drop_location, t.drop_zone)}</td>
    <td class="mis-time">${rcEsc(t.drop_time)}<div class="meta">${rcEsc(t.trip_duration && t.drop_time ? t.trip_duration + " h" : "")}</div></td>
    <td class="num">${rcEsc(t.total_kms)}</td><td class="num">${t.trip_fare ? misMoney(misFare(t)) : ""}${misNum(t.cash_to_receive) ? `<div class="meta">To collect ${misMoney(t.cash_to_receive)}</div>` : ""}</td>${misCheckCell(t)}${misDocsCell(t)}
    ${misActCell(t)}</tr>`;
}
function misSheetRow(t, sr) {
  const cells = MIS_SHEET.map(([key, , kind]) => {
    const value = kind === "date" ? misDmy(t[key]) : t[key] || "";
    const cls = kind === "num" ? "num" : kind === "long" ? "cut" : "";
    return `<td class="${cls}"${kind === "long" ? ` title="${rcEsc(value)}"` : ""}>${key === "driver_name" ? misDriverNameCell(t, value) : rcEsc(value)}</td>`;
  }).join("");
  return `<tr data-id="${rcEsc(t.id)}" class="${t.issues.length ? "mis-flag" : ""}"><td class="num mis-sr">${sr}</td>${misPick(t)}${misStatusCell(t)}${cells}${misCheckCell(t)}${misDocsCell(t)}</tr>`;
}
// The tab lights up on the click; its trips follow when the server has answered.
function misSetView(view) {
  _mis.view = view;
  $$("#misViews .mis-tab").forEach(tab => {
    tab.classList.toggle("active", tab.dataset.view === view);
    tab.setAttribute("aria-selected", tab.dataset.view === view);
  });
  misRefilter();
}
function misSetLayout(layout) { _mis.layout = layout; misSavePrefs(); misRender(); }
// The search runs on the server, so typing only lights Get data; Enter or the button asks.
function misOnSearch() { misShowDates(); }

// ── summary: the trips of the chosen tab added up by client, date, dispatcher... ──
function misToggleSummary() { _mis.summary = !_mis.summary; misSavePrefs(); misRenderSummary(); if (_mis.summary) misLoadSummary(); }
function misSetGroup(key) { _mis.groupBy = key; misSavePrefs(); misLoadSummary(); }
async function misLoadSummary() {
  const request = _mis.groupSeq = (_mis.groupSeq || 0) + 1;
  try {
    const params = misQuery();
    params.set("view", _mis.view);
    params.set("group", _mis.groupBy);
    const data = await api("/api/eee-taxi/mis/summary?" + params);
    if (request !== _mis.groupSeq) return;
    _mis.groups = data.groups;
    misRenderSummary();
  } catch (error) { misMessage("Could not load the summary: " + error.message, false, () => misLoadSummary()); }
}
function misRenderSummary() {
  $("#misSummary").classList.toggle("hidden", !_mis.summary);
  $("#misSummaryBtn").classList.toggle("active", _mis.summary);
  if (!_mis.summary) return;
  $("#misGroups").innerHTML = MIS_GROUPS.map(([key, label]) => `<button class="seg-btn${_mis.groupBy === key ? " active" : ""}" ${onAttr("misSetGroup", key)}>${label}</button>`).join("");
  const byDate = _mis.groupBy === "date";
  const rows = _mis.groups.map(g => ({ name: g.name || "(blank)", trips: g.trips, open: g.open, kms: g.total_kms, fare: g.total_trip_fare }));
  const top = rows.slice(0, 40), most = Math.max(1, ...top.map(g => g.trips));
  const add = key => rows.reduce((s, g) => s + g[key], 0);
  const total = { trips: add("trips"), open: add("open"), kms: add("kms"), fare: add("fare") };
  const line = (g, name, attrs = "") => `<tr${attrs}><td>${name}</td><td class="num">${misCount(g.trips)}</td>
    <td class="num">${g.open ? `<span class="mis-n warn">${g.open}</span>` : "0"}</td><td class="num">${misCount(g.kms)}</td>
    <td class="num">${misMoney(g.fare)}</td><td class="num">${g.trips - g.open ? misMoney(g.fare / (g.trips - g.open)) : ""}</td>`;
  $("#misSummaryBody").innerHTML = top.map(g => line(g, `<div class="mis-bar-cell"><i style="width:${Math.round(g.trips * 100 / most)}%"></i><span>${rcEsc(byDate ? misDay(g.name) : g.name)}</span></div>`,
    ` data-group="${rcEsc(g.name)}" title="Click to show only these trips"`) + "</tr>").join("") +
    (rows.length > top.length ? `<tr><td colspan="6" class="meta">${rows.length - top.length} more not shown</td></tr>` : "") +
    line(total, "<b>Total</b>", ' class="mis-total"') + "</tr>";
}
function misSummaryClick(event) {
  const row = event.target.closest("tr[data-group]");
  if (!row || row.dataset.group === "(blank)") return;
  const value = row.dataset.group;
  // A click on a summary row is itself the press: it chooses and asks at once.
  if (_mis.groupBy === "company_name") { misClientsSet([value]); misGetData(); }
  else if (_mis.groupBy === "date") misSetRange(value, value);
  else { $("#misSearch").value = value; misGetData(); }
}

// ── selection, delete, copy ──
function misRowClick(event) {
  const box = event.target.closest("[data-pick]");
  if (box) {
    box.checked ? _mis.selected.add(box.dataset.pick) : _mis.selected.delete(box.dataset.pick);
    misUpdateSelection();
    return;
  }
  if (event.target.closest("td.mis-pickcell")) return;
  const unpipe = event.target.closest("[data-unpipe]");
  if (unpipe) { misSetPipeline([unpipe.dataset.unpipe], false); return; }
  const row = event.target.closest("tr[data-id]");
  if (!row) return;
  // Close duty opens from its own button; a click elsewhere on the row only selects it (the user, 8 Dec 2026):
  // Edit, like Delete, works on the trip selected.
  if (event.target.closest("[data-close]")) { misOpenForm(_mis.trips.find(t => t.id === row.dataset.id), "close"); return; }
  const pick = row.querySelector("[data-pick]");
  if (!pick) return;
  pick.checked = !pick.checked;
  pick.checked ? _mis.selected.add(pick.dataset.pick) : _mis.selected.delete(pick.dataset.pick);
  misUpdateSelection();
}
function misEditSelected() {
  const trip = _mis.trips.find(t => _mis.selected.has(t.id));
  if (_mis.selected.size === 1 && trip) misOpenForm(trip, "edit");
}
// A dispatcher deletes an open booking himself (the Edit right); a closed duty has been run and billed, so it
// takes the Delete tick on MIS, Trips, which an admin always has (the user, 18 Dec 2026). The server checks both.
function misClosedPicked() {
  return [..._mis.selected].filter(id => (_mis.trips.find(t => t.id === id) || {}).status === "Closed").length;
}
function misUpdateSelection() {
  const boxes = [...$$("#misRows [data-pick]")], n = _mis.selected.size;
  $("#misSelected").textContent = n ? `${n} selected` : "";
  const closed = eeeCan("mis.trips", "d") ? 0 : misClosedPicked();
  $("#misDelete").disabled = !n || !!closed;
  $("#misDelete").title = closed
    ? `${misPlural(closed, "closed trip")} selected. A closed duty is deleted by an admin or a user with the Delete tick.`
    : "Delete the selected trips";
  $("#misEdit").disabled = n !== 1;
  if ($("#misAll")) $("#misAll").checked = boxes.length > 0 && boxes.every(b => b.checked);
}
function misSelectAll(on) {
  [...$$("#misRows [data-pick]")].forEach(box => { box.checked = on; on ? _mis.selected.add(box.dataset.pick) : _mis.selected.delete(box.dataset.pick); });
  misUpdateSelection();
}
function misPost(path, body) {
  return api("/api/eee-taxi/mis" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}
// The Pipeline view is a second place to see a future booking; the trip itself is one MIS entry.
async function misSetPipeline(ids, on) {
  try {
    await misPost("/pipeline", { ids, in_pipeline: on });
    await misLoad();
    misMessage(on ? "Added to the pipeline. The trip is in the MIS as before." : "Removed from the pipeline. The trip is still in the MIS.", true);
  } catch (error) { misMessage("Could not update the pipeline: " + error.message); }
}
function misDeleteTrips(ids, after = () => {}) {
  rcModal({ title: `Delete ${misPlural(ids.length, "trip")}?`,
    sub: "The trips go to Recently deleted, where they can be put back for 30 days.", okText: "Delete",
    onOk: async () => {
      const result = await misPost("/delete", { ids });
      _mis.selected.clear();
      after();
      await misReload();
      if (_mis.bin) await misBinLoad();      // the bin is open: the trips just deleted belong in it
      misDeletedMessage(result);
    } });
}
function misDeleteSelected() { misDeleteTrips([..._mis.selected]); }

// ── client file uploads (MMT, MongoDB) and Excel download ──
// The upload pop-up. Before the upload (done = false) it is a check that has saved nothing: the user
// can cancel, correct the Excel and upload again. After it (done = true) it says what was added.
function misUploadDialog(fileName, report, kind, done = false) {
  const changes = report.added + (report.updated || 0), repeats = report.skipped_existing + (report.repeated_in_file || 0);
  const table = (title, head, rows, more) => rows.length ? `<h4>${title}</h4><div class="mis-check"><table class="data-table"><thead><tr>${head.map(h => `<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.map(cells => `<tr>${cells.map((c, i) => `<td${i === cells.length - 1 ? ' class="num"' : ""}>${rcEsc(String(c))}</td>`).join("")}</tr>`).join("")}
    ${more > 0 ? `<tr><td colspan="${head.length}" class="meta">${more} more not shown</td></tr>` : ""}</tbody></table></div>` : "";
  const tile = (value, label, note, warn) => `<div class="mis-check-tile${warn && value ? " warn" : ""}"><b>${misCount(value)}</b><span>${label}</span><small>${note}</small></div>`;
  const tiles = tile(report.trips_in_file, "Trips in the file", kind === "mongodb" ? "one per Trip ID" : "one per row read")
    + tile(report.added, done ? "New trips added" : "New trips to add", report.updated ? `plus ${report.updated} open ${report.updated === 1 ? "trip" : "trips"} completed` : "not in the MIS yet")
    + tile(repeats, "Duplicate DS no/Route No", report.repeated_in_file ? `${report.skipped_existing} already in the MIS, ${report.repeated_in_file} repeated in the file` : "already in the MIS; skipped, not added again", true)
    + tile(report.drivers_to_fix, "Drivers not found in master", `on ${misPlural(report.driver_trips, "trip")}`, true)
    + tile(report.cabs_to_fix, "Cab Nos not found in master", `on ${misPlural(report.cab_trips, "trip")}`, true);
  const problems = report.drivers_to_fix || report.cabs_to_fix || report.errors.length;
  const advice = done ? (changes ? "The trips with a driver or cab problem are under Needs fixing." : "Nothing was added: every trip in the file was already in the MIS.")
    : problems ? "To correct these first, close this box, fix the Excel and upload it again. Nothing has been added yet."
    : "Every driver and cab in the file matches the masters. Nothing has been added yet.";
  return new Promise(resolve => {
    const wrap = document.createElement("div");
    wrap.className = "modal-backdrop";
    wrap.innerHTML = `<div class="modal mis-form mis-upload" role="dialog" aria-modal="true" aria-labelledby="misCheckTitle">
        <button type="button" class="mis-x" data-cancel aria-label="Close">&times;</button>
        <h3 id="misCheckTitle">${done ? "Upload finished" : "Check before uploading"}</h3><p class="modal-sub">${rcEsc(fileName)}</p>
        <div class="mis-check-tiles">${tiles}</div>
        <p class="${problems && !done ? "mis-check-warn" : "mis-check-ok"}">${advice}</p>
        ${table("Drivers not found in master", ["Driver name in file", "Mobile in file", "Problem", "Trips"], report.fix_drivers.map(d => [d.name || "(blank)", d.mobile || "(blank)", d.problem, d.trips]), report.drivers_to_fix - report.fix_drivers.length)}
        ${table("Cab Nos not found in master", ["Cab No in file", "Problem", "Trips"], report.fix_cabs.map(c => [c.cab_no || "(blank)", c.problem, c.trips]), report.cabs_to_fix - report.fix_cabs.length)}
        ${table(kind === "mmt" ? "Rows that could not be read" : "Trips that need a look", ["Detail", ""], report.errors.slice(0, 50).map(e => [e, ""]), report.errors.length - 50)}
        ${done || !changes ? "" : `<label class="mis-uploader">Dispatcher Name on these trips<input type="text" data-uploader maxlength="120" list="misDispatchers" autocomplete="off" value="${rcEsc(misUploader())}"></label>`}
        <div class="modal-actions">${done || !changes ? '<button type="button" class="btn" data-cancel>Close</button>'
          : `<button type="button" class="btn secondary" data-cancel>Cancel, add nothing</button><button type="button" class="btn" data-ok>Upload ${misPlural(changes, "trip")}</button>`}</div>
      </div>`;
    document.body.appendChild(wrap);
    const finish = answer => { wrap.remove(); resolve(answer); };
    wrap.querySelectorAll("[data-cancel]").forEach(button => { button.onclick = () => finish(false); });
    const name = wrap.querySelector("[data-uploader]");
    // Resolves to the dispatcher's name, so an upload can never go in without one.
    if (wrap.querySelector("[data-ok]")) wrap.querySelector("[data-ok]").onclick = () => { name.value.trim() ? finish(name.value.trim()) : name.focus(); };
    if (name) name.addEventListener("input", () => { wrap.querySelector("[data-ok]").disabled = !name.value.trim(); });
    wrap.addEventListener("keydown", event => { if (event.key === "Escape") finish(false); });
    (wrap.querySelector("[data-ok]") || wrap.querySelector(".modal-actions [data-cancel]")).focus();
  });
}
// The trips go in under a dispatcher's name: whoever is signed in, unless another is typed in the check (24 Dec 2026;
// it was a box on the page). Kept on this PC for an account that has no name of its own.
function misUploader() { return misAccountName() || misStore("misDispatcher") || misMe(); }
async function misUpload(input, kind = "mmt") {
  const [endpoint, client] = MIS_UPLOADS[kind];
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  if (_mis.uploading) { misMessage("Another file is still being uploaded. Wait for it to finish."); return; }
  const send = (dryRun, dispatcher) => {
    const form = new FormData();
    form.append("file", file);
    form.append("dispatcher_name", dispatcher);
    form.append("dry_run", dryRun ? "true" : "false");
    return api("/api/eee-taxi/mis" + endpoint, { method: "POST", body: form });
  };
  _mis.uploading = true;
  appSay(`Checking ${file.name}…`, { stay: true });
  try {
    // First a check that saves nothing; the trips go in only after the user has seen what needs fixing.
    const report = await send(true, misUploader());
    misMessage("");
    const dispatcher = await misUploadDialog(file.name, report, kind);
    if (!dispatcher) { misMessage("Nothing was added from " + file.name + ".", true); return; }
    misStore("misDispatcher", dispatcher);
    appSay(`Uploading ${file.name}…`, { stay: true });
    const result = await send(false, dispatcher);
    // Move the filters so the uploaded trips are on screen.
    misUseDates(result.first_date && (!_mis.from || result.first_date < _mis.from) ? result.first_date : _mis.from,
      result.last_date && _mis.to && result.last_date > _mis.to ? result.last_date : _mis.to);
    if (result.added || result.updated) misClientsKeep(client);
    _mis.page = 1;
    await misReload();
    misMessage("");
    misMessage(`Added ${misPlural(result.added, "trip")} from ${file.name}.` + (result.updated ? ` Completed ${misPlural(result.updated, "open trip")}.` : "") +
      (result.still_open ? ` ${result.still_open} came in Open with no fare because nobody had boarded; upload the report again after the shift to complete them.` : ""), true);
    await misUploadDialog(file.name, result, kind, true);
  } catch (error) { misMessage(""); misMessage("Upload failed: " + error.message); }
  finally { _mis.uploading = false; }
}
// ── Uber's "driver performance" file: one day, one MIS row a driver. Checked first, added on confirming. ──
function misUberSend(file, dryRun) {
  const form = new FormData();
  form.append("file", file);
  form.append("dry_run", dryRun ? "true" : "false");
  return api("/api/eee-taxi/mis/upload-uber", { method: "POST", body: form });
}
// The day is the first date of the file's name (the user, 10 Dec 2026): 20261209-20261210 is the trips of 9 Dec,
// those up to 4 am on the 10th included. The file is checked at once; nothing is added until Add is clicked.
async function misUberPicked(input) {
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  if (!/\.(csv|xlsx)$/i.test(file.name)) { misMessage("Uber file: upload Uber's driver performance file (.csv or .xlsx)."); return; }
  _mis.uberFile = file;
  _mis.uberDay = "";
  $("#ueUploadTitle").textContent = "Checking the file";
  $("#ueUploadBody").innerHTML = `<p class="meta">Reading <b>${rcEsc(file.name)}</b>…</p>`;
  $("#ueUploadAdd").classList.add("hidden");
  $("#ueUploadModal").classList.remove("hidden");
  try { misUberReport(await misUberSend(file, true), file); }
  catch (error) {
    $("#ueUploadTitle").textContent = "This file cannot be added";
    $("#ueUploadBody").innerHTML = `<p class="meta">${rcEsc(file.name)}</p><p class="ch-error" role="alert">${rcEsc(error.message)}</p>`;
    _mis.uberFile = null;
  }
}
function misUberReport(report, file) {
  _mis.uberFile = report.dry_run ? file : null;
  const rejected = report.rejected || [];
  const lines = [
    ["Drivers online in the file", report.read],
    ["Uber earnings in the file", misMoney(report.amount)],
    [report.dry_run ? "New rows to add to the MIS" : "Rows added to the MIS", report.added],
    [report.dry_run ? "Already in the MIS for this day, to be updated" : "Rows updated", report.updated],
    ["Already in the MIS and the same", report.same],
    ["Driver not found in the driver master", report.not_in_master.length],
    ["Rows that cannot be added", rejected.length],
  ];
  $("#ueUploadTitle").textContent = report.dry_run ? "Check before adding" : "Uber added to the MIS";
  _mis.uberDay = report.day;
  $("#ueUploadBody").innerHTML = `<p class="ue-day">Trips of <b>${misDmy(report.day)}</b> <span class="meta">(the first date of the file's name; trips up to 4 am the next morning count on this day)</span></p>
    <p class="meta">One MIS row a driver for the day, with Uber as the client: Trip Fare is the day's earnings, Driver Hours the hours online, No of Trips the rides, and Cash to be Collected the cash Uber says the driver took.</p>
    <ul class="ch-report">${lines.map(([label, value]) => `<li><span>${label}</span><b>${rcEsc(String(value))}</b></li>`).join("")}</ul>`
    + (report.not_in_master.length ? `<p class="meta">Not in the driver master (matched by phone): ${rcEsc(report.not_in_master.join(", "))}. They are still added, without a Driver ID, and show under Needs fixing.</p>` : "")
    // A row the MIS cannot take is named with its reason and left out; the rest still go in (the user,
    // 19 Dec 2026). Add or cancel, fix the row in Uber's file and upload it again.
    + (rejected.length ? `<div class="ue-rejected"><p class="ch-error" role="alert">${rejected.length === 1
        ? "One row cannot be added:" : `${rejected.length} rows cannot be added:`}</p>
      <ul class="ch-report">${rejected.map(one =>
        `<li><span>${rcEsc(one.driver)}</span><b>${rcEsc(one.reason)}</b></li>`).join("")}</ul>
      <p class="meta">${report.dry_run
        ? "The other rows are added as usual. To bring these in too, put the figure right in Uber's file and upload it again."
        : "These were left out. Put the figure right in Uber's file and upload it again."}</p></div>` : "");
  $("#ueUploadAdd").classList.toggle("hidden", !report.dry_run || !(report.added + report.updated));
  $("#ueUploadAdd").textContent = `Add for ${misDmy(report.day)}`;
  $("#ueUploadModal").classList.remove("hidden");
  $("#ueUploadClose").focus();
}
async function misUberAdd() {
  if (!_mis.uberFile) return;
  $("#ueUploadAdd").disabled = true;
  try {
    const report = await misUberSend(_mis.uberFile, false);
    // Move the filters so the day's Uber rows are on screen.
    misUseDates(!_mis.from || report.day < _mis.from ? report.day : _mis.from, _mis.to && report.day > _mis.to ? report.day : _mis.to);
    misClientsKeep("Uber");
    _mis.page = 1;
    await misReload();
    misUberReport(report, null);
  } catch (error) { $("#ueUploadBody").insertAdjacentHTML("beforeend", `<p class="ch-error" role="alert">${rcEsc(error.message)}</p>`); }
  finally { $("#ueUploadAdd").disabled = false; }
}
function misUberClose() { $("#ueUploadModal").classList.add("hidden"); _mis.uberFile = null; }
async function misExport() {
  const params = misQuery();
  if (_mis.view === "open") params.set("status", "Open");
  if (_mis.view === "closed") params.set("status", "Closed");
  if (_mis.exporting) return;
  _mis.exporting = true;
  appSay("Making the Excel file…", { stay: true });
  try {
    const resp = await fetch("/api/eee-taxi/mis/export?" + params, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    const url = URL.createObjectURL(await resp.blob());
    const link = document.createElement("a");
    link.href = url;
    link.download = ((resp.headers.get("content-disposition") || "").match(/filename="([^"]+)"/) || [])[1] || "MIS.xlsx";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    misMessage("");
    misMessage(`Downloaded ${link.download}.`, true);
  } catch (error) { misMessage(""); misMessage("Download failed: " + error.message); }
  finally { _mis.exporting = false; }
}

// ── master matching (same rule as the server) ──
function misNameKey(name) { return (name || "").toLowerCase().replace(/[^a-z0-9]/g, ""); }
function misFindByName(drivers, name) {
  const key = misNameKey(name);
  if (!key) return null;
  const same = drivers.filter(d => misNameKey(d.name) === key);
  if (same.length) return same.length === 1 ? same[0] : null;
  const starts = key.length >= 4 ? drivers.filter(d => misNameKey(d.name).startsWith(key)) : [];
  return starts.length === 1 ? starts[0] : null;
}
// A Driver ID without case or punctuation; "N/A" counts as no ID.
function misIdKey(id) { const key = (id || "").toUpperCase().replace(/[^A-Z0-9]/g, ""); return key === "NA" ? "" : key; }
function misHasPhone(driver, phone) { return phone.length === 10 && [driver.mobile, driver.alternate_mobile].some(m => misDigits(m) === phone); }
// "Faisal" fits "FAISAL KHAN"; a different name, or one too short to tell, does not.
function misNameFits(typed, driver) {
  const key = misNameKey(typed), full = misNameKey(driver.name);
  return !!key && (key === full || (key.length >= 4 && full.startsWith(key)));
}
// Same rule as the server: the Driver ID (Truein ID) decides when there is one; without one,
// the mobile and the name must both be the same master driver's.
function misFindDriver(values) {
  const drivers = (_mis.lookups && _mis.lookups.drivers) || [];
  const id = misIdKey(values.driver_id), phone = misDigits(values.driver_contact);
  if (id) return drivers.find(d => misIdKey(d.truein_id) === id) || null;
  const fits = drivers.filter(d => misHasPhone(d, phone) && misNameFits(values.driver_name, d));
  return fits.length === 1 ? fits[0] : null;
}
// While typing in the form one field is enough to look a driver up; the ID it fills in then decides.
function misGuessDriver(key, typed) {
  const drivers = (_mis.lookups && _mis.lookups.drivers) || [];
  if (!typed) return null;
  if (key === "driver_id") return drivers.find(d => misIdKey(d.truein_id) && misIdKey(d.truein_id) === misIdKey(typed)) || null;
  if (key === "driver_contact") { const owners = drivers.filter(d => misHasPhone(d, misDigits(typed))); return owners.length === 1 ? owners[0] : null; }
  return misFindByName(drivers, typed);
}

// ── trip form: new booking, full edit, or close duty ──
function misField([key, label, kind = ""], value) {
  const wide = kind.includes("wide") ? "wide" : "";
  if (kind === "company") {
    const companies = (_mis.lookups && _mis.lookups.companies) || [];
    const choices = value && !companies.includes(value) ? [value, ...companies] : companies;
    return `<label>${rcEsc(label)}<select data-m="${key}"><option value="">Choose client</option>${choices.map(c => `<option${c === value ? " selected" : ""}>${rcEsc(c)}</option>`).join("")}<option value="__new__">+ Add new client…</option></select></label>`;
  }
  // Dispatcher Name: whoever creates the trip, not typed (the server sets it too).
  if (kind === "locked") return `<label>${rcEsc(label)}<input type="text" data-m="${key}" value="${rcEsc(value || "")}" readonly tabindex="-1" title="The person who books the trip"></label>`;
  if (kind === "phone") return `<label>${rcEsc(label)}<input type="text" data-m="${key}" value="${rcEsc(value || "")}" inputmode="numeric" maxlength="16" autocomplete="off"><span class="field-hint" data-hint="${key}"></span></label>`;
  if (kind === "driverpick") {
    return `<label>${rcEsc(label)}<div class="drv-pick"><input type="text" data-m="${key}" value="${rcEsc(value || "")}" autocomplete="off"
      role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="misDrvList"><button type="button" class="drv-clear hidden" title="Choose another driver" aria-label="Choose another driver">&times;</button><ul class="drv-list hidden" id="misDrvList" role="listbox" aria-label="Drivers"></ul></div><span class="field-hint" data-hint="${key}"></span></label>`;
  }
  if (kind === "check") return `<label class="mis-tick"><input type="checkbox" data-m="${key}" value="Yes"${value === "Yes" ? " checked" : ""}>${rcEsc(label)}</label>`;
  // Trip Type and Model Name: their choices are the client's (misChoices fills them when the client is known).
  if (kind === "triptype" || kind === "vehmodel") {
    const kept = value ? `<option selected>${rcEsc(value)}</option>` : "";
    return `<label>${rcEsc(label)}<select data-m="${key}" data-choices=""><option value="">Choose</option>${kept}</select><span class="field-hint" data-hint="${key}"></span></label>`;
  }
  // Dalmia only: the location of an airport transfer's other end.
  if (kind === "dalmialoc") {
    const choices = ((_mis.lookups && _mis.lookups.dalmia) || { locations: [] }).locations;
    const list = value && !choices.includes(value) ? [value, ...choices] : choices;
    return `<label>${rcEsc(label)}<select data-m="${key}"><option value="">Choose</option>${list.map(c => `<option${c === value ? " selected" : ""}>${rcEsc(c)}</option>`).join("")}</select><span class="field-hint" data-hint="${key}"></span></label>`;
  }
  if (kind === "hired") return `<label>${rcEsc(label)}<select data-m="${key}"><option value="">Own fleet</option><option value="Yes"${value === "Yes" ? " selected" : ""}>Hired</option></select></label>`;
  // The cab's tracker fills the odometers and km on a press (the user, 23 Dec 2026); misRecalc hides it where there is
  // no tracker to ask (a new trip, a hired cab, an Uber or Rapido day). A div, not a label: a label's click would press the button.
  if (kind === "tracker") return `<div class="mis-tracker"><span class="mis-tracker-lbl">${rcEsc(label)}</span><button type="button" class="btn sm secondary" data-tracker title="Ask the tracker how far the cab ran between the pick-up and the drop, and fill the three boxes. Type over any of them to change.">Fill from the tracker</button><span class="field-hint" data-hint="tracker_km"></span></div>`;
  const type = kind === "date" || kind === "time" ? kind : "text";
  const list = (kind.match(/list:(\w+)/) || [])[1];
  // A number box takes digits and a point, whatever is typed or pasted (data-num; misNumericBox); Driver Hours also 4:30.
  const attrs = (list ? ` list="${list}"` : "") + (kind === "num" ? ` inputmode="decimal" data-num="${key === "driver_hours" ? "hours" : "1"}"` : "") + (kind === "auto" ? ' readonly tabindex="-1" placeholder="Worked out for you"' : "");
  const hinted = ["driver_name", "cab_no", "drop_time", "night_charge", "trip_fare", "total_kms", "driver_hours", "dead_run_kms", "package", "pickup_zone", "drop_zone"].includes(key) ? `<span class="field-hint" data-hint="${key}"></span>` : "";
  return `<label class="${wide}">${rcEsc(label)}<input type="${type}" data-m="${key}"${attrs} value="${rcEsc(value || "")}" autocomplete="off">${hinted}</label>`;
}
// "+ Add new client…" in the Company Name list: the name joins the list for every dispatcher.
function misAddClient(select) {
  select.value = "";
  rcModal({ title: "Add a new client", sub: "The name is added to the client list for everyone. For a one-off client, choose Others and type the name instead.",
    okText: "Add client", fields: [{ id: "name", label: "Client name", type: "text" }],
    onOk: async ({ name }) => {
      if (!name.trim()) throw new Error("Type the client's name.");
      const result = await misPost("/clients", { name: name.trim() });
      await misLoadLookups();
      select.innerHTML = '<option value="">Choose client</option>' + result.companies.map(c => `<option>${rcEsc(c)}</option>`).join("") + '<option value="__new__">+ Add new client…</option>';
      select.value = result.name;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    } });
}
function misFormValues(form) {
  return Object.fromEntries([...form.querySelectorAll("[data-m]")].map(input =>
    [input.dataset.m, input.type === "checkbox" ? (input.checked ? "Yes" : "") : input.value.trim()]));
}
// The booking fields still empty, by their sheet names (none for Uber and Rapido).
// A pipeline booking may wait for its cab and driver (awaitingCrew): the dispatcher does not know them days ahead.
function misBookingGaps(v, awaitingCrew) {
  // A Rapido day needs its cab (the server checks it too); Uber's rows come from its file.
  if (MIS_PLATFORMS.includes(v.company_name)) return v.company_name === "Rapido" && !v.cab_no ? ["Cab No"] : [];
  return MIS_BOOKING.filter(([key]) => !(key === "driver_id" && v.hired === "Yes") && !(awaitingCrew && MIS_CREW.includes(key)))
    .filter(([key]) => !v[key]).map(([, label]) => label)
    .concat(MIS_MODEL_CLIENTS.includes(v.company_name) && v.hired === "Yes" && !awaitingCrew && !v.vehicle_model ? ["Model Name"] : []);
}
function misCrewGaps(v) { return misBookingGaps(v).filter(label => MIS_BOOKING.some(([key, name]) => name === label && MIS_CREW.includes(key))); }
// Priced by the server from the client's rate card (misQuoteSoon): the clients with a Trip Type, and Capgemini.
function misQuoted(v) { return misRated(v) || v.company_name === MIS_CAPGEMINI; }
function misRated(v) { return MIS_RATE_CLIENTS.includes(v.company_name) && !!v.trip_type; }
// A select whose choices are the client's own (Trip Type, Model Name): refilled when the client changes, keeping the
// value when the new client has it too.
function misChoices(select, client, choices) {
  if (!select || select.dataset.choices === client) return;
  const value = select.value;
  select.dataset.choices = client;
  select.innerHTML = '<option value="">Choose</option>' + choices.map(c => `<option${c === value ? " selected" : ""}>${rcEsc(c)}</option>`).join("");
}
// Trip Type shows for the rate card clients only; on a Rental, Package is a drop-down of the client's rate card packages.
function misPackageControl(form, v) {
  const type = form.querySelector('[data-m="trip_type"]');
  if (type) {
    const rated = MIS_RATE_CLIENTS.includes(v.company_name);
    type.closest("label").style.display = rated ? "" : "none";
    misChoices(type, v.company_name, rated ? (((_mis.lookups && _mis.lookups.trip_types) || {})[v.company_name] || ["P2P", "Rental"]) : []);
    misHint(form, "trip_type", v.company_name === MIS_DECATHLON && !type.value ? "Km to Km, Airport Transfer or Rental package" : "");
  }
  const current = form.querySelector('[data-m="package"]');
  if (!current) return;
  // Dalmia's and Decathlon's packages are the vehicle's own (Tigor and Citroen are both 900 for 4/40).
  const model = misCabModel(v);
  const choices = ((_mis.lookups && _mis.lookups.rate_packages && _mis.lookups.rate_packages[v.company_name]) || [])
    .filter(c => !c.vehicle || c.vehicle === model);
  const wantSelect = MIS_RATE_CLIENTS.includes(v.company_name) && v.trip_type === "Rental" && choices.length;
  const key = wantSelect ? `${v.company_name}:${model}` : "";
  if ((current.dataset.packages || "") === key) { misDecathlonPackage(form, v, choices); return; }
  const next = wantSelect ? document.createElement("select") : document.createElement("input");
  next.dataset.m = "package";
  if (wantSelect) {
    // PWC, EY, Dalmia: worked out from the hours and km by the rate card (misQuoteSoon sets it). Decathlon: picked by
    // the kms (misDecathlonPackage) and open for the dispatcher to change.
    const picked = v.company_name === MIS_DECATHLON;
    next.dataset.packages = key;
    next.disabled = !picked;
    next.title = picked ? "Choose the package the duty is billed on" : "Worked out from the hours and km";
    next.innerHTML = `<option value="">${picked ? "Choose the package" : "From the hours and km"}</option>` + choices.map(c => `<option value="${c.fare}"${String(c.fare) === current.value ? " selected" : ""}>${rcEsc(c.label)} (Rs ${c.fare})</option>`).join("");
  } else {
    Object.assign(next, { type: "text", autocomplete: "off", value: current.tagName === "SELECT" ? "" : current.value });
    next.setAttribute("list", "misPackages");
  }
  current.replaceWith(next);
  misDecathlonPackage(form, v, choices);
}
// The Decathlon package of a rental's kms (the user, 10 Dec 2026): under 60 km 4/40, 60 to 79 6/60, 80 to 99 8/80,
// 100 to 119 10/100, 120 and over 12/120. The bands come from the server (decathlon_rates.AUTO_BANDS).
function misDecathlonAuto(v, choices) {
  const rule = misModelLists(MIS_DECATHLON).auto_package, kms = Number(v.total_kms);
  if (!rule || v.total_kms === "" || v.total_kms === undefined || !Number.isFinite(kms) || kms < 0) return "";
  const band = rule.bands.filter(([from]) => kms >= from).pop();
  const pick = band && choices.find(c => c.kms === band[1]);
  return pick ? String(pick.fare) : "";
}
// A Decathlon rental's package follows the kms until the dispatcher picks another (dataset.auto "0"); a saved package
// that is not the kms' own was picked by hand.
function misDecathlonPackage(form, v, choices) {
  const pack = form.querySelector('[data-m="package"]');
  if (!pack || pack.tagName !== "SELECT" || v.company_name !== MIS_DECATHLON) return;
  const auto = misDecathlonAuto(v, choices);
  if (pack.dataset.auto === undefined) pack.dataset.auto = !pack.value || pack.value === auto ? "1" : "0";
  if (pack.dataset.auto === "1") pack.value = auto;
  misHint(form, "package", pack.dataset.auto === "0" ? "Picked by hand" : auto ? "From the kms. Change it if needed."
    : "Picked from the Total kms", !!pack.value || !v.total_kms);
}
// The client's lists for its Model Name: Dalmia's vehicle types, Decathlon's Sedan and SUV.
function misModelLists(client) {
  const key = client === MIS_DALMIA ? "dalmia" : client === MIS_DECATHLON ? "decathlon" : "";
  return (key && _mis.lookups && _mis.lookups[key]) || {};
}
// The Model Name a Dalmia or Decathlon trip is priced as: an own cab's from the vehicle master (also on a trip booked
// before Model Name was kept), a hired cab's as chosen.
function misCabModel(v) {
  if (v.hired === "Yes") return v.vehicle_model || "";
  return (misModelLists(v.company_name).cab_models || {})[misPlate(v.cab_no)] || v.vehicle_model || "";
}
// Dalmia and Decathlon: an own cab's Model Name is its make in the vehicle master (locked); a hired cab's is chosen and
// needed. Dalmia's airport location is filled from the other end's zone when that names one, and can be changed.
function misDalmiaControls(form, v) {
  const model = form.querySelector('[data-m="vehicle_model"]'), place = form.querySelector('[data-m="dalmia_location"]');
  const dalmia = v.company_name === MIS_DALMIA, priced = MIS_MODEL_CLIENTS.includes(v.company_name);
  const lists = misModelLists(v.company_name);
  if (model) {
    model.closest("label").style.display = priced ? "" : "none";
    misChoices(model, v.company_name, priced ? lists.vehicles || [] : []);
    if (!priced) model.value = "";
  }
  if (place) { place.closest("label").style.display = dalmia ? "" : "none"; if (!dalmia) place.value = ""; }
  if (!priced) return;
  const kinds = dalmia ? "Dalmia's vehicle types" : "Sedan or SUV (our own cabs are all Sedan)";
  if (model) {
    const hired = v.hired === "Yes";
    model.disabled = !hired;
    if (!hired) {
      const own = (lists.cab_models || {})[misPlate(v.cab_no)] || "";
      model.value = own;
      model.dataset.auto = "1";
      misHint(form, "vehicle_model", !v.cab_no ? "From the cab's make in the vehicle master" : own ? "From the vehicle master" : `This cab's make is not one of ${kinds}: type the fare`, !!own || !v.cab_no);
    } else {
      // Switched to a hired cab: the own cab's type is not this cab's, so it is chosen again.
      if (model.dataset.auto === "1") { model.value = ""; model.dataset.auto = ""; }
      misHint(form, "vehicle_model", model.value ? "" : `Needed for a hired cab: ${kinds}`, !!model.value);
    }
  }
  if (place && dalmia) {
    const zones = [v.pickup_zone, v.drop_zone];
    const airport = zones.filter(z => z === "Airport").length === 1;
    const guess = airport ? ((lists.zone_locations || {})[zones.find(z => z !== "Airport")] || "") : "";
    // A saved trip's location is the zone's own unless it was picked by hand, so it follows the zone when that is changed.
    if (place.dataset.auto === undefined) place.dataset.auto = !place.value || place.value === guess ? "1" : "0";
    if (!place.value || place.dataset.auto === "1") { place.value = guess; place.dataset.auto = "1"; }
    misHint(form, "dalmia_location", !airport ? "" : place.dataset.auto === "1" && place.value ? "From the zone. Change it if needed." : place.value ? "" : "Choose it for the airport fare", !airport || !!place.value);
  }
}
// The user, 10 Dec 2026: a PWC or Decathlon rental's Hub In is "20km hub to hub" (locked); a PWC trip has no Hub Out;
// a Decathlon duty's Hub Out is the store it starts from, picked from the list or typed. The server does the same.
function misHubControls(form, v) {
  const hubIn = form.querySelector('[data-m="hub_in"]'), hubOut = form.querySelector('[data-m="hub_out"]');
  const rule = (_mis.lookups && _mis.lookups.hub_to_hub) || { note: "20km hub to hub", clients: ["PWC", MIS_DECATHLON] };
  if (hubIn) {
    const fixed = rule.clients.includes(v.company_name) && v.trip_type === "Rental";
    if (fixed) { hubIn.value = rule.note; hubIn.dataset.auto = "1"; }
    else if (hubIn.dataset.auto === "1") { hubIn.value = ""; hubIn.dataset.auto = ""; }
    hubIn.readOnly = fixed;
    hubIn.title = fixed ? "Every PWC and Decathlon rental" : "";
  }
  if (hubOut) {
    const pwc = v.company_name === "PWC";
    hubOut.closest("label").style.display = pwc ? "none" : "";
    if (pwc) hubOut.value = "";
    hubOut.setAttribute("list", v.company_name === MIS_DECATHLON ? "misDecathlonStores" : "misHubs");
    hubOut.placeholder = v.company_name === MIS_DECATHLON ? "Store: pick or type" : "";
  }
}
// Ask the server for the rate card fare (eee_taxi_mis_fares.py, every client's rule in one place) and put it in, unless
// the fare was typed over. A fare the card gave goes again when the trip becomes one the card cannot price.
let _misQuoteTimer = null;
function misQuoteSoon(form, base) {
  clearTimeout(_misQuoteTimer);
  const v = { ...base, ...misFormValues(form) };
  if (!misQuoted(v) || !v.date) {
    delete form.dataset.quoteNote;
    const fare = form.querySelector('[data-m="trip_fare"]');
    if (fare && fare.dataset.auto === "quote") fare.dataset.auto = "1";   // no longer the rate card's: back to package + extras
    return;
  }
  _misQuoteTimer = setTimeout(async () => {
    try {
      const got = await api("/api/eee-taxi/mis/quote", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(v) });
      const fare = form.querySelector('[data-m="trip_fare"]');
      if (!fare || !form.isConnected) return;
      // A saved fare equal to the card's for the saved trip is the card's, so it follows the kms and times from now on;
      // one that differs was typed and stays.
      if (fare.dataset.auto === "saved") fare.dataset.auto = got.fare && Number(got.fare) === Number(fare.value) ? "quote" : "0";
      const fillable = !fare.value || fare.dataset.auto === "1" || fare.dataset.auto === "quote";
      const pack = form.querySelector('[data-m="package"]');
      // The package the trip is billed as (its fare): every rental of PWC, EY, Dalmia and Decathlon, and Decathlon's
      // Km to Km slab or airport fare.
      // A package the dispatcher picks or the kms pick (Decathlon) is never changed by the quote.
      if (pack && !(pack.tagName === "SELECT" && !pack.disabled) && (pack.tagName === "SELECT" || got.package)) pack.value = got.package || "";
      if (got.fare ? fillable : fare.dataset.auto === "quote") {
        fare.value = got.fare; fare.dataset.auto = got.fare ? "quote" : "1";
        // Capgemini's card has no extras and sends none, so what was typed in those boxes stays.
        MIS_QUOTE_PARTS.forEach(key => { const input = form.querySelector(`[data-m="${key}"]`); if (input && key in got) input.value = got[key] === "0" ? "" : got[key]; });
      }
      form.dataset.quoteNote = got.fare ? (fare.dataset.auto === "quote" ? `${got.note}. Type over it to change.` : `Rate card says ${got.fare} (${got.note}).`) : got.note;
      misRecalc(form, base);
    } catch (error) { form.dataset.quoteNote = "Could not work out the rate card fare: " + error.message; }
  }, 300);
}
// A drop dated and timed before the pick-up is a typing mistake; the server refuses it too (drop_before_pickup).
function misDropBeforePickup(v) {
  return !!(v.date && v.pickup_time && v.drop_time && v.trip_end_date) && `${v.trip_end_date}T${v.drop_time}` < `${v.date}T${v.pickup_time}`;
}
function misNewRules(v) { return (v.date || "") >= MIS_DEAD_RUN.from; }
function misNeedsDeadRun(v) { return v.company_name === MIS_DEAD_RUN.client && misNewRules(v); }
// The closing fields still empty, by their sheet names; the trip stays Open while there are any.
function misClosingGaps(v) {
  if (MIS_PLATFORMS.includes(v.company_name)) return [["trip_fare", "Trip Fare"], ...(misNewRules(v) ? [["driver_hours", "Driver Hours"]] : [])].filter(([key]) => !v[key]).map(([, label]) => label);
  const needed = [["trip_fare", "Trip Fare"], ["drop_time", "Drop Time"], ["total_kms", "Total kms"],
    ...(misNewRules(v) ? [["trip_end_date", "Trip End Date"], ["driver_hours", "Driver Hours"]] : []), ...(misNeedsDeadRun(v) ? [["dead_run_kms", "Dead Run Kms"]] : [])];
  return needed.filter(([key]) => !v[key]).map(([, label]) => label);
}
function misHint(form, key, text, ok = true) {
  const hint = form.querySelector(`[data-hint="${key}"]`);
  if (!hint) return;
  hint.className = "field-hint " + (ok ? "mis-ok" : "warn");
  hint.textContent = text;
}
function misDuration(v) {
  if (!v.date || !v.pickup_time || !v.drop_time) return "";
  const start = new Date(`${v.date}T${v.pickup_time}:00Z`);
  let end = new Date(`${v.trip_end_date || v.date}T${v.drop_time}:00Z`);
  if (end < start && !v.trip_end_date) end = new Date(end.getTime() + 86400000);
  if (end < start) return "";
  const minutes = Math.round((end - start) / 60000);
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}
// The Pickup Zone and Drop Zone list follows the client (the user, 17 Dec 2026: "drop down should always reference the
// masters like we did for drivers"): a client whose rate card names its own places (Dalmia: the Airport and its ten
// locations, the five parts of Delhi included) gets them; the others keep the MIS zones, which their cards price by.
// A zone typed that is not on the card is pointed out, as the fare cannot be worked out from it.
function misZoneList(company) {
  const byClient = (_mis.lookups && _mis.lookups.zones_by_client) || {};
  return { own: !!byClient[company], zones: byClient[company] || (_mis.lookups && _mis.lookups.zones) || [] };
}
function misZoneControls(form, v, platform) {
  if (platform || !_mis.lookups) return;
  const list = misZoneList(v.company_name);
  if (_mis.zoneListFor !== v.company_name) { _mis.zoneListFor = v.company_name; misOptions("#misZones", list.zones); }
  ["pickup_zone", "drop_zone"].forEach(key => {
    const value = v[key] || "";
    const off = list.own && value && !list.zones.includes(value);
    misHint(form, key, off ? `Not on ${v.company_name}'s rate card: choose one of its places from the list` : "", !off);
  });
}
// Everything the form works out while you type: driver/cab checks, duration, kms, fare, total, status.
function misRecalc(form, base, changed = "") {
  const set = (key, value) => { const input = form.querySelector(`[data-m="${key}"]`); if (input) input.value = value; };
  const input = key => form.querySelector(`[data-m="${key}"]`);
  misSyncDates(form);
  let v = { ...base, ...misFormValues(form) };
  // Uber or Rapido: only the fields a driver's day has are shown, and the two that are theirs alone.
  const platform = MIS_PLATFORMS.includes(v.company_name);
  form.querySelectorAll("[data-m]").forEach(field => {
    const key = field.dataset.m;
    if (MIS_PLATFORM_ONLY.includes(key)) field.closest("label").style.display = platform ? "" : "none";
    else if (!MIS_PLATFORM_KEYS.includes(key)) field.closest("label").style.display = platform ? "none" : "";
  });
  if (platform && input("hired")) input("hired").value = "";
  misZoneControls(form, v, platform);
  if (platform && form.querySelector(".mis-later")) form.querySelector(".mis-later").open = true;
  misHint(form, "driver_hours", platform ? (v.company_name === "Uber" ? "Hours online" : "Total login time") + ", in hours: 4.5 or 4:30" : "");
  v = { ...base, ...misFormValues(form) };
  // Before the Package list, which shows the Dalmia or Decathlon vehicle's packages only.
  misDalmiaControls(form, v);
  v = { ...base, ...misFormValues(form) };
  misPackageControl(form, v);
  misHubControls(form, { ...base, ...misFormValues(form) });
  const other = input("company_other");
  if (other) other.closest("label").style.display = v.company_name === "Others" ? "" : "none";
  const guard = input("guard_route");
  if (guard) { guard.closest("label").style.display = v.company_name === MIS_CAPGEMINI ? "" : "none"; if (v.company_name !== MIS_CAPGEMINI) guard.checked = false; }
  // A hired cab and driver have no Truein ID and are not in the masters, so nothing is checked.
  const hired = v.hired === "Yes";
  if (input("driver_id")) input("driver_id").closest("label").style.display = hired ? "none" : "";
  // The tracker's button: only a saved trip on a cab of the vehicle master has a tracker to ask.
  const tracker = form.querySelector(".mis-tracker");
  if (tracker) tracker.style.display = !base.id || platform || hired || !(_mis.lookups && _mis.lookups.cabs.includes(misPlate(v.cab_no))) ? "none" : "";
  if (input("start_odometer") && v.start_odometer && v.end_odometer) {
    const kms = misNum(v.end_odometer) - misNum(v.start_odometer);
    // A Total kms already typed (old sheets add hub km) changes only when an odometer is edited.
    if (kms >= 0 && (!v.total_kms || ["start_odometer", "end_odometer"].includes(changed))) set("total_kms", misTrim(kms));
    const same = misNum(input("total_kms").value) === kms;
    misHint(form, "total_kms", kms < 0 ? "End odometer is lower than start" : same ? "From the odometers" : `Odometers show ${misTrim(kms)} km`, kms >= 0 && same);
  } else misHint(form, "total_kms", "");
  const fareInput = input("trip_fare");
  if (fareInput) {
    const parts = MIS_FARE_PARTS.map(key => v[key]).filter(x => x !== "" && Number.isFinite(Number(x)));
    const sum = parts.reduce((s, x) => s + Number(x), 0);
    if (!misRated(v) && parts.length && sum > 0 && (!fareInput.value || fareInput.dataset.auto === "1")) { fareInput.value = misTrim(sum); fareInput.dataset.auto = "1"; }
    else if (v.company_name === MIS_CAPGEMINI && fareInput.dataset.auto === "1" && !parts.length) fareInput.value = "";
    misHint(form, "trip_fare", platform ? `The day's earnings on ${v.company_name}` : misQuoted(v) ? (form.dataset.quoteNote || "") : (fareInput.dataset.auto === "1" && parts.length ? "Package + extras + night charge. Type over it to change." : ""));
    const hour = v.pickup_time ? Number(v.pickup_time.slice(0, 2)) : -1;
    misHint(form, "night_charge", (hour >= 23 || (hour >= 0 && hour < 5)) && !v.night_charge ? "Pick-up is in night hours" : "", false);
  }
  v = { ...base, ...misFormValues(form) };
  set("trip_duration", misDuration(v));
  if (input("drop_time")) misHint(form, "drop_time", misDropBeforePickup(v) ? `Before the pick-up (${v.pickup_time} on ${misDay(v.date)}): check Drop Time and Trip End Date` : "", false);
  // Driver Hours: Trip Duration's minutes rounded up to the hour, plus one (35 min is 2); typed hours are kept.
  const hoursInput = input("driver_hours");
  if (hoursInput && !platform) {
    const duration = misDuration(v).match(/^(\d+):(\d{2})$/);
    const auto = duration ? String(Math.ceil((Number(duration[1]) * 60 + Number(duration[2])) / 60) + 1) : "";
    if (!hoursInput.value || hoursInput.dataset.auto === "1") { hoursInput.value = auto; hoursInput.dataset.auto = auto ? "1" : ""; }
    misHint(form, "driver_hours", hoursInput.dataset.auto === "1" ? "Trip Duration rounded up, plus 1 hour. Type over it to change." : "");
  }
  set("total_trip_fare", v.trip_fare ? misTrim(MIS_TOTAL_PARTS.reduce((s, key) => s + misNum(v[key]), 0)) : "");
  const known = hired ? null : _mis.lookups && input("driver_name") && misFindDriver(v);
  misDriverFace(form, known);
  misDriverLock(form, !!known);
  const phone = v.driver_contact || "";
  misHint(form, "driver_contact", phone && phone.length !== 10 ? "Must be a 10-digit mobile number" : "", false);
  if (hired && input("driver_name")) {
    misHint(form, "driver_name", v.driver_name || v.driver_contact ? "Hired driver: not checked against the master" : "");
    const hiredPlate = misPlate(v.cab_no);
    misHint(form, "cab_no", !hiredPlate ? "" : MIS_CAB_NO.test(hiredPlate) ? "Hired cab: not checked against the master" : MIS_CAB_HINT, MIS_CAB_NO.test(hiredPlate));
  } else if (_mis.lookups && input("driver_name")) {
    const driver = misFindDriver(v);
    if (!v.driver_id && !v.driver_name && !v.driver_contact) misHint(form, "driver_name", "");
    else if (!driver) misHint(form, "driver_name", misIdKey(v.driver_id) ? "This Driver ID is not in the driver master" : "Name and mobile must both match one driver in the master", false);
    else misHint(form, "driver_name", driver.status === "Deactive" ? MIS_DEACTIVE_NOTE : "In the driver master", driver.status !== "Deactive");
    const plate = misPlate(v.cab_no);
    misHint(form, "cab_no", !plate ? "" : !MIS_CAB_NO.test(plate) ? MIS_CAB_HINT : _mis.lookups.cabs.includes(plate) ? "In the vehicle master" : "Not in the vehicle master", _mis.lookups.cabs.includes(plate));
  }
  misDeactiveMark(form, !!(known && known.status === "Deactive"));   // after the hints: misHint resets the hint's classes
  form.querySelectorAll("fieldset").forEach(set => { set.style.display = [...set.querySelectorAll("label")].some(label => label.style.display !== "none") ? "" : "none"; });
  const deadRun = !platform && misNeedsDeadRun(v);
  misHint(form, "dead_run_kms", deadRun ? "Needed to close a Decathlon duty" : "", !deadRun || !!v.dead_run_kms);
  const missing = misClosingGaps(v);
  const state = form.querySelector("[data-state]");
  state.className = "mis-state " + (missing.length ? "open" : "closed");
  state.textContent = missing.length ? `Will stay Open: needs ${missing.join(", ")}` : "Will be saved as Closed";
}
// How a driver reads in the Driver Name list: "NAME (EEED/VK/0044)", with " - In" when clocked in today.
function misOnDuty(driver) { return !!(driver.today && driver.today.in && !driver.today.out); }
function misDriverLabel(driver) { return (driver.truein_id ? `${driver.name} (${driver.truein_id})` : driver.name) + (misOnDuty(driver) ? " - In" : ""); }
// A cab number is "XX12XX1234" (the user, 10 Dec 2026), own fleet or hired; the server refuses another shape.
const MIS_CAB_NO = /^[A-Z]{2}\d{2}[A-Z]{1,2}\d{4}$/;
const MIS_CAB_HINT = "Write it like XX12XX1234";
function misPlate(text) { return String(text || "").toUpperCase().replace(/[^A-Z0-9]/g, ""); }
// The Driver Name list: the driver master with each driver's photo (a datalist cannot show pictures). The order
// and the labels are those of the old list: clocked in today first, Deactive left out, "NAME (TRUEIN ID) - In",
// so picking one fills the Driver ID and mobile (misFillDriver). A hired cab's driver is typed: no list.
// The list itself is the shared one of eee_driver_pick.js (every form that picks a driver uses it).
function misDriverOrder() {
  const working = ((_mis.lookups && _mis.lookups.drivers) || []).filter(d => d.status !== "Deactive");
  return [...working.filter(misOnDuty), ...working.filter(d => !misOnDuty(d))];
}
function misDriverPick(form) {
  const input = form.querySelector('[data-m="driver_name"]');
  if (!input) return;
  driverPick(input, {
    drivers: misDriverOrder,
    label: misDriverLabel,
    show: d => ({ ...driverPickShow(d), tag: misOnDuty(d) ? "In" : "" }),
    enabled: () => !!_mis.lookups && (form.querySelector('[data-m="hired"]') || {}).value !== "Yes",
    face: false,   // misDriverFace shows the chosen driver's face, once the form has worked him out
    meta: false,   // the form has Driver ID and Driver Cont No of its own, filled from the master and read-only
  });
}
// Once a driver of the master is chosen, his name, ID and mobile are the master's and cannot be typed over
// (the user, 10 Dec 2026); the x beside the name clears them to choose another. A hired driver is typed.
function misDriverLock(form, locked) {
  const fields = ["driver_name", "driver_id", "driver_contact"].map(key => form.querySelector(`[data-m="${key}"]`)).filter(Boolean);
  fields.forEach(field => { field.readOnly = locked; field.tabIndex = locked ? -1 : 0; });
  const clear = form.querySelector(".drv-clear");
  if (!clear) return;
  clear.classList.toggle("hidden", !locked);
  clear.onclick = () => {
    fields.forEach(field => { field.value = ""; field.readOnly = false; field.tabIndex = 0; delete field.dataset.filled; });
    fields[0].focus();
    fields[0].dispatchEvent(new Event("input", { bubbles: true }));   // the list opens, the form works itself out again
  };
}
// The trip's driver is Deactive in the driver master (the user, 17 Dec 2026): the Driver Name box turns red with
// the reason under it. The status is Truein's and cannot be changed here, so either HR activates the driver in
// Truein or the wrong driver was chosen. The list offers Active drivers only; a Deactive one is on an older
// trip, or typed in by ID.
const MIS_DEACTIVE_NOTE = "DEACTIVE in the driver master. The status comes from Truein and cannot be changed here: have the driver activated in Truein, or choose another driver.";
function misDeactiveMark(form, deactive) {
  const box = form.querySelector(".drv-pick"), hint = form.querySelector('[data-hint="driver_name"]');
  if (box) box.classList.toggle("deactive", deactive);
  if (hint) hint.classList.toggle("alert", deactive);
}
// The driver's name on the list, in red and bold when he is Deactive in the master (the user, 17 Dec 2026: "just show
// the name in red and bold just a little bigger font"; it stops nothing).
function misDriverNameCell(t, name) {
  return t.driver_deactive ? `<span class="mis-deactive" title="This driver is Deactive in the driver master. The status comes from Truein: have him activated there, or the trip names the wrong driver.">${rcEsc(name)}</span>` : rcEsc(name);
}
// The chosen driver's photo inside the Driver Name field once he is known to the master.
function misDriverFace(form, driver) {
  const box = form.querySelector(".drv-pick");
  if (!box) return;
  const photo = driver ? driver.photo || "" : null;
  const face = box.querySelector(":scope > .drv-face");
  if (face && face.dataset.for === `${driver && driver.truein_id}|${photo}`) return;
  if (face) face.remove();
  box.classList.toggle("with-face", !!driver);
  if (!driver) return;
  box.insertAdjacentHTML("afterbegin", driverFace(driver.name, photo, "xs"));
  box.firstElementChild.dataset.for = `${driver.truein_id}|${photo}`;
  facesWatch(box);
}
function misFillDriver(form, changedKey) {
  const values = misFormValues(form);
  if (values.hired === "Yes") return;
  const drivers = (_mis.lookups && _mis.lookups.drivers) || [];
  // The box holds the driver's name alone and remembers who was picked (eee_driver_pick.js), so two drivers of one
  // name are told apart; Driver ID and Driver Cont No below are filled from the master, never typed.
  const picked = changedKey === "driver_name" && driverPicked(form.querySelector('[data-m="driver_name"]'));
  const driver = picked || misGuessDriver(changedKey, values[changedKey]);
  const contact = form.querySelector('[data-m="driver_contact"]');
  // A name the master does not know cannot keep the ID and phone of whoever was chosen before it.
  if (!driver && changedKey === "driver_name") {
    form.querySelector('[data-m="driver_id"]').value = "";
    if (contact.value && contact.value === contact.dataset.filled) contact.value = "";
  }
  if (!driver) return;
  form.querySelector('[data-m="driver_id"]').value = driver.truein_id;
  form.querySelector('[data-m="driver_name"]').value = driver.name;
  contact.value = contact.dataset.filled = misDigits(driver.mobile);
}
function misContext(t) {
  return `<div class="mis-context"><div><b>${rcEsc(t.company_name)}</b> · ${rcEsc(t.guest_name || "No guest name")}${t.route_no ? ` · ${rcEsc(t.route_no)}` : ""}</div>
    <div>${rcEsc(misDay(t.date))} at <b>${rcEsc(t.pickup_time || "–")}</b></div>
    <div><span class="meta">Pickup:</span> <b>${rcEsc(t.pickup_address || "–")}</b>${t.pickup_zone ? ` <span class="meta">(${rcEsc(t.pickup_zone)})</span>` : ""}</div>
    <div><span class="meta">Drop:</span> <b>${rcEsc(t.drop_location || "–")}</b>${t.drop_zone ? ` <span class="meta">(${rcEsc(t.drop_zone)})</span>` : ""}</div>
    <div class="meta">${rcEsc([t.driver_name, t.cab_no, t.dispatcher_name && "booked by " + t.dispatcher_name].filter(Boolean).join(" · "))}</div></div>`;
}
// The pipeline is the bookings still to come, so a trip dated before today is not offered it (the user,
// 18 Dec 2026: editing yesterday's open trip showed "Save & add to pipeline", which means nothing there).
// A trip already in the pipeline always keeps the button that takes it out, whatever its date.
// ---- a trip's supporting documents, filed at close (the user, 22 Dec 2026) ----
// "when user closes a trip he should get option to attach the docuemnts isnt compulasory but user should
// have option at close and map where required will be auto picked based on trip start and end time".
// They go into the same store the invoice run reads, under the trip's DS no/Route No, so nothing about
// invoicing changes. The GPS map is drawn from the cab's tracker and is never a file anyone picks.
// The section (the user, 23 Dec 2026, on the first cut: "it isnt accepting both attach, copy / paste, remove,
// etc also the preview after attachment isnt available, gps should be attached automatically with preview
// option"): a row a category, each listing what is on file (a click opens it, x removes it, by the Edit
// right), what is picked and not yet sent (a thumbnail, x unpicks), several files a category, Attach, Paste
// (the clipboard, or Ctrl+V on the highlighted row), and the GPS row drawn by itself with Open and Redraw.
const MIS_DOC_LABELS = { ds: "DS", parking: "Parking", toll_mcd: "Toll / MCD", gps: "GPS map",
                         email_screenshot: "Email screenshot" };
const MIS_DOC_ACCEPT = ".pdf,image/png,image/jpeg,image/webp";
const MIS_DOC_API = id => `/api/eee-taxi/mis/${encodeURIComponent(id)}/documents`;

// The times the map and the tracker's km are asked for, as they stand on the form (the close form has no date or
// pick-up box, so those come from the trip).
const MIS_DOC_TIMES = ["date", "pickup_time", "drop_time", "trip_end_date"];

function misDocsSection(trip) {
  const client = (trip.company_name || "").trim().toUpperCase();
  if (client !== "EY" && client !== "PWC") return "";
  const route = (trip.route_no || "").trim();
  return `<fieldset class="mis-docs" data-docs>
      <legend>Supporting documents <span class="meta">optional</span></legend>
      <p class="field-hint">${route
        ? `Filed under DS no/Route No <b>${rcEsc(route)}</b>, so the invoice picks them up by itself. Attach a photo or PDF, or copy a screenshot, click the row's paste box and press <kbd>Ctrl+V</kbd>.`
        : "This trip has no DS no/Route No yet, so a document has nothing to hang on. Fill it in first."}</p>
      <div class="mis-doc-rows" data-doclist><span class="meta">Reading what is already filed…</span></div>
    </fieldset>`;
}

// What is filed already, and whether a map can be drawn. One small read when the form opens.
async function misDocsLoad(form, base) {
  const box = form.querySelector("[data-doclist]");
  if (!box) return null;
  form._docTrip = base.id;
  form._docBase = base;
  try {
    const state = await api(MIS_DOC_API(base.id));
    form._docs = state;
    misDocsRows(form, state);
    return state;
  } catch (error) {
    box.innerHTML = `<span class="text-err">${rcEsc(error.message)}</span>`;
    return null;
  }
}
// The window as typed, so a map previewed for other times is known to be stale; and whether there is one at all.
function misDocWindow(form) {
  const v = { ...(form._docBase || {}), ...misFormValues(form) };
  return MIS_DOC_TIMES.map(key => v[key] || "").join("|");
}
function misDocTimesReady(form) { return misDuration({ ...(form._docBase || {}), ...misFormValues(form) }) !== ""; }

function misDocShort(name) { return name.length > 26 ? `${name.slice(0, 16)}…${name.slice(-8)}` : name; }
function misDocSay(form, text, ok = false) {
  const err = form.querySelector("[data-err]");
  if (err) { err.className = ok ? "mis-ok" : "text-err"; err.textContent = text; }
}

function misDocsRows(form, state) {
  const box = form.querySelector("[data-doclist]");
  const picked = form._docPick || (form._docPick = {});
  const keys = state.categories || [];
  const canEdit = eeeCan("mis.trips", "e");
  const now = misDocWindow(form);
  box.innerHTML = keys.map(key => {
    const files = (state.files || {})[key] || [], mine = picked[key] || [];
    const label = MIS_DOC_LABELS[key] || key;
    // The map is the tracker's to draw while nothing is filed or picked on the GPS row; the dispatcher may set it
    // aside and attach or paste his own (the user, 23 Dec 2026).
    const tracker = key === "gps" && state.map, auto = tracker && !files.length && !mine.length;
    const onFile = files.map(f => `<span class="mis-doc-file">
        <button type="button" class="mis-doc-open" data-open="${rcEsc(f.id)}" data-name="${rcEsc(f.filename)}" data-type="${rcEsc(f.content_type)}"
          title="Open ${rcEsc(f.filename)}">${/^image\//.test(f.content_type) ? "🖼 " : "📄 "}${rcEsc(misDocShort(f.filename))}</button>
        ${canEdit ? `<button type="button" class="mis-doc-x" data-remove="${rcEsc(f.id)}" data-name="${rcEsc(f.filename)}" title="Remove ${rcEsc(f.filename)} from the file">×</button>` : ""}</span>`).join("");
    const toSend = mine.map((f, i) => `<span class="mis-doc-file new" title="${rcEsc(f.name)} — goes up when you save">
        ${/^image\//.test(f.type) ? `<img class="mis-doc-thumb" alt="" data-thumb="${key}:${i}">` : '<span class="mis-doc-pdf">PDF</span>'}
        <span class="mis-doc-nm2">${rcEsc(misDocShort(f.name))}</span>
        <button type="button" class="mis-doc-x" data-unpick="${key}:${i}" title="Do not attach this">×</button></span>`).join("");
    let drawn = "";
    if (auto && form._docAuto) {
      const stale = form._docAuto.window !== now;
      drawn = `<span class="mis-doc-file new auto" title="Drawn from the cab's tracker for the times as typed; filed when you save">
          <img class="mis-doc-thumb" alt="" data-autothumb>
          <span class="mis-doc-nm2">Tracker's map · ${rcEsc(String(form._docAuto.points))} points${stale ? " · <b>times changed: preview again</b>" : ""}</span>
          <button type="button" class="mis-doc-open" data-autoopen>Open</button>
          <button type="button" class="mis-doc-x" data-autox title="Set the tracker's map aside and attach or paste your own">×</button></span>`;
    }
    const empty = !files.length && !mine.length && !drawn
      ? `<span class="meta">${!auto ? "none yet" : form._docNoAuto ? "the tracker's map is set aside: attach or paste your own, or Preview to draw it again"
        : "drawn from the cab's tracker when you save; Preview shows it first"}</span>` : "";
    const why = key === "gps" && !state.map && state.why ? `<span class="meta">${rcEsc(state.why)}</span>` : "";
    const preview = tracker && canEdit
      ? `<button type="button" class="btn sm secondary" data-preview="${files.length ? "redraw" : "preview"}" title="${files.length
        ? "Draw the map again from the tracker, for the times as they stand now, in place of the one filed"
        : "Draw the map from the tracker for the times as typed, before anything is saved"}">${files.length ? "Redraw" : form._docAuto ? "Preview again" : "Preview the map"}</button>` : "";
    return `<div class="mis-doc-row" data-row="${key}">
        <span class="mis-doc-nm">${rcEsc(label)}</span>
        <span class="mis-doc-body">${onFile}${toSend}${drawn}${empty}${why}</span>
        <span class="mis-doc-acts">${preview}
          <label class="btn sm secondary mis-doc-pick">Attach<input type="file" accept="${MIS_DOC_ACCEPT}" multiple data-doc="${key}" hidden></label>
          <input type="text" class="mis-doc-pastebox" data-pastebox="${key}" placeholder="Paste here · Ctrl+V" autocomplete="off" spellcheck="false"
            aria-label="Paste a copied screenshot as ${rcEsc(label)}" title="Click here, then press Ctrl+V: a copied screenshot or picture lands on this row">
        </span></div>`;
  }).join("");
  box.querySelectorAll("img[data-thumb]").forEach(img => {
    const [key, i] = img.dataset.thumb.split(":"), file = (picked[key] || [])[Number(i)];
    if (file) { img.src = URL.createObjectURL(file); img.onload = () => URL.revokeObjectURL(img.src); }
  });
  const autoThumb = box.querySelector("img[data-autothumb]");
  if (autoThumb && form._docAuto) { autoThumb.src = URL.createObjectURL(form._docAuto.blob); autoThumb.onload = () => URL.revokeObjectURL(autoThumb.src); }
  box.querySelectorAll("[data-doc]").forEach(input => {
    input.onchange = () => misDocsPick(form, state, input.dataset.doc, [...(input.files || [])]);
  });
  // The paste box: Ctrl+V with the box clicked puts a copied picture on its own row and nowhere else (the user,
  // 23 Dec 2026, after an Excel cell meant for the odometer landed in Parking). Typed text means nothing in it.
  box.querySelectorAll("[data-pastebox]").forEach(input => {
    input.addEventListener("paste", event => misDocsPasteInto(form, state, input.dataset.pastebox, event));
    input.addEventListener("input", () => { input.value = ""; });
    input.addEventListener("keydown", event => { if (event.key === "Enter") event.preventDefault(); });
  });
  box.querySelectorAll("[data-unpick]").forEach(b => {
    b.onclick = () => { const [key, i] = b.dataset.unpick.split(":"); (picked[key] || []).splice(Number(i), 1); misDocsRows(form, state); };
  });
  box.querySelectorAll("[data-open]").forEach(b => { b.onclick = () => misDocOpen(form._docTrip, b.dataset.open, b.dataset.name, b.dataset.type); });
  box.querySelectorAll("[data-remove]").forEach(b => { b.onclick = () => misDocRemove(form, state, b.dataset.remove, b.dataset.name, b); });
  box.querySelectorAll("[data-preview]").forEach(b => { b.onclick = () => (b.dataset.preview === "redraw" ? misDocRedraw(form, state, b) : misDocPreview(form, state, b)); });
  const autoOpen = box.querySelector("[data-autoopen]");
  if (autoOpen) autoOpen.onclick = () => misDocView("GPS map (not saved yet)", "image/png", async () => form._docAuto.blob);
  const autoX = box.querySelector("[data-autox]");
  if (autoX) autoX.onclick = () => { form._docAuto = null; form._docNoAuto = true; misDocsRows(form, state); };
}

// Files picked for a category, kept until the trip saves. A file the server would refuse is refused here.
async function misDocsPick(form, state, key, files) {
  const picked = form._docPick || (form._docPick = {});
  const list = picked[key] || (picked[key] = []);
  let added = 0;
  for (const chosen of files) {
    const file = await dcFit(chosen);
    if (file.size > DC_MAX_BYTES) { misDocSay(form, `${file.name} is over 4 MB.`); continue; }
    if (!/^(image\/(png|jpeg|webp)|application\/pdf)$/.test(file.type) && !/\.(pdf|png|jpe?g|webp)$/i.test(file.name)) {
      misDocSay(form, `${file.name}: attach a PDF, PNG, JPG or WebP.`);
      continue;
    }
    list.push(file);
    added += 1;
  }
  misDocsRows(form, state);
  const again = form.querySelector(`[data-pastebox="${key}"]`);
  if (again && added) again.placeholder = `${added > 1 ? `${added} added` : "Added"} · paste more`;
}

function misDocsPasteFiles(items, key) {
  const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  return items.map((blob, n) => new File([blob], `${MIS_DOC_LABELS[key] || key} ${stamp}${n ? `-${n + 1}` : ""}.${(blob.type.split("/")[1] || "png").replace("jpeg", "jpg")}`, { type: blob.type }));
}

// Ctrl+V in a row's paste box: the pictures on the clipboard land on that row. The box takes pictures alone, so a
// copied Excel cell (which carries a picture of itself) pasted into a number box never reaches a document.
function misDocsPasteInto(form, state, key, event) {
  event.preventDefault();
  const items = [...((event.clipboardData && event.clipboardData.items) || [])].filter(item => item.type.startsWith("image/"));
  if (!items.length) { misDocSay(form, "Nothing to paste: copy a screenshot or a picture first, then press Ctrl+V in the box."); return; }
  misDocsPick(form, state, key, misDocsPasteFiles(items.map(item => item.getAsFile()).filter(Boolean), key));
  misDocSay(form, `Pasted on ${MIS_DOC_LABELS[key] || key}. It goes up when you save.`, true);
  const box = form.querySelector(`[data-pastebox="${key}"]`);
  if (box) box.focus();
}

// A document opens in a viewer of its own: a picture as a picture, a PDF in a frame. ``load`` gives the bytes.
async function misDocView(name, type, load) {
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop mis-docview";
  wrap.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-label="${rcEsc(name)}">
      <div class="dm-head"><div><h3>${rcEsc(name)}</h3></div>
        <div class="mis-docview-acts"><a class="btn secondary sm" data-download hidden>Download</a><button type="button" class="btn secondary sm" data-close>Close</button></div></div>
      <div class="mis-docview-body"><p class="meta">Opening…</p></div></div>`;
  document.body.appendChild(wrap);
  const close = () => { wrap.remove(); if (wrap._url) URL.revokeObjectURL(wrap._url); };
  wrap.querySelector("[data-close]").onclick = close;
  wrap.addEventListener("click", event => { if (event.target === wrap) close(); });
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") { event.stopPropagation(); close(); } });
  wrap.tabIndex = -1;
  wrap.focus();
  try {
    const blob = await load();
    const url = URL.createObjectURL(blob);
    wrap._url = url;
    const body = wrap.querySelector(".mis-docview-body");
    if (/^image\//.test(type || blob.type)) {
      body.innerHTML = `<img alt="${rcEsc(name)}">`;
      body.firstChild.src = url;
    } else {
      body.innerHTML = `<iframe title="${rcEsc(name)}"></iframe>`;
      body.firstChild.src = url;
    }
    const link = wrap.querySelector("[data-download]");
    link.href = url; link.download = name; link.hidden = false;
  } catch (error) { wrap.querySelector(".mis-docview-body").innerHTML = `<p class="text-err">${rcEsc(error.message)}</p>`; }
}
// A filed document, fetched with the login.
function misDocOpen(tripId, fileId, name, type) {
  return misDocView(name, type, async () => {
    const response = await fetch(`${MIS_DOC_API(tripId)}/${encodeURIComponent(fileId)}`, { headers: { Authorization: `Bearer ${authToken}` } });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || `The server answered ${response.status}.`);
    return response.blob();
  });
}

// The map drawn for the times as typed and shown before anything is saved (the user, 23 Dec 2026: "why would i save
// without check"); what is accepted goes up with the save, so the tracker is asked once.
async function misDocPreview(form, state, button) {
  if (!misDocTimesReady(form)) { misDocSay(form, "Fill in the drop time first: the map is drawn for the pick-up to drop window."); return; }
  const v = { ...(form._docBase || {}), ...misFormValues(form) };
  button.disabled = true;
  button.textContent = "Drawing…";
  try {
    const response = await fetch(`/api/eee-taxi/mis/${encodeURIComponent(form._docTrip)}/gps-map/preview`, {
      method: "POST", headers: { Authorization: `Bearer ${authToken}`, "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(MIS_DOC_TIMES.map(key => [key, v[key] || ""]))) });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail || `The server answered ${response.status}.`);
    const blob = await response.blob();
    form._docAuto = { blob, window: misDocWindow(form), points: Number(response.headers.get("X-Map-Points") || 0) };
    form._docNoAuto = false;
    misDocsRows(form, state);
    misDocSay(form, "Map drawn from the tracker. It is filed when you save; press × on it to attach or paste your own instead.", true);
  } catch (error) { misDocSay(form, `The map could not be drawn: ${error.message}`); misDocsRows(form, state); }
}

async function misDocRemove(form, state, fileId, name, button) {
  if (!(await ask(`Remove ${name} from this trip's file? The invoice will not carry it.`, { okText: "Remove", danger: true }))) return;
  button.disabled = true;
  try {
    const out = await api(`${MIS_DOC_API(form._docTrip)}/${encodeURIComponent(fileId)}`, { method: "DELETE" });
    state.filed = out.filed || {}; state.files = out.files || {};
    misDocsRows(form, state);
    misDocSay(form, `${name} removed.`, true);
  } catch (error) { misDocSay(form, error.message); button.disabled = false; }
}

async function misDocRedraw(form, state, button) {
  button.disabled = true;
  button.textContent = "Drawing…";
  try {
    const out = await api(`/api/eee-taxi/mis/${encodeURIComponent(form._docTrip)}/gps-map?force=true`, { method: "POST" });
    const fresh = await api(MIS_DOC_API(form._docTrip));
    state.filed = fresh.filed || {}; state.files = fresh.files || {};
    form._docAuto = null;
    misDocsRows(form, state);
    misDocSay(form, out.drawn ? `Map drawn again from the tracker (${out.points} points).` : "The map is as it was.", true);
  } catch (error) { misDocSay(form, error.message); misDocsRows(form, state); }
}

// After the trip has saved: send whatever was picked, then the map -- the one previewed and accepted, or drawn now
// when the pick-up and drop times are in and nothing of the dispatcher's own stands in for it. On any save, not
// only a close (the user, 23 Dec 2026: "i cant see gps even when i save"). Returns what to say, and the map's file
// so the message can offer to open it.
async function misDocsSend(form, tripId) {
  const picked = form._docPick || {}, state = form._docs || {};
  let filed = 0;
  const trouble = [];
  for (const key of Object.keys(picked)) {
    for (const file of picked[key] || []) {
      const body = new FormData();
      body.append("category", key);
      body.append("file", file, file.name);
      try {
        await api(MIS_DOC_API(tripId), { method: "POST", body });
        filed += 1;
      } catch (error) { trouble.push(`${MIS_DOC_LABELS[key] || key} (${misDocShort(file.name)}): ${error.message}`); }
    }
  }
  let map = "", mapFile = null;
  const own = (picked.gps || []).length > 0 || ((state.files || {}).gps || []).length > 0;
  if (state.map && !own && !form._docNoAuto && misDocTimesReady(form)) {
    try {
      const auto = form._docAuto;
      if (auto && auto.window === misDocWindow(form)) {
        const body = new FormData();
        body.append("file", auto.blob, "map.png");
        await api(`/api/eee-taxi/mis/${encodeURIComponent(tripId)}/gps-map/keep`, { method: "POST", body });
        map = `Map filed (${auto.points} tracker points).`;
      } else {
        const out = await api(`/api/eee-taxi/mis/${encodeURIComponent(tripId)}/gps-map`, { method: "POST" });
        map = out.drawn ? `Map drawn from the tracker (${out.points} points).` : "";
      }
      const fresh = await api(MIS_DOC_API(tripId)).catch(() => null);
      mapFile = fresh && fresh.files && fresh.files.gps ? fresh.files.gps[0] : null;
    } catch (error) { trouble.push(`GPS map: ${error.message}`); }
  }
  return { filed, map, mapFile, trouble, tripId };
}

// ---- the km and odometers, from the same tracker (the user, 23 Dec 2026) ----
// "cant we pick odometer start and end ... make sure this api km arent the final user can edit as well". The three
// boxes are filled and marked, never locked; a cab whose tracker is not working is skipped by the server with a note.

// A number box takes digits and one point, whatever is typed or pasted into it (the user, 23 Dec 2026: "odometer
// should only accept digits no image or anything else"); Driver Hours also takes 4:30.
function misNumeric(text, hours = false) {
  let clean = String(text || "").replace(hours ? /[^\d.:]/g : /[^\d.]/g, "");
  for (const mark of hours ? [".", ":"] : ["."]) {
    const at = clean.indexOf(mark);
    if (at >= 0) clean = clean.slice(0, at + 1) + clean.slice(at + 1).split(mark).join("");
  }
  return clean;
}
function misNumericBox(input) {
  const clean = misNumeric(input.value, input.dataset.num === "hours");
  if (clean !== input.value) input.value = clean;
  if (input.dataset.auto === "tracker") delete input.dataset.auto;   // typed over: the tracker's figure is no longer the box's
}

// Ask the tracker for the pick-up to drop window as typed and fill Start Odometer, End Odometer and Total kms. On a
// press every box is filled; when it runs by itself (the drop time just typed) only empty boxes are, and the same
// window is never asked for twice.
async function misTrackerFill(form, base, auto = false) {
  const button = form.querySelector("[data-tracker]");
  if (!button || !base.id || button.closest(".mis-tracker").style.display === "none") return;
  const v = { ...base, ...misFormValues(form) };
  const boxes = ["start_odometer", "end_odometer", "total_kms"];
  if (auto && boxes.every(key => v[key])) return;
  if (misDuration(v) === "") {
    if (!auto) misHint(form, "tracker_km", "Fill in the drop time first: the tracker is asked for the pick-up to drop window.", false);
    return;
  }
  const window = MIS_DOC_TIMES.map(key => v[key] || "").join("|");
  if (auto && form._trackerAsked === window) return;
  form._trackerAsked = window;
  button.disabled = true;
  const was = button.textContent;
  button.textContent = "Asking the tracker…";
  try {
    const out = await api(`/api/eee-taxi/mis/${encodeURIComponent(base.id)}/tracker-km`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(MIS_DOC_TIMES.map(key => [key, v[key] || ""]))) });
    if (!out.filled) { misHint(form, "tracker_km", out.note, false); return; }
    const put = (key, value) => {
      const input = form.querySelector(`[data-m="${key}"]`);
      if (!input || value === null || value === undefined || (auto && input.value)) return;
      input.value = String(value);
      input.dataset.auto = "tracker";
    };
    const odometers = out.start_odo !== null && out.end_odo !== null;
    put("start_odometer", out.start_odo);
    put("end_odometer", out.end_odo);
    put("total_kms", misTrim(odometers ? out.end_odo - out.start_odo : out.distance));
    misRecalc(form, base, "total_kms");
    misHint(form, "tracker_km", `From the tracker: ${misTrim(out.distance)} km${odometers ? `, odometer ${out.start_odo} to ${out.end_odo}` : ""}. Type over any box to change.`, true);
    misQuoteSoon(form, base);
  } catch (error) { misHint(form, "tracker_km", `The tracker could not be asked: ${error.message}`, false); }
  finally { button.disabled = false; button.textContent = was; }
}

// The "View map" action on the saved message, so the map can be seen the moment it is drawn.
function misDocsMessageAction(paper) {
  if (!paper || !paper.mapFile) return null;
  return { label: "View map", fn: () => misDocOpen(paper.tripId, paper.mapFile.id, paper.mapFile.filename, paper.mapFile.content_type) };
}

function misPipelineButton(base, isNew, closing) {
  if (closing || (base.status === "Closed" && !base.in_pipeline)) return "";
  const out = !!base.in_pipeline;
  if (!out && (base.date || misIstToday()) < misIstToday()) return "";
  const label = out ? "Save &amp; remove from pipeline" : isNew ? "Add to pipeline" : "Save &amp; add to pipeline";
  const title = `Saves the trip in the MIS and ${out ? "stops showing it" : "also shows it"} in the Pipeline view`
    + (out ? "" : ". The cab and driver can be assigned later");
  return `<button type="button" class="btn secondary" data-pipe title="${title}">${label}</button>`;
}
function misOpenForm(trip = null, mode = trip ? "edit" : "new", seed = null) {
  if (!trip && mode !== "new") return;
  const isNew = mode === "new", closing = mode === "close";
  const company = misOneClient(), from = _mis.from;
  const base = trip || { date: from && from === _mis.to ? from : misIstToday(), company_name: company, dispatcher_name: misMe(), ...(seed || {}) };
  const values = closing && !base.duty_closed_by ? { ...base, duty_closed_by: misMe() } : base;
  const sections = MIS_SECTIONS.filter(([part, , fields]) => !closing || part === "closing").map(([part, title, fields]) => {
    const shown = fields.filter(([key]) => !key.startsWith("mmt_") || values.company_name === "MMT")
      .filter(([key]) => key !== "b2c_payment_status" || !closing || values.company_name === "B2C");
    return { part, html: `<fieldset><legend>${title}</legend><div class="mis-grid">${shown.map(f => misField(f, values[f[0]])).join("")}</div></fieldset>` };
  });
  const dispatch = sections.filter(s => s.part === "dispatch").map(s => s.html).join("");
  const closeHtml = sections.filter(s => s.part === "closing").map(s => s.html).join("");
  const title = isNew ? "New trip" : closing ? "Close duty" : "Edit trip";
  const sub = isNew ? "Fields marked * are needed to open the trip. Whoever closes the duty adds hub out, fare, drop time and kms later."
    : closing ? "Fill what the duty slip shows. Fields marked * are needed to close the duty."
    : `Last saved by ${base.updated_by || base.created_by}${base.source === "mmt_upload" ? " · uploaded from MMT" : base.source === "copy" ? " · copied from an earlier trip" : ""}`;
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<form class="modal mis-form" role="dialog" aria-modal="true" aria-labelledby="misFormTitle" novalidate>
      <h3 id="misFormTitle">${title}</h3><p class="modal-sub">${rcEsc(sub)}</p>
      ${closing ? misContext(base) : dispatch}
      ${isNew ? `<details class="mis-later"><summary>Closing details (usually filled after the trip)</summary>${closeHtml}</details>` : closeHtml}
      ${isNew ? "" : misDocsSection(values, closing)}
      <div class="mis-foot"><span data-state class="mis-state"></span><span class="text-err" data-err aria-live="assertive"></span></div>
      <div class="modal-actions">
        ${isNew || closing ? "" : '<button type="button" class="btn secondary" data-dup style="margin-right:auto;">Book again</button>'}
        <button type="button" class="btn secondary" data-cancel>Cancel</button>
        ${isNew ? '<button type="button" class="btn secondary" data-again>Save &amp; add another</button>' : ""}
        ${closing ? '<button type="button" class="btn secondary" data-next>Save &amp; next open</button>' : ""}
        <button type="submit" class="btn">Save <kbd>Ctrl+Enter</kbd></button>
        ${misPipelineButton(base, isNew, closing)}
      </div>
    </form>`;
  document.body.appendChild(wrap);
  const form = wrap.querySelector("form"), err = wrap.querySelector("[data-err]");
  form.querySelectorAll('input[type="date"]').forEach(misWrapDate);
  const close = () => wrap.remove();
  if (!isNew && form.querySelector("[data-docs]")) misDocsLoad(form, base);
  const fare = form.querySelector('[data-m="trip_fare"]');
  // A saved fare may be the rate card's (filled when the trip was saved): the first quote tells (misQuoteSoon).
  if (fare) fare.dataset.auto = fare.value ? "saved" : "1";
  const save = async after => {
    // Ctrl+Enter reaches here even while a save is running; one save at a time.
    if (form.querySelector('button[type="submit"]').disabled) return;
    // Close mode shows only the closing fields; the booking details ride along unchanged.
    const kept = Object.fromEntries([...MIS_SHEET.map(([key]) => key), "company_other", "hired", "guard_route", "trip_type", "vehicle_model", "dalmia_location"].map(key => [key, base[key] || ""]));
    const body = { ...(isNew ? {} : kept), ...misFormValues(form) };
    if (form.querySelector(".mis-date-text.bad")) { err.textContent = "Type the date as DD/MM/YYYY, for example 05/11/2026."; return; }
    if (!body.date || !body.company_name) { err.textContent = "Date and Company Name are required."; return; }
    if (body.company_name === "Others" && !body.company_other) { err.textContent = "Type the client's name for Others."; return; }
    const toPipeline = after === "pipeline";
    const gaps = isNew ? misBookingGaps(body, toPipeline) : [];
    if (gaps.length) {
      // Only the cab and driver are missing: a booking for a later day can wait for them in the pipeline.
      const onlyCrew = !toPipeline && !misBookingGaps(body, true).length;
      err.className = "text-err";
      err.textContent = "To open a trip fill in " + gaps.join(", ") + "." + (onlyCrew ? " If the cab and driver are not known yet, use Add to pipeline." : "");
      return;
    }
    // A pipeline booking that waited for its cab and driver needs them before it is closed or leaves the pipeline.
    const closingGaps = misClosingGaps(body);
    // (Only when the duty would close: a pipeline trip saved still Open may go on waiting, as the server allows.)
    const crewGaps = !isNew && base.in_pipeline && ((closing && !closingGaps.length) || toPipeline) ? misCrewGaps(body) : [];
    if (crewGaps.length) {
      err.className = "text-err";
      err.textContent = (closing ? "Before closing the duty" : "Before taking it out of the pipeline") + " assign the cab and driver: open Edit and fill in " + crewGaps.join(", ") + ".";
      return;
    }
    // Close duty saves what is filled in and the trip stays Open until every closing field is in (the user, 10 Dec 2026:
    // drop time and kms typed before the fare is known are not to be lost). A closed duty is not reopened by emptying one.
    if (misDropBeforePickup(body)) {
      err.className = "text-err";
      err.textContent = "Drop Time is before the Pick up Time: check the Drop Time and Trip End Date.";
      return;
    }
    if (closingGaps.length && base.status === "Closed") {
      err.className = "text-err";
      err.textContent = "This duty is closed: fill in " + closingGaps.join(", ") + ".";
      return;
    }
    err.textContent = "";
    form.querySelectorAll("button").forEach(b => { b.disabled = true; });
    const send = anyway => api("/api/eee-taxi/mis" + (isNew ? (toPipeline ? "?pipeline=true" : "")
        : "/" + encodeURIComponent(base.id) + (anyway ? "?allow_duplicate=true" : "")),
      { method: isNew ? "POST" : "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    try {
      try {
        await send(false);
      } catch (clash) {
        // Correcting a trip can land it on another row's pick-up time (the user, 18 Dec 2026: a time typed PM for
        // AM). The person has both in front of them, so they decide; a new booking is still refused outright.
        if (isNew || clash.status !== 409 || !clash.message.startsWith(MIS_DUPLICATE)) throw clash;
        if (!await misAskAnyway(clash.message)) {
          form.querySelectorAll("button").forEach(b => { b.disabled = false; });
          err.className = "text-err";
          err.textContent = clash.message;
          return;
        }
        await send(true);
      }
      if (toPipeline && !isNew) await misPost("/pipeline", { ids: [base.id], in_pipeline: !base.in_pipeline });
      // The documents and the map come after the trip is in: both hang on its route, and a tracker that
      // will not answer must never undo a save (22 Dec 2026).
      const paper = form.querySelector("[data-docs]") ? await misDocsSend(form, base.id) : null;
      const order = _mis.trips.map(t => t.id), at = order.indexOf(base.id);
      await misReload();
      const said = [toPipeline ? (base.in_pipeline ? "Trip saved and removed from the pipeline." : "Trip saved in the MIS and added to the pipeline.") : isNew ? "Trip booked."
        : closing && closingGaps.length ? `Saved. The duty stays Open until ${closingGaps.join(", ")} ${closingGaps.length > 1 ? "are" : "is"} filled in.` : "Trip saved."];
      if (paper && paper.filed) said.push(`${paper.filed} document${paper.filed > 1 ? "s" : ""} filed.`);
      if (paper && paper.map) said.push(paper.map);
      if (paper && paper.trouble.length) said.push(paper.trouble.join(" "));
      appSay(said.join(" "), { tone: !paper || !paper.trouble.length ? "ok" : "err", action: misDocsMessageAction(paper) });
      if (after === "again") {
        form.querySelectorAll("[data-m]").forEach(input => { if (MIS_KEEP.includes(input.dataset.m)) return; if (input.type === "checkbox") input.checked = false; else input.value = ""; });
        if (fare) fare.dataset.auto = "1";
        misRecalc(form, {});
        err.className = "mis-ok"; err.textContent = "Booked. Enter the next one.";
        form.querySelector(`[data-m="${MIS_PLATFORMS.includes(body.company_name) ? "driver_name" : "guest_name"}"]`).focus();
        return;
      }
      close();
      if (after === "next") {
        const open = _mis.trips.filter(t => t.status === "Open" && t.id !== base.id);
        // The page holds 50 trips; when none of them is open, the next open duty is on another page.
        const next = order.slice(at + 1).map(id => open.find(t => t.id === id)).find(Boolean) || open[0] || await misNextOpen();
        if (next) misOpenForm(next, "close"); else misMessage("All duties in these dates are closed.", true);
      }
    } catch (error) { err.className = "text-err"; err.textContent = error.message; }
    finally { form.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
  };
  misDriverPick(form);
  const trackerBtn = form.querySelector("[data-tracker]");
  if (trackerBtn) trackerBtn.onclick = () => misTrackerFill(form, isNew ? {} : base);
  form.addEventListener("submit", e => { e.preventDefault(); save(); });
  form.addEventListener("input", e => {
    if (e.target.dataset.num) misNumericBox(e.target);
    if (e.target.dataset.m === "driver_contact") {
      const digits = e.target.value.replace(/\D/g, "");
      e.target.value = digits.length === 12 && digits.startsWith("91") ? digits.slice(2) : digits.length === 11 && digits.startsWith("0") ? digits.slice(1) : digits;
    }
    if (e.target.dataset.m === "trip_fare") e.target.dataset.auto = e.target.value ? "0" : "1";
    if (e.target.dataset.m === "driver_hours") e.target.dataset.auto = e.target.value ? "0" : "1";
    misRecalc(form, isNew ? {} : base, e.target.dataset.m);
    if (e.target.dataset.m !== "trip_fare") misQuoteSoon(form, isNew ? {} : base);
    // A map previewed for other times says so.
    if (MIS_DOC_TIMES.includes(e.target.dataset.m) && form._docAuto && form._docs) misDocsRows(form, form._docs);
  });
  form.addEventListener("change", e => {
    const key = e.target.dataset.m;
    if (MIS_DOC_TIMES.includes(key) && form._docAuto && form._docs) misDocsRows(form, form._docs);
    // The drop time just typed on a saved trip: the tracker fills the odometers and km while they are empty.
    if (!isNew && (key === "drop_time" || key === "trip_end_date")) misTrackerFill(form, base, true);
    if (key === "company_name" && e.target.value === "__new__") { misAddClient(e.target); return; }
    // Switched to Uber or Rapido: what was typed in the fields a day does not have (package, GST, parking, ...) must not ride along hidden.
    if (key === "company_name" && MIS_PLATFORMS.includes(e.target.value)) {
      form.querySelectorAll("[data-m]").forEach(field => { if (!MIS_PLATFORM_KEYS.includes(field.dataset.m)) field.value = ""; });
      if (fare && !fare.value) fare.dataset.auto = "0";
    }
    if (["driver_id", "driver_name", "driver_contact"].includes(key)) misFillDriver(form, key);
    if (key === "cab_no") e.target.value = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (key === "dalmia_location") e.target.dataset.auto = e.target.value ? "0" : "1";
    // A Decathlon package is picked for the duty's own Trip Type: a Km to Km slab fare is not a rental package.
    if (key === "trip_type" && misFormValues(form).company_name === MIS_DECATHLON) { const pack = form.querySelector('[data-m="package"]'); if (pack) { pack.value = ""; delete pack.dataset.auto; } }
    // A Decathlon package picked by hand stays; "Choose the package" goes back to the one of the kms.
    if (key === "package" && e.target.tagName === "SELECT") e.target.dataset.auto = e.target.value ? "0" : "1";
    misRecalc(form, isNew ? {} : base);
    if (key !== "trip_fare") misQuoteSoon(form, isNew ? {} : base);
  });
  wrap.querySelector("[data-cancel]").onclick = close;
  if (isNew) wrap.querySelector("[data-again]").onclick = () => save("again");
  else if (!closing) {
    wrap.querySelector("[data-dup]").onclick = () => { close(); misOpenForm(null, "new", { ...Object.fromEntries(MIS_DISPATCH_KEYS.map(key => [key, base[key]])), dispatcher_name: misMe(), date: misIstToday(), route_no: /^\d{10}$/.test(base.route_no) ? base.route_no : "" }); };
  }
  if (closing) wrap.querySelector("[data-next]").onclick = () => save("next");
  const pipe = wrap.querySelector("[data-pipe]");
  if (pipe) pipe.onclick = () => save("pipeline");
  wrap.addEventListener("keydown", e => {
    if (e.key === "Escape" && document.body.lastElementChild === wrap) close();
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); save(closing ? "next" : undefined); }
    // Plain Enter in a field would save half a trip; Ctrl+Enter is the save shortcut.
    if (e.key === "Enter" && !e.ctrlKey && !e.metaKey && e.target.tagName === "INPUT") e.preventDefault();
  });
  misRecalc(form, isNew ? {} : base);
  misQuoteSoon(form, isNew ? {} : base);
  const firstMissing = ["drop_time", "total_kms", "trip_fare"].find(key => !values[key]);
  const focusKey = MIS_PLATFORMS.includes(values.company_name) ? (values.driver_name ? "trip_fare" : "driver_name") : isNew ? (values.company_name ? "guest_name" : "company_name") : closing ? (firstMissing === "total_kms" ? "start_odometer" : firstMissing || "drop_time") : firstMissing || "guest_name";
  (form.querySelector(`[data-m="${focusKey}"]`) || form.querySelector("[data-m]")).focus();
}

// N books a trip and / jumps to search, when the MIS page is open and you are not typing.
function misShortcut(event) {
  // Other pages keep hidden dialogs in the document, so only a visible one counts.
  const dialogOpen = [...document.querySelectorAll(".modal-backdrop")].some(m => m.getClientRects().length);
  if (!$("#pane-eee-mis").classList.contains("active") || dialogOpen) return;
  if (event.ctrlKey || event.metaKey || event.altKey || /^(INPUT|SELECT|TEXTAREA)$/.test(event.target.tagName)) return;
  if (event.key === "n" || event.key === "N") { event.preventDefault(); if (eeeCan("mis.trips", "a")) misNew(); }
  if (event.key === "/") { event.preventDefault(); misToTrips(); $("#misSearch").focus(); }
}

// ── Masters page: MongoDB rate list (one fare per billing zone) ──
const MG_URL = "/api/eee-taxi/rate-cards/mongo";
let _mg = { saved: null, editing: false };
function mgMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function mgFill(zones) {
  const off = _mg.editing ? "" : "disabled";
  $("#mgRows").innerHTML = zones.map(z => `<tr><td><input type="text" data-mg="zone" maxlength="60" value="${rcEsc(z.zone)}" ${off} aria-label="Billing zone"></td>
    <td><input type="number" data-mg="fare" min="1" step="any" value="${rcEsc(z.fare)}" ${off} aria-label="Fare in rupees"></td></tr>`).join("");
  ["#mgCancel", "#mgAdd", "#mgSave"].forEach(sel => $(sel).classList.toggle("hidden", !_mg.editing));
  $("#mgEdit").classList.toggle("hidden", _mg.editing);
}
function mgRead() {
  return [...$$("#mgRows tr")].map(tr => ({ zone: tr.querySelector('[data-mg="zone"]').value.trim(), fare: tr.querySelector('[data-mg="fare"]').value.trim() })).filter(z => z.zone);
}
function mgShow(data) {
  _mg.saved = data.rates.zones;
  $("#mgMeta").textContent = "MongoDB · " + rcMetaText(data);
  mgFill(_mg.saved);
}
async function mgLoad() {
  if (_mg.editing) return;
  try {
    const data = await api(MG_URL);
    mgShow(data);
  } catch (error) { mgMessage("Could not load the MongoDB rate list: " + error.message, false, () => mgLoad()); }
}
function mgStartEdit() {
  if (!_mg.saved) return;
  _mg.editing = true; mgFill(_mg.saved); mgMessage("Editing the MongoDB rate list. Save when ready.", true);
}
function mgCancelEdit() { _mg.editing = false; mgFill(_mg.saved); appSay(""); }
function mgAddRow() { mgFill([...mgRead(), { zone: "", fare: "" }]); }
async function mgSave() {
  const zones = mgRead();
  if (!zones.length || zones.some(z => !(Number(z.fare) > 0))) { mgMessage("Every zone needs a fare above 0."); return; }
  try {
    const data = await api(MG_URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rates: { zones } }) });
    _mg.editing = false;
    mgShow(data);
    mstDashSaved("mongo", data);
    mgMessage("MongoDB rate list saved. The next MongoDB upload uses these fares.", true);
  } catch (error) { mgMessage("Could not save: " + error.message); }
}

// ── the recycle bin (22 Dec 2026) ───────────────────────────────────────────
//
// A dispatcher deleted two trips by mistake and nothing anywhere held them, so there was no way back.
// Two things catch it now: Undo, in the message the delete leaves behind, which costs one tap in the ten
// seconds a person notices; and the Recycle bin, a table of its own under the trips, for when they
// notice tomorrow. A restore puts the trip back with its own id, so pressing Undo twice cannot double a
// booking -- and a trip put back leaves the bin, so the bin is always a list of what is still missing.

const MIS_BIN_COLUMNS = [
  { key: "date", head: "Date" },
  { key: "pickup_time", head: "Pick-up" },
  { key: "company_name", head: "Client" },
  { key: "route_no", head: "DS no/Route" },
  { key: "guest_name", head: "Guest" },
  { key: "cab_no", head: "Cab" },
  { key: "driver_name", head: "Driver" },
  { key: "pickup_zone", head: "From" },
  { key: "drop_zone", head: "To" },
  { key: "total_kms", head: "Km", num: true },
  { key: "trip_fare", head: "Fare", num: true },
];

function misDeletedMessage(result) {
  const ids = result.row_ids || [];
  appSay(`Deleted ${misPlural(result.deleted, "trip")}.`, { tone: "ok", action: ids.length ? { label: "Undo", fn: () => misUndoDelete(ids, null) } : null });
}

async function misUndoDelete(rowIds, button) {
  if (button) button.disabled = true;
  try {
    const back = await misPost("/bin/restore-rows", { ids: rowIds });
    await misReload();
    if (_mis.bin) misBinLoad();
    misMessage(back.restored
      ? `Put ${misPlural(back.restored, "trip")} back.`
      : "Those trips are already back.", true);
  } catch (error) {
    if (button) button.disabled = false;
    misMessage(error.message);
  }
}

function misBinWhen(iso) {
  const when = new Date(iso);
  return isNaN(when) ? iso : when.toLocaleString("en-IN",
    { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

// The bin opens under the trips, like the Summary does, so it is a table a person reads and picks from.
function misBinCount(waiting) {
  const badge = $("#misBinCountBadge");
  if (!badge) return;
  const many = Number(waiting) || 0;
  badge.hidden = !many;
  badge.textContent = String(many);
  $("#misBinBtn").title = many
    ? `Recycle bin: ${misPlural(many, "trip")} you can put back`
    : "Recycle bin: nothing is waiting to be put back";
}

function misBinToggle() {
  _mis.bin = !_mis.bin;
  $("#misBin").classList.toggle("hidden", !_mis.bin);
  $("#misBinBtn").classList.toggle("on", _mis.bin);
  if (_mis.bin) misBinLoad();
}

async function misBinLoad() {
  $("#misBinNote").textContent = "Looking…";
  try { _mis.binRows = (await api("/api/eee-taxi/mis/bin")) || {}; }
  catch (error) { $("#misBinNote").textContent = error.message; return; }
  misBinRender();
}

function misBinRender() {
  const body = _mis.binRows || {};
  const rows = body.rows || [];
  const since = misBinSince(body.started_on);
  $("#misBinHead").innerHTML = `<th class="tick"><input type="checkbox" id="misBinAll" onchange="misBinTickAll(this)"
      aria-label="Tick every trip"></th>`
    + MIS_BIN_COLUMNS.map(col => `<th${col.num ? ' class="num"' : ""}>${rcEsc(col.head)}</th>`).join("")
    + `<th>Deleted by</th><th>Deleted at</th>`;
  $("#misBinRows").innerHTML = rows.length
    ? rows.map(one => `<tr><td class="tick"><input type="checkbox" value="${rcEsc(one.id)}"
        onchange="misBinTicked()" aria-label="Put this trip back"></td>`
      + MIS_BIN_COLUMNS.map(col => `<td${col.num ? ' class="num"' : ""}>${rcEsc(one.trip[col.key] || "")}</td>`).join("")
      + `<td>${rcEsc((one.deleted_by || "").split("@")[0])}</td>
         <td>${rcEsc(misBinWhen(one.deleted_at))}</td></tr>`).join("")
    : `<tr><td colspan="${MIS_BIN_COLUMNS.length + 3}" class="mis-empty">The bin is empty &mdash; nothing deleted is waiting to be put back.</td></tr>`;
  $("#misBinNote").textContent = (rows.length
    ? `${misPlural(rows.length, "trip")} can be put back. A trip is kept for ${body.keep_days} days.`
    : `Nothing is waiting. A deleted trip is kept for ${body.keep_days} days.`) + (since ? ` ${since}` : "");
  $("#misBinAll").disabled = !rows.length;
  misBinTicked();
}

// The bin keeps nothing from before the day it was built, and an empty bin without that sentence reads
// as "nothing was ever deleted". Once the bin is older than it keeps, there is nothing left to warn of.
function misBinSince(startedOn) {
  if (!startedOn) return "";
  const started = new Date(startedOn + "T00:00:00");
  if (isNaN(started) || (Date.now() - started) / 86400000 > 31) return "";
  return `The bin was switched on on ${started.toLocaleDateString("en-IN",
    { day: "numeric", month: "long", year: "numeric" })}; a trip deleted before that was not kept.`;
}

function misBinTicks() { return [...$$("#misBinRows input:checked")].map(box => box.value); }

function misBinTickAll(box) {
  $$("#misBinRows input[type=checkbox]").forEach(one => { one.checked = box.checked; });
  misBinTicked();
}

function misBinTicked() {
  const many = misBinTicks().length;
  $("#misBinRestore").disabled = !many;
  $("#misBinRestore").textContent = many ? `Put ${misPlural(many, "trip")} back` : "Put back";
  $("#misBinCount").textContent = many ? `${misPlural(many, "trip")} ticked` : "";
}

function misBinRestore() {
  const ids = misBinTicks();
  if (!ids.length) return;
  rcModal({
    title: `Put ${misPlural(ids.length, "trip")} back?`,
    sub: "They go back into the MIS exactly as they were, with their own trip ids, and leave the bin.",
    okText: "Put back",
    onOk: async () => {
      const back = await misPost("/bin/restore", { ids });
      await misReload();
      await misBinLoad();
      misMessage(`Put ${misPlural(back.restored, "trip")} back.`
        + (back.already_there ? ` ${misPlural(back.already_there, "trip")} were already there.` : "")
        + (back.failed.length ? ` ${misPlural(back.failed.length, "trip")} could not be read.` : ""), true);
    },
  });
}
