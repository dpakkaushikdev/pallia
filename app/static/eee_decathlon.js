// Masters page: Decathlon rate card (the user, 10 Dec 2026, from Decathlon's rate list). The New trip form fills a
// Decathlon trip's fare from it by Trip Type (Km to Km, Airport Transfer, Rental) and Sedan or SUV. Outstation figures
// are kept for later. Shares the masters password. Uses $, $$, api, rcEsc, rcMetaText, mstUnlock.
const DT_URL = "/api/eee-taxi/mis/decathlon-rates";
const DT_WHOLE = new Set(["hours", "kms", "outstation_min_km"]);   // whole numbers; the rest are rupees
let _dt = { saved: null, password: null };

function dtMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
// One number box; ``path`` is where it sits in the card ("packages.0.sedan").
function dtInput(path, value, label) {
  const off = _dt.password ? "" : "disabled";
  return `<input type="number" data-dt="${path}" min="0" step="any" value="${value === null || value === undefined ? "" : rcEsc(value)}" ${off} aria-label="${rcEsc(label)}" placeholder="–">`;
}
function dtPair(path, row, label) {
  return `<td>${dtInput(`${path}.sedan`, row.sedan, `${label} Sedan`)}</td><td>${dtInput(`${path}.suv`, row.suv, `${label} SUV`)}</td>`;
}
function dtFill(r) {
  const head = first => `<tr><th>${first}</th><th>Sedan (Rs)</th><th>SUV (Rs)</th></tr>`;
  $("#dtRental").innerHTML = "<thead><tr><th>Hours</th><th>Kms</th><th>Sedan (Rs)</th><th>SUV (Rs)</th></tr></thead><tbody>"
    + r.packages.map((p, i) => `<tr><td>${dtInput(`packages.${i}.hours`, p.hours, "Package hours")}</td><td>${dtInput(`packages.${i}.kms`, p.kms, "Package kms")}</td>${dtPair(`packages.${i}`, p, `${p.hours} hrs / ${p.kms} km`)}</tr>`).join("")
    + [["extra_km", "Extra km (Rs/km)"], ["extra_hour", "Extra hour (Rs/hr)"], ["night", "Night charge, 11 pm to 5 am"]]
      .map(([key, label]) => `<tr><td colspan="2"><b>${label}</b></td>${dtPair(key, r[key], label)}</tr>`).join("") + "</tbody>";
  $("#dtKm").innerHTML = `<thead>${head("Total kms up to")}</thead><tbody>`
    + r.km_slabs.map((s, i) => `<tr><td>${dtInput(`km_slabs.${i}.up_to_km`, s.up_to_km, "Km slab up to")}</td>${dtPair(`km_slabs.${i}`, s, `Up to ${s.up_to_km} km`)}</tr>`).join("") + "</tbody>";
  $("#dtAirport").innerHTML = `<thead>${head("Location")}</thead><tbody>`
    + r.airport.map((a, i) => `<tr><td><b>${rcEsc(a.location)}</b></td>${dtPair(`airport.${i}`, a, a.location)}</tr>`).join("") + "</tbody>";
  $("#dtOutstation").innerHTML = `<thead>${head("Outstation")}</thead><tbody>`
    + `<tr><td><b>Fixed km a day</b></td><td colspan="2">${dtInput("outstation_min_km", r.outstation_min_km, "Outstation fixed km a day")}</td></tr>`
    + [["outstation_km", "Per km"], ["outstation_night", "Night charge"], ["outstation_charge", "Outstation charge"]]
      .map(([key, label]) => `<tr><td><b>${label}</b></td>${dtPair(key, r[key], `Outstation ${label}`)}</tr>`).join("") + "</tbody>";
  // The stores a duty starts from: the trip form's Hub Out list (the user, 17 Dec 2026, on the dropdowns needing a
  // master behind them). One a line, in the order they are to be offered.
  $("#dtStores").value = (r.stores || []).join("\n");
  $("#dtStores").disabled = !_dt.password;
  ["#dtCancel", "#dtSave"].forEach(sel => $(sel).classList.toggle("hidden", !_dt.password));
  $("#dtEdit").classList.toggle("hidden", !!_dt.password);
}
// The saved card with every box's value put in its place.
function dtRead() {
  const rates = JSON.parse(JSON.stringify(_dt.saved));
  rates.stores = $("#dtStores").value.split("\n").map(line => line.trim()).filter(Boolean);
  $$("#mstDecathlon [data-dt]").forEach(input => {
    const path = input.dataset.dt.split("."), last = path.pop();
    const home = path.reduce((obj, key) => obj[key], rates);
    const text = input.value.trim();
    home[last] = text === "" ? null : DT_WHOLE.has(last) ? Number(text) : text;
  });
  return rates;
}
function dtShow(data) {
  _dt.saved = data.rates;
  $("#dtMeta").textContent = "Decathlon · " + rcMetaText(data);
  dtFill(_dt.saved);
}
async function dtLoad() {
  if (_dt.password) return;
  try {
    const data = await api(DT_URL);
    _mstHasPassword = data.has_edit_password;
    dtShow(data);
  } catch (error) { dtMessage("Could not load the Decathlon rates: " + error.message, false, () => dtLoad()); }
}
function dtStartEdit() {
  if (!_dt.saved) return;
  mstUnlock(password => { _dt.password = password; dtFill(_dt.saved); dtMessage("Editing the Decathlon rates. Save when ready.", true); });
}
function dtCancelEdit() { _dt.password = null; dtFill(_dt.saved); appSay(""); }
async function dtSave() {
  try {
    const data = await api(DT_URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ edit_password: _dt.password, rates: dtRead() }) });
    _dt.password = null;
    dtShow(data);
    dtMessage("Decathlon rates saved. New and edited Decathlon trips use them (reload the MIS page if it is open).", true);
  } catch (error) { dtMessage("Could not save: " + error.message); }
}
