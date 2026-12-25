// Operations -> Cash Pending: the cash report and what each driver owes (prefix cxd), the two tables above the entries.
// Cash report (the user, 8 Dec 2026): for the dates and client chosen, cards a platform and a table a driver (or a
// day) with the cash to be collected (MIS), collected (Cash Collection) and pending. Daily Rental drivers are not in
// it: they pay rent. Outstanding by driver reads the entries themselves (eee_ops.js gives them). It was inside
// eee_ops.js until 24 Dec 2026. Uses $, api, pgRender, pgCards, pgChips, pgNum, hrEsc, hrMoney, dcSigned, dcMonthText.

const CXD_CLIENTS = ["MMT", "Uber", "Rapido"];
const CXD_PERIOD_END = 6;   // the 6th ends a salary month's cash (7 Dec to 6 Jan is December)
// asked: the dates and client last asked for with Get data (the boxes can hold others). view: driver or day.
const _cxd = { asked: null, view: "driver", rows: [], whose: "" };   // whose: the one driver the page is opened on (pg_band.js), as asked

function cxdToday() { return istToday(); }
function cxdPeriodMonth(iso) {   // the salary month whose cash a day belongs to: "2026-12"
  const [y, m, d] = iso.split("-").map(Number);
  if (d > CXD_PERIOD_END) return `${y}-${String(m).padStart(2, "0")}`;
  return m === 1 ? `${y - 1}-12` : `${y}-${String(m - 1).padStart(2, "0")}`;
}

// The report is on Cash Pending alone. It opens on the salary month so far, the 7th to today.
function cxdShow(on) {
  $("#cxdCash").classList.toggle("hidden", !on);
  if (!on) return;
  const whose = pgWhoKey(pgBandWho("#dcBand")), other = whose !== _cxd.whose;
  _cxd.whose = whose;
  if ($("#cxdTo").value) { if (other) { cxdRender(); pgBandShow("#cxdBand"); } return; }   // already opened: keep what is shown
  pgBand("#cxdBand", { boxes: ["#cxdFrom", "#cxdTo"], label: "This report shows", arrows: false, load: cxdLoad,
    quick: [["cycle", "Since the 7th", cxdCycle], ["before", "The 7th to 6th before", today => { const start = cxdCycle(today)[0]; return [`${cxdPeriodMonth(shiftDay(start, -1))}-07`, shiftDay(start, -1)]; }]],
    shown: () => _cxd.asked && [_cxd.asked.date_from, _cxd.asked.date_to], also: () => { const who = pgBandWho("#dcBand"); return [_cxd.asked && _cxd.asked.client, who && `only ${who.name}`].filter(Boolean).join(" · "); },
    waiting: () => (_cxd.asked.client !== $("#cxdClient").value ? "the client" : "") });
  pgBandSet("#cxdBand", cxdCycle(cxdToday()));
  cxdLoad();
}
// The salary month's cash so far: from its 7th.
function cxdCycle(today) { return [`${cxdPeriodMonth(today)}-0${CXD_PERIOD_END + 1}`, today]; }
function cxdChosen() { return { date_from: $("#cxdFrom").value, date_to: $("#cxdTo").value, client: $("#cxdClient").value }; }

async function cxdLoad() {
  const chosen = cxdChosen();
  const turn = pgBandStart("#cxdBand");
  try {
    const { rows } = await api(`${DC_API}/cash-by-day?${new URLSearchParams(chosen)}`);
    if (!pgBandLast("#cxdBand", turn)) return;
    Object.assign(_cxd, { rows, asked: chosen });
    cxdRender();
  } catch (error) { dcSay("Could not load the cash report: " + error.message, false, () => cxdLoad()); }
  finally { pgBandEnd("#cxdBand", turn); }
}

// Whole rupees on the page; the sums are of the exact figures, so a total agrees with Uber's own.
function cxdMoney(n) { return hrMoney(Math.round(n)); }
function cxdSums(rows) {
  return rows.reduce((t, r) => ({ to_collect: t.to_collect + r.to_collect, collected: t.collected + r.collected, pending: t.pending + r.pending }),
    { to_collect: 0, collected: 0, pending: 0 });
}
function cxdTone(n) { n = Math.round(n); return n > 0 ? "ch-no" : n < 0 ? "dc-recover" : "ch-yes"; }   // owed, owed back, square
function cxdPending(n) { return `<b class="${cxdTone(n)}">${cxdMoney(n)}</b>`; }

