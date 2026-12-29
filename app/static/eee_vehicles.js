// EEE-Taxi -> Masters -> Vehicle master, also Maintenance -> Master, on the page standard (18 Dec 2026; the user:
// "check the vehicle master in appsheet and improve this web app's master, also use intellicar for status of charging,
// location, each master should have a dashboard"). The rows are the master's (app/services/eee_taxi_vehicles.py, saved
// as a whole; a row's Edit or Delete saves the list at once); Live, Charge, Location, Km today and Driver today come from the fleet store
// Intellicar fills (eee_taxi_fleet.py: nothing here asks Intellicar; Refresh runs the fleet page's budgeted poll); the
// papers are eee_taxi_vehicle_docs.py. Prefix vm.
const VM_API = "/api/eee-taxi/vehicles";
const VM_FIELDS = {
  vehicle_no: "Vehicle registration", make: "Make", availability: "Availability", customer: "Customer (attached to)", dispatcher: "Dispatcher group",
  registration_date: "Registration date (DD/MM/YYYY)", chassis_no: "Chassis number", engine_no: "Engine number",
  insurance_expiry: "Insurance expiry (DD/MM/YYYY)", fitness_expiry: "Fitness expiry (DD/MM/YYYY)", tax_expiry: "Road tax expiry (DD/MM/YYYY)", pollution_expiry: "Pollution expiry (DD/MM/YYYY)",
  insurance_provider: "Insurance provider", insurance_policy: "Policy number",
};
const VM_SECTIONS = [["Vehicle", ["vehicle_no", "make", "customer", "dispatcher"]], ["Registration", ["registration_date", "chassis_no", "engine_no"]],
  ["Documents' validity", ["insurance_expiry", "fitness_expiry", "tax_expiry", "pollution_expiry"]], ["Insurance", ["insurance_provider", "insurance_policy"]]];
// IN/OUT is the guard's gate alone and is never typed (the user, 22 Dec 2026: "if there is no entry in guard table
// the vehicle is IN, if there is a single OUT entry the status shows as OUT"), so the form has no box for it.
// Dispatcher is picked from the list kept on the master (vmDispatchersOpen).
function vmChoices(row) {
  const names = _vm.dispatchers.slice();
  const now = (row && row.dispatcher || "").trim();
  if (now && !names.some(n => n.toLowerCase() === now.toLowerCase())) names.push(now);   // an older value stays selectable
  return { dispatcher: ["", ...names] };
}
const VM_PAPERS = [["insurance_expiry", "Insurance"], ["fitness_expiry", "Fitness"], ["tax_expiry", "Road tax"], ["pollution_expiry", "Pollution"]];
const VM_LIVE = { moving: ["Moving", "ok"], idling: ["Engine on", "warn"], parked: ["Parked", ""], no_signal: ["No signal", "bad"] };
const VM_DUE_DAYS = 30;
const VM_LOW_CHARGE = 20;
const VM_TOP = 5;             // the rankings on the Overview
const VM_OUT_LONG_H = 24;     // a cab OUT by the gate this long is something to look at
let _vm = { rows: [], live: {}, docs: {}, kinds: [], rental: {}, dispatchers: [], asOf: null, configured: null,
  meta: "", chip: "", group: "", filters: {}, sort: null, wired: false, open: "",
  out: {},      // the cabs the guard has taken OUT, by plate (the IN/OUT rule, 22 Dec 2026)
  ov: null };   // the Overview's figures from beyond the master (they ride on its own read, ?overview=1), null until read

function vmEsc(value) { return esc(value); }
function vmMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function vmCan(act) { return eeeCan("masters.vehicles", act) || eeeCan("maint.master", act); }
function vmAgo(iso) {
  if (!iso) return "never";
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}
function vmWhen(iso) { return whenText(iso); }
function vmDay(iso) { return iso ? dayText(iso) : ""; }
function vmDmy(iso) { return dmyText(iso); }

// A paper's validity against today: expired, due within 30 days, valid, or no date.
function vmExpiry(text) {
  const iso = dmyIso(text || "");
  if (!iso) return { state: "none", label: "No date", iso: "", days: null };
  const days = Math.round((Date.parse(iso) - Date.parse(misIstToday())) / 86400000);
  if (days < 0) return { state: "expired", label: days === -1 ? "Expired yesterday" : `Expired ${-days} days ago`, iso, days };
  if (days <= VM_DUE_DAYS) return { state: "due", label: days === 0 ? "Expires today" : `${days} days left`, iso, days };
  return { state: "ok", label: `Valid till ${text}`, iso, days };
}
function vmPill(e) {
  const tone = e.state === "ok" ? "ok" : e.state === "none" ? "off" : e.state === "due" ? "warn" : "bad";
  return `<span class="pg-pill ${tone}">${vmEsc(e.state === "ok" ? "Valid" : e.state === "none" ? "No date" : e.state === "due" ? e.label : "Expired")}</span>`;
}

// ---- what the fleet store says of a cab ----
function vmLive(row) { return _vm.live[row.vehicle_no] || null; }
function vmLiveText(l) { return l && l.status ? VM_LIVE[l.status] || ["–", ""] : ["No tracker", "off"]; }
function vmCharge(l) { return l && l.soc != null ? `${l.soc}%${l.charging ? (l.fast_charge ? " · fast charging" : " · charging") : ""}` : ""; }
function vmWhere(l) { return l && l.lat != null ? (l.place || vmLatLng(l)) : ""; }
// Lat, Lng and Location are two columns (the user, 29 Dec 2026): the position as the tracker gave it, and its words.
function vmLatLng(l) { return l && l.lat != null ? `${l.lat.toFixed(4)}, ${l.lng.toFixed(4)}` : ""; }
function vmMap(l) { return l && l.lat != null ? `https://www.openstreetmap.org/?mlat=${l.lat}&mlon=${l.lng}#map=16/${l.lat}/${l.lng}` : ""; }
function vmDriver(row) {
  const l = vmLive(row), r = _vm.rental[row.vehicle_no];
  if (l && l.driver) return `${l.driver.name}${l.driver.company ? " · " + l.driver.company : ""}${l.driver.open ? " · on a trip" : ""}`;
  return r ? `${r.name} (rental)` : "";
}
function vmMissing(row) {
  const have = new Set((_vm.docs[row.vehicle_no] || []).map(d => d.kind));
  return _vm.kinds.filter(k => k.required && !have.has(k.key)).map(k => k.name);
}

