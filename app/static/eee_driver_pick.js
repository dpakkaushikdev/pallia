// One driver list for every form that picks a driver (the user, 15 Dec 2026: "use the same code block everywhere
// we need to select a driver"): the trip form (MIS), Driver Debit Credit and Maintenance Debit, Cash Collection,
// Uniform & Kit's issues and driver's kit, and Challans. Each driver shows with his photo (eee_faces.js) and
// Truein ID; type to search (every word must be in the label), arrow keys and Enter, mouse or tap. A native
// <datalist> cannot show pictures and is awkward on a phone, so it is not used.
//
// The box holds the driver's NAME ALONE (the user, 17 Dec 2026: "it is okay to show name, pic, id in the dropdown
// list for selection but u enter name in name only and id and driver contact etc should be as calculated field
// rather than actual field"). The driver chosen is kept on the box as his id (``data-driver-id``), the page reads
// him back with ``driverPicked`` and shows his Truein ID and mobile under the box as a line of its own, worked out,
// never typed. ``label(d)`` is now only what the typing searches, so typing an id still finds a driver, and a box
// filled before this change ("NAME (TRUEIN ID)") still reads. Uses $, driverFace, facesWatch, authHeaders.
const DRIVER_PICK_SHOWN = 80;

function driverPickEsc(text) { return esc(text); }

// The markup of a picking box: the input, the x that clears a locked driver (the MIS), and the list.
function driverPickMarkup(inputHtml, listId) {
  return `<div class="drv-pick">${inputHtml.replace(/\/?>$/, ` role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${listId}" />`)}<button type="button" class="drv-clear hidden" title="Choose another driver" aria-label="Choose another driver">&times;</button><ul class="drv-list hidden" id="${listId}" role="listbox" aria-label="Drivers"></ul></div>`;
}

// What a driver's line shows: his name, Truein ID and photo, "Deactive" when he has left, and a tag ("In").
function driverPickShow(driver) {
  const id = driver.id ?? driver.truein_id ?? "";
  return { name: driver.name || "", id, photo: driver.photo || "", inactive: driver.active === false || driver.status === "Deactive", tag: "" };
}

// The drivers whose label has every word typed. A box that already holds a driver opens on the whole list, but not while
// his name is being typed: until 25 Dec 2026 the last letter of a full name brought everybody back, and Enter took the first.
function driverPickChoices(drivers, typed, label, typing = false) {
  const text = String(typed || "").trim().toLowerCase();
  if (!text || (!typing && drivers.some(d => label(d).toLowerCase() === text || (d.name || "").toLowerCase() === text))) return drivers;
  const words = text.replace(/\s+-\s+in$/, "").split(/[\s()]+/).filter(Boolean);
  return drivers.filter(d => { const found = label(d).toLowerCase(); return words.every(word => found.includes(word)); });
}

