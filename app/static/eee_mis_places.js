// The trip form remembers each client's own places and guests, so that a booking is picked and not typed again (Q-13,
// 25 Dec 2026). Prefix mp; the server's side is eee_taxi_mis_memory.py. Uses listPick (eee_driver_pick.js), api, esc.
//
// Counted on 679 bookings: the exact last trip comes again once in seventy, while 6 in 10 addresses and guests were ones
// that client had had before. So nothing is filled in for the dispatcher to find wrong later: the boxes offer, a person
// picks. The one thing filled in is an empty zone, from the address, and the form says so. The zones are the client's
// rate card's own.
//
// A client's memory is read once a visit, when it is first needed, and grows by what is booked here since.
const MP_SHOWN = 12;
const MP_BOXES = ["guest_name", "pickup_address", "drop_location"];
const MP_ZONE_OF = { pickup_address: "pickup_zone", drop_location: "drop_zone" };
const MP_ZONES = Object.values(MP_ZONE_OF);
const MP_NONE = { places: [], guests: [] };   // places: [address, zone, times]; guests: [name, [their own places]]

function mpKey(text) { return String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim(); }

// The rows whose text has every word typed, by position: a guest's own places first, then what starts with the words
// typed, then the most used. Nothing typed: the list as it stands. Only the very text already in the box: nothing.
function mpFind(rows, typed, own = []) {
  const key = mpKey(typed), words = key.split(" ").filter(Boolean);
  // A number has to begin one: "gate 3" is not the 3 in the middle of a pin code.
  const has = (text, word) => (/^\d/.test(word) ? ` ${text}`.includes(` ${word}`) : text.includes(word));
  const found = rows.map((row, at) => ({ at, key: mpKey(row[0]) })).filter(one => words.every(word => has(one.key, word)));
  if (key && found.length === 1 && found[0].key === key) return [];
  const rank = one => (own.includes(one.at) ? 0 : 2) + (key && one.key.startsWith(key) ? 0 : 1);
  return found.sort((one, two) => rank(one) - rank(two) || one.at - two.at).map(one => one.at);
}
function mpPlaceOf(memory, address) { const key = mpKey(address); return key ? memory.places.find(place => mpKey(place[0]) === key) || null : null; }
function mpGuestOf(memory, name) { const key = mpKey(name); return key ? memory.guests.find(guest => mpKey(guest[0]) === key) || null : null; }

// What was just booked joins the memory, so the next booking finds it without asking the server again.
function mpAdd(memory, trip) {
  const ends = [["pickup_address", "pickup_zone"], ["drop_location", "drop_zone"]].filter(([key]) => mpKey(trip[key])).map(([key, zone]) => {
    let place = mpPlaceOf(memory, trip[key]);
    if (!place) memory.places.push(place = [trip[key], "", 0]);
    place[1] = place[1] || trip[zone] || "";
    place[2] += 1;
    return memory.places.indexOf(place);
  });
  if (!mpKey(trip.guest_name)) return;
  const known = mpGuestOf(memory, trip.guest_name) || [trip.guest_name, []];
  known[1] = [...new Set([...ends, ...known[1]])].slice(0, 4);
  memory.guests = [known, ...memory.guests.filter(guest => guest !== known)];
}

// ── the memory of a client, read once ──
function mpHas(client) { return !!client && client !== "Others" && !MIS_PLATFORMS.includes(client); }
function mpMemory(client) { const kept = (_mis.memory || {})[client]; return kept && kept.places ? kept : MP_NONE; }
function mpLoad(client) {
  _mis.memory = _mis.memory || {};
  if (!mpHas(client)) return Promise.resolve();
  // While it is being read the promise stands in its place, so three boxes ask once and all three wait.
  if (!_mis.memory[client]) {
    _mis.memory[client] = api("/api/eee-taxi/mis/places?company=" + encodeURIComponent(client)).then(got => { _mis.memory[client] = got; })
      .catch(error => { delete _mis.memory[client]; console.warn("The client's places could not be read; they can be typed:", error); });
  }
  return Promise.resolve(_mis.memory[client]);
}
function mpBooked(trip) {
  const mine = _mis.lookups && _mis.lookups.mine;
  if (!mpHas(trip.company_name) && trip.company_name !== "Others") return;
  if (mine) { mine.last = trip; mine.clients = [trip.company_name, ...mine.clients.filter(name => name !== trip.company_name)].slice(0, 5); }
  const kept = (_mis.memory || {})[trip.company_name];
  if (kept && kept.places) mpAdd(kept, trip);
}

