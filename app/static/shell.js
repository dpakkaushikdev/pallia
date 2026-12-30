// The shell: one list of every page, the home screen of icon tiles, and the icon rail of the computer.
//
// Since 19 Dec 2026 there is no Pallia / EEE-Taxi bifurcation: every group here is a module of its own, shown
// only to a user who may see one of its pages.
// The same list drives three things: the home screen (a tile a page, by group, shown only with the right to see
// it) on a computer and a phone alike; the rail down the left of a computer screen (an icon a group, a flyout
// with the group's pages); and which page is marked as open. The phone's bar, cards and + button are in
// eee_mobile.js. The sidebar this replaced was deleted on 19 Dec 2026 (UI-5): nothing reads it any more.
// Uses $, $$, currentUser, isAdmin, eeeCan, OPS_RIGHT, MST_RIGHT, switchTab,
// maintOpen, mstShow, pageAddress, getInitials, pwOpen, logout, _opsPage, _maintPage from index.html, _hr from
// eee_hr.js, and _m from eee_mobile.js.

const SHELL_ICON = {
  home: '<path d="M3 11l9-8 9 8v9a2 2 0 01-2 2h-4v-7H9v7H5a2 2 0 01-2-2z"/>',
  chevron: '<path d="m9 5 7 7-7 7"/>',   // the module card's arrow and, turned round in CSS, a landing's Back
  truck: '<path d="M1 4h14v12H1z"/><path d="M15 9h4l3 3v4h-7z"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/>',
  rupee: '<path d="M6 4h12M6 9h12M7 4c6 0 8 2 8 5s-2 5-8 5l8 6"/>',
  verify: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/><path d="m8 11 2 2 4-4"/>',
  list: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 8h10M7 12h10M7 16h6"/>',
  doc: '<path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8"/>',
  history: '<path d="M3 3v5h5"/><path d="M3.05 13A9 9 0 105 6.3L3 8"/><path d="M12 7v5l4 2"/>',
  export: '<path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  folder: '<path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2z"/>',
  trips: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18"/>',
  chart: '<path d="M3 3v18h18"/><path d="M7 15l4-5 4 3 5-7"/>',
  cash: '<rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M6 10v4M18 10v4"/>',
  debit: '<path d="M4 4.5h8M4 8h8M5 4.5c4.3 0 5.7 1.7 5.7 3.9s-1.4 3.9-5.7 3.9l6 6.7"/><path d="M18 7v9m0 0 2.6-2.7M18 16l-2.6-2.7"/>',
  kit: '<path d="M8 4l4 3 4-3 5 4-3 3v9H6v-9L3 8z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  'car-key': '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l2 2M15 8l2 2"/>',
  gate: '<path d="M4 21V5l8-2v18M12 7l8 2v12M4 21h16"/><path d="M9 12v1"/>',
  car: '<path d="M5 17H3v-5l2-5h14l2 5v5h-2M5 12h14"/><circle cx="7.5" cy="17" r="2"/><circle cx="16.5" cy="17" r="2"/>',
  challan: '<path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6M12 12v4M12 18.5v.5"/>',
  tool: '<path d="M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.7 2.7-2-2z"/>',
  wallet: '<path d="M3 7a2 2 0 012-2h14a2 2 0 012 2v10a2 2 0 01-2 2H5a2 2 0 01-2-2z"/><path d="M16 12h5v4h-5a2 2 0 010-4z"/><path d="M3 9h18"/>',
  calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
  personnel: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="12" cy="10" r="2.8"/><path d="M7 18.2a5 5 0 0 1 10 0"/>',
  master: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  tag: '<path d="M20.6 13.4l-7.2 7.2a2 2 0 01-2.8 0L3 13V3h10l7.6 7.6a2 2 0 010 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  building: '<rect x="4" y="2" width="16" height="20" rx="1"/><path d="M9 22v-4h6v4M8 6h2M14 6h2M8 10h2M14 10h2M8 14h2M14 14h2"/>',
  pie: '<path d="M21.2 15.9A10 10 0 118 2.8"/><path d="M22 12A10 10 0 0012 2v10z"/>',
  person: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0116 0"/>',
  server: '<rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 6h.01M6 18h.01"/>',
  lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0110 0v4"/>',
  users: '<path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  bars: '<path d="M3 21h18"/><path d="M6.5 17v-4M12 17V4.5M17.5 17V9" stroke-width="3"/>',   // Reports -> Business dashboard (24 Dec 2026)
  pulse: '<path d="M2 12h4l3-8 4 16 3-8h6"/>',   // Admin -> Health: the app's own heartbeat (24 Dec 2026)
  bell: '<path d="M18 8a6 6 0 00-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 01-3.4 0"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.8-9.8M17 6l3 3M14.5 8.5l2 2"/>',
  logout: '<path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9"/>',
  // the phone's bar and cards (eee_mobile.js)
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>', back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>', filter: '<path d="M3 5h18l-7 8v6l-4-2v-4z"/>',
  refresh: '<path d="M20 11a8 8 0 10-2.3 5.7M20 4v7h-7"/>', plus: '<path d="M12 5v14M5 12h14"/>', close: '<path d="M6 6l12 12M18 6L6 18"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>', bin: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/>',
  view: '<path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7S1 12 1 12z"/><circle cx="12" cy="12" r="3"/>',
  // -- a glyph of its own for every page, so no two pages wear the same icon (UI-4, 19 Dec 2026).
  // The six marked below are an existing glyph trimmed at the bottom right with one of the five
  // SHELL_BADGE marks drawn in the space that clears, the Lucide user-plus convention.
  'cash-hand': '<rect x="5" y="2.5" width="14" height="8" rx="1.5"/><circle cx="12" cy="6.5" r="2"/><path d="M3 15.5v2a4 4 0 0 0 4 4h10a4 4 0 0 0 4-4v-2"/>',
  ledger: '<path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M9 6.5h7M9 10.5h7"/>',
  hanger: '<path d="M12 7a2 2 0 1 1 2-2c0 1.4-2 1.3-2 2.6"/><path d="M12 9.6 3.4 15.8A1.2 1.2 0 0 0 4.1 18h15.8a1.2 1.2 0 0 0 .7-2.2z"/>',
  hourglass: '<path d="M7 2h10M7 22h10"/><path d="M7 2v4.5c0 2 5 3.2 5 5.5 0-2.3 5-3.5 5-5.5V2"/><path d="M7 22v-4.5c0-2 5-3.2 5-5.5 0 2.3 5 3.5 5 5.5V22"/>',
  'map-pin': '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="3"/>',
  // The attendance master: a pin inside its geofence (20 Dec 2026).
  bolt: '<path d="M12 2.5 5.5 13h5l-1 8.5L18 11h-5z"/>',
  'job-card': '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 2.5h6v3H9z"/><path d="M8.5 11h7M8.5 15h4"/>',
  flag: '<path d="M5 21V4"/><path d="M5 4h11l-2 4 2 4H5"/>',
  // The expense master: a list with a tag to each line (28 Dec 2026).
  headings: '<path d="M10 6h11M10 12h11M10 18h11"/><circle cx="4.5" cy="6" r="1.6"/><circle cx="4.5" cy="18" r="1.6"/><path d="M2.9 10.6h3.2v2.8H2.9z"/>',
  geofence: '<circle cx="12" cy="12" r="9.5" stroke-dasharray="3 2.5"/><path d="M12 6.5a3.2 3.2 0 0 1 3.2 3.2c0 2.6-3.2 5.8-3.2 5.8s-3.2-3.2-3.2-5.8A3.2 3.2 0 0 1 12 6.5z"/>',
  'rupee-note': '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M9 9h6M9 11.2h6M10.3 9c2.6 0 3.5.9 3.5 2.1s-.9 2.1-3.5 2.1l3.5 2.8"/>',
  'id-card': '<rect x="2" y="4" width="20" height="16" rx="2"/><circle cx="8.5" cy="11" r="2.5"/><path d="M4.5 17a4.3 4.3 0 0 1 8 0M15 9.5h4M15 13h4"/>',
  invoice: '<path d="M5 2.5h14v19l-2.3-1.5-2.4 1.5-2.3-1.5L9.3 21.5 7 20 5 21.5z"/><path d="M8.5 7h7M8.5 10.5h7M8.5 14h4"/>',
  payslip: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h6"/><path d="M14 2v6h6v4M8 12h6M8 16h3"/>',
  receipt: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h6"/><path d="M14 2v6h6v4M8 12h6M8 16h3"/>',
  'folder-clock': '<path d="M20 12.5V9a2 2 0 0 0-2-2h-7l-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h7"/>',
  'wrench-car': '<path d="M5 17H3v-5l2-5h13l1.5 3.8"/><path d="M5 12h12"/><circle cx="7.5" cy="17" r="2"/>',
  'calendar-check': '<path d="M20 12V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h7"/><path d="M16 2v4M8 2v4M3 10h17"/>',
  'user-plus': '<circle cx="11" cy="8" r="4"/><path d="M3.5 20.5a7.5 7.5 0 0 1 11.6-6.3"/>',
  // -- a glyph of its own for every group, never one a page inside it wears --
  wheel: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3.2"/><path d="M12 3v5.8M4.3 16.5l5-2.9M19.7 16.5l-5-2.9"/>',
  dashboard: '<path d="M3 19a9 9 0 1 1 18 0"/><path d="M3 19h18M12 19l4.6-6"/><circle cx="12" cy="19" r="1.3"/>',
  stack: '<rect x="3" y="8" width="13" height="13" rx="2"/><path d="M7 8V5.5A2.5 2.5 0 0 1 9.5 3h9A2.5 2.5 0 0 1 21 5.5v9a2.5 2.5 0 0 1-2.5 2.5H16"/>',
  garage: '<path d="M3 21V9.5L12 3l9 6.5V21"/><path d="M7 21v-7.5h10V21M7 17h10"/>',
  safe: '<rect x="2.5" y="3.5" width="19" height="17" rx="2"/><circle cx="10.5" cy="12" r="3.6"/><path d="M10.5 6.5v1.9M10.5 15.6v1.9M4.9 12h1.9M14.2 12h1.9M18 9v6"/>',
  // The two signing pages under one icon (28 Dec 2026): the USB token itself, with its tick.
  'usb-token': '<rect x="7" y="9" width="10" height="12" rx="2"/><path d="M9 9V3.5h6V9M11 6.2h.01M13 6.2h.01"/><path d="m9.8 15 1.6 1.6 2.9-3.1"/>',
  sign: '<path d="M3 19.5c2.6.6 4.4-.3 5.4-2.7 1-2.4-.1-4-1.4-3.8-1.6.3-1.6 3.4-.3 6 1 2 2.6 2.9 4.6 2.2"/><path d="M12 15.6c2.6-.6 5-2 7-4.3"/><path d="m14.5 9.3 5.1-5.1a1.6 1.6 0 0 1 2.3 2.3l-5.1 5.1-3 .7z"/>',
  plug: '<path d="M9 2v6M15 2v6"/><path d="M6 8h12v3a6 6 0 0 1-12 0z"/><path d="M12 17v5"/>',
  route: '<circle cx="6" cy="19" r="2.6"/><circle cx="18" cy="5" r="2.6"/><path d="M9 19h7a3.5 3.5 0 0 0 0-7H8a3.5 3.5 0 0 1 0-7h7"/>',
};