// Wires the list to a box (once; called again, it only takes the new options). options:
//   drivers()  the drivers to offer, in order (the page's lookups)
//   label(d)   what the typing searches ("NAME (TRUEIN ID)"); the box itself is given the name alone
//   show(d)    optional: { name, id, photo, inactive, tag } for the line (driverPickShow)
//   enabled()  optional: false keeps the list closed (a hired cab's driver in the MIS is typed)
//   face       optional: false when the page shows the chosen driver's face itself (the MIS)
//   meta       optional: false leaves out the worked-out line of Truein ID and mobile under the box (the MIS,
//              which has Driver ID and Driver Cont No as read-only fields of its own)
//   activeOnly optional: false offers drivers who have left too (the driver's kit lookup); the list shows Active
//              drivers only otherwise (the user, 15 Dec 2026). A box already holding a Deactive driver (an old
//              entry being edited) still finds him (driverPicked looks at every driver).
function driverPick(input, options) {
  if (!input) return;
  if (input._pick) { input._pick = { ...input._pick, ...options }; return; }
  input._pick = { show: driverPickShow, enabled: () => true, face: true, meta: true, activeOnly: true, ...options };
  const box = input.closest(".drv-pick"), list = box && box.querySelector(".drv-list");
  if (!list) return;
  let shown = [];
  const opts = () => input._pick;
  input.addEventListener("input", () => { delete input.dataset.driverId; driverPickSync(input); });
  listPick(input, list, {
    find: typing => {
      const o = opts();
      if (!o.enabled()) return null;
      const offered = (o.drivers() || []).filter(d => o.activeOnly === false || !o.show(d).inactive);
      const found = driverPickChoices(offered, input.value, o.label, typing);
      shown = found.slice(0, DRIVER_PICK_SHOWN);
      return { lines: shown.map(d => {
        const line = o.show(d);
        return `${driverFace(line.name, line.photo, "lg")}
        <span>${driverPickEsc(line.name)}<br><span class="meta">${driverPickEsc(line.id || "No Truein ID")}${line.inactive ? " · Deactive" : ""}</span></span>${line.tag ? `<span class="drv-in">${driverPickEsc(line.tag)}</span>` : ""}`;
      }), note: found.length > shown.length ? `${found.length - shown.length} more: type more of the name` : shown.length ? "" : "No driver of the master has that name" };
    },
    pick: index => { if (shown[index]) driverPickSet(input, shown[index]); return !!shown[index]; },
    opened: () => facesWatch(list),
  });
}

// The list under a box, for every box that offers and still lets a person type: the drivers above, and the trip form's
// guests and addresses (eee_mis_places.js). It opens on a click, on typing and, unless onFocus is false, when an empty
// box is reached; arrows and Enter, mouse or tap; Escape closes the list and not the form.
//   find(typing) what to offer now: { lines: [the inside of each line], note }, or null to stay closed
//   pick(i)  puts line i in the box; false when there is none
//   opened() optional, after the list is drawn
function listPick(input, list, { find, pick, opened, onFocus = true }) {
  let count = 0, active = -1;
  const isOpen = () => !list.classList.contains("hidden");
  const close = () => {
    list.classList.add("hidden");
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    active = -1;
  };
  const mark = index => {
    active = index;
    list.querySelectorAll("li[data-i]").forEach(li => li.setAttribute("aria-selected", String(Number(li.dataset.i) === index)));
    const item = list.querySelector(`li[data-i="${index}"]`);
    if (item) { input.setAttribute("aria-activedescendant", item.id); item.scrollIntoView({ block: "nearest" }); }
  };
  // Upwards when the box is near the foot of its dialog and there is more room over it than under it.
  const place = () => {
    list.classList.remove("up");
    const dialog = (input.closest(".modal") || document.body).getBoundingClientRect(), box = input.getBoundingClientRect();
    const under = Math.min(innerHeight, dialog.bottom) - box.bottom, over = box.top - Math.max(0, dialog.top);
    list.classList.toggle("up", list.offsetHeight + 8 > under && over > under);
  };
  const open = (typing = false) => {
    const found = find(typing);
    if (!found) { close(); return; }
    count = found.lines.length;
    list.innerHTML = found.lines.map((line, i) => `<li role="option" id="${list.id}-${i}" data-i="${i}" aria-selected="false">${line}</li>`).join("")
      + (found.note ? `<li class="drv-empty">${esc(found.note)}</li>` : "");
    const was = isOpen();
    list.classList.remove("hidden");
    if (!was) place();   // once an opening, so that it does not jump about while a person types
    input.setAttribute("aria-expanded", "true");
    active = -1;
    list.scrollTop = 0;
    if (opened) opened();
  };
  const choose = index => {
    if (!pick(index)) return;
    close();
    input.dispatchEvent(new Event("change", { bubbles: true }));   // the page fills what follows from the choice
    input.dataset.picked = input.value;
  };
  input.addEventListener("input", () => { delete input.dataset.picked; open(true); });
  input.addEventListener("click", () => { if (!isOpen() && !input.readOnly) open(); });
  if (onFocus) input.addEventListener("focus", () => { if (!isOpen() && !input.readOnly && !input.value) open(); });
  // The browser's own change when the field is left after a pick would find the driver again by name alone.
  input.addEventListener("change", event => { if (input.dataset.picked && input.value === input.dataset.picked) event.stopImmediatePropagation(); });
  // Closed when the field is left, unless it has the focus back by then (the x beside the name gives it back).
  input.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== input) close(); }, 150));
  input.addEventListener("keydown", event => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!isOpen()) { open(); return; }
      if (count) mark(event.key === "ArrowDown" ? (active + 1) % count : (active <= 0 ? count : active) - 1);
    } else if (event.key === "Enter" && !event.ctrlKey && !event.metaKey && isOpen() && active >= 0) {
      event.preventDefault(); event.stopPropagation(); choose(active);
    } else if (event.key === "Escape" && isOpen()) {
      event.stopPropagation(); close();   // the list closes, not the form
    } else if (event.key === "Tab") close();
  });
  list.addEventListener("mousedown", event => event.preventDefault());   // keeps the field in focus
  list.addEventListener("click", event => {
    event.preventDefault();   // a click inside the label would otherwise be passed on to the field
    const item = event.target.closest("li[data-i]");
    if (item) choose(Number(item.dataset.i));
  });
  return { open, close };
}