// ── the zones ──
// Where a client's rate card prices by the zone, the form offers the zones that card names and no others (the user, 25 Dec
// 2026: "make sure where there is rate master zone is from the mentioned zone in master because rate is going to be
// calculated on master"). EY's card names none, and a client without a card has none to name: those have the MIS's own.
// From /mis/lookups: the names; how each is billed (notes); every way one is typed (typed); the trip types whose fare goes
// by them (types). A zone the card does not have can still be typed, since a cab is booked at any hour: the form says so.
function mpZones(client) {
  const sent = _mis.lookups || {}, own = (sent.zones_by_client || {})[client];
  return { own: !!own, names: own || sent.zones || [], notes: {}, typed: {}, types: [], ...(sent.zone_rules || {})[own ? client : ""] };
}
// A zone by the name the client's card has for it (MongoDB's "Noida/Gr. Noida/Ghaziabad" for Ghaziabad); "" when it has none.
function mpNamed(client, zone) {
  const card = mpZones(client);
  return card.typed[mpKey(zone).replace(/ /g, "")] || (card.own ? "" : zone || "");
}
// What to offer for the letters typed: the zone they name ("ggn"), then those with every word of them in the name or the note.
function mpZoneFind(card, typed) {
  const key = mpKey(typed), named = card.typed[key.replace(/ /g, "")], words = key.split(" ").filter(Boolean);
  const found = card.names.filter(name => { const text = mpKey(`${name} ${card.notes[name] || ""}`); return words.every(word => text.includes(word)); });
  return named ? [named, ...found.filter(name => name !== named)] : found;
}

// ── the boxes ──
function mpBox(key, label, value) {
  const zone = MP_ZONES.includes(key), list = zone ? "Zones" : key === "guest_name" ? "This client's guests" : "This client's places";
  return `<label${zone ? "" : ' class="wide"'}>${esc(label)}<div class="text-pick"><input type="text" data-m="${key}" value="${esc(value || "")}" autocomplete="off" role="combobox"
    aria-autocomplete="list" aria-expanded="false" aria-controls="mpList-${key}"><ul class="drv-list hidden" id="mpList-${key}" role="listbox" aria-label="${list}"></ul></div>${zone ? `<span class="field-hint" data-hint="${key}"></span>` : ""}</label>`;
}
function mpLine(text, meta, tag = "") {
  return `<span class="mp-text">${esc(text)}${meta ? `<span class="meta">${esc(meta)}</span>` : ""}</span>${tag ? `<span class="drv-in">${esc(tag)}</span>` : ""}`;
}
// done() works the form out again once a zone has come from the server.
function mpWire(form, done) {
  const box = key => form.querySelector(`[data-m="${key}"]`), client = () => (box("company_name") || {}).value || "";
  MP_BOXES.filter(box).forEach(key => {
    const input = box(key), guests = key === "guest_name";
    let rows = [];
    const list = listPick(input, form.querySelector(`#mpList-${key}`), {
      // A guest box opens when it is clicked or typed in; an empty address box as soon as it is reached.
      onFocus: !guests,
      find: typing => {
        const memory = mpMemory(client()), guest = guests ? null : mpGuestOf(memory, (box("guest_name") || {}).value);
        const own = guest ? guest[1] : [], all = guests ? memory.guests : memory.places;
        // A box clicked while it holds one of them offers them all, to choose another.
        const held = !typing && (guests ? mpGuestOf : mpPlaceOf)(memory, input.value);
        const found = mpFind(all, held ? "" : input.value, own);
        rows = found.slice(0, MP_SHOWN).map(at => all[at]);
        if (!rows.length) return null;   // nothing to offer: it is typed, as before
        return { lines: rows.map((row, i) => (guests ? mpLine(row[0], (memory.places[row[1][0]] || [""])[0])
          : mpLine(row[0], [row[1], `${row[2]} time${row[2] === 1 ? "" : "s"}`].filter(Boolean).join(" · "), own.includes(found[i]) ? "This guest" : ""))),
          note: found.length > rows.length ? `${found.length - rows.length} more: type more of the ${guests ? "name" : "address"}` : "" };
      },
      pick: at => { if (rows[at]) input.value = rows[at][0]; return !!rows[at]; },
    });
    input.addEventListener("focus", async () => {
      const asked = client(), before = input.value;
      if (!mpHas(asked) || mpMemory(asked) !== MP_NONE) return;
      await mpLoad(asked);
      if (document.activeElement === input && client() === asked && (input.value !== before || (!guests && !input.value))) list.open();
    });
  });
  MP_ZONES.filter(box).forEach(key => {
    const input = box(key);
    let rows = [];
    listPick(input, form.querySelector(`#mpList-${key}`), {
      find: typing => {
        const card = mpZones(client()), whose = card.own ? `${client()}'s rate card` : "";
        rows = mpZoneFind(card, typing ? input.value : "");   // a box clicked while it holds one offers them all
        if (!rows.length && !whose) return null;
        return { lines: rows.map(name => mpLine(name, card.notes[name])), note: !whose ? "" : rows.length ? `The zones of ${whose}` : `Not on ${whose}` };
      },
      pick: at => { if (rows[at]) { input.value = rows[at]; input.dataset.auto = ""; } return !!rows[at]; },
    });
  });
  form._mpDone = done;
}

