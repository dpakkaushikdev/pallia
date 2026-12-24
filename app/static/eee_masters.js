// The dashboards of the Masters page (the user, 18 Dec 2026: "each master should have a dashboard"): one read of
// GET /api/eee-taxi/masters/summary (app/services/eee_taxi_masters_summary.py) when the page opens, drawn as a row of
// pg-stats above each master: the month's MIS trips priced by each rate card, the client entities of the profile on
// show, the cost centres against the cabs. The vehicle and driver masters count their own rows. Prefix mstDash.
const MST_DASH_API = "/api/eee-taxi/masters/summary";
const MST_DASH_CARDS = { rc: "pwc", ey: "ey", mg: "mongo", cg: "capgemini", dl: "dalmia", dt: "decathlon" };
let _mstDash = { body: null, wired: false };

// A rate master's trips and revenue are that client's MIS trips of the month, so the card opens the MIS
// with the client ticked rather than leaving the reader to find it (UI-9, the drill-through).
function mstToMis(client) {
  if (!client || typeof shellOpen !== "function" || !eeeCan("mis.trips")) return;
  shellOpen("mis.trips");
  if (typeof misClientsSet === "function") misClientsSet([client]);
}
function mstDashWhen(card) {
  return card && card.updated_at ? `${card.updated_by ? card.updated_by + " · " : ""}${dcDayText(card.updated_at.slice(0, 10))}` : "Not changed yet";
}
function mstDashMonth(body) { return new Date(body.from + "T00:00:00").toLocaleString("en-IN", { month: "long", year: "numeric" }); }

async function mstDashLoad() {
  try { _mstDash.body = await api(MST_DASH_API); } catch (error) { return; }   // the masters work without their figures
  if (!_mstDash.wired) {
    _mstDash.wired = true;
    const profile = $("#cmProfile");
    if (profile) profile.addEventListener("change", mstDashRender);
  }
  mstDashRender();
}
// A card just saved: its reply says who and when, so "Rates last changed" follows without asking for the figures again.
function mstDashSaved(key, data) {
  const card = _mstDash.body && _mstDash.body.cards[key];
  if (!card) return;
  Object.assign(card, { updated_at: data.updated_at, updated_by: data.updated_by });
  mstDashRender();
}
function mstDashRender() {
  const body = _mstDash.body;
  if (!body) return;
  const month = mstDashMonth(body);
  Object.entries(MST_DASH_CARDS).forEach(([prefix, key]) => {
    const box = document.getElementById(`${prefix}Dash`), c = body.cards[key];
    if (!box || !c) return;
    const types = Object.entries(c.types || {}).sort((a, b) => b[1] - a[1]).map(([type, n]) => `${type} ${n}`).join(" · ");
    const toMis = eeeCan("mis.trips") ? () => mstToMis(c.client) : null;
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
    const profile = profileBox.value, e = body.entities[profile], other = profile === "pwc" ? body.entities.ey : body.entities.pwc;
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