// The five corner marks. A badge is drawn in the bottom-right corner the glyph above has left clear, so the
// same mark means the same thing wherever it appears: added, done, over time, in the workshop, money.
const SHELL_BADGE = {
  plus: '<path d="M18.5 15.3v6.2M15.4 18.4h6.2"/>',
  check: '<path d="m15.2 18.5 2.3 2.3 4-4.4"/>',
  clock: '<circle cx="18.4" cy="18.4" r="4.1"/><path d="M18.4 16.3v2.1l1.5 1"/>',
  money: '<rect x="13.9" y="15.4" width="8.6" height="6" rx="1.5"/><circle cx="18.2" cy="18.4" r="1.4"/>',
  wrench: '<g transform="translate(13.6 12.4) scale(.46)" stroke-width="3.9"><path d="M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.7 2.7-2-2z"/></g>',
};
// Which badge each composite glyph wears. payslip and receipt share a base: the badge is what tells a
// salary slip from an expense bill.
const SHELL_BADGED = { "user-plus": "plus", "calendar-check": "check", "folder-clock": "clock",
  "wrench-car": "wrench", payslip: "money", receipt: "check" };

// The logo: a filled 22x15 drawing, so it is not a SHELL_ICON (those are stroked 24x24 line glyphs) and
// does not go through shellSvg. It used to be read out of the hidden sidebar's markup.
const SHELL_BRAND = `<svg viewBox="0 0 22 15" fill="currentColor" aria-hidden="true" style="width:17px;height:auto;display:block;">
  <rect x="0" y="0.5" width="12" height="8.5" rx="1.4"/>
  <path d="M12 3.5h5.5l3 4.5v3H12V3.5z"/>
  <rect x="13" y="4.5" width="4" height="3" rx="0.6" fill="#2563eb" fill-opacity="0.4"/>
  <circle cx="4" cy="13" r="2"/><circle cx="4" cy="13" r="0.9" fill="#2563eb"/>
  <circle cx="16.5" cy="13" r="2"/><circle cx="16.5" cy="13" r="0.9" fill="#2563eb"/>
</svg>`;

function shellSvg(name) {
  const badge = SHELL_BADGED[name];
  return `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${SHELL_ICON[name] || ""}${badge ? SHELL_BADGE[badge] : ""}</svg>`;
}
// A group's own two colours, for the chip behind an icon: the home tiles, the rail and the flyout all
// read --tone and --tone-soft, so a page is the same colour wherever it is shown.
function shellTone(group) {
  return `--tone:${group.tone};--tone-soft:${group.soft}`;
}
function shellEsc(value) { return esc(value); }

const _shell = { home: false, mod: "", sum: null, sumError: "", asking: null, period: "month", periods: {} };
// home: the home screen is up (a page is not) — eee_mobile.js reads it, so its meaning must not change.
// mod: the module whose page is up, "" for the dashboard itself.
// sum: the figures of GET /api/eee-taxi/home/summary (UI-6), fetched once a sign-in; asking: that promise.

// ---- the pages ----
// Each page: can (the user may see it), open, tab (its pane), address (its #address), and for the panes several
// pages share, active (is it this page that the pane shows).
const shellAdmin = id => ({ can: () => isAdmin(), open: () => switchTab(id), tab: id, address: id });   // Users, User Rights, Health: the admins' alone
const shellEee = (right, tab) => ({ can: () => eeeCan(right), open: () => switchTab(tab), tab, address: tab });
// Reports are open to every office account but one that has Signing or API alone (the user, 24 Dec 2026: "Dashboard and Reports should be for all"),
// as the server's rules have them (eee_rights.py); a driver's own login has none of it. everyone: the page is given to
// all, so it does not count when a user of one page lands on that page (shellLanding).
const shellReport = tab => ({ can: () => !!currentUser && !isDriverUser() && (isAdmin() || (currentUser.permissions || []).includes("eee_taxi")),
  open: () => switchTab(tab), tab, address: tab, everyone: true });
const shellOps = name => ({ can: () => eeeCan(OPS_RIGHT(name)), open: () => { _opsPage = name; switchTab("eee-operations"); },
  tab: "eee-operations", address: `eee-operations/${name}`, active: () => !_maintPage && _opsPage === name });
// The panes of Maintenance are MAINT_TABS in index.html, which is declared after this script runs.
// The accounts manager sees Job cards for its Bills alone (mjPays in eee_maint.js, 30 Dec 2026).
const shellMaint = name => ({ can: () => eeeCan(`maint.${name}`) || (name === "jobs" && typeof mjPays === "function" && mjPays()), open: () => maintOpen(name),
  tab: { master: "eee-rates", challan: "eee-challans", debit: "eee-operations", jobs: "eee-maint-jobs", spares: "eee-maint-spares" }[name], address: `eee-maintenance/${name}`, active: () => _maintPage === name });
const shellHr = name => ({ can: () => eeeCan(`hr.${name}`), open: () => { _hr.tab = name; switchTab("eee-hr"); },
  tab: "eee-hr", address: `eee-hr/${name}`, active: () => _hr.tab === name });
// The Masters pane has a seg button a master, and one a rate card: the six rate cards are one page. MST_FAMILY says
// which page a seg belongs to, so each master has an address of its own (#eee-rates/vehicles) and
// shellActivePage can tell them apart — comparing MST_RIGHT made four of the five look identical.
const MST_FAMILY = { rates: "rates", ey: "rates", mongo: "rates", capgemini: "rates", dalmia: "rates", decathlon: "rates",
  clients: "clients", cc: "cc", vehicles: "vehicles", drivers: "drivers", attendance: "attendance", expenses: "expenses" };
const shellMaster = seg => ({ can: () => eeeCan(MST_RIGHT[seg]), open: () => { switchTab("eee-rates"); mstShow(seg); },
  tab: "eee-rates", address: `eee-rates/${seg}`,
  active: () => { const on = $("#pane-eee-rates .seg-btn[data-mst].active"); return !_maintPage && !!on && MST_FAMILY[on.dataset.mst] === seg; } });

// A driver's own login (eee_driver.js): his pages, and nothing else of the business.
const shellMe = name => ({ can: () => typeof isDriverUser === "function" && isDriverUser(), open: () => { _dv.view = name; switchTab("eee-me"); },
  tab: "eee-me", address: `eee-me/${name}`, active: () => _dv.view === name });