// The id of a driver of the list, however the page spells it.
function driverPickId(driver) { return String((driver && (driver.id ?? driver.truein_id)) || ""); }

// Puts a driver in the box: his name alone, with his id kept on the box so two drivers of one name are told apart.
// ``fallback`` is the name to show when there is no driver (an old entry naming somebody not in the master).
function driverPickSet(input, driver, fallback = "") {
  if (!input) return;
  input.value = driver ? (driver.name || "") : String(fallback || "");
  if (driver) input.dataset.driverId = driverPickId(driver);
  else delete input.dataset.driverId;
  delete input.dataset.picked;
  driverPickSync(input);
}

// The driver the box holds now: the one picked from the list, else the only driver of that name, else one named by
// his id or by the older "NAME (TRUEIN ID)" text. Null when the box names nobody of the list.
function driverPicked(input) {
  const o = input && input._pick;
  if (!o) return null;
  const drivers = o.drivers() || [];
  const kept = input.dataset.driverId;
  const typed = input.value.trim().toLowerCase();
  if (kept) {
    const held = drivers.find(d => driverPickId(d) === kept);
    // The box still says who was picked only while the name is his; typing over it clears the id anyway.
    if (held && (!typed || (held.name || "").trim().toLowerCase() === typed)) return held;
  }
  if (!typed) return null;
  const named = drivers.filter(d => (d.name || "").trim().toLowerCase() === typed);
  if (named.length === 1) return named[0];
  return drivers.find(d => o.label(d).toLowerCase() === typed || driverPickId(d).toLowerCase() === typed) || null;
}

// The chosen driver's face inside the box and, under it, his Truein ID and mobile worked out from the master
// (the user, 17 Dec 2026: "id and driver contact etc should be as calculated field"). Called whenever the box changes.
function driverPickSync(input) {
  const o = input && input._pick, box = input && input.closest(".drv-pick");
  if (!o || !box) return;
  const driver = driverPicked(input), line = driver ? o.show(driver) : null;
  driverPickMeta(box, o, driver);
  if (o.face === false) return;
  const face = box.querySelector(":scope > .drv-face"), key = line ? `${line.id}|${line.photo}` : "";
  if (face && face.dataset.for === key) return;
  if (face) face.remove();
  box.classList.toggle("with-face", !!line);
  if (!line) return;
  box.insertAdjacentHTML("afterbegin", driverFace(line.name, line.photo, "xs"));
  box.firstElementChild.dataset.for = key;
  facesWatch(box);
}

// The line under the box: the driver's Truein ID and mobile, read from the master, never typed.
function driverPickMeta(box, o, driver) {
  let note = box.querySelector(":scope > .drv-meta");
  if (o.meta === false) { if (note) note.remove(); return; }
  const parts = driver ? [driverPickId(driver), driver.mobile || driver.driver_contact || ""].filter(Boolean) : [];
  if (!parts.length) { if (note) note.remove(); return; }
  if (!note) {
    box.insertAdjacentHTML("beforeend", '<div class="drv-meta"></div>');
    note = box.querySelector(":scope > .drv-meta");
  }
  note.textContent = parts.join(" · ");
}

