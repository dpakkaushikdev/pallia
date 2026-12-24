// Masters page: Dalmia rate card (the user, 10 Dec 2026, from Dalmia Bharat's sheet; made wholly dynamic 18 Dec 2026:
// "we are creating a system everything should be dynamic so that we dont need to change code each time").
// Every list here is edited on this page and nothing is fixed in code: the vehicle types (with the vehicle master's
// make keywords of each), the rental packages and when a trip moves up from one, the airport locations, the night
// window and the night charge. Shares the masters password. Uses $, $$, api, rcEsc, rcMetaText, mstUnlock.
const DL_URL = "/api/eee-taxi/mis/dalmia-rates";
const DL_VEHICLE_KEYS = [["makes", "Makes in the vehicle master", "text"], ["extra_km_rate", "Extra km (Rs/km)"],
  ["extra_hour_rate", "Extra hour (Rs/hr)"], ["outstation_km_rate", "Outstation extra km"], ["outstation_night", "Outstation night allowance"]];
const DL_NIGHT_KEYS = [["night_charge", "Night charge (Rs)", "number"], ["night_from", "Night from", "time"], ["night_to", "Night to", "time"]];
let _dl = { saved: null, password: null };

function dlMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function dlNames(rates) { return rates.vehicles.map(v => v.name); }
function dlCell(attrs, value, label, type = "number") {
  const off = _dl.password ? "" : "disabled";
  const step = type === "number" ? ' min="0" step="any"' : "";
  return `<td><input type="${type}" ${attrs}${step} value="${value === null || value === undefined ? "" : rcEsc(value)}" ${off} aria-label="${rcEsc(label)}" placeholder="${type === "number" ? "–" : ""}"></td>`;
}
function dlRemoveCell(what, index) {
  if (!_dl.password) return "<td></td>";
  return `<td><button type="button" class="btn secondary xs" ${onAttr("dlRemove", what, index)}>Remove</button></td>`;
}
function dlFill(rates) {
  const names = dlNames(rates), off = _dl.password ? "" : "disabled";
  DL_NIGHT_KEYS.forEach(([key, , type]) => {
    const input = $(`#dl_${key}`);
    input.value = rates[key] === null || rates[key] === undefined ? "" : rates[key];
    input.disabled = !_dl.password;
  });
  // Vehicle types: the name, what makes in the vehicle master are this type, and its own rates.
  $("#dlVehicleHead").innerHTML = "<th>Vehicle type</th>" + DL_VEHICLE_KEYS.map(([, label]) => `<th>${rcEsc(label)}</th>`).join("") + "<th></th>";
  $("#dlVehicles").innerHTML = rates.vehicles.map((v, i) => `<tr data-dl-vehicle="${i}">`
    + dlCell('data-dl-name="1"', v.name, "Vehicle type", "text")
    + DL_VEHICLE_KEYS.map(([key, label, type]) => dlCell(`data-dl="${key}"`, v[key], `${v.name} ${label}`, type || "number")).join("")
    + dlRemoveCell("vehicles", i) + "</tr>").join("");
  // Packages: hours and kms, when a trip moves up from this one, then a fare for each vehicle type.
  $("#dlPackageHead").innerHTML = "<th>Hours</th><th>Kms</th><th>Moves up at (minutes)</th><th>Moves up at (kms)</th>"
    + names.map(name => `<th>${rcEsc(name)} (Rs)</th>`).join("") + "<th></th>";
  $("#dlPackages").innerHTML = rates.packages.map((p, i) => `<tr data-dl-package="${i}">`
    + [["hours", "Hours"], ["kms", "Kms"], ["upgrade_minutes", "Moves up at minutes"], ["upgrade_kms", "Moves up at kms"]]
      .map(([key, label]) => dlCell(`data-dl="${key}"`, p[key], `${p.hours} hrs ${label}`)).join("")
    + names.map(name => dlCell(`data-dl-fare="${rcEsc(name)}"`, p.fares[name], `${p.hours} hrs / ${p.kms} km ${name}`)).join("")
    + dlRemoveCell("packages", i) + "</tr>").join("");
  $("#dlAirportHead").innerHTML = "<th>Location</th>" + names.map(name => `<th>${rcEsc(name)} (Rs)</th>`).join("") + "<th></th>";
  $("#dlAirport").innerHTML = rates.airport.map((row, i) => `<tr data-dl-location="${i}">`
    + dlCell('data-dl-name="1"', row.location, "Location", "text")
    + names.map(name => dlCell(`data-dl-fare="${rcEsc(name)}"`, row.fares[name], `${row.location} ${name}`)).join("")
    + dlRemoveCell("airport", i) + "</tr>").join("");
  ["#dlCancel", "#dlSave", "#dlAddVehicle", "#dlAddPackage", "#dlAddLocation"].forEach(sel => $(sel).classList.toggle("hidden", !_dl.password));
  $("#dlEdit").classList.toggle("hidden", !!_dl.password);
}
function dlRead() {
  const number = input => (input.value.trim() === "" ? null : Number(input.value));
  const fares = tr => Object.fromEntries([...tr.querySelectorAll("[data-dl-fare]")]
    .map(input => [input.dataset.dlFare, number(input)]).filter(([, fare]) => fare !== null));
  const rows = (sel, build) => [...$$(sel)].map(build);
  return {
    ...Object.fromEntries(DL_NIGHT_KEYS.map(([key, , type]) => {
      const value = $(`#dl_${key}`).value.trim();
      return [key, type === "number" ? (value === "" ? 0 : Number(value)) : value];
    })),
    vehicles: rows("#dlVehicles tr", tr => ({
      name: tr.querySelector("[data-dl-name]").value.trim(),
      ...Object.fromEntries(DL_VEHICLE_KEYS.map(([key, , type]) => {
        const input = tr.querySelector(`[data-dl="${key}"]`);
        return [key, type === "text" ? input.value.trim() : number(input)];
      })),
    })),
    packages: rows("#dlPackages tr", tr => ({
      ...Object.fromEntries(["hours", "kms", "upgrade_minutes", "upgrade_kms"].map(key => [key, number(tr.querySelector(`[data-dl="${key}"]`))])),
      fares: fares(tr),
    })),
    airport: rows("#dlAirport tr", tr => ({ location: tr.querySelector("[data-dl-name]").value.trim(), fares: fares(tr) })),
  };
}
// Add and Remove work on what is on screen, so several changes are made and then saved together.
function dlAdd(what) {
  const rates = dlRead();
  if (what === "vehicles") rates.vehicles.push({ name: "", makes: "", extra_km_rate: null, extra_hour_rate: null, outstation_km_rate: null, outstation_night: null });
  if (what === "packages") {
    const last = rates.packages[rates.packages.length - 1] || { hours: 0, kms: 0 };
    rates.packages.push({ hours: (last.hours || 0) + 4, kms: (last.kms || 0) + 40, upgrade_minutes: 391, upgrade_kms: 61, fares: {} });
  }
  if (what === "airport") rates.airport.push({ location: "", fares: {} });
  dlFill(rates);
}
function dlRemove(what, index) {
  const rates = dlRead();
  rates[what].splice(index, 1);
  dlFill(rates);
}
function dlShow(data) {
  _dl.saved = data.rates;
  $("#dlMeta").textContent = "Dalmia · " + rcMetaText(data);
  dlFill(_dl.saved);
}
async function dlLoad() {
  if (_dl.password) return;
  try {
    const data = await api(DL_URL);
    _mstHasPassword = data.has_edit_password;
    dlShow(data);
  } catch (error) { dlMessage("Could not load the Dalmia rates: " + error.message, false, () => dlLoad()); }
}
function dlStartEdit() {
  if (!_dl.saved) return;
  mstUnlock(password => { _dl.password = password; dlFill(_dl.saved); dlMessage("Editing the Dalmia rates. Add or remove rows, then Save.", true); });
}
function dlCancelEdit() { _dl.password = null; dlFill(_dl.saved); appSay(""); }
async function dlSave() {
  const rates = dlRead();
  if (rates.vehicles.some(v => !v.name)) { dlMessage("Every vehicle type needs a name, or remove the row."); return; }
  if (rates.airport.some(row => !row.location)) { dlMessage("Every airport row needs its location, or remove the row."); return; }
  if (!rates.packages.length) { dlMessage("Keep at least one rental package."); return; }
  try {
    const data = await api(DL_URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ edit_password: _dl.password, rates }) });
    _dl.password = null;
    dlShow(data);
    dlMessage("Dalmia rates saved. New and edited Dalmia trips use them (reload the MIS page if it is open).", true);
  } catch (error) { dlMessage("Could not save: " + error.message); }
}
