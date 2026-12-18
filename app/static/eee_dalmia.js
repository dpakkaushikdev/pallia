// Masters page: Dalmia rate card (the user, 10 Dec 2026, from Dalmia Bharat's sheet). The New trip form fills a Dalmia
// trip's fare from it: a Rental by the vehicle's 4/40 or 8/80 (switched as on PWC), a P2P airport transfer by location
// and vehicle. Outstation figures are kept for later. Shares the masters password. Uses $, $$, api, rcEsc, rcMetaText, mstUnlock.
const DL_URL = "/api/eee-taxi/mis/dalmia-rates";
const DL_VEHICLE_KEYS = [["rental_small", "small"], ["rental_large", "large"], ["extra_km_rate", "Extra km (Rs/km)"], ["extra_hour_rate", "Extra hour (Rs/hr)"],
  ["outstation_km_rate", "Outstation extra km"], ["outstation_night", "Outstation night allowance"]];
// night_charge is in rupees, the rest are the package's hours and kms (the user, 18 Dec 2026).
const DL_PACKAGE_KEYS = ["small_hours", "small_kms", "large_hours", "large_kms", "night_charge"];
let _dl = { saved: null, vehicles: [], locations: [], password: null };

function dlMessage(text, ok = false) {
  $("#dlMsg").className = "extraction-note " + (ok ? "ok" : "err");
  $("#dlMsg").textContent = text;
}
function dlCell(attrs, value, label) {
  const off = _dl.password ? "" : "disabled";
  return `<td><input type="number" ${attrs} min="0" step="any" value="${value === null || value === undefined ? "" : rcEsc(value)}" ${off} aria-label="${rcEsc(label)}" placeholder="–"></td>`;
}
function dlFill(rates) {
  DL_PACKAGE_KEYS.forEach(key => { const input = $(`#dl_${key}`); input.value = rates[key]; input.disabled = !_dl.password; });
  const pack = size => `${rates[size + "_hours"]} hrs / ${rates[size + "_kms"]} km (Rs)`;
  $("#dlRentalHead").innerHTML = "<th>Vehicle</th>" + DL_VEHICLE_KEYS.map(([key, label]) => `<th>${rcEsc(label === "small" || label === "large" ? pack(label) : label)}</th>`).join("");
  $("#dlRental").innerHTML = rates.vehicles.map(v => `<tr data-dl-vehicle="${rcEsc(v.name)}"><td><b>${rcEsc(v.name)}</b></td>`
    + DL_VEHICLE_KEYS.map(([key, label]) => dlCell(`data-dl="${key}"`, v[key], `${v.name} ${label}`)).join("") + "</tr>").join("");
  $("#dlAirportHead").innerHTML = "<th>Location</th>" + _dl.vehicles.map(name => `<th>${rcEsc(name)} (Rs)</th>`).join("");
  $("#dlAirport").innerHTML = rates.airport.map(row => `<tr data-dl-location="${rcEsc(row.location)}"><td><b>${rcEsc(row.location)}</b></td>`
    + _dl.vehicles.map(name => dlCell(`data-dl-fare="${rcEsc(name)}"`, row.fares[name], `${row.location} ${name}`)).join("") + "</tr>").join("");
  ["#dlCancel", "#dlSave"].forEach(sel => $(sel).classList.toggle("hidden", !_dl.password));
  $("#dlEdit").classList.toggle("hidden", !!_dl.password);
}
function dlRead() {
  const number = input => (input.value.trim() === "" ? null : input.value.trim());
  return {
    // An empty night charge is none at all; the others are always filled in.
    ...Object.fromEntries(DL_PACKAGE_KEYS.map(key => [key, $(`#dl_${key}`).value.trim() === "" ? (key === "night_charge" ? 0 : null) : Number($(`#dl_${key}`).value)])),
    vehicles: [...$$("#dlRental tr")].map(tr => ({ name: tr.dataset.dlVehicle,
      ...Object.fromEntries(DL_VEHICLE_KEYS.map(([key]) => [key, number(tr.querySelector(`[data-dl="${key}"]`))])) })),
    airport: [...$$("#dlAirport tr")].map(tr => ({ location: tr.dataset.dlLocation,
      fares: Object.fromEntries([...tr.querySelectorAll("[data-dl-fare]")].map(input => [input.dataset.dlFare, number(input)]).filter(([, fare]) => fare !== null)) })),
  };
}
function dlShow(data) {
  _dl.saved = data.rates;
  _dl.vehicles = data.vehicles;
  _dl.locations = data.locations;
  $("#dlMeta").textContent = "Dalmia · " + rcMetaText(data);
  dlFill(_dl.saved);
}
async function dlLoad() {
  if (_dl.password) return;
  try {
    const data = await api(DL_URL);
    _mstHasPassword = data.has_edit_password;
    dlShow(data);
  } catch (error) { dlMessage("Could not load the Dalmia rates: " + error.message); }
}
function dlStartEdit() {
  if (!_dl.saved) return;
  mstUnlock(password => { _dl.password = password; dlFill(_dl.saved); dlMessage("Editing the Dalmia rates. Save when ready.", true); });
}
function dlCancelEdit() { _dl.password = null; dlFill(_dl.saved); $("#dlMsg").className = "hidden"; }
async function dlSave() {
  const rates = dlRead();
  const rentalKeys = DL_VEHICLE_KEYS.slice(0, 4).map(([key]) => key);
  const half = rates.vehicles.find(v => rentalKeys.some(key => v[key] !== null) && rentalKeys.some(key => v[key] === null));
  if (half) { dlMessage(`${half.name}: fill both package fares and both extra rates, or clear all four.`); return; }
  try {
    const data = await api(DL_URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ edit_password: _dl.password, rates }) });
    _dl.password = null;
    dlShow(data);
    dlMessage("Dalmia rates saved. New and edited Dalmia trips use them (reload the MIS page if it is open).", true);
  } catch (error) { dlMessage("Could not save: " + error.message); }
}
