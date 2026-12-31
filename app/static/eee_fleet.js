// EEE-Taxi -> Operations -> Fleet: where every cab is, from the Intellicar trackers (app/services/eee_taxi_fleet.py;
// the user, 16 Dec 2026). A map of the fleet with each cab's status, today's kilometres, the driver on it from
// today's MIS trips, and an electric cab's charge and range; a tap on a cab shows its details and its trail
// for a day. The page reads the store; every 30 seconds while it is open it asks the server to refresh the
// stalest cabs (a few seconds' worth), until Intellicar's push makes that unnecessary.
// Uses $, api, hrEsc, dcDayText from the page. Leaflet (the map) is loaded from cdnjs the first time the page opens.
const FL_API = "/api/eee-taxi/fleet";
const FL_LEAFLET = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min";
const FL_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const FL_STATUS = { moving: ["Moving", "#16a34a"], idling: ["Stopped, engine on", "#d97706"], parked: ["Parked", "#64748b"], no_signal: ["No signal", "#dc2626"] };
// A tracker reports every minute or two, so asking twice a minute only spent CPU on Vercel; a tab nobody
// is looking at asks for nothing, and one left open and forgotten stops asking after half an hour
// (21 Dec 2026, the day the free CPU ran out).
const FL_EVERY_MS = 60000;
const FL_IDLE_STOP_MS = 30 * 60000;
const _fl = { body: null, map: null, markers: {}, layer: null, trailLayer: null, picked: "", filter: "", timer: null, fitted: false, leaflet: null };

function flSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

// Leaflet, once: a stylesheet and a script from cdnjs; the page keeps working as a list if they do not load.
function flLeaflet() {
  if (_fl.leaflet) return _fl.leaflet;
  _fl.leaflet = new Promise(resolve => {
    if (window.L) { resolve(true); return; }
    const css = document.createElement("link");
    css.rel = "stylesheet"; css.href = `${FL_LEAFLET}.css`;
    document.head.appendChild(css);
    const script = document.createElement("script");
    script.src = `${FL_LEAFLET}.js`;
    script.onload = () => resolve(true);
    script.onerror = () => { _fl.leaflet = null; resolve(false); };
    document.head.appendChild(script);
  });
  return _fl.leaflet;
}

function flInit() {
  const who = pgWanted("cab");   // opened on one cab: that one picked, on the list and on the map
  if (who) { _fl.filter = ""; $("#flSearch").value = ""; _fl.picked = who.cab; }
  $("#flDay").max = istToday();
  if (!$("#flDay").value) $("#flDay").value = $("#flDay").max;
  flLoad(who);
  _fl.touched = Date.now();
  if (_fl.timer) clearInterval(_fl.timer);
  // While the page is open and watched: a refresh a minute; the timer stops itself once the page is left.
  _fl.timer = setInterval(() => {
    if (!$("#pane-eee-fleet").classList.contains("active")) { clearInterval(_fl.timer); _fl.timer = null; return; }
    if (document.visibilityState !== "visible") return;                 // nobody is looking
    if (Date.now() - (_fl.touched || 0) > FL_IDLE_STOP_MS) return;      // open since morning, untouched
    flRefresh();
  }, FL_EVERY_MS);
  if (!_fl.wired) {
    _fl.wired = true;
    // Coming back to the tab, or touching the page, counts as asking for it again.
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState !== "visible" || !$("#pane-eee-fleet").classList.contains("active")) return;
      _fl.touched = Date.now();
      flRefresh();
    });
    $("#pane-eee-fleet").addEventListener("pointerdown", () => { _fl.touched = Date.now(); });
  }
}