// ---- The cab box: one for every form that picks a cab (the user, 30 Dec 2026: "at all places where we use drop down to
// select cab remove the model name from that list just show number ... make the list searchable list same like IN/OUT").
// Typing "3509", "GD3509" or "HR26GD" lists the cabs whose number holds it, spaces and dashes ignored, the numbers ending
// in it first; a line is the number alone, with a tag when the page has one (the charge, "with RAM" on a cab another
// rental driver has, which cannot be picked). The make goes to a read-only Model box of the page's own (`model`).
//   cabs()   the cabs to offer: plates, or { vehicle_no, make, tag, taken } (taken: why it cannot be picked)
//   model    optional: the box that shows the chosen cab's make
//   free     optional: true lets a number the list does not hold stand (the MIS's hired cab); else only a listed cab counts
//   enabled() optional: false keeps the list closed
const CAB_PICK_SHOWN = 60;
function cabPickMarkup(inputHtml, listId) {
  return `<div class="drv-pick">${inputHtml.replace(/\/?>$/, ` role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${listId}" autocomplete="off" autocapitalize="characters" />`)}<ul class="drv-list hidden" id="${listId}" role="listbox" aria-label="Cabs"></ul></div>`;
}
function cabKey(text) { return String(text || "").toUpperCase().replace(/[^A-Z0-9]/g, ""); }
function cabOf(cab) { return typeof cab === "string" ? { vehicle_no: cab, make: "" } : cab; }
function cabMatches(cabs, typed) {
  const want = cabKey(typed);
  const found = (cabs || []).map(cabOf).filter(c => cabKey(c.vehicle_no).includes(want));
  return want ? found.sort((a, b) => Number(cabKey(b.vehicle_no).endsWith(want)) - Number(cabKey(a.vehicle_no).endsWith(want))) : found;
}
// The cab the box holds, from the list (by its number, however it was typed), or null.
function cabPicked(input) {
  if (!input || !input._cab) return null;
  const key = cabKey(input.value);
  return key ? ((input._cab.cabs() || []).map(cabOf).find(c => cabKey(c.vehicle_no) === key && !c.taken) || null) : null;
}
// Puts a cab in the box (a form opened on a saved row) and its make in the Model box.
function cabPickSet(input, plate) {
  if (!input) return;
  input.value = plate || "";
  cabPickSync(input);
}
function cabPickSync(input) {
  const o = input && input._cab;
  if (!o || !o.model) return;
  const cab = cabPicked(input);
  o.model.value = cab ? cab.make || "" : "";
}
function cabPick(input, options) {
  if (!input) return;
  if (input._cab) { input._cab = { ...input._cab, ...options }; cabPickSync(input); return; }
  input._cab = { enabled: () => true, free: false, model: null, ...options };
  const list = input.parentElement.querySelector(".drv-list");
  let shown = [];
  input.addEventListener("input", () => cabPickSync(input));
  input.addEventListener("change", () => cabPickSync(input));
  listPick(input, list, {
    find: typing => {
      const o = input._cab;
      if (!o.enabled()) return null;
      const found = cabMatches(o.cabs(), typing ? input.value : "");
      shown = found.slice(0, CAB_PICK_SHOWN);
      return { lines: shown.map(c => `<span${c.taken ? ' class="meta"' : ""}><b>${esc(c.vehicle_no)}</b></span>${c.taken ? `<span class="drv-in">${esc(c.taken)}</span>` : c.tag ? `<span class="drv-in">${esc(c.tag)}</span>` : ""}`),
        note: found.length > shown.length ? `${found.length - shown.length} more: type more of the number` : shown.length ? "" : o.free ? "" : "No cab has that number" };
    },
    pick: index => { const c = shown[index]; if (!c || c.taken) return false; input.value = c.vehicle_no; cabPickSync(input); return true; },
  });
  cabPickSync(input);
}