// To collect, collected and pending: three columns, of all the clients or (the user, 9 Dec 2026) a group a client.
function cxdTrio(group, pick) {
  const dash = (one, words) => (one.to_collect || one.collected ? words : "–"), total = (rows, key) => rows.reduce((sum, row) => sum + pick(row)[key], 0);
  const name = group || "all";
  return [
    { key: `${name}_to`, name: "To collect", group, number: true, cls: "cxd-g", cell: row => (pick(row).to_collect ? cxdMoney(pick(row).to_collect) : "–"), foot: rows => `<b>${cxdMoney(total(rows, "to_collect"))}</b>` },
    { key: `${name}_in`, name: "Collected", group, number: true, cell: row => (pick(row).collected ? cxdMoney(pick(row).collected) : "–"), foot: rows => `<b>${cxdMoney(total(rows, "collected"))}</b>` },
    { key: `${name}_left`, name: "Pending", group, number: true, cell: row => dash(pick(row), cxdPending(pick(row).pending)), foot: rows => cxdPending(total(rows, "pending")) },
  ];
}
const CXD_NOTHING = { to_collect: 0, collected: 0, pending: 0 };
const CXD_WHO = { key: "driver", name: "Driver", cell: r => `<b>${hrEsc(r.driver_name || "–")}</b><span class="hr-sub">${hrEsc(r.driver_id || "No Driver ID in the MIS")}</span>` };
const CXD_MOBILE = { key: "mobile", name: "Mobile", cell: r => hrEsc(r.mobile || "–") };
function cxdColumns() {
  if (_cxd.view === "day") return [{ key: "date", name: "Date", cls: "ch-when", cell: r => dayText(r.date) }, CXD_WHO, CXD_MOBILE, { key: "client", name: "Client", cell: r => hrEsc(r.client) }, ...cxdTrio("", r => r)];
  const days = { key: "days", name: "Days", number: true, cell: d => String(d.days.size) };
  if (_cxd.asked.client) return [CXD_WHO, CXD_MOBILE, days, ...cxdTrio("", d => d)];
  return [CXD_WHO, CXD_MOBILE, days, ...CXD_CLIENTS.flatMap(client => cxdTrio(client, d => d.by[client] || CXD_NOTHING)), ...cxdTrio("All clients", d => d)];
}
function cxdDrivers(rows) {   // a line a driver, who owes the most first
  const drivers = new Map();
  for (const r of rows) {
    const key = r.driver_id || `${r.driver_name}|${r.mobile}`;
    const d = drivers.get(key) || { ...r, ...CXD_NOTHING, key, by: {}, days: new Set() };
    Object.assign(d, cxdSums([d, r]));
    d.by[r.client] = cxdSums([d.by[r.client] || CXD_NOTHING, r]);
    d.days.add(r.date);
    drivers.set(key, d);
  }
  return [...drivers.values()].sort((a, b) => b.pending - a.pending);
}

// On a phone a line is a card (Q-16): who, what is still pending on the right, and under the name the cash behind
// it, a line a client where the report is of all three.
function cxdCashLine(one, client = "", pending = false) {   // pending: only where the card's own figure is of several clients
  return client ? `${client} · to collect ${cxdMoney(one.to_collect)} · collected ${cxdMoney(one.collected)}${pending ? ` · pending ${cxdMoney(one.pending)}` : ""}`
    : `To collect ${cxdMoney(one.to_collect)} · Collected ${cxdMoney(one.collected)}`;
}
function cxdCard(day) {
  const id = r => hrEsc(r.driver_id || "No Driver ID in the MIS");
  return {
    main: r => hrEsc(r.driver_name || "–"),
    meta: r => (day ? [dayText(r.date), hrEsc(r.client), id(r)] : [id(r), hrEsc(r.mobile), `${r.days.size} day${r.days.size === 1 ? "" : "s"}`]).filter(Boolean).join(" · "),
    line: r => {
      if (day || _cxd.asked.client) return [cxdCashLine(r)];
      const clients = CXD_CLIENTS.filter(client => r.by[client] && (r.by[client].to_collect || r.by[client].collected));
      return clients.map(client => cxdCashLine(r.by[client], client, clients.length > 1));
    },
    side: r => `<span class="${cxdTone(r.pending)}">${cxdMoney(r.pending)}</span>`,
    note: () => "pending",
  };
}

