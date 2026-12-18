// The dashboards of the Masters page (the user, 18 Dec 2026: "each master should have a dashboard"): one read of
// GET /api/eee-taxi/masters/summary (app/services/eee_taxi_masters_summary.py) when the page opens, drawn as a row of
// pg-stats above each master: the month's MIS trips priced by each rate card, the client entities of the profile on
// show, the cost centres against the cabs. The vehicle and driver masters count their own rows. Prefix mstDash.
const MST_DASH_API = "/api/eee-taxi/masters/summary";
const MST_DASH_CARDS = { rc: "pwc", ey: "ey", mg: "mongo", cg: "capgemini", dl: "dalmia", dt: "decathlon" };
let _mstDash = { body: null, wired: false };

function mstDashCard(label, value, note, tone = "") {
  return `<div class="pg-stat${tone ? " " + tone : ""}"><span>${hrEsc(label)}</span><b>${value}</b><small>${hrEsc(note)}</small></div>`;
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
function mstDashRender() {
  const body = _mstDash.body;
  if (!body) return;
  const month = mstDashMonth(body);
  Object.entries(MST_DASH_CARDS).forEach(([prefix, key]) => {
    const box = document.getElementById(`${prefix}Dash`), c = body.cards[key];
    if (!box || !c) return;
    const types = Object.entries(c.types || {}).sort((a, b) => b[1] - a[1]).map(([type, n]) => `${type} ${n}`).join(" · ");
    box.innerHTML = [
      mstDashCard(`${c.client} trips in ${month}`, c.trips, c.trips ? `${c.closed} closed · ${c.trips - c.closed} open` : "No trips yet this month", "lead"),
      mstDashCard("Revenue this month", hrMoney(c.fare), c.trips ? `${hrMoney(c.avg)} a trip on average` : ""),
      mstDashCard("Average kms a trip", c.avg_kms, types || "By trip type once trips are in"),
      mstDashCard("Rates last changed", c.updated_at ? dcDayText(c.updated_at.slice(0, 10)) : "–", c.updated_by ? `by ${c.updated_by}` : "Never saved: the built-in card"),
    ].join("");
  });
  const entitiesBox = document.getElementById("cmDash"), profileBox = $("#cmProfile");
  if (entitiesBox && profileBox) {
    const profile = profileBox.value, e = body.entities[profile], other = profile === "pwc" ? body.entities.ey : body.entities.pwc;
    if (e) entitiesBox.innerHTML = [
      mstDashCard(`${profile.toUpperCase()} entities`, e.entities, other ? `${profile === "pwc" ? "EY" : "PWC"} has ${other.entities}` : "", "lead"),
      mstDashCard("Delhi GST (local)", e.local, "CGST and SGST on their invoices"),
      mstDashCard("Other states", e.other, "IGST on their invoices"),
      mstDashCard("Last saved", e.updated_at ? dcDayText(e.updated_at.slice(0, 10)) : "–", e.updated_by ? `by ${e.updated_by}` : "The built-in list"),
    ].join("");
  }
  const ccBox = document.getElementById("ccDash"), cc = body.cost_centres;
  if (ccBox && cc) ccBox.innerHTML = [
    mstDashCard("Cost centres", cc.count, cc.not_in_master ? `${cc.not_in_master} for cabs not in the vehicle master` : "Every one is a cab of the vehicle master", "lead"),
    mstDashCard("Cabs with a cost centre", cc.with, `of ${cc.cabs} in the vehicle master`),
    mstDashCard("Cabs without one", cc.without.length, cc.without.length ? cc.without.slice(0, 6).join(", ") + (cc.without.length > 6 ? " …" : "") : "Nothing to add", cc.without.length ? "bad" : ""),
    mstDashCard("Last saved", cc.updated_at ? dcDayText(cc.updated_at.slice(0, 10)) : "–", cc.updated_by ? `by ${cc.updated_by}` : "Not saved yet"),
  ].join("");
}