const SHELL_GROUPS = [
  { id: "me", label: "Mine", title: "My account", icon: "person", tone: "#2563eb", soft: "#eff4ff",
    blurb: "Your duty, your money and your slips", pages: [
    { id: "me.home", label: "Notifications", icon: "bell", ...shellMe("home") },
    { id: "me.cash", label: "My cash collections", icon: "cash", ...shellMe("cash") },
    { id: "me.entries", label: "My debits and credits", icon: "rupee-note", ...shellMe("entries") },
    { id: "me.salary", label: "My salary slips", icon: "wallet", ...shellMe("salary") },
    { id: "me.kit", label: "My uniform and kit", icon: "kit", ...shellMe("kit") },
    { id: "me.pending", label: "My cash pending", icon: "clock", ...shellMe("pending") },
    { id: "me.issues", label: "Report a problem", icon: "flag", ...shellMe("issues") },
  ] },
  { id: "ops", label: "Ops", title: "Operations", icon: "wheel", tone: "#d97706", soft: "#fffbeb",
    blurb: "Trips, cash, kit, the gate and the fleet",
    stat: sum => [{ v: shellNum(sum.out_now), label: "Cabs out now" },
                  { v: shellMoney(sum.cash_pending), label: "Cash pending" }], pages: [
    // kpi(sum, all): the one figure this page's square carries, from the module's own block of the summary (all: the
    // whole of it). null when this user has no figure to see: the square is drawn plain.
    { id: "mis.trips", label: "Trip MIS", icon: "trips", ...shellEee("mis.trips", "eee-mis"),
      kpi: (sum, all) => (all.mis ? { v: shellNum(all.mis.trips_today), label: "Duties today",
                     badge: all.mis.open_before_today ? { text: `${shellNum(all.mis.open_before_today)} to close`, tone: "amber" } : null } : null) },
    { id: "ops.debit_credit", label: "Driver Debit Credit", icon: "debit", ...shellOps("debit-credit"),
      kpi: sum => ({ v: shellMoney(sum.debits_month), label: "Debits this month", tone: sum.debits_month ? "dn" : "",
                     badge: sum.debits_waiting ? { text: `${shellNum(sum.debits_waiting)} to take`, tone: "amber" } : null }) },
    { id: "ops.uniform_kit", label: "Uniform & Kit", icon: "hanger", ...shellOps("uniform-kit"),
      kpi: sum => ({ v: shellMoney(sum.kit_value), label: "Kit in stock",
                     badge: sum.kit_low ? { text: `${shellNum(sum.kit_low)} low`, tone: "red" } : null }) },
    { id: "ops.cash_collection", label: "Cash Collection", icon: "cash-hand", ...shellOps("cash-collection"),
      kpi: sum => ({ v: shellMoney(sum.collected_today), label: "Handed in today", tone: sum.collected_today ? "up" : "",
                     badge: sum.collections_today ? { text: `${shellNum(sum.collections_today)} today`, tone: "grey" } : null }) },
    { id: "ops.cash_pending", label: "Cash Pending", icon: "hourglass", ...shellOps("cash-pending"),
      kpi: sum => ({ v: shellMoney(sum.cash_pending), label: "Cash not handed in", tone: sum.cash_pending ? "dn" : "",
                     badge: sum.cash_drivers ? { text: `${shellNum(sum.cash_drivers)} drivers`, tone: "red" } : null }) },
    { id: "ops.in_out", label: "IN/OUT", icon: "gate", ...shellOps("in-out"),
      kpi: sum => ({ v: shellNum(sum.out_now), label: "Cabs out of the hub now", tone: sum.out_now ? "" : "quiet",
                     badge: sum.back_today ? { text: `${shellNum(sum.back_today)} back today`, tone: "grey" } : null }) },
    { id: "ops.fleet", label: "Fleet", icon: "map-pin", ...shellEee("ops.fleet", "eee-fleet"),
      kpi: sum => ({ v: `${shellNum(sum.km_today)} km`, label: "Run today",
                     badge: sum.on_road ? { text: `${shellNum(sum.on_road)} on road`, tone: "green" } : null }) },
    { id: "ops.rental", label: "Rental", icon: "car-key", ...shellEee("ops.rental", "eee-rental") },
  ] },
  { id: "reports", label: "Reports", title: "Reports", icon: "dashboard", tone: "#2563eb", soft: "#eff4ff",
    blurb: "The whole business, each driver, and any one day", pages: [
    { id: "reports.business", label: "Business dashboard", icon: "bars", ...shellReport("eee-business"),
      kpi: (sum, all) => (all.period && all.period.revenue ? { v: shellMoney(all.period.revenue), label: "From trips this month" } : null) },
    { id: "mis.revenue", label: "Driver Revenue", icon: "chart", ...shellReport("eee-revenue"),
      kpi: (sum, all) => (all.period && (all.period.top || []).length ? { v: shellMoney(all.period.top[0].revenue), label: "The top driver this month" } : null) },
    { id: "mis.day", label: "Day report", icon: "calendar", ...shellReport("eee-day"),
      kpi: (sum, all) => (all.mis ? { v: shellMoney(all.mis.fare_today), label: "Earned today so far" } : null) },
  ] },
  { id: "ebilling", label: "Billing", title: "Billing", icon: "stack", tone: "#0d9488", soft: "#f0fdfa",
    blurb: "Invoices, Tally and the documents",
    stat: sum => [{ v: shellNum(sum.waiting), label: "Invoices to make" },
                  { v: shellNum(sum.done), label: "Invoices made" }], pages: [
    { id: "billing.invoices", label: "Invoices", icon: "invoice", ...shellEee("billing.invoices", "eee-billing") },
    { id: "billing.history", label: "Invoice History", icon: "history", ...shellEee("billing.history", "eee-history") },
    { id: "billing.tally", label: "Tally Export", icon: "export", ...shellEee("billing.tally", "eee-tally") },
    { id: "billing.documents", label: "Documents", icon: "folder", ...shellEee("billing.documents", "eee-documents") },
    { id: "billing.document_history", label: "Document History", icon: "folder-clock", ...shellEee("billing.documents", "eee-document-history") },
  ] },
  { id: "maint", label: "Maint.", title: "Maintenance", icon: "garage", tone: "#e11d48", soft: "#fff1f2",
    blurb: "The cabs, their challans and their debits",
    stat: sum => [{ v: shellNum(sum.unpaid), label: "Challans unpaid" },
                  { v: shellMoney(sum.penalty), label: "Penalty on them" }], pages: [
    { id: "maint.master", label: "Vehicle Master", icon: "wrench-car", ...shellMaint("master") },
    { id: "maint.challan", label: "Challan", icon: "challan", ...shellMaint("challan") },
    { id: "maint.debit", label: "Maintenance Debit", icon: "tool", ...shellMaint("debit") },
    { id: "maint.jobs", label: "Job cards", icon: "job-card", ...shellMaint("jobs") },
    { id: "maint.spares", label: "Spares", icon: "bolt", ...shellMaint("spares") },
  ] },
  { id: "hr", label: "HR", title: "HR", icon: "personnel", tone: "#7c3aed", soft: "#f5f3ff",
    blurb: "Salary, attendance and hiring",
    stat: sum => [{ v: sum.month ? shellMoney(sum.net_pay) : undefined,
                    label: `Paid for ${shellMonthName(sum.month)}` }], pages: [
    // The HR figures the summary already carries: nothing new is read for these squares.
    { id: "hr.salary", label: "Salary", icon: "payslip", ...shellHr("salary"),
      kpi: sum => (sum.month
        ? { v: shellMoney(sum.net_pay), label: `Paid for ${shellMonthName(sum.month)}`,
            badge: { text: "submitted", tone: "green" } }
        : { v: "–", label: "No month submitted yet", tone: "quiet" }) },
    { id: "hr.attendance", label: "Attendance", icon: "calendar-check", ...shellHr("attendance"),
      kpi: sum => (sum.present == null
        // Truein down costs this figure and nothing else, so the square says so rather than reading zero.
        ? { v: "–", label: "Truein not read", tone: "quiet" }
        : { v: shellNum(sum.present), label: "Drivers present today", tone: sum.present ? "" : "quiet",
            badge: sum.active ? { text: `of ${shellNum(sum.active)}`, tone: "grey" } : null }) },
    { id: "hr.hiring", label: "Driver Hiring", icon: "user-plus", ...shellHr("hiring"),
      kpi: sum => ({ v: shellNum(sum.docs_short), label: "Drivers missing documents",
                     tone: sum.docs_short ? "dn" : "up",
                     badge: sum.active ? { text: `of ${shellNum(sum.active)}`, tone: "grey" } : null }) },
  ] },
  { id: "masters", label: "Masters", title: "Masters", icon: "master", tone: "#475569", soft: "#f1f5f9",
    blurb: "Rates, clients, cabs and drivers",
    stat: sum => [{ v: shellNum(sum.cabs), label: "Cabs" },
                  { v: shellNum(sum.drivers), label: "Drivers" }], pages: [
    { id: "masters.rates", label: "Rate cards", icon: "tag", ...shellMaster("rates") },
    { id: "masters.clients", label: "Client entities", icon: "building", ...shellMaster("clients") },
    { id: "masters.cost_centres", label: "Cost centres", icon: "pie", ...shellMaster("cc") },
    { id: "masters.vehicles", label: "Vehicle master", icon: "car", ...shellMaster("vehicles") },
    { id: "masters.drivers", label: "Driver master", icon: "id-card", ...shellMaster("drivers") },
    { id: "masters.attendance", label: "Attendance master", icon: "geofence", ...shellMaster("attendance") },
    { id: "masters.expenses", label: "Expense master", icon: "headings", ...shellMaster("expenses") },
  ] },
  { id: "accounts", label: "Accounts", title: "Accounts", icon: "safe", tone: "#0f766e", soft: "#f0fdfa",
    blurb: "The cash in hand and what was spent",
    stat: sum => [{ v: shellMoney(sum.balance), label: "Cash in hand" },
                  { v: shellNum(sum.to_clear), label: "Expenses to approve" }], pages: [
    { id: "accounts.khata", label: "Khata book", icon: "ledger", ...shellEee("accounts.khata", "eee-khata") },
    { id: "accounts.expenses", label: "Expense Book", icon: "receipt", ...shellEee("accounts.expenses", "eee-expenses") },
  ] },
  { id: "admin", label: "Admin", title: "Administration", icon: "shield", tone: "#0369a1", soft: "#f0f9ff",
    blurb: "The accounts and what each may see", pages: [
    { id: "user-rights", label: "User Rights", icon: "lock", ...shellAdmin("user-rights") },
    { id: "admin", label: "Users", icon: "users", ...shellAdmin("admin") },
    { id: "health", label: "Health", icon: "pulse", ...shellAdmin("admin-health") },
  ] },
  { id: "signing", label: "Signing", title: "Signing", icon: "usb-token", tone: "#4f46e5", soft: "#eef2ff",
    blurb: "Sign PDFs with the DSC token", pages: [
    { id: "billing", label: "Invoice Signing", icon: "sign", ...shellEee("sign.invoices", "billing") },
    { id: "accounts", label: "Accounts Signing", icon: "rupee", ...shellEee("sign.accounts", "accounts") },
  ] },
  { id: "api", label: "API", title: "API", icon: "plug", tone: "#0369a1", soft: "#f0f9ff",
    blurb: "Vehicle verification and what it has cost", pages: [
    { id: "pallia-verification", label: "Verification API", icon: "verify", ...shellEee("api.verify", "pallia-verification") },
    { id: "pallia-master", label: "Verification Master", icon: "list", ...shellEee("api.master", "pallia-master") },
    { id: "api-dashboard", label: "API Dashboard", icon: "server", ...shellEee("api.dashboard", "api-dashboard") },
  ] },
];