// An address is typed or picked: its zone is the one that place always had with this client, else what its words say.
// Only an empty zone, or one that came from an address, is filled; one a person chose stays, and the form points out
// when the address says another.
async function mpZone(form, key) {
  const box = name => form.querySelector(`[data-m="${name}"]`), zone = box(MP_ZONE_OF[key]), input = box(key);
  if (!zone || !input) return;
  const client = (box("company_name") || {}).value || "", address = input.value.trim(), asked = `${client}|${address}`;
  zone.dataset.asked = asked;
  const place = mpPlaceOf(mpMemory(client), address), known = place ? mpNamed(client, place[1]) : "";
  mpSays(zone, known);
  if (!address || known) return;
  try {
    const got = await misPost("/zone", { address: address.slice(0, 1000), company: client });
    if (!form.isConnected || zone.dataset.asked !== asked) return;   // the address or the client has changed since
    mpSays(zone, mpNamed(client, got.zone));
    form._mpDone();
  } catch (error) { console.warn("The zone could not be worked out; it can be chosen:", error); }
}
// The client was chosen or changed: a zone already in its box takes the name this client's card has for it, and one that
// came from an address is worked out again. One a person chose stays, and the form points out when the card has none such.
async function mpClient(form) {
  const box = name => form.querySelector(`[data-m="${name}"]`), client = box("company_name").value;
  MP_ZONES.map(box).filter(Boolean).forEach(zone => { zone.value = mpNamed(client, zone.value) || zone.value; });
  await mpLoad(client);
  if (!form.isConnected || box("company_name").value !== client) return;
  Object.keys(MP_ZONE_OF).filter(key => box(key) && box(key).value.trim()).forEach(key => mpZone(form, key));
  form._mpDone();
}
function mpSays(zone, says) {
  zone.dataset.says = says;
  if (zone.value && zone.dataset.auto !== "1") return;
  zone.value = says;
  zone.dataset.auto = says ? "1" : "";
}
// What stands under a zone box: where the zone came from, or that the address says another one.
function mpZoneHint(zone) {
  const says = zone && zone.dataset.says;
  if (!says || !zone.value) return ["", true];
  if (zone.dataset.auto === "1") return ["From the address. Change it if it is wrong.", true];
  return says === zone.value || zone.value.endsWith(says) || says.endsWith(zone.value) ? ["", true] : [`The address looks like ${says}`, false];
}
// Under each zone box, once it is left: that the client's card does not have the zone, when the fare goes by it; else
// where the zone came from.
function mpZoneControls(form, v, typing) {
  if (!_mis.lookups) return;
  const card = mpZones(v.company_name), priced = card.own && (!v.trip_type || card.types.includes(v.trip_type));
  MP_ZONES.forEach(key => {
    const off = priced && v[key] && !mpNamed(v.company_name, v[key]);
    misHint(form, key, ...(key === typing ? [""] : off ? [`Not on ${v.company_name}'s rate card: choose one of its zones from the list`, false]
      : mpZoneHint(form.querySelector(`[data-m="${key}"]`))));
  });
}
// A new form that starts from another booking (Repeat, Book again, Save & add another): its zones are its addresses', so
// they follow when an address is changed, and one the client's card no longer has is worked out again. On a trip being
// edited the zone is what somebody saved, and stays.
function mpZoneStart(form) {
  const box = name => form.querySelector(`[data-m="${name}"]`), client = (box("company_name") || {}).value || "";
  Object.entries(MP_ZONE_OF).filter(([, zone]) => box(zone)).forEach(([key, name]) => {
    const zone = box(name), was = zone.value;
    zone.value = mpNamed(client, was);
    zone.dataset.says = "";
    zone.dataset.auto = zone.value ? "1" : "";
    if (was && !zone.value) mpZone(form, key);
  });
}

// ── the client list and Repeat last trip ──
// The clients this person booked for lately stand first; the box itself still opens blank.
function mpClientOptions(value) {
  const all = (_mis.lookups && _mis.lookups.companies) || [], lately = (((_mis.lookups || {}).mine || {}).clients || []).filter(name => all.includes(name));
  const option = (name, on) => `<option${on ? " selected" : ""}>${esc(name)}</option>`;
  const rest = (value && !all.includes(value) ? [value, ...all] : all).map(name => option(name, name === value && !lately.includes(value))).join("");
  return '<option value="">Choose client</option>' + (lately.length ? `<optgroup label="You booked lately">${lately.map(name => option(name, name === value)).join("")}</optgroup><optgroup label="All clients">${rest}</optgroup>` : rest)
    + '<option value="__new__">+ Add new client…</option>';
}
function mpLast() { return ((_mis.lookups || {}).mine || {}).last || null; }
function mpRepeatButton() { $("#misRepeat").hidden = !mpLast(); }
// The last booking again: the DS number, the driver and the cab are left to fill in, as they are another one nearly every time.
function misRepeatLast() {
  const last = mpLast();
  if (!last) return;
  const today = istToday();
  const kept = Object.fromEntries(["company_name", "company_other", "guard_route", "guest_name", "hired", "pickup_address", "pickup_zone", "pickup_time",
    "drop_location", "drop_zone", "dalmia_location"].map(key => [key, last[key] || ""]));
  misOpenForm(null, "new", { ...kept, date: last.date > today ? last.date : today, repeated: true });
}
