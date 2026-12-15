// One driver list for every form that picks a driver (the user, 15 Dec 2026: "use the same code block everywhere
// we need to select a driver"): the trip form (MIS), Driver Debit Credit and Maintenance Debit, Cash Collection,
// Uniform & Kit's issues and driver's kit, and Challans. Each driver shows with his photo (eee_faces.js) and
// Truein ID; type to search (every word must be in the label), arrow keys and Enter, mouse or tap. A native
// <datalist> cannot show pictures and is awkward on a phone, so it is not used.
//
// The box keeps the page's own text for a driver ("NAME (TRUEIN ID)"), so each page still finds the driver from
// the box as before. Uses $, driverFace, facesWatch, authHeaders.
const DRIVER_PICK_SHOWN = 80;

function driverPickEsc(text) {
  return String(text ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// The markup of a picking box: the input, the x that clears a locked driver (the MIS), and the list.
function driverPickMarkup(inputHtml, listId) {
  return `<div class="drv-pick">${inputHtml.replace(/\/?>$/, ` role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${listId}" />`)}<button type="button" class="drv-clear hidden" title="Choose another driver" aria-label="Choose another driver">&times;</button><ul class="drv-list hidden" id="${listId}" role="listbox" aria-label="Drivers"></ul></div>`;
}

// What a driver's line shows: his name, Truein ID and photo, "Deactive" when he has left, and a tag ("In").
function driverPickShow(driver) {
  const id = driver.id ?? driver.truein_id ?? "";
  return { name: driver.name || "", id, photo: driver.photo || "", inactive: driver.active === false || driver.status === "Deactive", tag: "" };
}

// The drivers whose label has every word typed; a box already holding a driver opens on the whole list.
function driverPickChoices(drivers, typed, label) {
  const text = String(typed || "").trim().toLowerCase();
  if (!text || drivers.some(d => label(d).toLowerCase() === text || (d.name || "").toLowerCase() === text)) return drivers;
  const words = text.replace(/\s+-\s+in$/, "").split(/[\s()]+/).filter(Boolean);
  return drivers.filter(d => { const found = label(d).toLowerCase(); return words.every(word => found.includes(word)); });
}

// Wires the list to a box (once; called again, it only takes the new options). options:
//   drivers()  the drivers to offer, in order (the page's lookups)
//   label(d)   the text put in the box on a pick, and what finds the driver again ("NAME (TRUEIN ID)")
//   show(d)    optional: { name, id, photo, inactive, tag } for the line (driverPickShow)
//   enabled()  optional: false keeps the list closed (a hired cab's driver in the MIS is typed)
//   face       optional: false when the page shows the chosen driver's face itself (the MIS)
//   activeOnly optional: false offers drivers who have left too (the driver's kit lookup); the list shows Active
//              drivers only otherwise (the user, 15 Dec 2026). A box already holding a Deactive driver (an old
//              entry being edited) still finds him (driverPicked looks at every driver).
function driverPick(input, options) {
  if (!input) return;
  if (input._pick) { input._pick = { ...input._pick, ...options }; return; }
  input._pick = { show: driverPickShow, enabled: () => true, face: true, activeOnly: true, ...options };
  const box = input.closest(".drv-pick"), list = box && box.querySelector(".drv-list");
  if (!list) return;
  let shown = [], active = -1;
  const opts = () => input._pick;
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
  const open = () => {
    const o = opts();
    if (!o.enabled()) { close(); return; }
    const offered = (o.drivers() || []).filter(d => o.activeOnly === false || !o.show(d).inactive);
    const found = driverPickChoices(offered, input.value, o.label);
    shown = found.slice(0, DRIVER_PICK_SHOWN);
    list.innerHTML = shown.map((d, i) => {
      const line = o.show(d);
      return `<li role="option" id="${list.id}-${i}" data-i="${i}" aria-selected="false">${driverFace(line.name, line.photo, "lg")}
        <span>${driverPickEsc(line.name)}<br><span class="meta">${driverPickEsc(line.id || "No Truein ID")}${line.inactive ? " · Deactive" : ""}</span></span>${line.tag ? `<span class="drv-in">${driverPickEsc(line.tag)}</span>` : ""}</li>`;
    }).join("") + (found.length > shown.length ? `<li class="drv-empty">${found.length - shown.length} more: type more of the name</li>` : "")
      || '<li class="drv-empty">No driver of the master has that name</li>';
    list.classList.remove("hidden");
    input.setAttribute("aria-expanded", "true");
    active = -1;
    list.scrollTop = 0;
    facesWatch(list);
  };
  const pick = index => {
    const driver = shown[index];
    if (!driver) return;
    input.value = opts().label(driver);
    close();
    input.dispatchEvent(new Event("change", { bubbles: true }));   // the page fills what follows from the driver
    input.dataset.picked = input.value;
    driverPickSync(input);
  };
  input.addEventListener("input", () => { delete input.dataset.picked; driverPickSync(input); open(); });
  input.addEventListener("click", () => { if (!isOpen() && !input.readOnly) open(); });
  input.addEventListener("focus", () => { if (!isOpen() && !input.readOnly && !input.value) open(); });
  // The browser's own change when the field is left after a pick would find the driver again by name alone.
  input.addEventListener("change", event => { if (input.dataset.picked && input.value === input.dataset.picked) event.stopImmediatePropagation(); });
  // Closed when the field is left, unless it has the focus back by then (the x beside the name gives it back).
  input.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== input) close(); }, 150));
  input.addEventListener("keydown", event => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!isOpen()) { open(); return; }
      if (shown.length) mark(event.key === "ArrowDown" ? (active + 1) % shown.length : (active <= 0 ? shown.length : active) - 1);
    } else if (event.key === "Enter" && !event.ctrlKey && !event.metaKey && isOpen() && active >= 0) {
      event.preventDefault(); event.stopPropagation(); pick(active);
    } else if (event.key === "Escape" && isOpen()) {
      event.stopPropagation(); close();   // the list closes, not the form
    } else if (event.key === "Tab") close();
  });
  list.addEventListener("mousedown", event => event.preventDefault());   // keeps the field in focus
  list.addEventListener("click", event => {
    event.preventDefault();   // a click inside the label would otherwise be passed on to the field
    const item = event.target.closest("li[data-i]");
    if (item) pick(Number(item.dataset.i));
  });
}

// The driver the box holds now, by the page's label or his Truein ID; null when it names nobody of the list.
function driverPicked(input) {
  const o = input && input._pick;
  if (!o) return null;
  const typed = input.value.trim().toLowerCase();
  if (!typed) return null;
  return (o.drivers() || []).find(d => o.label(d).toLowerCase() === typed || String(d.id ?? d.truein_id ?? "").toLowerCase() === typed) || null;
}

// The chosen driver's face inside the box, or none: called after the page fills the box itself.
function driverPickSync(input) {
  const o = input && input._pick, box = input && input.closest(".drv-pick");
  if (!o || !box || o.face === false) return;
  const driver = driverPicked(input), line = driver ? o.show(driver) : null;
  const face = box.querySelector(":scope > .drv-face"), key = line ? `${line.id}|${line.photo}` : "";
  if (face && face.dataset.for === key) return;
  if (face) face.remove();
  box.classList.toggle("with-face", !!line);
  if (!line) return;
  box.insertAdjacentHTML("afterbegin", driverFace(line.name, line.photo, "xs"));
  box.firstElementChild.dataset.for = key;
  facesWatch(box);
}
