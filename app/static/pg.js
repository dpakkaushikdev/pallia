// The page standard's shared code (the user, 19 Dec 2026: "make pages as same as possible ... each master
// should have a detailed dashboard, drill through filters etc, then data tab will take us to actual tabular data").
//
// The pg-* classes have been the layout since 16 Dec 2026, but every page wrote its own stat card, its own
// table row and its own phone card, so a page cost ~200 lines to move onto the standard and the migrated
// pages drifted apart anyway. This file is the layer that was missing: one stat card, one chip, one row,
// one table, one Filters dialog, one Overview/Data split, for every page.
//
// LOAD ORDER: $ and $$ are declared in index.html AFTER every <script src>, so nothing here may run at load
// time. Define only — no $(), no document., no api() outside a function body. eee_hr_filter.js keeps the
// same rule.
//
// A page's state stays in its own _xx object, as before. The only state here is _pgDrawn: what was last
// drawn into a container, so a delegated click can find the item's callback without an inline onclick.

// ── Small shared bits ────────────────────────────────────────────────────────

function pgEsc(value) { return esc(value); }

function pgNum(value, places = 0) { return fmtNum(value, { places }); }

// A preference that may not persist (a private window throws). The same shape as misStore in eee_mis.js.
function pgStore(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(key) || "";
    if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, value);
  } catch (_) { /* private window, or storage is full: the preference just does not persist */ }
  return "";
}

const _pgDrawn = new Map();   // container selector -> the items last drawn into it

// One listener a container, however often it is redrawn, so nothing needs an inline onclick with a key
// interpolated into a JS string (which breaks on an apostrophe in a driver's name or a vendor's).
function pgOn(sel, match) {
  const box = typeof sel === "string" ? $(sel) : sel;
  if (!box || box.dataset.pgwired === match) return;
  box.dataset.pgwired = match;
  const fire = event => {
    // A button that carries its own handler (onAttr, util.js) is never a row click: the document's onFire runs
    // after this listener, so a data-stop there could not keep the row's click off (Q-3, 24 Dec 2026).
    if (event.target.closest("[data-fn]")) return;
    const hit = event.target.closest(match);
    if (!hit || !box.contains(hit)) return;
    const items = _pgDrawn.get(sel) || [];
    const item = items.find(one => String(one.key == null ? "" : one.key) === hit.dataset.key);
    if (!item || !item.onClick) return;
    event.preventDefault();
    item.onClick(item.key, item);
  };
  box.addEventListener("click", fire);
}

// ── Stat cards ───────────────────────────────────────────────────────────────

// One card of the stat strip. value is HTML the caller has already formatted (hrMoney, pgNum); the rest is
// escaped here. No onClick means a figure to read, not a filter: a <div>, as the master dashboards want.
//   { key, label, value, line, note, tone: "" | "lead" | "ok" | "bad", on, title, onClick }
function pgStat(stat) {
  const cls = `pg-stat${stat.on ? " on" : ""}${stat.tone ? " " + stat.tone : ""}`;
  const title = stat.title ? ` title="${pgEsc(stat.title)}"` : "";
  const body = `<span>${pgEsc(stat.label)}</span><b>${stat.value}</b>`
    + (stat.line ? `<em>${pgEsc(stat.line)}</em>` : "")
    + (stat.note ? `<small>${pgEsc(stat.note)}</small>` : "");
  if (!stat.onClick) return `<div class="${cls}" style="cursor:default"${title}>${body}</div>`;
  return `<button type="button" class="${cls}" data-key="${pgEsc(stat.key == null ? "" : stat.key)}" aria-pressed="${!!stat.on}"${title}>${body}</button>`;
}

function pgCards(sel, stats) {
  const box = $(sel);
  if (!box) return;
  _pgDrawn.set(sel, stats);
  box.innerHTML = stats.map(pgStat).join("");
  pgOn(sel, ".pg-stat[data-key]");
}

// ── Chips ────────────────────────────────────────────────────────────────────