async function flLoad(who = null) {
  try {
    await api(`${FL_API}/sync`).catch(error => console.warn("The fleet's day sync did not run", error));   // today's running, when due: one call, so the first picture has the kilometres
    const body = await api(`${FL_API}/refresh`);
    _fl.body = body;
    await flLeaflet();
    flRender();
    if (who) flGoTo();
    flSay(body.configured ? "" : "Intellicar is not set up on this server: the username and password are missing.");
  } catch (error) { flSay("Could not load the fleet: " + error.message, false, () => flLoad(who)); }
}

async function flRefresh() {
  try {
    const body = await api(`${FL_API}/refresh`, { wait: false });
    _fl.body = body;
    flRender();
  } catch (error) { console.warn("The fleet could not be refreshed; the last picture stays and the next tick tries again", error); }
}

function flAgo(iso) {
  if (!iso) return "never";
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} h ago`;
  return `${Math.round(minutes / 1440)} days ago`;
}
function flWhen(iso) { return whenText(iso); }

function flShown() {
  const search = ($("#flSearch").value || "").trim().toLowerCase();
  return (_fl.body ? _fl.body.cabs : []).filter(c => (!_fl.filter || (_fl.filter === "charging" ? c.charging : _fl.filter === "ev" ? c.soc != null
    : _fl.filter === "road" ? (c.status === "moving" || c.status === "idling") : c.status === _fl.filter))
    && (!search || `${c.vehicle_no} ${c.make} ${c.driver ? c.driver.name + " " + c.driver.truein_id + " " + c.driver.company : ""}`.toLowerCase().includes(search)));
}

function flRender() {
  const body = _fl.body;
  if (!body) return;
  const t = body.totals;
  // Each card filters the list, the same as the chip of that name (pg.js wires both).
  pgCards("#flCards", [
    { key: "", tone: "lead", label: "Cabs", value: String(t.cabs),
      note: body.as_of ? `Latest position ${flAgo(body.as_of)}` : "No position yet" },
    { key: "road", label: "On the road", value: String(t.moving + t.idling),   // the card lists what it counts: moving and engine on
      note: `${t.moving} moving · ${t.idling} stopped, engine on` },
    { key: "parked", label: "Parked", value: String(t.parked), note: `${t.no_signal} with no signal` },
    { key: "", label: "Km today", value: t.km_today.toLocaleString("en-IN"), note: `${body.today}, from the trackers` },
    { key: "charging", label: "Charging", value: String(t.charging),
      note: `${t.ev} electric cabs report charge · ${t.low_charge} under 20%` },
  ].map((card, n) => ({ ...card, key: card.key || `all${n}`, on: _fl.filter === card.key,
                        onClick: () => flFilter(card.key) })));
  const counts = { "": body.cabs.length, moving: t.moving, idling: t.idling, parked: t.parked, no_signal: t.no_signal, charging: t.charging, ev: t.ev };
  pgChips("#flChips", [["", "All"], ["moving", "Moving"], ["idling", "Engine on"], ["parked", "Parked"],
                       ["no_signal", "No signal"], ["ev", "Electric"], ["charging", "Charging"]]
    .map(([key, label]) => ({ key, label, count: counts[key] || 0 })), _fl.filter, flFilter);
  $("#flSub").textContent = `${t.cabs} cabs · ${t.moving + t.idling} on the road · `
    + `${t.km_today.toLocaleString("en-IN")} km today`;
  const shown = flShown();
  $("#flCount").textContent = `${shown.length} of ${body.cabs.length} cabs`;
  $("#flList").innerHTML = shown.map(c => {
    const [text, colour] = FL_STATUS[c.status];
    return `<button type="button" class="fl-row${_fl.picked === c.vehicle_no ? " on" : ""}" onclick="flPick(this.dataset.cab)" data-cab="${hrEsc(c.vehicle_no)}">
      <i class="fl-dot" style="background:${colour}"></i>
      <div class="fl-main"><b>${hrEsc(c.vehicle_no)}</b><span class="meta">${hrEsc(c.make)}${c.driver ? ` · ${hrEsc(c.driver.name)}${c.driver.company ? " · " + hrEsc(c.driver.company) : ""}` : " · no trip today"}</span></div>
      <div class="fl-side"><span style="color:${colour}">${text}${c.status === "moving" ? ` ${Math.round(c.speed || 0)} km/h` : ""}</span>
        <small class="meta">${c.km_today != null ? `${c.km_today} km today` : "–"}${c.soc != null ? ` · ${c.soc}%${c.charging ? " ⚡" : ""}` : ""} · ${flAgo(c.seen_at)}</small></div>
    </button>`;
  }).join("") || '<div class="hr-empty">No cab matches.</div>';
  flMap(shown);
  if (_fl.picked) flDetail();
}

function flFilter(key) { _fl.filter = key; flRender(); }

// ---- the map ----
function flMap(shown) {
  if (!window.L || !$("#pane-eee-fleet").classList.contains("active")) return;   // made while the page is hidden it has no size and stays grey
  if (!_fl.map) {
    _fl.map = L.map("flMap", { zoomControl: true, attributionControl: true }).setView([28.56, 77.17], 11);
    L.tileLayer(FL_TILES, { maxZoom: 19, attribution: "&copy; OpenStreetMap" }).addTo(_fl.map);
    _fl.layer = L.layerGroup().addTo(_fl.map);
    _fl.trailLayer = L.layerGroup().addTo(_fl.map);
  }
  _fl.map.invalidateSize();   // the window may have changed while another page was open
  _fl.layer.clearLayers();
  _fl.markers = {};
  const placed = shown.filter(c => c.lat != null && c.lng != null);
  placed.forEach(c => {
    const [text, colour] = FL_STATUS[c.status];
    const marker = L.circleMarker([c.lat, c.lng], { radius: _fl.picked === c.vehicle_no ? 10 : 7, color: "#fff", weight: 2, fillColor: colour, fillOpacity: 0.95 })
      .bindTooltip(hrEsc(`${c.vehicle_no}${c.driver ? " · " + c.driver.name : ""}`), { direction: "top", offset: [0, -8] })
      .bindPopup(`<b>${hrEsc(c.vehicle_no)}</b> ${hrEsc(c.make)}<br>${text}${c.status === "moving" ? `, ${Math.round(c.speed || 0)} km/h` : ""}<br>${c.driver ? hrEsc(c.driver.name) + "<br>" : ""}${c.soc != null ? `Charge ${c.soc}%${c.dte != null ? `, ${c.dte} km range` : ""}<br>` : ""}<small>${flAgo(c.seen_at)}</small>`)
      .on("click", () => flPick(c.vehicle_no));
    marker.addTo(_fl.layer);
    _fl.markers[c.vehicle_no] = marker;
  });
  if (!_fl.fitted && placed.length) {
    _fl.map.fitBounds(L.latLngBounds(placed.map(c => [c.lat, c.lng])).pad(0.1));
    _fl.fitted = true;
  }
}

function flPick(cab) {
  _fl.picked = _fl.picked === cab ? "" : cab;
  if (_fl.trailLayer) _fl.trailLayer.clearLayers();
  flRender();
  flPan();
}
function flPan() {
  const marker = _fl.markers[_fl.picked];
  if (marker && _fl.map) { _fl.map.panTo(marker.getLatLng()); marker.openPopup(); }
}
// Opened on one cab: its row is brought into view as well, wherever it is in the list.
function flGoTo() {
  const row = $("#flList .fl-row.on"), list = $("#flList");
  if (row) list.scrollTop += row.getBoundingClientRect().top - list.getBoundingClientRect().top - 8;
  flPan();
}

function flDetail() {
  const c = (_fl.body ? _fl.body.cabs : []).find(one => one.vehicle_no === _fl.picked);
  const box = $("#flDetail");
  if (!c) { box.hidden = true; return; }
  const [text, colour] = FL_STATUS[c.status];
  const facts = [
    ["Status", `<span style="color:${colour}">${text}</span>`], ["Speed", c.speed != null ? `${Math.round(c.speed)} km/h` : "–"],
    ["Position seen", c.seen_at ? `${flWhen(c.seen_at)} (${flAgo(c.seen_at)})` : "never"],
    ["Driver today", c.driver ? `${hrEsc(c.driver.name)}${c.driver.truein_id ? " (" + hrEsc(c.driver.truein_id) + ")" : ""}${c.driver.company ? " · " + hrEsc(c.driver.company) : ""}${c.driver.open ? " · on a trip" : ""}` : "No MIS trip today"],
    ["Km today", c.km_today != null ? `${c.km_today} km` : "–"], ["Odometer", c.odometer != null ? `${Math.round(c.odometer).toLocaleString("en-IN")} km` : "–"],
    ["Charge", c.soc != null ? `${c.soc}%${c.charging ? (c.fast_charge ? " · fast charging" : " · charging") : ""}${c.ttc_minutes ? ` · full in ${Math.floor(c.ttc_minutes / 60)} h ${c.ttc_minutes % 60} m` : ""}` : "–"],
    ["Range left", c.dte != null ? `${c.dte} km` : "–"], ["Battery temp", c.battery_temp != null ? `${c.battery_temp} °C` : "–"],
    ["12 V battery", c.veh_battery != null ? `${c.veh_battery} V` : "–"], ["Source", c.source === "push" ? "Intellicar push" : c.source === "poll" ? "Polled" : "–"],
  ];
  box.hidden = false;
  box.innerHTML = `<div class="dv-top"><b>${hrEsc(c.vehicle_no)} <span class="meta">${hrEsc(c.make)}</span></b>
      <div class="dv-acts" style="margin:0"><button type="button" class="ch-quick" onclick="flTrail()">Trail for the day</button><button type="button" class="ch-quick" ${onAttr("flPick", c.vehicle_no)}>×</button></div></div>
    <dl class="dm-facts" style="margin-top:8px">${facts.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>
    <div class="meta" id="flTrailNote"></div>`;
}

// ---- a day's trail ----
async function flTrail() {
  if (!_fl.picked) return;
  const asked = _fl.picked;
  let note = $("#flTrailNote");
  note.textContent = "Getting the trail…";
  try {
    const body = await api(`${FL_API}/trail?vehicle_no=${encodeURIComponent(asked)}&day=${encodeURIComponent($("#flDay").value)}`);
    if (_fl.picked !== asked) return;   // another cab was picked while this one's trail was read: it is not drawn under that cab
    note = $("#flTrailNote") || note;   // the details are redrawn every minute
    if (!body.points.length) { note.textContent = `No trail for ${dcDayText(body.day)}.`; return; }
    note.textContent = `${body.points.length} points on ${dcDayText(body.day)}${body.distance_km != null ? ` · ${body.distance_km} km` : ""}${body.from_store ? "" : " (read from Intellicar, now kept)"}`;
    if (!window.L || !_fl.map) return;
    _fl.trailLayer.clearLayers();
    const line = L.polyline(body.points.map(p => [p.lat, p.lng]), { color: "#2563eb", weight: 4, opacity: 0.8 }).addTo(_fl.trailLayer);
    const first = body.points[0], last = body.points[body.points.length - 1];
    L.circleMarker([first.lat, first.lng], { radius: 6, color: "#fff", weight: 2, fillColor: "#16a34a", fillOpacity: 1 }).bindTooltip(`Start ${flWhen(first.at)}`).addTo(_fl.trailLayer);
    L.circleMarker([last.lat, last.lng], { radius: 6, color: "#fff", weight: 2, fillColor: "#dc2626", fillOpacity: 1 }).bindTooltip(`Last ${flWhen(last.at)}`).addTo(_fl.trailLayer);
    _fl.map.fitBounds(line.getBounds().pad(0.1));
  } catch (error) { note.textContent = error.message; }
}