// ---- the table's columns (Excel-like filter and sort, eee_hr_filter.js) ----
const VM_DASH = '<span class="meta">–</span>';
const VM_COLUMNS = [
  { key: "vehicle_no", name: "Vehicle", values: r => [r.vehicle_no], cell: r => `<b>${vmEsc(r.vehicle_no)}</b>` },
  { key: "make", name: "Make", values: r => [r.make] },
  { key: "availability", name: "IN/OUT", values: r => [vmInOut(r)], cell: r => vmInOutCell(r) },
  { key: "customer", name: "Customer", values: r => [r.customer || ""] },
  { key: "dispatcher", name: "Dispatcher", values: r => [r.dispatcher || ""] },
  { key: "live", name: "Live", values: r => [vmLiveText(vmLive(r))[0]],
    cell: r => { const l = vmLive(r), [live, tone] = vmLiveText(l); return `<span class="pg-pill ${tone}">${live}</span>${l && l.seen_at ? `<div class="meta">${vmAgo(l.seen_at)}</div>` : ""}`; } },
  // The cell reads "72% - charging" (vmCharge). What the filter and the sort go by is the charge itself.
  { key: "charge", name: "Charge", number: true, values: r => [vmLive(r) && vmLive(r).soc != null ? vmLive(r).soc : ""], text: v => v === "" ? "" : `${v}%`,
    cell: r => vmEsc(vmCharge(vmLive(r))) || VM_DASH },
  { key: "latlng", name: "Lat, Lng", cls: "vm-where", values: r => [vmLatLng(vmLive(r))],
    cell: r => { const l = vmLive(r), at = vmLatLng(l), map = vmMap(l); return !at ? VM_DASH : map ? `<a href="${map}" target="_blank" rel="noopener">${vmEsc(at)}</a>` : vmEsc(at); } },
  { key: "where", name: "Location", cls: "vm-where", values: r => [(vmLive(r) || {}).place || ""],
    cell: r => { const place = (vmLive(r) || {}).place; return place ? vmEsc(place) : VM_DASH; } },
  { key: "km", name: "Km today", head: "Km<br>today", number: true, values: r => [vmLive(r) && vmLive(r).km_today != null ? vmLive(r).km_today : ""],
    cell: r => { const l = vmLive(r); return l && l.km_today != null ? String(l.km_today) : VM_DASH; } },
  { key: "driver", name: "Driver today", values: r => [vmDriver(r)], cell: r => vmEsc(vmDriver(r)) || VM_DASH },
  ...VM_PAPERS.map(([key, name]) => ({ key, name, dates: true, values: r => [vmExpiry(r[key]).iso], text: vmDmy, order: r => vmExpiry(r[key]).iso,
    cell: r => { const e = vmExpiry(r[key]); return vmPill(e) + (e.iso ? `<div class="meta">${vmEsc(r[key])}</div>` : ""); } })),
  { key: "docs", name: "Documents", head: "Documents<br>on file", values: r => { const m = vmMissing(r); return m.length ? m.map(n => `Missing ${n}`) : ["Complete"]; }, order: r => -vmMissing(r).length,
    cell: r => vmPapersCell(r) },
];
function vmInOut(row) { return _vm.out[row.vehicle_no] ? "OUT" : "IN"; }
function vmOutHours(row) { const o = _vm.out[row.vehicle_no]; return o && o.hours != null ? o.hours : null; }
function vmYear(row) { const m = /(\d{4})\s*$/.exec(row.registration_date || ""); return m ? m[1] : ""; }
function vmOv() { return _vm.ov || {}; }
function vmOf(name, row) { return (vmOv()[name] || {})[row.vehicle_no] || null; }
// A cab that has not run this month: no km on the tracker and no trip in the MIS (when that may be read).
function vmIdle(row) {
  const km = vmOf("km", row), rev = vmOf("revenue", row);
  return !(km && km.km > 0) && !(rev && rev.trips > 0);
}
function vmQuiet(row) { const l = vmLive(row); return !l || l.status === "no_signal"; }

// Every card, tile, bar and row of the Overview opens Data on one of these keys (vmDrillCard), so a
// figure is never a dead end. The group chips (make:TIGOR-EV, year:2023) go through vmPass's tail.
const VM_CHIPS = {
  "": () => true,
  in: row => vmInOut(row) === "IN",
  out: row => vmInOut(row) === "OUT",
  outlong: row => (vmOutHours(row) || 0) >= VM_OUT_LONG_H,
  road: row => { const l = vmLive(row); return !!(l && (l.status === "moving" || l.status === "idling")); },
  parked: row => { const l = vmLive(row); return !!(l && l.status === "parked"); },
  nosignal: vmQuiet,
  charging: row => { const l = vmLive(row); return !!(l && l.charging); },
  low: row => { const l = vmLive(row); return !!(l && l.soc != null && l.soc < VM_LOW_CHARGE); },
  athub: row => ((vmOv().hub || {}).at_hub || []).includes(row.vehicle_no),
  expired: row => VM_PAPERS.some(([k]) => vmExpiry(row[k]).state === "expired"),
  docs: row => vmMissing(row).length > 0,
  challans: row => !!vmOf("challans", row),
  jobs: row => !!vmOf("jobs", row),
  idle: row => !!_vm.ov && vmIdle(row),
};
function vmPass(row) {
  const c = _vm.chip;
  if (VM_CHIPS[c] && !VM_CHIPS[c](row)) return false;
  if (VM_PAPERS.some(([k]) => k === c) && !["expired", "due"].includes(vmExpiry(row[c]).state)) return false;
  if (_vm.group) {
    const at = _vm.group.indexOf(":"), key = _vm.group.slice(0, at), value = _vm.group.slice(at + 1);
    const have = key === "year" ? vmYear(row) : (row[key] || "").trim();
    if (have !== value) return false;
  }
  return true;
}
function vmShown() {
  const q = ($("#vmSearch").value || "").trim().toLowerCase();
  return _vm.rows.filter(r => vmPass(r) && (!q || `${r.vehicle_no} ${r.make} ${r.customer || ""} ${r.dispatcher || ""} ${vmDriver(r)} ${vmWhere(vmLive(r))} ${r.chassis_no || ""} ${r.engine_no || ""}`.toLowerCase().includes(q)));
}