// The filter chips under the cards. Keeps .mis-chip, which is already styled and already scrolls sideways
// on a phone (eee_mobile.css).  items: [{ key, label, count, title }]
function pgChips(sel, items, activeKey, onPick) {
  const box = $(sel);
  if (!box) return;
  const list = items.map(item => ({ ...item, onClick: onPick }));
  _pgDrawn.set(sel, list);
  box.innerHTML = list.map(item => {
    const on = String(item.key) === String(activeKey);
    return `<button type="button" class="mis-chip${on ? " on" : ""}" data-key="${pgEsc(item.key)}" aria-pressed="${on}"${item.title ? ` title="${pgEsc(item.title)}"` : ""}>${pgEsc(item.label)}${item.count == null ? "" : `<b>${pgNum(item.count)}</b>`}</button>`;
  }).join("");
  pgOn(sel, ".mis-chip[data-key]");
}

// The quick-period chips a page draws in its markup (Yesterday, Today, This month ...): the one whose range the
// date boxes hold is lit, the rest are not. Derived from the boxes by the page, never from the last click.
function pgMarkChips(sel, key) {
  const box = $(sel);
  if (!box) return;
  box.querySelectorAll(".mis-chip[data-key]").forEach(chip => {
    const on = key != null && chip.dataset.key === String(key);
    chip.classList.toggle("on", on);
    chip.setAttribute("aria-pressed", String(on));
  });
}

// ── One row, both widths ─────────────────────────────────────────────────────

// A phone card. main/meta/side/sideNote/acts are HTML the caller built, normally the same cell() the table
// uses, so a row's shape is written once.
function pgRow(row) {
  const side = row.side || row.sideNote
    ? `<div class="pg-row-side"><b>${row.side || ""}</b>${row.sideNote ? `<small>${row.sideNote}</small>` : ""}</div>` : "";
  return `<div class="pg-row${row.on ? " on" : ""}" data-key="${pgEsc(row.key == null ? "" : row.key)}">`
    + `<div class="pg-row-main"><b>${row.main || ""}</b>${row.meta ? `<span class="meta">${row.meta}</span>` : ""}</div>`
    + side + `<div class="pg-row-acts">${row.acts || ""}</div></div>`;
}

// A page declares one view and ends its render with pgRender(view):
//   { name, body, table, list, count, foot, columns, key(row), rows(), total(), noun, empty,
//     on(row), acts(row), click(row), note(row) }
// note(row) is the line under a phone card, for a page whose note is not one of its columns.
// name is the filterTable name ("" for a page with no column filters); body is the .pg-body element.
// The columns are the page's own *_COLUMNS, which eee_hr_filter.js already uses: a column that is drawn
// adds cell(row) (the <td> body), card ("main" | "meta" | "side" | "note" | "" to leave it off the phone
// card) and, when it totals, foot ("sum" | "count" | rows => html). A cell too rich for a 440px card adds
// cardCell(row), which the card shows instead — the table keeps the whole of it.
function pgRender(view) {
  const table = view.name ? FILTER_TABLES[view.name] : null;
  let rows = view.rows();
  const total = view.total ? view.total() : rows.length;
  // A server-side table (the MIS) has already filtered and sorted in its own render.
  if (table && !table.loadValues) rows = hrSorted(rows.filter(row => hrPassesColumns(row, "", table)), table);
  pgTable(view, rows, total);
  if (table) hrFilterMarks(table);
  return rows;
}

function pgTable(view, rows, total) {
  const cols = view.columns.filter(col => col.cell);
  const span = cols.length + (view.acts ? 1 : 0);
  if (view.click) {
    _pgDrawn.set(view.body, rows.map(row => ({ key: String(view.key(row)), row, onClick: () => view.click(row) })));
  }
  $(view.table).innerHTML = rows.map(row =>
    `<tr data-key="${pgEsc(view.key(row))}"${view.on && view.on(row) ? ' class="on"' : ""}>`
    + cols.map(col => `<td${col.number ? ' class="num"' : ""}>${col.cell(row)}</td>`).join("")
    + (view.acts ? `<td class="pg-acts-cell">${view.acts(row)}</td>` : "") + "</tr>"
  ).join("") || `<tr><td colspan="${span}" class="hr-empty">${pgEsc(view.empty)}</td></tr>`;

  const draw = col => col.cardCell || col.cell;
  const slot = name => cols.filter(col => col.card === name);
  const first = name => (slot(name)[0] ? draw(slot(name)[0]) : null);
  $(view.list).innerHTML = rows.map(row => pgRow({
    key: view.key(row),
    on: view.on && view.on(row),
    main: slot("main").map(col => draw(col)(row)).join(" "),
    meta: slot("meta").map(col => draw(col)(row)).filter(Boolean).join(" · "),
    side: first("side") ? first("side")(row) : "",
    sideNote: view.note ? view.note(row) : (first("note") ? first("note")(row) : ""),
    acts: view.acts ? view.acts(row) : "",
  })).join("") || `<div class="hr-empty">${pgEsc(view.empty)}</div>`;

  if (view.count && $(view.count)) $(view.count).textContent = `${pgNum(rows.length)} of ${pgNum(total)} ${view.noun}`;
  if (view.foot && $(view.foot)) pgTotals(view, rows);
  if (view.click) pgOn(view.body, "tr[data-key], .pg-row[data-key]");
}

