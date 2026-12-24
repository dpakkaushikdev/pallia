// Masters page: Capgemini rate master (the user, 8 Dec 2026). The New trip form fills a Capgemini trip's fare from it:
// a flat fare when the pickup or drop zone is one of the chosen zones, else the first km slab the trip fits in, plus
// the guard's fare on a guard route. Shares the masters password. Uses $, $$, api, rcEsc, rcMetaText, mstUnlock.
const CG_URL = "/api/eee-taxi/mis/capgemini-rates";
let _cg = { saved: null, zones: [], password: null };

function cgMessage(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function cgFill(rates) {
  const off = _cg.password ? "" : "disabled";
  const chosen = rates.flat_zones.map(z => z.toLowerCase());
  $("#cgZones").innerHTML = _cg.zones.map(z => `<label class="mis-tick"><input type="checkbox" data-cg-zone value="${rcEsc(z)}"${chosen.includes(z.toLowerCase()) ? " checked" : ""} ${off}>${rcEsc(z)}</label>`).join("");
  $("#cgFlatFare").value = rates.flat_fare;
  $("#cgGuardFare").value = rates.guard_fare;
  [$("#cgFlatFare"), $("#cgGuardFare")].forEach(input => { input.disabled = !_cg.password; });
  $("#cgSlabs").innerHTML = rates.slabs.map(s => `<tr><td><input type="number" data-cg="up_to_km" min="1" step="any" value="${rcEsc(s.up_to_km)}" ${off} aria-label="Up to km"></td>
    <td><input type="number" data-cg="fare" min="1" step="any" value="${rcEsc(s.fare)}" ${off} aria-label="Fare in rupees"></td></tr>`).join("");
  ["#cgCancel", "#cgAdd", "#cgSave"].forEach(sel => $(sel).classList.toggle("hidden", !_cg.password));
  $("#cgEdit").classList.toggle("hidden", !!_cg.password);
}
function cgRead() {
  return {
    flat_zones: [...$$("#cgZones [data-cg-zone]")].filter(box => box.checked).map(box => box.value),
    flat_fare: $("#cgFlatFare").value.trim(),
    guard_fare: $("#cgGuardFare").value.trim(),
    slabs: [...$$("#cgSlabs tr")].map(tr => ({ up_to_km: tr.querySelector('[data-cg="up_to_km"]').value.trim(), fare: tr.querySelector('[data-cg="fare"]').value.trim() }))
      .filter(s => s.up_to_km || s.fare),
  };
}
function cgShow(data) {
  _cg.saved = data.rates;
  _cg.zones = data.zones;
  $("#cgMeta").textContent = "Capgemini · " + rcMetaText(data);
  cgFill(_cg.saved);
}
async function cgLoad() {
  if (_cg.password) return;
  try {
    const data = await api(CG_URL);
    _mstHasPassword = data.has_edit_password;
    cgShow(data);
  } catch (error) { cgMessage("Could not load the Capgemini rates: " + error.message, false, () => cgLoad()); }
}
function cgStartEdit() {
  if (!_cg.saved) return;
  mstUnlock(password => { _cg.password = password; cgFill(_cg.saved); cgMessage("Editing the Capgemini rates. Save when ready.", true); });
}
function cgCancelEdit() { _cg.password = null; cgFill(_cg.saved); appSay(""); }
function cgAddSlab() { const rates = cgRead(); cgFill({ ...rates, slabs: [...rates.slabs, { up_to_km: "", fare: "" }] }); }
async function cgSave() {
  const rates = cgRead();
  if (!(Number(rates.flat_fare) > 0)) { cgMessage("The Noida and Ghaziabad fare must be above 0."); return; }
  if (!(Number(rates.guard_fare) >= 0) || rates.guard_fare === "") { cgMessage("Type the guard route fare (0 for none)."); return; }
  if (!rates.slabs.length || rates.slabs.some(s => !(Number(s.up_to_km) > 0) || !(Number(s.fare) > 0))) { cgMessage("Every km slab needs its kms and a fare above 0."); return; }
  try {
    const data = await api(CG_URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ edit_password: _cg.password, rates }) });
    _cg.password = null;
    cgShow(data);
    cgMessage("Capgemini rates saved. New and edited Capgemini trips use them (reload the MIS page if it is open).", true);
  } catch (error) { cgMessage("Could not save: " + error.message); }
}