// ---- the cards, each a filter of one click, and the group chips ----
function vmChip(chip) { _vm.chip = _vm.chip === chip ? "" : chip; vmRender(); }
function vmGroup(group) { _vm.group = _vm.group === group ? "" : group; vmRender(); }
function vmCards() {
  const rows = _vm.rows, n = rows.length, lives = rows.map(vmLive), count = test => rows.filter(test).length;
  const inside = count(r => vmInOut(r) === "IN");
  const charging = lives.filter(l => l && l.charging).length, ev = lives.filter(l => l && l.soc != null).length, low = lives.filter(l => l && l.soc != null && l.soc < VM_LOW_CHARGE).length;
  const paper = key => { const s = rows.map(r => vmExpiry(r[key]).state); return { expired: s.filter(x => x === "expired").length, due: s.filter(x => x === "due").length, none: s.filter(x => x === "none").length }; };
  const expired = count(r => VM_PAPERS.some(([k]) => vmExpiry(r[k]).state === "expired")), due = count(r => VM_PAPERS.some(([k]) => vmExpiry(r[k]).state === "due"));
  const required = _vm.kinds.filter(k => k.required), docs = count(r => vmMissing(r).length);
  // Five document cards became one: "Documents to put right" underneath already lists them worst first, and
  // a strip of nine said less than the list did (the user, 22 Dec 2026: "remove unnncesary details"). They
  // are "documents" everywhere on the page, never "papers" (the user, the same day: "rename papers to documents").
  pgCards("#vmCards", [
    { key: "", label: "Cabs", value: n, note: `${inside} IN · ${n - inside} OUT`, tone: "lead" },
    { key: "expired", label: "Documents expired", value: expired, tone: expired ? "bad" : "",
      note: `${due} more due in ${VM_DUE_DAYS} days` },
    { key: "docs", label: "No copy on file", value: docs,
      note: required.length ? `of ${required.length} required documents` : "" },
    { key: "charging", label: "Charging", value: charging,
      note: ev ? `${low} under ${VM_LOW_CHARGE}%` : "No charge reported yet" },
  ].map(card => ({ ...card, on: _vm.chip === card.key, onClick: vmChip })));
  const values = key => [...new Set(rows.map(r => (r[key] || "").trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
  const chips = [["", "All", n]];
  values("make").forEach(v => chips.push([`make:${v}`, v, count(r => (r.make || "").trim() === v)]));
  values("customer").forEach(v => chips.push([`customer:${v}`, v, count(r => (r.customer || "").trim() === v)]));
  values("dispatcher").forEach(v => chips.push([`dispatcher:${v}`, `Dispatcher ${v}`, count(r => (r.dispatcher || "").trim() === v)]));
  $("#vmChips").innerHTML = chips.map(([key, label, total]) => `<button type="button" class="mis-chip${_vm.group === key ? " on" : ""}" onclick="vmGroup(this.dataset.key)" data-key="${vmEsc(key)}">${vmEsc(label)}<b>${total}</b></button>`).join("");
  vmOverview(rows, { n, inside, charging, ev, low, expired, due, docs, required, lives, paper });
}

// ---- Overview: the fleet as it stands (UI-11; a master has no date filters, it is not a report) ----

// A card or a bar opens Data with exactly those cabs, so a figure is never a dead end. A drill clears the
// other kind of narrowing (a card the chip, a bar the group): found in the browser, 22 Dec 2026, when a
// year bar pressed after the challans row showed "0 of 90" -- the two had stacked. On Data itself the cards
// and the chips still stack, as filters do.
function vmDrill(group) {
  _vm.group = group;
  _vm.chip = "";
  pgTab("vm", "data");
  vmRender();
}

function vmGroupBars(sel, key, rows, label, read) {
  const counts = new Map();
  for (const row of rows) {
    const value = read ? read(row) : (row[key] || "").trim();
    counts.set(value || "Not set", (counts.get(value || "Not set") || 0) + 1);
  }
  const items = [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([name, count]) => ({
    key: `${key}:${name === "Not set" ? "" : name}`, label: name, value: count,
    note: `${Math.round((count / Math.max(rows.length, 1)) * 100)}% of the fleet`,
  }));
  pgBreakdown(sel, { title: label, items, onPick: group => vmDrill(group) });
}

function vmOverview(rows, f) {
  vmBand(rows, f);
  vmTopCabs(rows);
  vmDocBars(rows, f);
  vmNeeds(rows, f);
  vmChargeNow(rows, f);
  vmUse(rows);
  vmOdometer(rows);
  vmGroupBars("#vmByMake", "make", rows, "By make");
  vmGroupBars("#vmByCustomer", "customer", rows, "By customer");
  vmGroupBars("#vmByYear", "year", rows, "By registration year", vmYear);
  vmGroupBars("#vmByDispatcher", "dispatcher", rows, "By dispatcher");

  // The documents, worst first: each row opens the cabs it counts.
  const papers = VM_PAPERS.map(([key, name]) => ({ key, name, ...f.paper(key) }));
  const missing = rows.filter(row => vmMissing(row).length).length;
  const list = [
    ...papers.filter(one => one.expired).map(one => ({ tone: "red", key: one.key, t: `${one.name} expired`,
      s: `${one.due} more due within ${VM_DUE_DAYS} days · ${one.none} with no date`, n: one.expired })),
    ...papers.filter(one => !one.expired && one.due).map(one => ({ tone: "amber", key: one.key,
      t: `${one.name} due soon`, s: `within ${VM_DUE_DAYS} days`, n: one.due })),
    ...(missing ? [{ tone: "amber", key: "docs", t: "No copy on file", s: "", n: missing }] : []),
    ...papers.filter(one => !one.expired && !one.due && one.none).map(one => ({ tone: "blue", key: one.key,
      t: `${one.name} has no date`, s: "", n: one.none })),
  ];
  $("#vmPapersList").innerHTML = list.length
    ? list.map(one => `<button type="button" class="dash-row ${one.tone}" ${onAttr("vmDrillCard", one.key)}>
        <i></i><span class="t">${vmEsc(one.t)}${one.s ? `<small>${vmEsc(one.s)}</small>` : ""}</span><b>${one.n}</b></button>`).join("")
    : '<p class="dash-none">Nothing has run out and nothing is due in the next ' + VM_DUE_DAYS + ' days.</p>';

}

// ---- the Overview, detailed like the home (the user, 22 Dec 2026) ----

function vmNum(n) { return fmtNum(Math.round(Number(n) || 0)); }

// The band: the fleet right now. Each tile opens those cabs under Data; Km today opens the Fleet page.
function vmBand(rows, f) {
  const n = rows.length, out = n - f.inside;
  const road = f.lives.filter(l => l && (l.status === "moving" || l.status === "idling")).length;
  const parked = f.lives.filter(l => l && l.status === "parked").length;
  const quiet = rows.filter(vmQuiet).length;
  const hub = vmOv().hub || null;
  const km = f.lives.reduce((sum, l) => sum + (l && l.km_today ? l.km_today : 0), 0);
  const ranToday = f.lives.filter(l => l && l.km_today > 0).length;
  const tiles = [
    { v: n, l: "Cabs", note: `${f.inside} IN · ${out} OUT`, chip: "" },
    { v: out, l: "OUT of the hub", chip: "out" },
    { v: road, l: "On the road", chip: "road" },
    { v: parked, l: "Parked", chip: "parked" },
    { v: quiet, l: "No signal", chip: "nosignal", tone: quiet ? "dn" : "" },
    { v: f.charging, l: "Charging", note: `${f.low} under ${VM_LOW_CHARGE}%`, chip: "charging", tone: f.low ? "dn" : "" },
    hub && { v: hub.at_hub.length, l: "At the hub", chip: "athub",
             note: hub.spots ? "" : "no branch location set yet" },
    { v: vmNum(km), l: "Km today", note: `${ranToday} cabs ran`, fleet: true },
  ].filter(Boolean);
  $("#vmBand").innerHTML = tiles.map(t => {
    const body = `<b>${vmEsc(t.v)}</b><span>${vmEsc(t.l)}</span>${t.note ? `<em class="${t.tone || ""}">${vmEsc(t.note)}</em>` : ""}`;
    if (t.fleet) {
      return eeeCan("ops.fleet", "s")
        ? `<a href="#eee-fleet" onclick="event.preventDefault(); shellOpen('ops.fleet')" title="Open the Fleet page">${body}</a>`
        : `<div>${body}</div>`;
    }
    return `<a href="#eee-rates/vehicles" ${onAttr("vmDrillCard", t.chip)} title="Open these cabs">${body}</a>`;
  }).join("");
}

// One ranked row, as the home's Top clients and Top drivers draw theirs: a place, the cab, a line of
// detail, the figure, and a bar against the leader. It opens the cab's own dashboard (eee_about.js).
function vmRankRow(n, plate, meta, figure, share) {
  return `<button type="button" class="dash-rank${n < 3 ? " top" : ""}" ${onAttr("abCabOpen", plate)} title="Open the dashboard of ${vmEsc(plate)}">
    <span class="dash-pos p${n + 1}">${n + 1}</span><span class="t">${vmEsc(plate)}<small>${vmEsc(meta)}</small></span>
    <em>${vmEsc(figure)}</em><i class="dash-share"><s style="width:${Math.max(2, Math.round(share * 100))}%"></s></i></button>`;
}

// The two rankings of the month (the user: "Revenue, KM both"), top five each.
function vmTopCabs(rows) {
  const ov = vmOv(), known = new Map(rows.map(r => [r.vehicle_no, r]));
  const make = plate => (known.get(plate) || {}).make || "";
  const km = ov.km || {}, rev = ov.revenue || null;
  const revBox = $("#vmTopRev"), kmBox = $("#vmTopKm");
  if (!rev) {
    $("#vmTopRevSub").textContent = "";
    revBox.innerHTML = `<p class="dash-none">${_vm.ov ? "Needs See on MIS Trips." : "The figures could not be read."}</p>`;
  } else {
    const list = Object.entries(rev).filter(([p, one]) => known.has(p) && one.fare > 0).sort((a, b) => b[1].fare - a[1].fare);
    const lead = list.length ? list[0][1].fare : 1;
    $("#vmTopRevSub").textContent = list.length ? `${list.length} cabs earned` : "";
    revBox.innerHTML = list.length ? list.slice(0, VM_TOP).map(([p, one], i) => vmRankRow(i, p,
      `${make(p)} · ${vmNum(one.trips)} trips${km[p] ? ` · ${vmNum(km[p].km)} km` : ""}`, hrMoney(one.fare), one.fare / lead)).join("")
      : '<p class="dash-none">No trip on one of our cabs this month yet.</p>';
  }
  const ran = Object.entries(km).filter(([p, one]) => known.has(p) && one.km > 0).sort((a, b) => b[1].km - a[1].km);
  const top = ran.length ? ran[0][1].km : 1;
  $("#vmTopKmSub").textContent = ran.length ? `${ran.length} cabs ran` : "";
  kmBox.innerHTML = !_vm.ov ? '<p class="dash-none">The figures could not be read.</p>'
    : ran.length ? ran.slice(0, VM_TOP).map(([p, one], i) => vmRankRow(i, p,
      `${make(p)} · ${one.days} days${rev && rev[p] ? ` · ${hrMoney(rev[p].fare)}` : ""}`, `${vmNum(one.km)} km`, one.km / top)).join("")
    : '<p class="dash-none">No km from the trackers this month yet.</p>';
}

// A stacked bar a document across the fleet: valid, due, expired, no date. The bar opens the cabs
// whose copy of it is expired or due, as the card of the same name does.
function vmDocBars(rows, f) {
  const n = Math.max(rows.length, 1);
  const seg = (cls, v) => v ? `<b class="${cls}" style="width:${(v / n) * 100}%"></b>` : "";
  $("#vmDocBars").innerHTML = VM_PAPERS.map(([key, name]) => {
    const p = f.paper(key), ok = rows.length - p.expired - p.due - p.none;
    return `<button type="button" class="vm-stack" ${onAttr("vmDrillCard", key)} title="Open the cabs whose ${vmEsc(name.toLowerCase())} is expired or due">
      <span class="t">${vmEsc(name)}</span><i>${seg("ok", ok)}${seg("warn", p.due)}${seg("bad", p.expired)}${seg("off", p.none)}</i>
      <small>${ok} valid · ${p.due} due · ${p.expired} expired · ${p.none} no date</small></button>`;
  }).join("");
}

// What needs someone, across every page the user may see: each row opens those cabs.
function vmNeeds(rows, f) {
  const ov = vmOv();
  const quiet = rows.filter(vmQuiet).length;
  const withChallans = ov.challans ? rows.filter(r => vmOf("challans", r)) : null;
  const penalty = withChallans ? withChallans.reduce((sum, r) => sum + vmOf("challans", r).amount, 0) : 0;
  const onJobs = ov.jobs ? rows.filter(r => vmOf("jobs", r)).length : null;
  const idle = _vm.ov ? rows.filter(vmIdle).length : null;
  const outLong = rows.filter(r => (vmOutHours(r) || 0) >= VM_OUT_LONG_H).length;
  const list = [
    f.expired && { tone: "red", key: "expired", t: "Documents expired", s: `${f.due} more due within ${VM_DUE_DAYS} days`, n: f.expired },
    withChallans && withChallans.length && { tone: "red", key: "challans", t: "Unpaid challans", s: `${hrMoney(penalty)} across these cabs`, n: withChallans.length },
    f.docs && { tone: "amber", key: "docs", t: "No copy on file", s: "", n: f.docs },
    onJobs && { tone: "amber", key: "jobs", t: "On an open job card", s: "", n: onJobs },
    outLong && { tone: "amber", key: "outlong", t: `OUT over ${VM_OUT_LONG_H} hours`, s: "", n: outLong },
    f.low && { tone: "amber", key: "low", t: `Charge under ${VM_LOW_CHARGE}%`, s: "", n: f.low },
    quiet && { tone: "amber", key: "nosignal", t: "No tracker signal", s: "", n: quiet },
    idle && { tone: "blue", key: "idle", t: "Not run this month", s: "", n: idle },
  ].filter(Boolean);
  $("#vmNeedList").innerHTML = list.length
    ? list.map(one => `<button type="button" class="dash-row ${one.tone}" ${onAttr("vmDrillCard", one.key)}>
        <i></i><span class="t">${vmEsc(one.t)}${one.s ? `<small>${vmEsc(one.s)}</small>` : ""}</span><b>${one.n}</b></button>`).join("")
    : '<p class="dash-none">Nothing needs anyone right now.</p>';
}

// The charge across the fleet, in four bands, and how many are on charge.
function vmChargeNow(rows, f) {
  const socs = f.lives.filter(l => l && l.soc != null).map(l => l.soc);
  const band = (from, to) => socs.filter(s => s >= from && s < to).length;
  $("#vmChargeBands").innerHTML = [["good", band(80, 101), "80% and over"], ["cool", band(50, 80), "50 to 79%"],
    ["fair", band(VM_LOW_CHARGE, 50), `${VM_LOW_CHARGE} to 49%`], ["bad", band(0, VM_LOW_CHARGE), `under ${VM_LOW_CHARGE}%`]]
    .map(([tone, count, label]) => `<div class="dash-band ${tone}"><b>${count}</b><span>${label}</span></div>`).join("");
  $("#vmChargeNote").innerHTML = socs.length
    ? `<b>${f.charging} charging now</b> · ${socs.length} of ${rows.length} cabs report a charge${_vm.asOf ? ` · readings ${vmEsc(vmAgo(_vm.asOf))}` : ""}.`
    : "No cab has reported a charge yet.";
}

// How much of the fleet worked the month, and the km by make (the two EVs against each other).
function vmUse(rows) {
  const box = $("#vmUse");
  if (!_vm.ov) { box.innerHTML = '<p class="dash-none">The figures could not be read.</p>'; return; }
  const km = vmOv().km || {}, n = rows.length;
  const ran = rows.filter(r => !vmIdle(r)).length, share = n ? Math.round((ran / n) * 100) : 0;
  const total = rows.reduce((sum, r) => sum + ((km[r.vehicle_no] || {}).km || 0), 0);
  const byMake = new Map();
  rows.forEach(r => { const k = (r.make || "").trim() || "Not set"; byMake.set(k, (byMake.get(k) || 0) + ((km[r.vehicle_no] || {}).km || 0)); });
  const makes = [...byMake.entries()].filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1])
    .map(([k, v]) => `<li><b>${vmEsc(k)}</b> ${vmNum(v)} km</li>`).join("");
  $("#vmUseSub").textContent = `${vmOv().month.label}, to date`;
  box.innerHTML = `<div class="dash-dial"><div class="ring" style="--pc:${share}%"><i>${share}%</i></div>
    <ul><li><b>${ran}</b> of ${n} cabs ran</li><li><b>${n - ran}</b> did not turn a wheel</li>
      <li><b>${vmNum(total)}</b> km in all${ran ? ` · ${vmNum(total / ran)} a running cab` : ""}</li></ul></div>
    ${makes ? `<ul class="vm-makes">${makes}</ul>` : ""}`;
}

// The cabs with the most on the clock, against the fleet's average: the service and replacement signal.
function vmOdometer(rows) {
  const have = rows.map(r => [r, vmLive(r)]).filter(([, l]) => l && l.odometer != null);
  if (!have.length) {
    $("#vmOdo").innerHTML = '<p class="dash-none">No odometer reading from the trackers yet.</p>';
    $("#vmOdoNote").textContent = "";
    return;
  }
  const sorted = have.sort((a, b) => b[1].odometer - a[1].odometer), lead = sorted[0][1].odometer || 1;
  const average = have.reduce((sum, [, l]) => sum + l.odometer, 0) / have.length;
  $("#vmOdo").innerHTML = sorted.slice(0, VM_TOP).map(([r, l], i) => vmRankRow(i, r.vehicle_no,
    `${r.make}${vmYear(r) ? ` · registered ${vmYear(r)}` : ""}`, `${vmNum(l.odometer)} km`, l.odometer / lead)).join("");
  $("#vmOdoNote").innerHTML = `Fleet average <b>${vmNum(average)} km</b> over the ${have.length} cabs with a reading.`;
}

// A papers or live row opens Data filtered by the card of the same name.
function vmDrillCard(chip) {
  _vm.chip = chip;
  _vm.group = "";
  pgTab("vm", "data");
  vmRender();
}

// ---- the list: a table on a computer, cards on a phone ----
function vmRender() {
  const table = FILTER_TABLES.vm;
  if (!table) return;
  vmCards();
  pgRender({
    name: "vm", body: "#vmBody", table: "#vmRows", list: "#vmList", count: "#vmCount", noun: "cabs",
    key: r => r.vehicle_no, rows: vmShown, total: () => _vm.rows.length, empty: _vm.rows.length ? "No cab matches." : "No cabs in the master yet.",
    click: r => vmDetails(r.vehicle_no), acts: r => vmActs(r),
    main: r => `${vmEsc(r.vehicle_no)} <span class="meta">${vmEsc(r.make)}</span>`,
    meta: r => vmEsc([r.customer, r.dispatcher ? `Dispatcher ${r.dispatcher}` : "", vmDriver(r)].filter(Boolean).join(" · ") || "No driver today"),
    line: r => vmWarnings(r).map(words => `<span class="vm-warn">${vmEsc(words)}</span>`),
    side: r => { const [live, tone] = vmLiveText(vmLive(r)); return `<span class="pg-pill ${tone}">${live}</span>`; },
    note: r => { const l = vmLive(r); return vmEsc([vmCharge(l), l && l.km_today != null ? `${l.km_today} km today` : ""].filter(Boolean).join(" · ")); },
    cardActs: r => pgAct("View", onAttr("vmDetails", r.vehicle_no)) + vmActs(r, true),
  });
  const out = _vm.rows.filter(r => vmInOut(r) === "OUT").length;
  $("#vmSub").textContent = `${_vm.rows.length} cabs · ${_vm.rows.length - out} IN · ${out} OUT${_vm.asOf ? ` · positions as of ${vmAgo(_vm.asOf)}` : _vm.configured === false ? " · Intellicar not set up" : " · no tracker positions yet"}${_vm.meta}`;
  vmButtons();
  abDraw("cab");   // the strip counts the cabs, and the one picked is drawn from its own row and its tracker
}
// IN, or OUT with the driver who took it and for how long (the guard's gate; never typed).
function vmInOutCell(row) {
  const o = _vm.out[row.vehicle_no];
  if (!o) return '<span class="pg-pill ok">IN</span>';
  const line = [o.driver, o.hours != null ? `${Math.round(o.hours)} h` : ""].filter(Boolean).join(" · ");
  return `<span class="pg-pill warn">OUT</span>${line ? `<div class="meta">${vmEsc(line)}</div>` : ""}`;
}
// The documents are what this page is kept for, so every row carries the button; Edit and Delete show to whoever has
// that right on the page, as they do on every other list.
function vmActs(row, count = false) {
  const index = _vm.rows.indexOf(row);
  return pgAct(`${vmCan("a") ? "Documents" : "View documents"}${count ? ` ${vmPapersCount(row)}` : ""}`, onAttr("vmPapers", row.vehicle_no))
    + (vmCan("e") ? pgAct("Edit", onAttr("vmEditRow", index)) : "")
    + (vmCan("d") ? pgAct("Delete", onAttr("vmDeleteRow", index), "del") : "");
}
// What is wrong with a cab's documents, a line each, for the phone's card.
function vmWarnings(row) {
  const dates = VM_PAPERS.map(([key, name]) => [name, vmExpiry(row[key])]).filter(([, e]) => e.state === "expired" || e.state === "due");
  const missing = vmMissing(row);
  return [dates.map(([name, e]) => `${name}: ${e.label.toLowerCase()}`).join(" · "), missing.length ? `Missing ${missing.join(", ")}` : ""].filter(Boolean);
}
function vmPapersCount(row) {
  const have = _vm.kinds.filter(k => k.required).length - vmMissing(row).length;
  return `${have}/${_vm.kinds.filter(k => k.required).length}`;
}
function vmPapersCell(row) {
  const missing = vmMissing(row), count = vmPapersCount(row);
  const pill = missing.length ? `<span class="pg-pill bad" title="Missing ${vmEsc(missing.join(", "))}">${count}</span>` : `<span class="pg-pill ok">${count}</span>`;
  const extra = (_vm.docs[row.vehicle_no] || []).filter(d => !_vm.kinds.some(k => k.required && k.key === d.kind)).length;
  return `<button type="button" class="vm-papers" ${onAttr("vmPapers", row.vehicle_no)} title="Open the documents of ${vmEsc(row.vehicle_no)}">${pill}${extra ? `<small class="meta">+${extra} more</small>` : ""}</button>`;
}
// A pop-up of its own for the cab's documents: Add, Replace, Remove and Open, by the page's rights.
function vmPapers(plate) {
  const row = _vm.rows.find(r => r.vehicle_no === plate);
  if (!row) return;
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<div class="modal mis-form dm-details" role="dialog" aria-modal="true" aria-labelledby="vmPapersTitle">
      <div class="dm-head"><div><h3 id="vmPapersTitle">Documents of ${vmEsc(plate)}</h3>
        <p class="modal-sub">${vmEsc(row.make)}${vmCan("a") ? " · a photo or PDF, up to 4 MB" : " · you may open them, not change them"}</p></div></div>
      <fieldset><legend>Validity (typed on the cab)</legend><dl class="dm-facts">${VM_PAPERS.map(([key, name]) => {
        const e = vmExpiry(row[key]);
        return `<div><dt>${vmEsc(name)}</dt><dd>${vmPill(e)} ${vmEsc(row[key] || "")}</dd></div>`;
      }).join("")}</dl></fieldset>
      <fieldset><legend>Documents</legend><div id="vmDocs">${vmDocsHtml(plate)}</div></fieldset>
      <div class="modal-actions"><button type="button" class="btn" data-close>Close</button></div>
    </div>`;
  document.body.appendChild(wrap);
  _vm.open = plate;
  const close = () => { wrap.remove(); _vm.open = ""; };
  wrap.querySelector("[data-close]").onclick = close;
  wrap.addEventListener("click", event => { if (event.target === wrap) close(); });
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  wrap.querySelector("[data-close]").focus({ preventScroll: true });   // Close is at the foot: the pop-up opens at its top
}

// ---- one cab: the live picture, the vehicle, its papers' validity and the documents ----
function vmDetails(plate) {
  const index = _vm.rows.findIndex(r => r.vehicle_no === plate), row = _vm.rows[index];
  if (!row) return;
  const l = vmLive(row), [live, tone] = vmLiveText(l), rental = _vm.rental[plate];
  const fact = (name, value) => `<div><dt>${vmEsc(name)}</dt><dd>${value || '<span class="meta">–</span>'}</dd></div>`;
  const liveFacts = l && l.seen_at ? [
    fact("Status", `<span class="pg-pill ${tone}">${live}</span>${l.status === "moving" ? ` ${Math.round(l.speed || 0)} km/h` : ""}`),
    fact("Position seen", `${vmWhen(l.seen_at)} (${vmAgo(l.seen_at)})`),
    fact("Location", `<span id="vmPlace">${vmEsc(vmWhere(l)) || "–"}</span>${vmMap(l) ? ` <a href="${vmMap(l)}" target="_blank" rel="noopener">Open map</a>` : ""}`),
    fact("Charge", l.soc != null ? `${vmEsc(vmCharge(l))}${l.ttc_minutes ? ` · full in ${Math.floor(l.ttc_minutes / 60)} h ${l.ttc_minutes % 60} m` : ""}` : ""),
    fact("Range left", l.dte != null ? `${l.dte} km` : ""),
    fact("Odometer", l.odometer != null ? `${Math.round(l.odometer).toLocaleString("en-IN")} km` : ""),
    fact("Km today", l.km_today != null ? `${l.km_today} km` : ""),
    fact("Driver today", l.driver ? `${vmEsc(l.driver.name)}${l.driver.truein_id ? " (" + vmEsc(l.driver.truein_id) + ")" : ""}${l.driver.company ? " · " + vmEsc(l.driver.company) : ""}${l.driver.open ? " · on a trip" : ""}` : "No MIS trip today"),
    fact("Rental driver", rental ? `${vmEsc(rental.name)} (${vmEsc(rental.truein_id)})` : ""),
  ].join("") : "";
  const vehicle = [fact("IN/OUT", vmInOutCell(row)), fact("Customer", vmEsc(row.customer)), fact("Dispatcher group", vmEsc(row.dispatcher)),
    fact("Registration date", vmEsc(row.registration_date)), fact("Chassis number", vmEsc(row.chassis_no)), fact("Engine number", vmEsc(row.engine_no))].join("");
  const papers = VM_PAPERS.map(([key, name]) => { const e = vmExpiry(row[key]); return fact(name, `${vmPill(e)} ${vmEsc(row[key] || "")}`); }).join("")
    + fact("Insurance provider", vmEsc(row.insurance_provider || "")) + fact("Policy number", vmEsc(row.insurance_policy || ""));
  const wrap = document.createElement("div");
  wrap.className = "modal-backdrop";
  wrap.innerHTML = `<div class="modal mis-form dm-details" role="dialog" aria-modal="true" aria-labelledby="vmDetailsTitle">
      <div class="dm-head"><div><h3 id="vmDetailsTitle">${vmEsc(row.vehicle_no)}</h3><p class="modal-sub">${vmEsc(row.make)} · ${vmInOut(row)}${l && l.seen_at ? " · " + live : ""}</p></div></div>
      ${liveFacts ? `<fieldset><legend>Live, from the tracker</legend><dl class="dm-facts">${liveFacts}</dl></fieldset>`
        : `<p class="meta">No tracker position for this cab yet${_vm.configured === false ? " (Intellicar is not set up)" : ""}.${rental ? ` Rental driver: ${vmEsc(rental.name)}.` : ""}</p>`}
      <fieldset><legend>Vehicle</legend><dl class="dm-facts">${vehicle}</dl></fieldset>
      <fieldset><legend>Documents' validity</legend><dl class="dm-facts">${papers}</dl></fieldset>
      <fieldset><legend>Documents</legend><div id="vmDocs">${vmDocsHtml(plate)}</div></fieldset>
      <div class="modal-actions">${abIs("cab", plate) ? "" : `<button type="button" class="btn secondary" ${onAttr("abCabOpen", plate)}>Dashboard</button>`}${vmCan("e") ? '<button type="button" class="btn secondary" data-edit>Edit</button>' : ""}<button type="button" class="btn" data-close>Close</button></div>
    </div>`;
  document.body.appendChild(wrap);
  const close = () => { wrap.remove(); _vm.open = ""; };
  _vm.open = plate;
  wrap.querySelector("[data-close]").onclick = close;
  wrap.addEventListener("click", event => { if (event.target === wrap) close(); });
  wrap.addEventListener("keydown", event => { if (event.key === "Escape") close(); });
  const edit = wrap.querySelector("[data-edit]");
  if (edit) edit.onclick = () => { close(); vmEditRow(index); };
  wrap.querySelector("[data-close]").focus({ preventScroll: true });   // Close is at the foot: the pop-up opens at its top
  if (l && l.lat != null && !l.place) vmPlace(plate);
}
// The place in words is looked up once a spot, when a cab's details are opened (eee_taxi_fleet.place_of).
async function vmPlace(plate) {
  try {
    const got = await api(`${VM_API}/${encodeURIComponent(plate)}/place`);
    if (!got.place) return;
    if (_vm.live[plate]) _vm.live[plate].place = got.place;
    const box = document.getElementById("vmPlace");
    if (box && _vm.open === plate) box.textContent = got.place;
  } catch (error) { console.warn("The place of the cab could not be read; the map link still works without the words", error); }
}
function vmDocsHtml(plate) {
  const docs = _vm.docs[plate] || [];
  return _vm.kinds.map(kind => {
    const mine = docs.filter(d => d.kind === kind.key);
    const add = vmCan("a") ? `<button type="button" class="ch-quick" ${onAttr("vmUpload", plate, kind.key, "")}>${mine.length ? "Add another" : "Add"}</button>` : "";
    if (kind.key === "other") {
      return mine.map(d => vmDocLine(plate, kind, d)).join("") + (add && mine.length < 10 ? `<div class="vm-doc"><span>${vmEsc(kind.name)}</span><span class="meta">${mine.length ? `${mine.length} on file` : "None"}</span><span class="vm-doc-acts">${add}</span></div>` : "");
    }
    if (mine.length) return vmDocLine(plate, kind, mine[0]);
    return `<div class="vm-doc"><span>${vmEsc(kind.name)}${kind.required ? ' <span class="pg-pill bad">Missing</span>' : ""}</span><span class="meta">${kind.required ? "Required" : "Optional"}</span><span class="vm-doc-acts">${add}</span></div>`;
  }).join("") || '<span class="meta">No kinds of document are set up.</span>';
}
function vmDocLine(plate, kind, d) {
  const url = `${VM_API}/${encodeURIComponent(plate)}/docs/${d.id}?inline=true`;
  return `<div class="vm-doc"><span>${vmEsc(kind.name)} <span class="pg-pill ok">${d.pdf ? "PDF" : "Photo"}</span></span>
    <span class="meta">${vmEsc(d.file_name)} · ${vmEsc(d.appsheet ? "from AppSheet" : d.added_by)} ${vmEsc(vmDay(d.added_at))}</span>
    <span class="vm-doc-acts"><a class="ch-quick" href="${url}" onclick="return vmOpenDoc(event, this.href)">Open</a>${vmCan("e") ? `<button type="button" class="ch-quick" ${onAttr("vmUpload", plate, kind.key, d.id)}>Replace</button>` : ""}${vmCan("d") ? `<button type="button" class="ch-quick" ${onAttr("vmRemoveDoc", plate, d.id)}>Delete</button>` : ""}</span></div>`;
}
function vmRedrawDocs(plate) {
  const box = document.getElementById("vmDocs");
  if (box && _vm.open === plate) box.innerHTML = vmDocsHtml(plate);
}
// A document opens in a new tab through the sign-in token (a plain link would carry none).
function vmOpenDoc(event, url) {
  event.preventDefault();
  const tab = window.open("", "_blank");
  fetch(url, { headers: { Authorization: `Bearer ${authToken}` } }).then(async resp => {
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || resp.statusText);
    const blob = await resp.blob();
    if (tab) tab.location = URL.createObjectURL(blob); else window.open(URL.createObjectURL(blob), "_blank");
  }).catch(error => { if (tab) tab.close(); vmMessage(error.message); });
  return false;
}
function vmUpload(plate, kind, docId) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "image/*,.pdf,application/pdf";
  input.className = "hidden";
  document.body.appendChild(input);
  input.onchange = async () => {
    const file = input.files[0];
    input.remove();
    if (!file) return;
    try {
      const sent = file.type.startsWith("image/") && typeof dcShrink === "function" ? await dcShrink(file) : file;
      if (sent.size > DC_MAX_BYTES) throw new Error("The file is over 4 MB.");
      const body = new FormData();
      body.append("kind", kind);
      body.append("file", sent, sent.name || file.name);
      const got = await api(`${VM_API}/${encodeURIComponent(plate)}/docs${docId ? "/" + docId : ""}`, { method: docId ? "PUT" : "POST", body });
      _vm.docs[plate] = got.docs;
      vmRedrawDocs(plate);
      vmRender();
      vmMessage(`${docId ? "Replaced" : "Added"} on ${plate}.`, true);
    } catch (error) { vmMessage(error.message); }
  };
  input.click();
}
function vmRemoveDoc(plate, docId) {
  const doc = (_vm.docs[plate] || []).find(d => d.id === docId);
  rcModal({
    title: `Delete ${doc ? doc.name : "this document"} from ${plate}?`, sub: "The file is deleted. The expiry date on the cab stays.", okText: "Delete",
    onOk: async () => {
      await api(`${VM_API}/${encodeURIComponent(plate)}/docs/${docId}`, { method: "DELETE" });
      _vm.docs[plate] = (await api(`${VM_API}/${encodeURIComponent(plate)}/docs`)).docs;
      vmRedrawDocs(plate);
      vmRender();
    },
  });
}

// ---- editing the rows ----
//
// A row is edited where it is, and the change is kept at once (the user, 19 Dec 2026: "as edit delete, add all
// are permission based why you giving this edit button at top use some standard approch like other erp do").
// Until then the page had a mode: "Edit vehicles" at the top turned the whole table editable, the row buttons
// appeared, and nothing was kept until "Save vehicle master" — so a change could be lost by navigating away,
// and a user with no Edit right still saw a button that did nothing for them. Now Add, Edit and Delete each
// show only to someone with that right, and each saves on its own.
function vmButtons() {
  $("#vmPrimary").classList.toggle("hidden", !vmCan("a"));
  $("#vmImportBtn").classList.toggle("hidden", !vmCan("e"));
}
function vmEditRow(index) {
  if (!vmCan("e")) return;
  const row = _vm.rows[index];
  mstRowForm("Edit vehicle", VM_FIELDS, row, async values => {
    if (!values.vehicle_no || !values.make) throw new Error("Vehicle registration and make are required.");
    // "was" is the plate the cab had on this page: it is how the server finds it when the plate itself was corrected.
    // "seen" is the cab as this page showed it: the server writes only what differs from it, so a page open since the
    // morning does not put back the availability the gate has changed since.
    await vmSaveRow("PUT", { was: row.vehicle_no, seen: row, row: { ...row, ...values } }, `${values.vehicle_no} saved.`);
  }, vmChoices(row), VM_SECTIONS);
}
function vmAddRow() {
  if (!vmCan("a")) return;
  mstRowForm("Add vehicle", VM_FIELDS, {}, async values => {
    if (!values.vehicle_no || !values.make) throw new Error("Vehicle registration and make are required.");
    if (_vm.rows.some(row => (row.vehicle_no || "").toUpperCase() === values.vehicle_no.toUpperCase())) {
      throw new Error(`${values.vehicle_no} is already in the vehicle master.`);
    }
    await vmSaveRow("POST", { row: values }, `${values.vehicle_no} added.`);
  }, vmChoices(null), VM_SECTIONS);
}
function vmDeleteRow(index) {
  if (!vmCan("d")) return;
  const gone = _vm.rows[index].vehicle_no;
  mstConfirmDelete(`Delete vehicle ${gone}?`, () => vmSaveRow("DELETE", gone, `${gone} deleted.`));
}
// A cab is a row of its own since Q-18 (25 Dec 2026), and Add, Edit and Delete send that cab alone: POST adds, PUT
// changes, DELETE deletes, each by its own right. Until then every change sent the whole list as this page had it,
// which put back whatever somebody else, the gate or an import had changed since the page was opened. The form stays
// open and shows the reason if the server refuses, because mstRowForm waits for this to settle.
async function vmSaveRow(method, what, said) {
  if (method === "DELETE") await api(`${VM_API}/rows/${encodeURIComponent(what)}`, { method });
  else await api(`${VM_API}/rows`, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(what) });
  await vmSaved(said);
}
// An import replaces every cab, so it alone still sends the whole list.
async function vmSaveAll(rows, said) {
  await api(VM_API, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rows }) });
  await vmSaved(said);
}
async function vmSaved(said) {
  misLookupsDrop();   // the trip form offers these cabs: it reads them again at its next opening
  await vmLoad();
  vmMessage(said, true);
}
// The dispatchers a cab can be assigned to: one name a line, kept on the master.
function vmDispatchersOpen() {
  rcModal({
    title: "Dispatchers",
    sub: "The names offered under Dispatcher on a cab. One a line; a name in use on a cab stays until you change the cab.",
    fields: [{ id: "names", label: "Dispatcher names", type: "textarea", value: _vm.dispatchers.join("\n"), rows: 10 }],
    okText: "Save dispatchers",
    onOk: async values => {
      const names = (values.names || "").split("\n").map(n => n.trim()).filter(Boolean);
      const got = await api(`${VM_API}/dispatchers`, { method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ names }) });
      _vm.dispatchers = got.dispatchers;
      vmRender();
      vmMessage(`${got.dispatchers.length} dispatchers kept.`, true);
    },
  });
}
async function vmImport() {
  const file = $("#vmCsv").files[0];
  if (!file) return;
  try {
    const body = new FormData();
    body.append("file", file);
    const data = await api(`${VM_API}/import-csv`, { method: "POST", body });
    // The file replaces every cab, so this one asks first: it is the only change here that is not one row.
    rcModal({ title: `Replace all ${_vm.rows.length} vehicles with the ${data.rows.length} in this file?`, okText: "Replace",
      danger: true, onOk: () => vmSaveAll(data.rows, `${data.rows.length} vehicles imported.`) });
  } catch (error) { vmMessage(error.message); }
  finally { $("#vmCsv").value = ""; }
}

// ---- loading ----
function vmInit() {
  if (!_vm.wired) {
    _vm.wired = true;
    filterTable({ name: "vm", state: _vm, columns: VM_COLUMNS, searched: vmShown, render: vmRender, head: "#vmHead",
      clear: "#vmClear", search: "#vmSearch", ready: () => _vm.rows.length > 0 });
    filterListen();
    // Overview is the fleet as it stands; Data is the master itself. A master has no date filters: it is
    // what the fleet is now, not a report of a period (the user, 19 Dec 2026).
    // The stat cards are Data's filters of one click; on Overview the band says the same figures, and a
    // figure must not be in two places (the user's rule, UI-13), so the strip shows on Data alone.
    pgTabs({ key: "vm", nav: "#vmTabs", start: "overview",
             views: { overview: "#vmOverview", data: "#vmData" },
             labels: { overview: "Overview", data: "Data" },
             on: view => { $("#vmCards").classList.toggle("hidden", view === "overview"); abDraw("cab"); } });   // and the box that picks one cab
    $("#vmHelp").innerHTML = "<p>Every cab of the fleet, as the forms, the invoices and the Tally export know it. <b>Live</b>, <b>Charge</b>, "
      + "<b>Location</b>, <b>Km today</b> and <b>Driver today</b> come from the Intellicar trackers through the fleet store; nothing on this page asks "
      + "Intellicar itself (Refresh live status runs the fleet's own poll). <b>Documents</b> on a cab's row opens its RC, insurance, fitness certificate and "
      + "road tax receipt to add, replace or delete (a photo or PDF, up to 4 MB); the dates beside them are typed on the cab, and clicking the row opens "
      + "everything about it. <b>IN/OUT is the guard's gate alone</b>: a cab is IN until the guard takes it OUT at IN/OUT and IN again when he brings it "
      + "back; it is never typed here. <b>Dispatcher</b> is picked from the list under the ... menu. <b>Overview</b> is the fleet as it stands: the band of what is "
      + "happening now, the month's rankings by revenue and by km, the documents, what needs someone (challans, job cards and the trackers included), the charge, "
      + "how much of the fleet is working and the highest-run cabs. Every figure on it opens those cabs under <b>Data</b>, which is the master itself. "
      + "<b>Pick a cab</b> in the dark strip over it, or press one of the ranked cabs, and Overview is that cab's own dashboard: where it is now, "
      + "the year month by month, who drove it and what every page holds on it. <b>All cabs</b> brings the fleet back. <b>No signal</b> is a tracker "
      + "silent for 6 hours, <b>At the hub</b> a cab inside a branch's location, <b>Not run this month</b> one with no km on the tracker and no trip in the MIS; "
      + "the month's revenue is the MIS trip fare by cab number, hired cabs left out. Every card is a filter of one "
      + "click. <b>Add</b>, <b>Edit</b> and <b>Delete</b> show only to someone with that right on the page, and each is kept as soon as it is done.</p>";
  }
  abShow("cab", pgWanted("cab"));   // opened on one cab: the Overview is its own dashboard (eee_about.js)
  vmLoad();
}
async function vmLoad() {
  try {
    // The master with the Overview's figures from beyond it, in one request (Q-15; two until 25 Dec 2026). The server
    // leaves the figures out when they cannot be read or are not the reader's to see, and the Overview draws without them.
    // A read that worked says nothing and clears nothing: the cab's dashboard beside it may just have said it could not be read.
    const data = await api(`${VM_API}?full=1&overview=1`);
    Object.assign(_vm, { rows: data.rows, live: data.live || {}, docs: data.docs || {}, out: data.out || {}, ov: data.overview || null,
      kinds: data.kinds || [], rental: data.rental || {}, dispatchers: data.dispatchers || [], asOf: data.as_of || null, configured: data.configured,
      meta: data.updated_by ? ` · last saved by ${data.updated_by}` : " · from Vehicle Master.csv" });
    vmRender();
  } catch (error) { vmMessage("Could not load the vehicle master: " + error.message, false, () => vmLoad()); }
}
// The fleet page's budgeted poll (the stalest cabs first), then the store as it stands.
async function vmRefresh() {
  vmMessage("Asking the trackers for the stalest cabs…", true);
  try { if (eeeCan("ops.fleet", "s")) await api("/api/eee-taxi/fleet/refresh?budget=4"); } catch (error) { console.warn("The trackers could not be polled; the store as it stands is still shown", error); }
  await vmLoad();
  abAgain("cab");   // and the one cab the Overview is showing
}