// The heading of a page with no column filters (one that does not register with filterTable).
function pgHead(view) {
  const head = $(view.head);
  if (!head) return;
  head.innerHTML = view.columns.filter(col => col.cell)
    .map(col => `<th${col.number ? ' class="num"' : ""}>${col.head || pgEsc(col.name)}</th>`).join("")
    + (view.acts ? "<th></th>" : "");
}

// ── Totals ───────────────────────────────────────────────────────────────────

// The foot line of the money and count columns. A column opts in with foot.
function pgTotals(view, rows) {
  const cols = view.columns.filter(col => col.cell);
  const sumOf = col => rows.reduce((running, row) =>
    running + (Number(col.order ? col.order(row) : (col.values ? col.values(row)[0] : 0)) || 0), 0);
  const cell = col => {
    if (!col.foot) return "<td></td>";
    if (typeof col.foot === "function") return `<td${col.number ? ' class="num"' : ""}>${col.foot(rows)}</td>`;
    if (col.foot === "count") return `<td class="num"><b>${pgNum(rows.length)}</b></td>`;
    const sum = sumOf(col);
    return `<td class="num"><b>${col.money ? hrMoney(sum) : pgNum(sum)}</b></td>`;
  };
  $(view.foot).innerHTML = `<tr class="pg-total">`
    + cols.map((col, at) => (at ? cell(col) : "<td><b>Total</b></td>")).join("")
    + (view.acts ? "<td></td>" : "") + "</tr>";
}

// ── Overview and Data ────────────────────────────────────────────────────────

// A page's two views (the user, 19 Dec 2026: the dashboard first, the table behind a Data tab). Reuses the
// seg tab strip and the .hidden toggling the panes already use, so switchTab needs no change.
//   pgTabs({ key, nav, views: { overview: "#xOverview", data: "#xData" }, labels, start, on(view) })
const _pgTabs = {};

function pgTabs(spec) {
  _pgTabs[spec.key] = spec;
  const nav = $(spec.nav);
  if (!nav) return;
  nav.className = "seg pg-tabs";
  nav.setAttribute("role", "tablist");
  nav.innerHTML = Object.keys(spec.views).map(name =>
    `<button type="button" class="seg-btn" role="tab" data-view="${name}">${pgEsc((spec.labels || {})[name] || name)}</button>`).join("");
  if (nav.dataset.pgwired !== "tabs") {
    nav.dataset.pgwired = "tabs";
    nav.addEventListener("click", event => {
      const hit = event.target.closest("[data-view]");
      if (hit) pgTab(spec.key, hit.dataset.view);
    });
  }
  const start = spec.now || spec.start || Object.keys(spec.views)[0];
  spec.now = "";
  pgTab(spec.key, start);
}

function pgTab(key, view) {
  const spec = _pgTabs[key];
  if (!spec || spec.now === view || !spec.views[view]) return;
  spec.now = view;
  Object.entries(spec.views).forEach(([name, sel]) => {
    const pane = $(sel);
    if (pane) pane.classList.toggle("hidden", name !== view);
  });
  $$(`${spec.nav} .seg-btn`).forEach(button => {
    const on = button.dataset.view === view;
    button.classList.toggle("active", on);
    button.setAttribute("aria-selected", String(on));
  });
  if (spec.on) spec.on(view);
}

// A card or a breakdown bar on the Overview jumps to the Data tab with one column filtered to one value.
// A blank value means "everything": the filters are cleared rather than narrowed.
// hrColumnValues makes every value a string, so an unstringified number would quietly match nothing.
function pgDrill(tabsKey, tableName, filterKey, value) {
  const table = FILTER_TABLES[tableName];
  if (!table) return;
  table.state.filters = (value == null || value === "")
    ? {} : { ...table.state.filters, [filterKey]: new Set([String(value)]) };
  if (tabsKey) pgTab(tabsKey, "data");
  table.render();
}