// The groups and pages this user may see.
function shellGroups() {
  return SHELL_GROUPS.map(group => ({ ...group, pages: group.pages.filter(page => page.can()) })).filter(group => group.pages.length);
}
function shellPage(id) { return SHELL_GROUPS.flatMap(group => group.pages).find(page => page.id === id); }
function shellPages() { return SHELL_GROUPS.flatMap(group => group.pages); }

// The page an #address names, and the first page of a pane this user may open (#eee-hr with no page, or an
// address from before a page had one of its own). This is what openPageFromAddress reads: the list of pages
// is SHELL_GROUPS, not the markup of the old sidebar.
function shellByAddress(address) { return shellPages().find(page => page.address === address); }
function shellFirstOf(tab) {
  return shellPages().find(page => (page.address === tab || page.address.startsWith(`${tab}/`)) && page.can());
}

// The panes several pages share open on a page the user may see. This used to be a side effect of building
// the sidebar this replaced.
function shellDefaults() {
  const seg = page => page.address.split("/")[1];
  const group = id => (SHELL_GROUPS.find(one => one.id === id) || { pages: [] }).pages.filter(page => page.can());
  const hr = group("hr");
  if (hr.length && !hr.some(page => seg(page) === _hr.tab)) _hr.tab = seg(hr[0]);
  const ops = group("ops").filter(page => page.address.startsWith("eee-operations/"));
  if (ops.length && !ops.some(page => seg(page) === _opsPage)) _opsPage = seg(ops[0]);
}

// ---- the module cards' figures (UI-6) ----

// Indian money, short enough for a card: 42,300 as is, a lakh and over as 4.2L, a crore as 1.2Cr.
function shellMoney(n) {
  const value = Number(n) || 0, sign = value < 0 ? "-" : "", size = Math.abs(value);
  if (size >= 1e7) return `${sign}\u20b9${(size / 1e7).toFixed(size >= 1e8 ? 0 : 1)}Cr`;
  if (size >= 1e5) return `${sign}\u20b9${(size / 1e5).toFixed(size >= 1e6 ? 0 : 1)}L`;
  return `${sign}\u20b9${Math.round(size).toLocaleString("en-IN")}`;
}

function shellNum(n) { return fmtNum(Number(n) || 0); }

function shellMonthName(month) { return monthText(month, true); }

// One read a sign-in, cached in _shell.sum. Until it lands the home is a taxi over the list of pages (homeDash),
// so a page can be opened at once. A driver never calls it (his own figures come from dvDashboard), nor does a Pallia-only
// user, whose modules have no figures and who would be refused anyway.
function shellSummary() {
  if (_shell.sum || _shell.asking) return _shell.asking || Promise.resolve(_shell.sum);
  if (typeof isDriverUser === "function" && isDriverUser()) return Promise.resolve(null);
  if (!shellGroups().some(group => group.stat)) return Promise.resolve(null);
  // The home shows its own taxi, over the pages that can be opened meanwhile. An answer that lands after somebody else
  // has signed in here is dropped: the figures are by right.
  const user = currentUser, mine = () => currentUser === user;
  const asking = _shell.asking = api("/api/eee-taxi/home/summary", { wait: false })
    .then(data => { if (!mine()) return null; _shell.sum = data || {}; shellKeepPeriod(_shell.sum.period); return _shell.sum; })
    .catch(e => { console.warn("home summary", e); if (!mine()) return null; _shell.sumError = e.message; _shell.sum = {}; return _shell.sum; })
    .finally(() => { if (_shell.asking === asking) _shell.asking = null; });
  return _shell.asking;
}

// ---- the Control room's period chips (22 Dec 2026) ----
//
// The user: "also need yesterday, today, last mnth, this month filter". A chip is itself the deliberate
// press, as on Driver Revenue, so it fetches at once -- but only the first time: what each chip answered
// is kept for the visit, so pressing back and forth costs nothing. The chip the home opens on rides with
// the summary, so a sign-in is still one request.
const HOME_PERIODS = [{ id: "today", label: "Today" }, { id: "yesterday", label: "Yesterday" },
                      { id: "month", label: "This month" }, { id: "last_month", label: "Last month" }];

function shellKeepPeriod(block) {
  if (block && block.period) _shell.periods[block.period] = block;
}

function shellPeriod(name) {
  if (_shell.periods[name]) return Promise.resolve(_shell.periods[name]);
  return api(`/api/eee-taxi/home/period?period=${encodeURIComponent(name)}`)
    .then(data => { shellKeepPeriod(data); return _shell.periods[name] || {}; });
}

// The chip lights at once and the figures of the one before stay under the taxi until its own are in; a chip that cannot
// be read goes back to the one before. Nothing here re-asks for a block it already holds.
function homePeriodPick(name) {
  const before = _shell.period;
  if (!HOME_PERIODS.some(one => one.id === name) || before === name) return;
  _shell.period = name;
  if (_shell.periods[name]) { homeRender(); return; }
  $$("#homePane .dash-period .mis-chip").forEach(chip => chip.classList.toggle("on", chip.dataset.key === name));
  shellPeriod(name).then(() => { if (_shell.home && _shell.period === name) homeRender(); }).catch(e => {
    if (_shell.period !== name) return;
    _shell.period = before;
    if (_shell.home) homeRender();
    appSay(`Could not load the figures: ${e.message}`, { tone: "err", action: { label: "Retry", fn: () => homePeriodPick(name) } });
  });
}
function homeAgain() { _shell.sum = null; _shell.sumError = ""; homeRender(); }

// Opens a page from a tile or the rail. On a phone the phone's Back button then comes back home.
function shellOpen(id) {
  const page = shellPage(id);
  if (!page || !page.can()) return;
  page.open();   // the page's own address goes into the history (pageAddress), so Back returns here
}