function cxdRender() {
  if (!_cxd.asked) return;
  const find = $("#cxdFind").value.trim().toLowerCase(), { client, date_from, date_to } = _cxd.asked;
  const who = pgBandWho("#dcBand"), rows = _cxd.rows.filter(r => (!who || idKey(r.driver_id) === idKey(who.driver))
    && (!find || [r.driver_name, r.driver_id, r.mobile].some(v => (v || "").toLowerCase().includes(find))));
  const card = (key, tone, label, t, note) => ({ key, tone, label, value: cxdMoney(t.pending), line: `To collect ${cxdMoney(t.to_collect)} · Collected ${cxdMoney(t.collected)}`, note });
  pgCards("#cxdCards", [card("all", "lead", `Pending, ${client || "all clients"}`, cxdSums(rows), `${dayText(date_from)} to ${dayText(date_to)}`),
    ...(client ? [] : CXD_CLIENTS.map((c, i) => card(c, ["fare", "avg", "rate"][i], `${c} pending`, cxdSums(rows.filter(r => r.client === c)), "")))]);
  pgChips("#cxdView", [{ key: "driver", label: "By driver" }, { key: "day", label: "By day" }], _cxd.view, view => { _cxd.view = view; cxdRender(); });
  const day = _cxd.view === "day";
  pgRender({ body: "#cxdBody", table: "#cxdRows", list: "#cxdList", head: "#cxdHead", foot: "#cxdFoot", count: "#cxdCount", noun: day ? "lines" : "drivers", ...cxdCard(day),
    columns: cxdColumns(), key: r => (day ? `${r.date} ${r.driver_id || r.driver_name} ${r.client}` : r.key), rows: () => (day ? rows : cxdDrivers(rows)),
    empty: "No cash to collect or collected on these dates." });
}

// ---- Outstanding by driver: what each still owes (+) or is owed (-), by platform. Debited by a submitted salary, it is 0. ----

const CXD_PLATFORMS = [["MMT Cash Pending", "MMT"], ["Uber Cash Pending", "Uber"], ["Rapido Cash Pending", "Rapido"]];
const CXD_OWED_COLUMNS = [
  { key: "driver", name: "Driver", cell: d => `<b>${hrEsc(d.name)}</b><span class="hr-sub">${hrEsc(d.id || "not in the driver master")}</span>` },
  ...CXD_PLATFORMS.map(([reason, name]) => ({ key: name, name, number: true, money: true, foot: "sum", values: d => [d.sums[reason] || 0], cell: d => (d.sums[reason] ? hrMoney(d.sums[reason]) : "–") })),
  { key: "open", name: "Outstanding", number: true, money: true, foot: "sum", values: d => [d.open], cell: d => `<b>${hrMoney(d.open)}</b>` },
  { key: "state", name: "Status", cell: d => cxdOwedState(d) },
];
function cxdOwedState(d) {
  return d.open === 0 ? '<span class="ch-yes">Paid</span>' : d.recover ? '<span class="dc-recover">Recoverable</span>'
    : `<span class="ch-no">On the ${hrEsc([...d.months].join(", ") || "–")} salary</span>`;
}
function dcOutstanding(rows) {
  const on = _dc.section === "cash";
  cxdShow(on);
  $("#dcOutstanding").classList.toggle("hidden", !on);
  if (!on) return;
  const drivers = new Map();
  for (const row of rows) {
    const key = row.driver_id || row.driver_name;
    const found = drivers.get(key) || { key, name: row.driver_name, id: row.driver_id, sums: {}, open: 0, recover: false, months: new Set() };
    const owed = row.status === "settled" ? 0 : dcSigned(row);
    found.sums[row.reason] = (found.sums[row.reason] || 0) + owed;
    found.open += owed;
    if (row.status === "recoverable") found.recover = true;
    if (row.status === "open" && row.debit_month) found.months.add(dcMonthText(row.debit_month));
    drivers.set(key, found);
  }
  pgRender({ body: "#dcOwedBody", table: "#dcOwedRows", list: "#dcOwedList", head: "#dcOwedHead", foot: "#dcOwedFoot", columns: CXD_OWED_COLUMNS, key: d => d.key,
    rows: () => [...drivers.values()].sort((a, b) => b.open - a.open), empty: "No cash pending.",
    // The phone's card: the driver, what is outstanding and where it stands, and the platforms it is made of.
    main: d => hrEsc(d.name), meta: d => hrEsc(d.id || "not in the driver master"),
    line: d => CXD_PLATFORMS.filter(([reason]) => d.sums[reason]).map(([reason, name]) => `${name}\u00a0${hrMoney(d.sums[reason])}`).join(" · "),
    side: d => hrMoney(d.open), note: cxdOwedState });
}