// ── The Overview's breakdown list ────────────────────────────────────────────

// "Tigor 42 ██████" — a labelled bar an item, drawn in CSS. No chart library.
//   items: [{ key, label, value, text, note }]; the largest value fills the bar.
function pgBreakdown(sel, { title, items, onPick, money } = {}) {
  const box = $(sel);
  if (!box) return;
  const rows = items || [];
  const top = Math.max(1, ...rows.map(item => Math.abs(Number(item.value) || 0)));
  const list = rows.map(item => ({ ...item, onClick: onPick }));
  _pgDrawn.set(sel, list);
  box.className = "pg-break";
  box.innerHTML = (title ? `<h4>${pgEsc(title)}</h4>` : "") + list.map(item =>
    `<button type="button" class="pg-bar" data-key="${pgEsc(item.key)}"${onPick ? "" : " disabled"}>`
    + `<span>${pgEsc(item.label)}</span>`
    + `<i style="--w:${Math.round(Math.abs(Number(item.value) || 0) / top * 100)}%"></i>`
    + `<b>${item.text || (money ? hrMoney(item.value) : pgNum(item.value))}</b>`
    + (item.note ? `<small>${pgEsc(item.note)}</small>` : "") + "</button>").join("")
    || '<div class="hr-empty">Nothing to show yet.</div>';
  if (onPick) pgOn(sel, ".pg-bar[data-key]");
}

// ── The Filters dialog ───────────────────────────────────────────────────────

// One dialog a page, holding every filter that costs a fetch, with Reset, Search and the downloads beside
// them so a file always matches what is on screen.
//
// NOTHING IS FETCHED UNTIL Search or Get data IS PRESSED (the user, 17 Dec 2026: "each filter should have a
// get data button unless get data is pressed app should [not] start filtering, it will help us control
// unwanted egress or computation"). Changing a box only lights the buttons.
//
//   pgFiltersMake({ id, title, note, fields, exports, onSearch, onReset })
//     fields:  [{ key, label, type: "date"|"month"|"text"|"search"|"select"|"tick", options, value, wide, placeholder }]
//     exports: [{ label, run(values) }]
const _pgFilters = {};

function pgFiltersMake(spec) {
  spec.values = {};
  spec.fields.forEach(field => { spec.values[field.key] = field.value == null ? "" : field.value; });
  _pgFilters[spec.id] = spec;
  if ($(`#${spec.id}`)) return spec;
  const box = document.createElement("div");
  box.id = spec.id;
  box.className = "modal-backdrop hidden";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-modal", "true");
  box.addEventListener("click", event => { if (event.target === box) pgFiltersClose(spec.id); });
  box.innerHTML = `<div class="modal mis-form" onclick="event.stopPropagation()">
    <h3>${pgEsc(spec.title || "Filters")}</h3>
    ${spec.note ? `<p class="modal-sub">${pgEsc(spec.note)}</p>` : ""}
    <div class="mis-grid pg-fgrid">${spec.fields.map(pgFiltersField).join("")}</div>
    <div class="pg-fexports">${(spec.exports || []).map((one, at) =>
      `<button type="button" class="btn secondary xs" data-x="${at}">${pgEsc(one.label)}</button>`).join("")}</div>
    <div class="modal-actions">
      <button type="button" class="btn secondary" data-act="reset">Reset</button>
      <button type="button" class="btn" data-act="search">Search</button>
    </div></div>`;
  document.body.appendChild(box);
  box.querySelector('[data-act="reset"]').addEventListener("click", () => pgFiltersReset(spec.id));
  box.querySelector('[data-act="search"]').addEventListener("click", () => pgFiltersSearch(spec.id));
  box.querySelectorAll("[data-x]").forEach(button => button.addEventListener("click", () => {
    const one = spec.exports[Number(button.dataset.x)];
    if (one) one.run(pgFiltersRead(spec.id));
  }));
  // A box changing marks the dialog dirty; it never fetches.
  box.addEventListener("input", () => pgFiltersDirty(spec.id, true));
  box.addEventListener("change", () => pgFiltersDirty(spec.id, true));
  box.addEventListener("keydown", event => {
    if (event.key === "Escape") pgFiltersClose(spec.id);
    if (event.key === "Enter" && event.target.tagName === "INPUT") pgFiltersSearch(spec.id);
  });
  return spec;
}

