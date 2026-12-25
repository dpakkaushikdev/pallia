// The dashboards of the Masters page (the user, 18 Dec 2026: "each master should have a dashboard"): a row of pg-stats
// above each master: the month's MIS trips priced by a rate card, the client entities of the profile on show, the cost
// centres against the cabs. **A master's figures come with the master's own read** (?figures=1, mstRead; Q-15): until
// 25 Dec 2026 they were a request of their own for every master at once (app/services/eee_taxi_masters_summary.py).
// The vehicle and driver masters count their own rows. Prefix mstDash.
const MST_DASH_CARDS = { rc: "pwc", ey: "ey", mg: "mongo", cg: "capgemini", dl: "dalmia", dt: "decathlon" };
let _mstDash = { body: null, wired: false };

// A rate master's trips and revenue are that client's MIS trips of the month, so the card opens the MIS
// on exactly those trips rather than leaving the reader to find them (UI-9, the drill-through).
function mstToMis(client, from, to) {
  if (!client || typeof misOpenFor !== "function" || !eeeCan("mis.trips")) return;
  misOpenFor(client, from, to);
}
function mstDashWhen(card) {
  return card && card.updated_at ? `${card.updated_by ? card.updated_by + " · " : ""}${dcDayText(card.updated_at.slice(0, 10))}` : "Not changed yet";
}
function mstDashMonth(body) { return new Date(body.from + "T00:00:00").toLocaleString("en-IN", { month: "long", year: "numeric" }); }

// The figures of the one master just read, laid over what is kept of the others: one part at a time, in the summary's
// shape. None came (the reader sees no master's figures, or they could not be read): the master works without them.
function mstDashTake(figures) {
  if (!figures) return;
  const was = _mstDash.body || { cards: {}, entities: {} };
  _mstDash.body = { ...was, ...figures, cards: { ...was.cards, ...figures.cards }, entities: { ...was.entities, ...figures.entities } };
  if (!_mstDash.wired) {
    _mstDash.wired = true;
    const profile = $("#cmProfile");
    if (profile) profile.addEventListener("change", mstDashRender);   // both clients' counts are here: the other shows at once
  }
  mstDashRender();
}
// A card just saved: its reply says who and when, so "Rates last changed" follows without asking for the figures again.
// A master saved is also what lets the trip form's lists go (misLookupsDrop), so that a zone added is offered at once.
function mstDashSaved(key, data) {
  misLookupsDrop();
  const card = _mstDash.body && _mstDash.body.cards[key];
  if (!card) return;
  Object.assign(card, { updated_at: data.updated_at, updated_by: data.updated_by });
  mstDashRender();
}
function mstDashRender() {
  const body = _mstDash.body;
  if (!body) return;
  const month = body.from ? mstDashMonth(body) : "";
  Object.entries(MST_DASH_CARDS).forEach(([prefix, key]) => {
    const box = document.getElementById(`${prefix}Dash`), c = body.cards[key];
    if (!box || !c) return;
    const types = Object.entries(c.types || {}).sort((a, b) => b[1] - a[1]).map(([type, n]) => `${type} ${n}`).join(" · ");
    const toMis = eeeCan("mis.trips") ? () => mstToMis(c.client, body.from, body.to) : null;
    const seeTrips = toMis ? `Open the MIS for ${c.client}` : "";
    pgCards(`#${prefix}Dash`, [
      { key: "trips", label: `${c.client} trips in ${month}`, value: c.trips, tone: "lead", title: seeTrips,
        note: c.trips ? `${c.closed} closed · ${c.trips - c.closed} open` : "No trips yet this month", onClick: toMis },
      { key: "fare", label: "Revenue this month", value: hrMoney(c.fare), title: seeTrips,
        note: c.trips ? `${hrMoney(c.avg)} a trip on average` : "", onClick: toMis },
      { key: "kms", label: "Average kms a trip", value: c.avg_kms, note: types || "By trip type once trips are in" },
      { key: "changed", label: "Rates last changed", value: c.updated_at ? dcDayText(c.updated_at.slice(0, 10)) : "–",
        note: c.updated_by ? `by ${c.updated_by}` : "Never saved: the built-in card" },
    ]);
  });
  const entitiesBox = document.getElementById("cmDash"), profileBox = $("#cmProfile");
  if (entitiesBox && profileBox) {
    const profile = profileBox.value, e = body.entities[profile], other = body.entities[profile === "pwc" ? "ey" : "pwc"];
    if (e) pgCards("#cmDash", [
      { key: "entities", label: `${profile.toUpperCase()} entities`, value: e.entities, tone: "lead",
        note: other ? `${profile === "pwc" ? "EY" : "PWC"} has ${other.entities}` : "" },
      { key: "local", label: "Delhi GST (local)", value: e.local, note: "CGST and SGST on their invoices" },
      { key: "other", label: "Other states", value: e.other, note: "IGST on their invoices" },
      { key: "saved", label: "Last saved", value: e.updated_at ? dcDayText(e.updated_at.slice(0, 10)) : "–",
        note: e.updated_by ? `by ${e.updated_by}` : "The built-in list" },
    ]);
  }
  const ccBox = document.getElementById("ccDash"), cc = body.cost_centres;
  if (ccBox && cc) pgCards("#ccDash", [
    { key: "centres", label: "Cost centres", value: cc.count, tone: "lead",
      note: cc.not_in_master ? `${cc.not_in_master} for cabs not in the vehicle master`
        : "Every one is a cab of the vehicle master" },
    { key: "with", label: "Cabs with a cost centre", value: cc.with, note: `of ${cc.cabs} in the vehicle master` },
    { key: "without", label: "Cabs without one", value: cc.without.length, tone: cc.without.length ? "bad" : "",
      note: cc.without.length ? cc.without.slice(0, 6).join(", ") + (cc.without.length > 6 ? " …" : "") : "Nothing to add" },
    { key: "saved", label: "Last saved", value: cc.updated_at ? dcDayText(cc.updated_at.slice(0, 10)) : "–",
      note: cc.updated_by ? `by ${cc.updated_by}` : "Not saved yet" },
  ]);
}
