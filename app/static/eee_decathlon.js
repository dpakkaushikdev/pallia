// Masters page: Decathlon rate card (the user, 10 Dec 2026, from Decathlon's rate list). The New trip form fills a
// Decathlon trip's fare from it by Trip Type (Km to Km, Airport Transfer, Rental) and Sedan or SUV. Outstation figures
// are kept for later. Uses $, $$, api, rcEsc, rcMetaText.
const DT_URL = "/api/eee-taxi/rate-cards/decathlon";
const DT_WHOLE = new Set(["hours", "kms", "outstation_min_km"]);   // whole numbers; the rest are rupees
const DT_WORDS = new Set(["location", "covers"]);                  // but for these: an airport row's place and what it covers
let _dt = { saved: null, shown: null, editing: false };            // shown: the card on screen, rows added and removed

function dtMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
// One number box; ``path`` is where it sits in the card ("packages.0.sedan").
function dtInput(path, value, label) {
  const off = _dt.editing ? "" : "disabled";
  return `<input type="number" data-dt="${path}" min="0" step="any" value="${value === null || value === undefined ? "" : rcEsc(value)}" ${off} aria-label="${rcEsc(label)}" placeholder="–">`;
}
function dtText(path, value, label, longest) {
  return `<input type="text" data-dt="${path}" maxlength="${longest}" value="${rcEsc(value || "")}" ${_dt.editing ? "" : "disabled"} aria-label="${rcEsc(label)}">`;
}
function dtPair(path, row, label) {
  return `<td>${dtInput(`${path}.sedan`, row.sedan, `${label} Sedan`)}</td><td>${dtInput(`${path}.suv`, row.suv, `${label} SUV`)}</td>`;
}
function dtFill(r) {
  _dt.shown = r;
  const head = first => `<tr><th>${first}</th><th>Sedan (Rs)</th><th>SUV (Rs)</th></tr>`;
  $("#dtRental").innerHTML = "<thead><tr><th>Hours</th><th>Kms</th><th>Sedan (Rs)</th><th>SUV (Rs)</th></tr></thead><tbody>"
    + r.packages.map((p, i) => `<tr><td>${dtInput(`packages.${i}.hours`, p.hours, "Package hours")}</td><td>${dtInput(`packages.${i}.kms`, p.kms, "Package kms")}</td>${dtPair(`packages.${i}`, p, `${p.hours} hrs / ${p.kms} km`)}</tr>`).join("")
    + [["extra_km", "Extra km (Rs/km)"], ["extra_hour", "Extra hour (Rs/hr)"], ["night", "Night charge, 11 pm to 5 am"]]
      .map(([key, label]) => `<tr><td colspan="2"><b>${label}</b></td>${dtPair(key, r[key], label)}</tr>`).join("") + "</tbody>";
  $("#dtKm").innerHTML = `<thead>${head("Total kms up to")}</thead><tbody>`
    + r.km_slabs.map((s, i) => `<tr><td>${dtInput(`km_slabs.${i}.up_to_km`, s.up_to_km, "Km slab up to")}</td>${dtPair(`km_slabs.${i}`, s, `Up to ${s.up_to_km} km`)}</tr>`).join("") + "</tbody>";
  $("#dtAirport").innerHTML = "<thead><tr><th style='min-width:150px'>Location</th><th style='min-width:250px'>Also covers</th><th style='min-width:110px'>Sedan (Rs)</th><th style='min-width:110px'>SUV (Rs)</th><th></th></tr></thead><tbody>"
    + r.airport.map((a, i) => `<tr><td>${dtText(`airport.${i}.location`, a.location, "Location", 40)}</td><td>${dtText(`airport.${i}.covers`, a.covers, `Zones billed as ${a.location || "this location"}`, 200)}</td>
      ${dtPair(`airport.${i}`, a, a.location)}<td>${_dt.editing ? `<button type="button" class="btn secondary xs" ${onAttr("dtRemove", i)}>Delete</button>` : ""}</td></tr>`).join("") + "</tbody>";
  $("#dtOutstation").innerHTML = `<thead>${head("Outstation")}</thead><tbody>`
    + `<tr><td><b>Fixed km a day</b></td><td colspan="2">${dtInput("outstation_min_km", r.outstation_min_km, "Outstation fixed km a day")}</td></tr>`
    + [["outstation_km", "Per km"], ["outstation_night", "Night charge"], ["outstation_charge", "Outstation charge"]]
      .map(([key, label]) => `<tr><td><b>${label}</b></td>${dtPair(key, r[key], `Outstation ${label}`)}</tr>`).join("") + "</tbody>";
  // The stores a duty starts from: the trip form's Hub Out list (the user, 17 Dec 2026, on the dropdowns needing a
  // master behind them). One a line, in the order they are to be offered.
  $("#dtStores").value = (r.stores || []).join("\n");
  $("#dtStores").disabled = !_dt.editing;
  ["#dtCancel", "#dtSave", "#dtAddLocation"].forEach(sel => $(sel).classList.toggle("hidden", !_dt.editing));
  $("#dtEdit").classList.toggle("hidden", _dt.editing);
}
// The card on screen with every box's value put in its place.
function dtRead() {
  const rates = JSON.parse(JSON.stringify(_dt.shown));
  rates.stores = $("#dtStores").value.split("\n").map(line => line.trim()).filter(Boolean);
  $$("#mstDecathlon [data-dt]").forEach(input => {
    const path = input.dataset.dt.split("."), last = path.pop();
    const home = path.reduce((obj, key) => obj[key], rates);
    const text = input.value.trim();
    home[last] = DT_WORDS.has(last) ? text : text === "" ? null : DT_WHOLE.has(last) ? Number(text) : text;
  });
  return rates;
}
// Add and Remove work on what is on screen; Save keeps it.
function dtAdd() {
  const rates = dtRead();
  rates.airport.push({ location: "", covers: "", sedan: null, suv: null });
  dtFill(rates);
  $("#dtAirport tbody tr:last-child input").focus();
}
function dtRemove(index) {
  const rates = dtRead();
  rates.airport.splice(index, 1);
  dtFill(rates);
}
function dtShow(data) {
  _dt.saved = data.rates;
  $("#dtMeta").textContent = "Decathlon · " + rcMetaText(data);
  dtFill(_dt.saved);
}
function dtLoad() { return mstRead("dt", () => _dt, DT_URL, "the Decathlon rates", dtShow, dtLoad); }
function dtStartEdit() {
  if (!_dt.saved) return;
  _dt.editing = true; dtFill(_dt.saved); dtMessage("Editing the Decathlon rates. Save when ready.", true);
}
function dtCancelEdit() { _dt.editing = false; dtFill(_dt.saved); appSay(""); }
async function dtSave() {
  const rates = dtRead();
  if (rates.airport.some(row => !row.location)) { dtMessage("Every airport row needs its location, or delete the row."); return; }
  try {
    const data = await api(DT_URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ rates }) });
    _dt.editing = false;
    dtShow(data);
    mstDashSaved("decathlon", data);
    dtMessage("Decathlon rates saved. New and edited Decathlon trips use them (reload the MIS page if it is open).", true);
  } catch (error) { dtMessage("Could not save: " + error.message); }
}