function pgFiltersField(field) {
  const wide = field.wide ? ' class="wide"' : "";
  const hold = field.placeholder ? ` placeholder="${pgEsc(field.placeholder)}"` : "";
  if (field.type === "select") {
    return `<label${wide}>${pgEsc(field.label)}<select data-f="${field.key}">${(field.options || []).map(option => {
      const [value, text] = Array.isArray(option) ? option : [option, option];
      return `<option value="${pgEsc(value)}">${pgEsc(text)}</option>`;
    }).join("")}</select></label>`;
  }
  if (field.type === "tick") {
    return `<label${wide} class="tick"><input type="checkbox" data-f="${field.key}" /> ${pgEsc(field.label)}</label>`;
  }
  return `<label${wide}>${pgEsc(field.label)}<input type="${field.type || "text"}" data-f="${field.key}"${hold} autocomplete="off" /></label>`;
}

function pgFiltersOpen(id) {
  const spec = _pgFilters[id], box = $(`#${id}`);
  if (!spec || !box) return;
  box.querySelectorAll("[data-f]").forEach(input => {
    const held = spec.values[input.dataset.f];
    if (input.type === "checkbox") input.checked = !!held; else input.value = held == null ? "" : held;
  });
  pgFiltersDirty(id, false);
  box.classList.remove("hidden");
  const first = box.querySelector("[data-f]");
  if (first) first.focus();
}

function pgFiltersClose(id) {
  const box = $(`#${id}`);
  if (box) box.classList.add("hidden");
}

function pgFiltersRead(id) {
  const box = $(`#${id}`), values = {};
  if (!box) return values;
  box.querySelectorAll("[data-f]").forEach(input => {
    values[input.dataset.f] = input.type === "checkbox" ? input.checked : input.value;
  });
  return values;
}

// What a page reads when it builds its request.
function pgFiltersValues(id) {
  const spec = _pgFilters[id];
  return spec ? { ...spec.values } : {};
}

function pgFiltersSearch(id) {
  const spec = _pgFilters[id];
  if (!spec) return;
  if ($(`#${id}`) && !$(`#${id}`).classList.contains("hidden")) spec.values = pgFiltersRead(id);
  pgFiltersDirty(id, false);
  pgFiltersClose(id);
  pgFiltersBarDraw(id);
  if (spec.onSearch) spec.onSearch({ ...spec.values });
}

function pgFiltersReset(id) {
  const spec = _pgFilters[id];
  if (!spec) return;
  spec.fields.forEach(field => { spec.values[field.key] = field.value == null ? "" : field.value; });
  if (spec.onReset) spec.onReset({ ...spec.values });
  pgFiltersOpen(id);
  pgFiltersSearch(id);
}

// The bar in the page's .pg-filters: the Filters button with how many are set, what they say, and Get data.
function pgFiltersBar(sel, id) {
  const spec = _pgFilters[id], box = $(sel);
  if (!spec || !box) return;
  spec.bar = sel;
  box.innerHTML = `<button type="button" class="btn secondary pg-fbtn" data-act="open">Filters<b></b></button>`
    + `<span class="pg-fsum"></span>`
    + `<button type="button" class="btn pg-fgo" data-act="go">Get data</button>`;
  box.querySelector('[data-act="open"]').addEventListener("click", () => pgFiltersOpen(id));
  box.querySelector('[data-act="go"]').addEventListener("click", () => pgFiltersSearch(id));
  pgFiltersBarDraw(id);
}

function pgFiltersBarDraw(id) {
  const spec = _pgFilters[id];
  if (!spec || !spec.bar || !$(spec.bar)) return;
  const set = spec.fields.filter(field => {
    const held = spec.values[field.key];
    return held !== "" && held != null && held !== false && held !== field.blank;
  });
  const count = $(`${spec.bar} .pg-fbtn b`), words = $(`${spec.bar} .pg-fsum`);
  if (count) count.textContent = set.length ? String(set.length) : "";
  if (words) words.textContent = spec.summary ? spec.summary({ ...spec.values }) : set.map(field => spec.values[field.key]).join(" · ");
}

function pgFiltersDirty(id, dirty) {
  const spec = _pgFilters[id];
  if (!spec || !spec.bar) return;
  [`${spec.bar} .pg-fbtn`, `${spec.bar} .pg-fgo`].forEach(sel => {
    const button = $(sel);
    if (button) button.classList.toggle("dirty", !!dirty);
  });
}