// A link to a page: a plain click opens it here; a right-click, Ctrl+click or middle click is the browser's.
function shellLinkClicked(event) {
  // A Top clients row: the MIS on that client's trips of the period on show (the drill-through a rate card's cards have).
  const client = event.target.closest("[data-client]");
  if (client && typeof mstToMis === "function") { event.preventDefault(); const per = _shell.periods[_shell.period] || {}; mstToMis(client.dataset.client, per.from, per.to); return; }
  const link = event.target.closest("a[data-page], a[data-module]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button !== 0) return;
  event.preventDefault();
  if ("module" in link.dataset) homeOpen(link.dataset.module);   // "" is the hub: a module's Back
  else shellOpen(link.dataset.page);
}

// ---- built once ----

function shellStart() {
  if (!$("#rail")) shellBuild();
  shellDefaults();   // the shared panes open on a page this user may see
  railRender();
  $("#railUser").textContent = getInitials(currentUser);
  $("#railUser").title = currentUser.email;
}

function shellBuild() {
  document.body.insertAdjacentHTML("beforeend", `
    <nav id="rail" aria-label="Pages">
      <a class="rail-brand" href="#home" data-page="home" title="Home" onclick="event.preventDefault(); homeOpen()">${SHELL_BRAND}</a>
      <div class="rail-nav" id="railNav"></div>
      <div class="rail-foot"><button type="button" class="rail-user" id="railUser" onclick="railUserToggle()" aria-label="My account" aria-haspopup="true"></button></div>
    </nav>
    <div id="railMenu" hidden></div>`);
  const home = document.createElement("section");
  home.id = "homePane";
  home.hidden = true;
  $("#contentArea").insertBefore(home, $("#contentArea .tab-pane"));
  home.addEventListener("click", shellLinkClicked);
  document.addEventListener("mousedown", event => {
    if (!event.target.closest("#railMenu, #railUser")) $("#railMenu").hidden = true;
  });
  document.addEventListener("keydown", event => { if (event.key === "Escape") $("#railMenu").hidden = true; });
}

function shellSignedOut() {
  $("#railMenu").hidden = true;
  _shell.home = false;
  Object.assign(_shell, { sum: null, sumError: "", asking: null, periods: {} });   // the next one to sign in here reads their own
  $("#homePane").hidden = true;
}

// Where the app opens after sign-in with no page in the address: home, or the one page a user has.
function shellLanding() {
  const own = shellGroups().flatMap(group => group.pages).filter(page => !page.everyone);
  if (own.length === 1) shellOpen(own[0].id); else homeOpen();
}

// ---- home ----

// The home, either the hub of module cards (no argument) or one module's landing of pages. A module of one
// page is not a landing worth opening: it opens the page, as the rail already does.
function homeOpen(mod = "") {
  const group = mod ? shellGroups().find(one => one.id === mod) : null;
  if (mod && !group) return homeOpen();
  if (group && group.pages.length === 1) { shellOpen(group.pages[0].id); return; }
  appWaitClear();
  _shell.home = true;
  _shell.mod = group ? group.id : "";
  $$(".tab-pane").forEach(pane => pane.classList.remove("active"));
  homeRender();
  $("#homePane").hidden = false;
  $("#contentTitle").textContent = group ? group.title : "Home";
  pageAddress(group ? `home/${group.id}` : "home");
  railSync();
  if (typeof mHomeOpened === "function") mHomeOpened();   // the phone's bar (eee_mobile.js)
  window.scrollTo(0, 0);
}

// switchTab starts here: a page is opening, so the home screen goes.
function homeLeave() {
  appWaitClear();   // what the page left behind still reads is nobody's wait
  _shell.home = false;
  _shell.mod = "";
  const home = $("#homePane");
  if (home) home.hidden = true;
}

function shellToday() { return dayWeek(istToday(), true); }

function homeRender() {
  const user = currentUser;
  const name = user.full_name || user.email.split("@")[0];
  const role = isAdmin() ? "Admin" : (user.group_name || "User");
  const groups = shellGroups();
  const driver = typeof isDriverUser === "function" && isDriverUser();
  // A driver's card carries his photo (eee_driver.js fills it from /api/eee-taxi/me/photo) and what the dashboard says of him.
  const hero = `<div class="home-hero">
      <div class="home-avatar" id="homeAvatar" aria-hidden="true">${shellEsc(getInitials(user))}</div>
      <div class="home-who"><b>${shellEsc(name)}</b><span id="homeWho">${shellEsc(role)}</span><small id="homeWhen">${shellEsc(shellToday())}</small></div>
      <div class="home-acts">
        ${!driver && canAccessEee() && typeof mjIssueForm === "function" ? `<button type="button" class="home-act" onclick="mjIssueForm()" title="Report a cab issue" aria-label="Report a cab issue">${shellSvg("flag")}</button>` : ""}
        <button type="button" class="home-act" onclick="pwOpen()" title="Change my password" aria-label="Change my password">${shellSvg("key")}</button>
        <button type="button" class="home-act" onclick="logout()" title="Sign out" aria-label="Sign out">${shellSvg("logout")}</button>
      </div></div>`;
  const open = _shell.mod ? groups.find(one => one.id === _shell.mod) : null;
  if (_shell.mod && !open) _shell.mod = "";
  // A driver's home is his own dashboard (today's duty, this month's attendance, his money, his location).
  const dash = driver ? `<div id="dvDash" class="dv-dash">${appTaxi("Getting your day…")}</div>` : "";
  // The Control room is for a user with figures to show. A driver has his own, and a Pallia-only user has
  // none at all, so both keep the plain hub of cards.
  const control = !driver && groups.some(group => group.stat);
  const body = !groups.length ? '<div class="home-empty">No page has been given to you yet. Ask an admin to set your rights.</div>'
    : open ? homeModule(open) : control ? homeDash(groups) : homeHub(groups, driver);
  $("#homePane").innerHTML = (open ? "" : hero + dash) + body;
  if (open) { $("#contentTitle").textContent = open.title; window.scrollTo(0, 0); }
  if (!open && driver && typeof dvDashboard === "function") dvDashboard();
  // An office user's bell: the expenses to clear, or cleared (eee_expenses.js).
  if (!open && !driver && typeof bxBell === "function") bxBell();
  // The top drivers wear their hiring photo; eee_faces.js fetches each small picture once a visit.
  if (typeof facesWatch === "function") facesWatch($("#homePane"));
  // The figures fill in when they land, and the home is drawn once more to show them. Only while there
  // is nothing to draw with: once _shell.sum is set shellSummary resolves at once, and re-rendering on
  // that would ask again and spin the page until the tab died. The same spin, found 24 Dec 2026: a
  // driver's login that is also of an office user type has modules with figures, but shellSummary gives a
  // driver null and never sets _shell.sum -- so the home re-drew itself for ever, and every pass fetched
  // his driver home: one phone sent 5,879 requests in three hours and took the app down for everyone.
  // Never re-render on a summary that did not land, and never ask for a driver.
  if (!driver && !_shell.sum && groups.some(group => group.stat || group.pages.some(page => page.kpi))) {
    shellSummary().then(sum => { if (sum && _shell.home) homeRender(); });
  }
}

// ---- the Control room (the home of a user with figures) ----

// Every figure the dashboard draws, each with the block it comes from, so one missing block costs its own
// tiles and nothing else. The order is the order they are read in.
// One card. A figure whose page this user may open is a link to it, so a number on the home is never a
// dead end (the home used to be clickable only on the "Needs someone" rows).
function homeKpi(one) {
  const page = one.page && shellPage(one.page);
  const body = `<b>${shellEsc(one.v)}</b><span>${shellEsc(one.l)}</span>`
    + (one.note ? `<em class="${one.tone || "up"}">${shellEsc(one.note)}</em>` : "");
  const cls = `dash-kpi${one.lead ? " lead" : ""}${one.now ? " now" : ""}`;
  return page && page.can()
    ? `<a class="${cls}" href="#${page.address}" data-page="${one.page}">${body}</a>`
    : `<div class="${cls}">${body}</div>`;
}

// "22 Dec", for the line that says which days the period chips are showing.
function shellDay(iso) { return dayShort(iso); }

function homeDash(groups) {
  const sum = _shell.sum || {};
  const mis = sum.mis || {}, ops = sum.ops || {}, maint = sum.maint || {}, hr = sum.hr || {},
        masters = sum.masters || {}, accounts = sum.accounts || {}, billing = sum.ebilling || {};
  const has = value => value !== undefined && value !== null;
  const pages = `<h4 class="dash-label">All pages</h4>
    <div class="dash-chips">${groups.flatMap(group => group.pages.map(page =>
      `<a class="dash-chip" style="${shellTone(group)}" href="#${page.address}" data-page="${page.id}"><i>${shellSvg(page.icon)}</i>${shellEsc(page.label)}</a>`)).join("")}</div>`;
  // Never an empty dashboard: a taxi until the figures are here, and the reason when they cannot be read.
  if (!_shell.sum) return `<div class="dash">${appTaxi("Getting the dashboard…")}${pages}</div>`;
  if (_shell.sumError) return `<div class="dash"><div class="home-empty">The dashboard could not be read: ${shellEsc(_shell.sumError)}<br><button type="button" class="btn" style="margin-top:12px" onclick="homeAgain()">Try again</button></div>${pages}</div>`;
  const can = id => { const page = shellPage(id); return !!(page && page.can()); };
  const per = _shell.periods[_shell.period] || null;

  // -- The period zone: the only part of the home a chip moves. Absent for a user who may not see MIS
  // Trips, since every figure in it is a figure of that page.
  const chips = HOME_PERIODS.map(one =>
    `<button type="button" class="mis-chip${_shell.period === one.id ? " on" : ""}" data-key="${one.id}"
       ${onAttr("homePeriodPick", one.id)}>${shellEsc(one.label)}</button>`).join("");
  const open = per ? Math.max(0, (per.corp_trips || 0) - (per.closed || 0)) : 0;
  const kpis = per ? [
    { v: shellNum(per.trips), l: "Trips", tone: "flat", page: "mis.trips",
      note: has(per.corp_trips) ? `${shellNum(per.corp_trips)} corporate` : "" },
    { v: shellNum(per.closed), l: "Duties closed", tone: open ? "dn" : "up", page: "mis.trips",
      note: open ? `${shellNum(open)} still open` : "all of them" },
    { v: shellMoney(per.corp_trips ? Math.round(per.corp / per.corp_trips) : 0), l: "Average fare",
      note: "a corporate duty", tone: "flat", page: "mis.trips" },
    per.cabs_ran ? { v: shellMoney(Math.round(per.revenue / per.cabs_ran)), l: "Revenue a cab", tone: "flat",
                     note: `${shellNum(per.cabs_ran)} ${per.cabs_ran === 1 ? "cab" : "cabs"} ran`,
                     page: "masters.vehicles" } : null,
  ].filter(Boolean) : [];

  const attention = [
    has(maint.insurance_expired) && maint.insurance_expired > 0 && { tone: "red", n: maint.insurance_expired, t: "Insurance expired", s: "Vehicle master", page: "masters.vehicles" },
    has(maint.unpaid) && maint.unpaid > 0 && { tone: "red", n: maint.unpaid, t: "Challans unpaid", s: `${shellMoney(maint.penalty || 0)} · Maintenance`, page: "maint.challan" },
    has(maint.fitness_expired) && maint.fitness_expired > 0 && { tone: "amber", n: maint.fitness_expired, t: "Fitness expired", s: "Vehicle master", page: "masters.vehicles" },
    has(maint.issues) && maint.issues > 0 && { tone: "amber", n: maint.issues, t: "Cab issues to decide", s: "Job cards", page: "maint.jobs" },
    has(maint.jobs_open) && maint.jobs_open > 0 && { tone: "blue", n: maint.jobs_open, t: "Cabs under repair", s: "Job cards open", page: "maint.jobs" },
    has(hr.docs_short) && hr.docs_short > 0 && { tone: "amber", n: hr.docs_short, t: "Drivers missing documents", s: "Driver Hiring", page: "hr.hiring" },
    has(ops.cash_pending) && ops.cash_pending > 0 && { tone: "amber", n: ops.cash_drivers || "", t: "Cash pending", s: `${shellMoney(ops.cash_pending)} not handed in`, page: "ops.cash_pending" },
    has(mis.open_before_today) && mis.open_before_today > 0 && { tone: "blue", n: mis.open_before_today, t: "Trips still open", s: "Yesterday and before", page: "mis.trips" },
    has(billing.waiting) && billing.waiting > 0 && { tone: "blue", n: billing.waiting, t: "Invoices to make", s: "Billing", page: "billing.invoices" },
    has(accounts.asked) && accounts.asked > 0 && { tone: "green", n: accounts.asked, t: "Money asked for the cash in hand", s: "Khata book", page: "accounts.khata" },
    has(accounts.to_clear) && accounts.to_clear > 0 && { tone: "green", n: accounts.to_clear, t: "Expenses to approve", s: "Expense Book", page: "accounts.expenses" },
    has(accounts.to_pay) && accounts.to_pay > 0 && { tone: "green", n: accounts.to_pay, t: "Expenses to pay from the account", s: "Expense Book", page: "accounts.expenses" },
  ].filter(one => one && shellPage(one.page) && shellPage(one.page).can());

  const attentionHtml = attention.length
    ? attention.map(one => `<a class="dash-row ${one.tone}" href="#${shellPage(one.page).address}" data-page="${one.page}">
        <i></i><span class="t">${shellEsc(one.t)}<small>${shellEsc(one.s)}</small></span>
        <b>${shellEsc(String(one.n))}</b><em>${shellSvg("chevron")}</em></a>`).join("")
    : `<p class="dash-none">Nothing is waiting. Everything on your pages is clear.</p>`;

  const span = per ? (per.from === per.to ? shellDay(per.from) : `${shellDay(per.from)} to ${shellDay(per.to)}`) : "";
  // The three who take the incentive lead the page, with the chips beside them: the chips drive the
  // podium as much as the figures under it, so the one row of them sits where the eye lands first.
  const period = can("mis.trips") ? `<div class="dash-zone">
      <h4 class="dash-label">Top drivers · the three in colour take the revenue incentive</h4>
      <div class="dash-period">${chips}</div></div>
    ${homePodium(per)}` : "";

  return `<div class="dash">
    <h4 class="dash-label">Right now · ${shellEsc(shellToday())}</h4>
    ${homeToday(sum)}
    ${period}
    <div class="dash-main">
      ${can("mis.trips") ? homeRevenue(per) : ""}
      <section class="card dash-card dash-attention">
        <h3>Needs someone</h3>
        <p class="dash-sub">As things stand now</p>
        ${attentionHtml}
      </section>
    </div>
    ${can("mis.trips") ? `<h4 class="dash-label">The business${span ? ` · ${shellEsc(span)}` : ""}</h4>
      <div class="dash-kpis">${kpis.length ? kpis.map(homeKpi).join("")
        : `<div class="dash-kpi"><b>–</b><span>The figures could not be read</span></div>`}</div>
      <div class="dash-three">${homeMix(per)}${homeHours(per)}${homeHourly(per)}</div>
      <div class="dash-pair">${homeClients(per)}${homeFleetCash(per, sum)}</div>` : ""}
    ${pages}
  </div>`;
}

// "8% more than the same days of November", or nothing when there is nothing to compare with. What the
// stretch before a chip is, is the server's (``period_range``); this only names it.
const HOME_AGAINST = { today: "yesterday", yesterday: "the day before", month: "the same days last month",
                       last_month: "the month before" };

function homeAgainst(now, before, period) {
  if (!before) return "";
  const change = Math.round(((now - before) / before) * 100);
  return `${change >= 0 ? "▲" : "▼"} ${Math.abs(change)}% on ${HOME_AGAINST[period] || "the stretch before"}`;
}

// ---- the band across the top: what is happening now (the user, 22 Dec 2026: "today first") ----
//
// No period chip touches it. It is the thing an ops owner opens the app for, so it comes before the
// drivers and before any analysis; each tile is only drawn for a user who may see the page behind it.
function homeToday(sum) {
  const mis = sum.mis || {}, ops = sum.ops || {}, hr = sum.hr || {},
        masters = sum.masters || {}, accounts = sum.accounts || {};
  const has = value => value !== undefined && value !== null;
  const tiles = [
    has(ops.out_now) && { v: shellNum(ops.out_now), l: "Cabs out of the hub", page: "ops.in_out",
                          note: has(masters.cabs) ? `of ${shellNum(masters.cabs)} cabs` : "" },
    has(hr.present) && { v: shellNum(hr.present), l: "Drivers present", page: "hr.attendance",
                         note: has(hr.active) ? `of ${shellNum(hr.active)} active` : "" },
    has(mis.trips_today) && { v: shellNum(mis.trips_today), l: "Duties today", page: "mis.trips",
                              note: `${shellNum(mis.closed_today || 0)} closed so far` },
    has(mis.fare_today) && { v: shellMoney(mis.fare_today), l: "Earned today", page: "mis.day",
                             note: "so far" },
    has(ops.cash_pending) && { v: shellMoney(ops.cash_pending), l: "Cash not handed in", page: "ops.cash_pending",
                               note: has(ops.cash_drivers) ? `${shellNum(ops.cash_drivers)} drivers` : "", tone: "dn" },
    has(ops.km_today) && { v: shellNum(ops.km_today), l: "Km run today", page: "ops.fleet",
                           note: has(ops.on_road) ? `${shellNum(ops.on_road)} cabs on the road` : "" },
    has(accounts.balance) && { v: shellMoney(accounts.balance), l: "Cash in hand", page: "accounts.khata",
                               note: "Khata book" },
    has(hr.net_pay) && { v: shellMoney(hr.net_pay), l: `Paid for ${shellMonthName(hr.month)}`, page: "hr.salary",
                         note: "the last month submitted" },
  ].filter(Boolean).slice(0, 8);
  if (!tiles.length) return "";
  return `<div class="dash-today">${tiles.map(one => {
    const page = shellPage(one.page);
    const body = `<b>${shellEsc(one.v)}</b><span>${shellEsc(one.l)}</span>${
      one.note ? `<em class="${one.tone || ""}">${shellEsc(one.note)}</em>` : ""}`;
    return page && page.can()
      ? `<a href="#${page.address}" data-page="${one.page}">${body}</a>` : `<div>${body}</div>`;
  }).join("")}</div>`;
}

// ---- the revenue panel: the figure, where the month is heading, and the trend with the stretch before ----
function homeRevenue(per) {
  if (!per) return `<section class="card dash-card"><h3>Revenue</h3>
    <p class="dash-sub">The figures could not be read.</p></section>`;
  const days = per.days || [], before = per.before_days || [];
  // A duty is closed the next day, so on the Today chip the revenue is a fraction of what the day earned
  // and a percentage against yesterday would read as a collapse. The panel says why instead.
  const early = (per.corp_trips || 0) > 0 && !per.closed;
  const earned = days.filter(one => one[1] > 0);
  const average = Math.round(earned.reduce((sum, one) => sum + one[1], 0) / (earned.length || 1));
  const best = days.length ? days.reduce((high, one) => (one[1] > high[1] ? one : high), days[0]) : null;
  const pace = homePace(per);
  return `<section class="card dash-card">
    <h3>Revenue · ${shellEsc(per.label.toLowerCase())} <a href="#eee-business" data-page="reports.business">Business dashboard ›</a></h3>
    <div class="dash-rev-top">
      <div><b>${shellEsc(shellMoney(per.revenue))}</b>
        <em class="${early ? "flat" : per.revenue >= per.before ? "up" : "dn"}">${shellEsc(
          early ? "so far · duties are closed the next day"
            : homeAgainst(per.revenue, per.before, per.period) || "Nothing to measure it against")}</em></div>
      ${pace ? `<div class="dash-pace"><span>At this run rate, ${shellEsc(pace.name)} lands near</span>
        <b>${shellEsc(shellMoney(pace.value))}</b></div>` : ""}
    </div>
    ${homeTrend(days, before, average)}
    <div class="dash-foot">
      ${best ? `<span>Best <b>${Number(best[0].slice(8, 10))} · ${shellEsc(shellMoney(best[1]))}</b></span>` : ""}
      <span>Average <b>${shellEsc(shellMoney(average))}</b></span>
      <span>Days earning <b>${shellNum(earned.length)} of ${shellNum(days.length)}</b></span>
    </div></section>`;
}

// Where the month ends up if the rest of it runs like the days so far. Only for a month in progress: a
// finished month needs no guess, and one day is far too little to pace from.
function homePace(per) {
  if (per.period !== "month" || !per.revenue) return null;
  const to = new Date(`${per.to}T00:00:00`);
  if (isNaN(to)) return null;
  const sofar = to.getDate(), whole = new Date(to.getFullYear(), to.getMonth() + 1, 0).getDate();
  if (sofar < 5 || sofar >= whole) return null;      // too early to mean anything, or the month is over
  return { name: to.toLocaleDateString("en-IN", { month: "long" }),
           value: Math.round((per.revenue / sofar) * whole) };
}

// The trend, with the stretch before it drawn behind in grey and the average across it. Bars became a
// line here on the user's pick of 22 Dec 2026: what he wanted off the bars was weight, and two series of
// thirty bars each cannot have it.
const TREND_W = 720, TREND_H = 190;

function homeTrend(days, before, average) {
  if (!days.length) return `<p class="dash-none">No trip is dated in this period.</p>`;
  const top = Math.max(...days.map(one => one[1]), ...before, 1);
  const y = value => (TREND_H - 12) - (value / top) * (TREND_H - 26);
  const x = (n, many) => (many < 2 ? TREND_W / 2 : (n / (many - 1)) * TREND_W);
  const path = series => series.map((value, n) => `${n ? "L" : "M"}${x(n, series.length).toFixed(1)},${y(value).toFixed(1)}`).join(" ");
  const now = days.map(one => one[1]);
  const ghost = before.length === now.length ? before : [];
  const label = iso => Number(iso.slice(8, 10));
  const every = Math.max(1, Math.ceil(days.length / 10));
  return `<div class="dash-trend">
    <svg viewBox="0 0 ${TREND_W} ${TREND_H}" preserveAspectRatio="none" aria-hidden="true">
      <defs><linearGradient id="dashFill" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#2563eb" stop-opacity=".30"/>
        <stop offset="1" stop-color="#2563eb" stop-opacity="0"/></linearGradient></defs>
      ${ghost.length ? `<path d="${path(ghost)} L${TREND_W},${TREND_H} L0,${TREND_H} Z" fill="#eef2f7"/>
        <path d="${path(ghost)}" fill="none" stroke="#cbd5e1" stroke-width="2"/>` : ""}
      <path d="${path(now)} L${TREND_W},${TREND_H} L0,${TREND_H} Z" fill="url(#dashFill)"/>
      <path d="${path(now)}" fill="none" stroke="#2563eb" stroke-width="2.6" stroke-linejoin="round"/>
      <line x1="0" y1="${y(average).toFixed(1)}" x2="${TREND_W}" y2="${y(average).toFixed(1)}"
            stroke="#fda4af" stroke-width="2" stroke-dasharray="6 5"/>
    </svg>
    <div class="dash-days">${days.map((one, n) =>
      `<span>${n % every === 0 || n === days.length - 1 ? label(one[0]) : ""}</span>`).join("")}</div>
    <div class="dash-legend"><span class="now">${shellEsc(days.length)} days</span>
      ${ghost.length ? `<span class="was">the ${shellEsc(ghost.length)} days before</span>` : ""}
      <span class="avg">average ${shellEsc(shellMoney(average))}</span></div></div>`;
}

// ---- what the money was made of ----
function homeMix(per) {
  const split = per ? [["Corporate", per.corp || 0], ["Uber", per.uber || 0], ["Rapido", per.rapido || 0]]
    .filter(one => one[1] > 0) : [];
  const whole = split.reduce((sum, one) => sum + one[1], 0) || 1;
  const clients = (per && per.clients) || [];
  return `<section class="card dash-card">
    <h3>What the money was made of</h3>
    <p class="dash-sub">${per ? shellEsc(per.label) : "The figures could not be read."}</p>
    ${split.length ? `<div class="dash-splitbar">${split.map((one, n) =>
        `<i class="s${n}" style="width:${(one[1] / whole) * 100}%"></i>`).join("")}</div>
      <div class="dash-splitkeys down">${split.map((one, n) =>
        `<span class="s${n}"><i></i>${shellEsc(one[0])} <b>${shellEsc(shellMoney(one[1]))}</b> · ${Math.round((one[1] / whole) * 100)}%</span>`).join("")}</div>`
      : `<p class="dash-none">Nothing was earned in this period.</p>`}
    ${clients.length ? `<p class="dash-note">Top client <b>${shellEsc(clients[0].name)} ${shellEsc(shellMoney(clients[0].fare))}</b> · ${shellNum(clients.length)} clients ran</p>` : ""}
  </section>`;
}

// ---- when the day is busy ----
function homeHours(per) {
  const hours = (per && per.hours) || [];
  const total = hours.reduce((sum, one) => sum + one, 0);
  if (!total) return `<section class="card dash-card"><h3>When the day is busy</h3>
    <p class="dash-sub">${per ? "No duty in this period carries a pick-up time." : "The figures could not be read."}</p></section>`;
  const top = Math.max(...hours);
  const peak = hours.indexOf(top);
  // The busiest hours and what share of the duties start in them: the figure a dispatcher uses. An hour
  // nobody was picked up in is not the second busiest, so only hours with pick-ups are ranked.
  const best = hours.map((n, hour) => [hour, n]).filter(one => one[1] > 0)
    .sort((a, b) => b[1] - a[1]).slice(0, 2);
  const share = Math.round((best.reduce((sum, one) => sum + one[1], 0) / total) * 100);
  const clock = hour => `${String(hour).padStart(2, "0")}:00`;
  return `<section class="card dash-card">
    <h3>When the day is busy</h3>
    <p class="dash-sub">Pick-ups by hour · busiest ${shellEsc(clock(peak))}</p>
    <div class="dash-hours">${hours.map((n, hour) => `<div class="${n === top ? "peak" : ""}"
      style="height:${Math.max(3, Math.round((n / top) * 100))}%"
      title="${shellEsc(clock(hour))}: ${shellNum(n)} pick-ups">${
      hour % 6 === 0 ? `<span>${hour}</span>` : ""}</div>`).join("")}</div>
    <p class="dash-note">${best.length > 1
      ? `Busiest <b>${shellEsc(clock(best[0][0]))}</b> and <b>${shellEsc(clock(best[1][0]))}</b> · ${share}% of the duties start in them`
      : `Every duty of this period is picked up at <b>${shellEsc(clock(best[0][0]))}</b>`}</p>
  </section>`;
}

// One row of a Top card: a place, who or what, a line of detail, the money, and a bar against the leader.
// The key never goes into an inline onclick -- a client called "Bird's Eye" would break the page -- so a
// row that opens something carries data-client and shellLinkClicked wires it.
function homeRankRow(n, who, name, meta, money, share, open) {
  const tag = open ? "button" : "div";
  const act = open ? ` type="button" data-client="${shellEsc(name)}" title="Open the MIS on ${shellEsc(name)}"` : "";
  return `<${tag} class="dash-rank${n < 3 ? " top" : ""}"${act}>
    ${who}<span class="t">${shellEsc(name)}<small>${shellEsc(meta)}</small></span>
    <em>${shellEsc(money)}</em>
    <i class="dash-share"><s style="width:${Math.max(2, Math.round(share * 100))}%"></s></i></${tag}>`;
}

// Where the period's money came from, client by client. It follows the chips like everything else in the
// period zone (the user, 22 Dec 2026: "today by client isnt moving with any filter ?"), and a row opens
// the MIS on that client, as a rate card's figures do.
function homeClients(per) {
  if (!per) return `<section class="card dash-card dash-rankcard"><h3>Top clients</h3>
    <p class="dash-sub">The figures could not be read.</p></section>`;
  const rows = per.clients || [];
  const drill = typeof mstToMis === "function" && (shellPage("mis.trips") || {}).can && shellPage("mis.trips").can();
  const lead = Math.max(...rows.map(one => one.fare), 1);
  const whole = rows.reduce((sum, one) => sum + one.fare, 0) || 1;
  const open = Math.max(0, (per.corp_trips || 0) - (per.closed || 0));
  const body = rows.length ? rows.map((one, n) => {
    const kms = one.closed && one.kms ? ` · ${shellNum(Math.round(one.kms / one.closed))} km a duty` : "";
    const meta = one.fare
      ? `${shellNum(one.trips)} trips · ${Math.round((one.fare / whole) * 100)}% of the revenue${kms}`
      : `${shellNum(one.trips)} trips · none closed yet`;
    return homeRankRow(n, `<span class="dash-pos p${n + 1}">${n + 1}</span>`, one.name, meta,
                       one.fare ? shellMoney(one.fare) : "–", one.fare / lead, drill);
  }).join("") : `<p class="dash-none">No trip is dated in this period.</p>`;
  return `<section class="card dash-card dash-rankcard">
    <h3>Top clients · ${shellEsc(per.label.toLowerCase())} <a href="#eee-day" data-page="mis.day">Day report ›</a></h3>
    <p class="dash-sub">${open > 0
      ? `${shellNum(open)} ${open === 1 ? "duty is" : "duties are"} still open` : ""}</p>
    ${body}</section>`;
}

// ---- the podium: the three who take the revenue incentive, at the top of the home ----
//
// The user, 22 Dec 2026: "Shouldnt top 3 Drivers be at top with a better boundry around a bigger face
// picture". So they lead the page as three cards with an 84px face in a gold, silver or bronze ring, and
// 4 and 5 follow as chips -- near enough to see how close the race is, small enough not to compete.
// The photo is the hiring one eee_faces.js already fetches; initials stand in when a driver has none.
const HOME_PLACES = ["p1", "p2", "p3"];

function homePodium(per) {
  const rows = (per && per.top) || [];
  const revenue = shellPage("mis.revenue");
  const all = revenue && revenue.can()
    ? `<a class="pod-all" href="#${revenue.address}" data-page="mis.revenue">All drivers ›</a>` : "";
  if (!rows.length) {
    return `<div class="pod-empty">${per ? "Nobody has earned anything in this period yet."
      : "The drivers could not be read."}</div>`;
  }
  const best = rows.slice(0, 3).map((one, n) => `<div class="pod ${HOME_PLACES[n]}">
      <div class="pod-ring">${typeof driverFace === "function" ? driverFace(one.name, one.photo, "podium") : ""}
        <b>${n + 1}</b></div>
      <div class="pod-nm">${shellEsc(one.name)}</div>
      <div class="pod-mn">${shellEsc(shellMoney(one.revenue))}</div>
      <div class="pod-mt">${shellNum(one.trips)} trips${one.hours ? ` · ${shellNum(one.hours)} h` : ""}</div>
      ${homeEph(one)}</div>`).join("");
  const rest = rows.slice(3).map((one, n) => `<span class="pod-run">
      ${typeof driverFace === "function" ? driverFace(one.name, one.photo, "sm") : ""}
      <b>${n + 4} · ${shellEsc(one.name)}</b>
      <span>${shellEsc(shellMoney(one.revenue))}${one.hours ? ` · ${shellEsc(shellMoney(Math.round(one.revenue / one.hours)))}/h` : ""}</span></span>`).join("");
  return `<div class="pod-grid">${best}</div>${rest || all ? `<div class="pod-runners">${rest}${all}</div>` : ""}`;
}

// What a driver earned an hour, in the team's own colours: ₹250 and over good, under ₹200 to look at.
function homeEph(one) {
  if (!one.hours) return "";
  const rate = Math.round(one.revenue / one.hours);
  const tone = rate >= 250 ? "good" : rate >= 200 ? "fair" : "bad";
  return `<span class="pod-eph ${tone}">${shellEsc(shellMoney(rate))} an hour</span>`;
}

// ---- the two analysis cards (the user's pick of 22 Dec 2026) ----

// Earnings an hour, the figure the ops team's own daily sheet colours. The point of the card is the last
// band: how many drivers are under the line, and what those hours cost.
function homeHourly(per) {
  const band = (per && per.hourly) || null;
  if (!band) return `<section class="card dash-card"><h3>Earnings an hour</h3>
    <p class="dash-sub">The figures could not be read.</p></section>`;
  const revenue = shellPage("mis.revenue");
  const link = revenue && revenue.can()
    ? ` <a href="#${revenue.address}" data-page="mis.revenue">Driver Revenue ›</a>` : "";
  const counted = (band.good || 0) + (band.fair || 0) + (band.poor || 0);
  return `<section class="card dash-card">
    <h3>Earnings an hour${link}</h3>
    <p class="dash-sub"></p>
    <div class="dash-bands">
      <div class="dash-band good"><b>${shellNum(band.good || 0)}</b><span>₹250 and over</span></div>
      <div class="dash-band fair"><b>${shellNum(band.fair || 0)}</b><span>₹200 to 249</span></div>
      <div class="dash-band bad"><b>${shellNum(band.poor || 0)}</b><span>under ₹200</span></div>
    </div>
    <p class="dash-note">${counted
      ? (band.poor
        ? `<b>${shellNum(band.poor)} drivers</b> under the line worked ${shellNum(band.poor_hours)} hours for ${shellEsc(shellMoney(band.poor_revenue))}.`
        : `Every one of the ${shellNum(counted)} drivers who ran is at ₹200 an hour or better.`)
      : "No driver has hours recorded in this period."}</p></section>`;
}

// What the fleet did with the period, and what came back in cash. Three figures, each on its own basis:
// the cabs and the collections are the period's, "not handed in" is as things stand now.
function homeFleetCash(per, sum) {
  const ops = sum.ops || {}, masters = sum.masters || {};
  const ran = per && per.cabs_ran != null ? per.cabs_ran : null;
  const cabs = masters.cabs || 0;
  const share = ran != null && cabs ? Math.round((ran / cabs) * 100) : null;
  const idle = cabs ? Math.max(0, cabs - ran) : 0;
  const dial = ran == null ? "" : `<div class="dash-dial">
      <div class="ring"${share == null ? "" : ` style="--pc:${share}%"`}><i>${share == null ? shellNum(ran) : `${share}%`}</i></div>
      <ul><li><b>${shellNum(ran)}</b> ${ran === 1 ? "cab" : "cabs"} ran${cabs ? ` of ${shellNum(cabs)}` : ""}</li>
        ${cabs ? `<li><b>${shellNum(idle)}</b> ${idle === 1 ? "never turned" : "never turned"} a wheel</li>` : ""}</ul></div>`;
  const cash = [];
  if (per && per.handed_in != null) {
    cash.push(`<div><b>${shellEsc(shellMoney(per.handed_in))}</b><span>handed in this period</span></div>`);
  }
  if (ops.cash_pending != null) {
    cash.push(`<div><b class="dn">${shellEsc(shellMoney(ops.cash_pending))}</b><span>not handed in, as things stand now${
      ops.cash_drivers ? ` · ${shellNum(ops.cash_drivers)} drivers` : ""}</span></div>`);
  }
  if (!dial && !cash.length) return "";
  return `<section class="card dash-card">
    <h3>Cabs and cash${ran != null ? ` <a href="#eee-fleet" data-page="ops.fleet">Fleet ›</a>` : ""}</h3>
    <p class="dash-sub"></p>
    ${dial}${cash.length ? `<div class="dash-cash">${cash.join("")}</div>` : ""}</section>`;
}

// The hub: a card a module, with what it is for, its live figures and its pages. A module of one page is
// that page's own card, so a tap opens the page and there are no pills under it.
function homeHub(groups, driver) {
  return `<div class="mod-cards">${groups.map(group => {
    const one = group.pages.length === 1 ? group.pages[0] : null;
    const to = one ? `href="#${one.address}" data-page="${one.id}"` : `href="#home/${group.id}" data-module="${group.id}"`;
    const pills = one ? "" : `<div class="mod-pills">${group.pages.map(page =>
      `<a class="mod-pill" href="#${page.address}" data-page="${page.id}"><i>${shellSvg(page.icon)}</i>${shellEsc(page.label)}</a>`).join("")}</div>`;
    return `<section class="mod-card" style="${shellTone(group)}">
      <a class="mod-head" ${to}>
        <i>${shellSvg(one ? one.icon : group.icon)}</i>
        <span class="mod-name"><b>${shellEsc(group.title)}</b><small>${shellEsc(group.blurb || (one ? "" : `${group.pages.length} pages`))}</small></span>
        <em class="mod-go" aria-hidden="true">${shellSvg("chevron")}</em>
      </a>
      <div class="mod-stats" data-stats="${group.id}">${homeStatHtml(group)}</div>
      ${pills}</section>`;
  }).join("")}</div>${driver ? "" : ""}`;
}

// One module: a square a page, the module's colour band carrying the page's glyph and the page's own live
// figure under it (the user, 21 Dec 2026). The module's figures are on the squares of the pages they belong
// to, so the strip of stats that used to sit above them is gone: a number is never in two places.
function homeModule(group) {
  const sum = (_shell.sum || {})[group.id] || {};
  return `<div class="mod-top" style="${shellTone(group)}">
      <a class="mod-back" href="#home" data-module="">${shellSvg("chevron")}<span>Home</span></a>
      <h2><i>${shellSvg(group.icon)}</i>${shellEsc(group.title)}</h2>
      ${group.blurb ? `<p>${shellEsc(group.blurb)}</p>` : ""}
    </div>
    <div class="mod-grid" style="${shellTone(group)}">${group.pages.map(page => homeSquare(page, sum)).join("")}</div>`;
}

// One square. A page with a figure shows it under the band; a page with none gives the band the room the
// figure would have taken, so the drawing is the card. That is what stands in for a picture: nothing is
// fetched, and the glyph tints with the module.
function homeSquare(page, sum) {
  const waiting = page.kpi && !_shell.sum;
  const kpi = waiting ? {} : page.kpi ? page.kpi(sum, _shell.sum) : null;
  const badge = kpi && kpi.badge && !waiting
    ? `<span class="mod-badge ${shellEsc(kpi.badge.tone || "grey")}">${shellEsc(kpi.badge.text)}</span>` : "";
  const figure = !kpi ? ""
    : `<b class="mod-val ${shellEsc(waiting ? "quiet" : (kpi.tone || ""))}">${shellEsc(waiting ? "…" : String(kpi.v))}</b>
       <span class="mod-lab">${shellEsc(waiting ? "Getting the figure" : (kpi.label || ""))}</span>`;
  return `<a class="mod-sq${kpi ? "" : " plain"}" href="#${page.address}" data-page="${page.id}">
      <span class="mod-band"><i>${shellSvg(page.icon)}</i></span>${badge}
      <span class="mod-sq-body">${figure}
        <span class="mod-foot"><span>${shellEsc(page.label)}</span><em aria-hidden="true">${shellSvg("chevron")}</em></span>
      </span></a>`;
}

// A module's figures from the summary. Nothing is drawn until it lands, and a module with no figures of its
// own (Administration, the Pallia modules, a driver's own pages) never has any.
function homeStatHtml(group) {
  if (!group.stat || !_shell.sum) return "";
  const figures = group.stat(_shell.sum[group.id] || {}) || [];
  return figures.filter(one => one && one.v !== undefined && one.v !== "").map(one =>
    `<div class="mod-stat"><b>${shellEsc(String(one.v))}</b><span>${shellEsc(one.label)}</span></div>`).join("");
}

// Fills the figures in where they stand, without redrawing the cards under the pointer.
function homeStats() {
  $$("#homePane .mod-stats").forEach(box => {
    const group = SHELL_GROUPS.find(one => one.id === box.dataset.stats);
    if (group) box.innerHTML = homeStatHtml(group);
  });
}

// ---- the rail (a computer) ----

function railRender() {
  $("#railNav").innerHTML = `<button type="button" class="rail-btn" data-group="home" onclick="homeOpen()" title="Home"><i>${shellSvg("home")}</i><span>Home</span></button>` +
    shellGroups().map(group => `<button type="button" class="rail-btn" data-group="${group.id}" style="${shellTone(group)}" ${onAttr("railPick", group.id)} title="${shellEsc(group.title)}"><i>${shellSvg(group.icon)}</i><span>${shellEsc(group.label)}</span></button>`).join("");
}

// A module opens its own page of cards (the user, 19 Dec 2026: "OPs will go to another page with the
// card view for each module"). A module of one page has nothing to choose, so it opens the page itself.
// The little flyout that used to appear beside the rail is gone with the Control room.
function railPick(id) {
  const group = shellGroups().find(found => found.id === id);
  if (!group) return;
  if (group.pages.length === 1) shellOpen(group.pages[0].id);
  else homeOpen(group.id);
}

// The page the screen shows now, from the pane that is open and the page it is set to.
function shellActivePage() {
  if (_shell.home) return null;
  const pane = $(".tab-pane.active");
  if (!pane) return null;
  const tab = pane.id.replace(/^pane-/, "");
  for (const group of SHELL_GROUPS) {
    for (const page of group.pages) if (page.tab === tab && (!page.active || page.active())) return page;
  }
  return null;
}

// switchTab ends here (and hrTab, mstShow): the rail marks the group of the page open.
function railSync() {
  if (!$("#railNav")) return;
  const page = shellActivePage();
  const group = page ? SHELL_GROUPS.find(found => found.pages.includes(page)).id
    : _shell.mod || (_shell.home ? "home" : "");
  $$("#railNav .rail-btn").forEach(button => {
    const on = button.dataset.group === group;
    button.classList.toggle("active", on);
    if (on) button.setAttribute("aria-current", "page"); else button.removeAttribute("aria-current");
  });
}

function railUserToggle() {
  const menu = $("#railMenu");
  if (!menu.hidden) { menu.hidden = true; return; }
  const user = currentUser;
  menu.innerHTML = `<div class="rail-menu-who"><b>${shellEsc(user.full_name || user.email.split("@")[0])}</b><span>${shellEsc(user.email)}</span><span>${shellEsc(isAdmin() ? "Admin" : (user.group_name || "User"))}</span></div>
    <button type="button" onclick="$('#railMenu').hidden = true; pwOpen()">${shellSvg("key")}<span>Change my password</span></button>
    <button type="button" onclick="logout()">${shellSvg("logout")}<span>Sign out</span></button>`;
  menu.hidden = false;
  menu.querySelector("button").focus();
}
