// The page standard's shared code (the user, 19 Dec 2026: "make pages as same as possible ... each master
// should have a detailed dashboard, drill through filters etc, then data tab will take us to actual tabular data").
//
// The pg-* classes have been the layout since 16 Dec 2026, but every page wrote its own stat card, its own
// table row and its own phone card, so a page cost ~200 lines to move onto the standard and the migrated
// pages drifted apart anyway. This file is the layer that was missing: one stat card, one chip, one row,
// one table, one page turner, one Overview/Data split, for every page.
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

// A preference that may not persist (a private window throws).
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
    const hit = event.target.closest(match);
    if (!hit || !box.contains(hit)) return;
    // A button, link or box inside a row is never a click on the row: the document's onFire runs after this
    // listener, so a data-stop there could not keep the row's click off (Q-3, 24 Dec 2026).
    const own = event.target.closest("[data-fn], a[href], button, input, select, label");
    if (own && own !== hit && hit.contains(own)) return;
    const items = _pgDrawn.get(sel) || [];
    const item = items.find(one => String(one.key == null ? "" : one.key) === hit.dataset.key);
    if (!item || !item.onClick) return;
    event.preventDefault();
    item.onClick(item.key, item);
  };
  box.addEventListener("click", fire);
  // A row is not a button, so Enter on it is answered here (a chip or a card is one, and answers by itself).
  box.addEventListener("keydown", event => { if (event.key === "Enter" && event.target.matches("tr[data-key], .pg-row[data-key]")) fire(event); });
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

// ── Several of a list, or all of it ─────────────────────────────────────────

// A button that says what is chosen, over a list of ticks (the MIS's clients). Nothing is read here: onPick gets the
// names ticked, [] for all of them.   { all: "All clients", noun: "clients", names, picked, onPick(names) }
const _pgMulti = new WeakMap();
function pgMulti(sel, spec) {
  const box = $(sel);
  if (!box) return;
  if (!_pgMulti.has(box)) pgMultiWire(box);
  _pgMulti.set(box, spec);
  const [button, pop] = box.children, picked = [...spec.picked];
  button.textContent = !picked.length ? spec.all : picked.length === 1 ? picked[0] : `${picked.length} ${spec.noun}`;
  button.title = picked.join(", ");
  button.classList.toggle("on", picked.length > 0);
  // A name chosen that the list does not have (an old client) can still be unticked.
  const names = [...spec.names, ...picked.filter(name => !spec.names.includes(name))], drawn = JSON.stringify(names);
  if (pop.dataset.drawn !== drawn) {   // the list is drawn again only when it changed, so a tick keeps its place and the keyboard
    pop.dataset.drawn = drawn;
    pop.innerHTML = `<label class="pg-multi-item all"><input type="checkbox" data-all>${pgEsc(spec.all)}</label>`
      + names.map(name => `<label class="pg-multi-item"><input type="checkbox" value="${pgEsc(name)}">${pgEsc(name)}</label>`).join("");
  }
  pop.querySelectorAll("input").forEach(tick => { tick.checked = "all" in tick.dataset ? !picked.length : picked.includes(tick.value); });
}
function pgMultiWire(box) {
  box.classList.add("pg-multi");
  box.innerHTML = '<button type="button" class="pg-multi-btn" aria-haspopup="true" aria-expanded="false"></button><div class="pg-multi-pop hidden" role="group"></div>';
  const [button, pop] = box.children;
  pop.setAttribute("aria-label", box.getAttribute("aria-label") || "");
  const open = on => { pop.classList.toggle("hidden", !on); button.setAttribute("aria-expanded", String(on)); };
  button.addEventListener("click", () => open(pop.classList.contains("hidden")));
  pop.addEventListener("change", event => _pgMulti.get(box).onPick("all" in event.target.dataset ? []
    : [...pop.querySelectorAll("input[value]:checked")].map(tick => tick.value)));
  box.addEventListener("keydown", event => { if (event.key === "Escape") { open(false); button.focus(); } });
  document.addEventListener("click", event => { if (!box.contains(event.target)) open(false); });
}

// ── A date typed as DD/MM/YYYY ───────────────────────────────────────────────

const PG_CALENDAR = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>';

// A browser's own date box shows MM/DD/YYYY when the browser is set to US English. So the box gets a typed DD/MM/YYYY one in
// front; the browser's stays behind it, holding the value (YYYY-MM-DD) and supplying the calendar.
function pgDate(input) {
  const box = document.createElement("span"), text = document.createElement("input"), button = document.createElement("button");
  box.className = "pg-date";
  input.replaceWith(box);
  Object.assign(text, { type: "text", className: "pg-date-text", maxLength: 10, placeholder: "DD/MM/YYYY", autocomplete: "off", inputMode: "numeric", value: dmyText(input.value) });
  text.setAttribute("aria-label", (input.getAttribute("aria-label") || "Date") + ", day/month/year");
  Object.assign(button, { type: "button", className: "pg-date-btn", tabIndex: -1, innerHTML: PG_CALENDAR });
  button.setAttribute("aria-label", "Open calendar");
  input.tabIndex = -1;
  input.setAttribute("aria-hidden", "true");
  box.append(text, button, input);
  button.addEventListener("click", () => { try { input.showPicker(); } catch (_) { text.focus(); } });
  input.addEventListener("change", () => { text.value = dmyText(input.value); text.classList.remove("bad"); });
  text.addEventListener("change", () => {
    const iso = dmyIso(text.value);
    text.classList.toggle("bad", iso === null);
    if (iso === null) return;
    text.value = dmyText(iso);
    if (iso === input.value) return;
    input.value = iso;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
}
// After the page itself changes a date (a chip, the arrows, an upload), show it in the typed box. The box being typed in
// is left alone, unless the page has just changed that date itself (all).
function pgDateSync(root, all = false) {
  root.querySelectorAll(".pg-date").forEach(box => {
    const text = box.querySelector(".pg-date-text");
    if (!all && document.activeElement === text) return;
    text.value = dmyText(box.querySelector('input[type="date"]').value);
    text.classList.remove("bad");
  });
}

// ── One row, both widths ─────────────────────────────────────────────────────

// A phone card. Everything but key is HTML the caller built, normally the same cell() the table uses, so a row's
// shape is written once. lines is a list: each stands on a line of its own under meta.
function pgRow(row) {
  const side = row.side || row.sideNote
    ? `<div class="pg-row-side"><b>${row.side || ""}</b>${row.sideNote ? `<small>${row.sideNote}</small>` : ""}</div>` : "";
  const cls = ["pg-row", row.face ? "faced" : "", row.on ? "on" : "", row.cls || ""].filter(Boolean).join(" ");
  return `<div class="${cls}" data-key="${pgEsc(row.key == null ? "" : row.key)}">`
    + (row.face ? `<div class="pg-row-face">${row.face}</div>` : "")
    + `<div class="pg-row-main"><b>${row.main || ""}</b>${row.meta ? `<span class="meta">${row.meta}</span>` : ""}`
    + (row.lines || []).filter(Boolean).map(line => `<span class="meta">${line}</span>`).join("") + "</div>"
    + side + `<div class="pg-row-acts">${row.acts || ""}</div></div>`;
}

// Every list of the app is drawn here (Q-11, 24 Dec 2026). A page declares one view and ends its render with
// pgRender(view), which filters, sorts, turns the pages, draws the heading, the rows, the phone's cards and the
// total line, and gives back the rows it let through:
//   { name, body, table, list, columns, lead, key(row), rows(), empty,
//     total(), noun, count, foot, head, size, scope, on(row), rowClass(row), acts(row), click(row),
//     main(row), meta(row), line(row), side(row), note(row), face(row), cardActs(row) }
// name     the filterTable name; "" (with head, the <tr> of the heading) for a table with no column filters
// body     the .pg-body element; table its tbody; list its .pg-list, left out by a .pg-sheet, which stays a table
// lead     columns that always stand first and are not the reader's to hide or move (a serial number, a tick)
// size     rows a page; left out, the list is one page. scope: the page's own chips, so a new choice starts at page 1
// main ... cardActs   a phone card's part when no one column says it
// The columns are the page's own *_COLUMNS, which eee_hr_filter.js already uses. A column adds
//   cell(row)   the <td>'s HTML (its value, when left out);  cls  the <td>'s class, or cls(row);  title(row)  its tooltip
//   headCls, hint   the heading's own class and tooltip, in a table with no column filters
//   card        where it lands on the phone's card: "main" | "meta" | "line" | "side" | "note"; cardCell(row) when
//               the cell is too rich for 440px
//   foot        "sum" | "count" | rows => html, when it totals
//   group       a name over several columns that stand together at the end (no column filters; head is the <thead>)
// A column hidden or moved in "Columns..." is hidden or moved in the rows as well, which no hand-drawn row did.
function pgRender(view) {
  const table = view.name ? FILTER_TABLES[view.name] : null;
  let rows = view.rows();
  const total = view.total ? view.total() : rows.length;
  // A server-side table (the MIS) has already filtered and sorted in its own render.
  if (table && !table.loadValues) rows = hrSorted(rows.filter(row => hrPassesColumns(row, "", table)), table);
  const drawn = { ...view, columns: [...(view.lead || []), ...(table ? table.columns : view.columns)], all: table ? table.all : view.columns };
  pgHeading(drawn, table);
  pgTable(drawn, pgPaged(drawn, rows, table), rows, total);
  if (table) hrFilterMarks(table);
  return rows;
}

// A column's <td>: its own cell, or its value.
function pgCell(col, row) {
  if (col.cell) return col.cell(row);
  const values = (col.values ? col.values(row) : []).filter(value => !hrIsBlank(value));
  return values.map(value => pgEsc(hrValueText(col, value))).join(", ");
}
function pgTd(col, row) {
  const cls = [col.number ? "num" : "", typeof col.cls === "function" ? col.cls(row) : col.cls || ""].filter(Boolean).join(" ");
  return `<td${cls ? ` class="${cls}"` : ""}${col.title ? ` title="${pgEsc(col.title(row))}"` : ""}>${pgCell(col, row)}</td>`;
}

function pgTable(view, rows, matched, total) {
  const cols = view.columns, empty = typeof view.empty === "function" ? view.empty() : view.empty;
  const body = $(view.body);
  if (view.click) {
    _pgDrawn.set(view.body, rows.map(row => ({ key: String(view.key(row)), row, onClick: () => view.click(row) })));
    if (body) body.classList.add("pg-tap");
  }
  const rowClass = row => [view.on && view.on(row) ? "on" : "", view.rowClass ? view.rowClass(row) : ""].filter(Boolean).join(" ");
  $(view.table).innerHTML = rows.map(row => {
    const cls = rowClass(row);
    return `<tr data-key="${pgEsc(view.key(row))}"${view.click ? ' tabindex="0"' : ""}${cls ? ` class="${cls}"` : ""}>` + cols.map(col => pgTd(col, row)).join("")
      + (view.acts ? `<td class="pg-acts-cell">${view.acts(row)}</td>` : "") + "</tr>";
  }).join("") || `<tr><td colspan="${cols.length + (view.acts ? 1 : 0)}" class="hr-empty">${pgEsc(empty)}</td></tr>`;

  if (view.list && $(view.list)) {
    $(view.list).innerHTML = rows.map(row => pgCard(view, row, rowClass(row))).join("") || `<div class="hr-empty">${pgEsc(empty)}</div>`;
  }
  if (view.count && $(view.count)) $(view.count).textContent = `${pgNum(matched.length)} of ${pgNum(total)} ${view.noun}`;
  if (view.foot && $(view.foot)) pgTotals(view, matched);
  if (view.click) pgOn(view.body, "tr[data-key], .pg-row[data-key]");
  if (body) facesWatch(body);
}

function pgCard(view, row, cls) {
  const draw = col => (col.cardCell ? col.cardCell(row) : pgCell(col, row));
  const slot = name => view.columns.filter(col => col.card === name).map(draw).filter(Boolean);
  // What a card is about stays on it, even when its column is hidden from the table.
  const main = view.main ? view.main(row)
    : (slot("main").length ? slot("main") : view.all.filter(col => col.card === "main").map(draw)).join(" ");
  return pgRow({
    key: view.key(row), cls, main,
    face: view.face ? view.face(row) : "",
    meta: view.meta ? view.meta(row) : slot("meta").join(" · "),
    lines: view.line ? [].concat(view.line(row)) : slot("line"),
    side: view.side ? view.side(row) : slot("side")[0] || "",
    sideNote: view.note ? view.note(row) : slot("note")[0] || "",
    acts: view.cardActs ? view.cardActs(row) : view.acts ? view.acts(row) : "",
  });
}

// The heading, drawn again only when the columns or the actions changed: an open filter hangs from its button.
const PG_ACTS_HEAD = '<th class="pg-acts-cell"><span class="ch-hide">Actions</span></th>';
// One button on a row, the same on every list. kind "go" is the row's next step (Approve, IN), "del" what removes it;
// "of" is read out after the label where the row's own text would not say which row it is ("Edit the entry of ...").
function pgAct(label, attrs, kind = "", of = "") {
  return `<button type="button" class="btn ${kind === "go" ? "" : "secondary "}xs${kind === "del" ? " dc-del" : ""}" ${attrs}${of ? ` aria-label="${pgEsc(`${label} ${of}`)}"` : ""}>${pgEsc(label)}</button>`;
}
function pgHeading(view, table) {
  const box = $(table ? table.head : view.head || "");
  if (!box) return;
  const drawn = view.columns.map(col => col.key).join() + (view.acts ? "+" : "");
  if (box.dataset.cols === drawn && box.children.length) return;
  box.dataset.cols = drawn;
  const cols = view.columns, one = (col, more = "") => `<th class="${[col.number ? "num" : "", col.headCls || (col.group && col.cls) || ""].filter(Boolean).join(" ")}"${col.hint ? ` title="${pgEsc(col.hint)}"` : ""}${more}>${col.head || pgEsc(col.name)}</th>`;
  if (table) { Object.assign(table, { lead: (view.lead || []).map(col => one(col)).join(""), tail: view.acts ? PG_ACTS_HEAD : "" }); hrHead(table); return; }
  if (box.tagName !== "THEAD") { box.innerHTML = cols.map(col => one(col)).join("") + (view.acts ? PG_ACTS_HEAD : ""); return; }
  // Columns with a group stand under its name: head is then the <thead>, which gets two rows.
  const names = [...new Set(cols.map(col => col.group).filter(Boolean))];
  if (!names.length) { box.innerHTML = `<tr>${cols.map(col => one(col)).join("")}</tr>`; return; }
  box.innerHTML = `<tr class="pg-groups">${cols.filter(col => !col.group).map(col => one(col, ' rowspan="2"')).join("")}`
    + names.map(name => `<th colspan="${cols.filter(col => col.group === name).length}" class="pg-group">${pgEsc(name)}</th>`).join("")
    + `</tr><tr class="pg-grouped">${cols.filter(col => col.group).map(col => one(col)).join("")}</tr>`;
}

// ── Pages of a long list ─────────────────────────────────────────────────────

const _pgPages = {};              // the .pg-body's selector -> { page, scope }
const _pgPagers = new WeakMap();  // a pager's element -> what was last drawn into it

function pgPaged(view, rows, table) {
  if (!view.size) return rows;
  const held = _pgPages[view.body] || (_pgPages[view.body] = { page: 1, scope: "" });
  // Another filter, search, sort or chip starts again from the first page; a row saved does not.
  const scope = JSON.stringify([view.scope || "", table ? [table.state.sort, $(table.search).value,
    Object.entries(table.state.filters).map(([key, values]) => [key, [...values]])] : ""]);
  if (scope !== held.scope) Object.assign(held, { page: 1, scope });
  held.page = Math.min(held.page, Math.max(1, Math.ceil(rows.length / view.size)));
  const body = $(view.body);
  let bar = body.nextElementSibling;
  if (!bar || !bar.classList.contains("pg-pager")) {
    bar = document.createElement("div");
    body.insertAdjacentElement("afterend", bar);
  }
  pgPager(bar, { page: held.page, size: view.size, total: rows.length, noun: view.noun, go: page => {
    held.page = page;
    if (table) table.render(); else pgRender(view);
    pgTop(body);
  } });
  return rows.slice((held.page - 1) * view.size, held.page * view.size);
}

// The page turner, the one of the app.  spec: { page, size, total, noun, go(page), sizes, resize(size), short }
// short is the two arrows alone, for above a table. Nothing is drawn when there is one page, unless its size can be set.
function pgPager(box, spec) {
  if (!box) return;
  if (!_pgPagers.has(box)) {
    box.addEventListener("click", event => {
      const hit = event.target.closest("[data-go]");
      if (hit && !hit.disabled) _pgPagers.get(box).go(Number(hit.dataset.go));
    });
    box.addEventListener("change", event => { if (event.target.matches("[data-size]")) _pgPagers.get(box).resize(Number(event.target.value)); });
  }
  _pgPagers.set(box, spec);
  box.classList.add("pg-pager");
  const pages = Math.max(1, Math.ceil(spec.total / spec.size)), page = spec.page, sizes = spec.short ? null : spec.sizes;
  const go = (to, text, label, off) => `<button type="button" class="btn secondary sm" data-go="${to}" aria-label="${label}"${off ? " disabled" : ""}>${text}</button>`;
  const at = `<span>Page <b>${pgNum(page)}</b> of <b>${pgNum(pages)}</b></span>`;
  if (pages < 2 && !(sizes && spec.total > sizes[0])) { box.innerHTML = ""; return; }
  if (spec.short) { box.innerHTML = go(page - 1, "‹", "Previous page", page <= 1) + at + go(page + 1, "›", "Next page", page >= pages); return; }
  box.innerHTML = go(1, "« First", "First page", page <= 1) + go(page - 1, "‹ Previous", "Previous page", page <= 1) + at
    + go(page + 1, "Next ›", "Next page", page >= pages) + go(pages, "Last »", "Last page", page >= pages)
    + (sizes ? `<label>${pgEsc(spec.noun || "Rows")} a page <select data-size>${sizes.map(size => `<option${size === spec.size ? " selected" : ""}>${size}</option>`).join("")}</select></label>` : "");
}

// A new page is read from its first row.
function pgTop(body) {
  if (!body) return;
  body.scrollTop = 0;
  if (body.getBoundingClientRect().top < 0) body.scrollIntoView({ block: "start" });
}

// ── Totals ───────────────────────────────────────────────────────────────────

// The foot line of the money and count columns. A column opts in with foot.
function pgTotals(view, rows) {
  if (!rows.length) { $(view.foot).innerHTML = ""; return; }
  const cols = view.columns;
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
    + cols.map((col, at) => (at || col.foot ? cell(col) : "<td><b>Total</b></td>")).join("")
    + (view.acts ? "<td></td>" : "") + "</tr>";
}

// ── Waiting ──────────────────────────────────────────────────────────────────

// The taxi that drives while something is read, with what it is reading. Every wait of the app is this one.
const PG_CAB = '<svg class="mis-cab" viewBox="0 0 56 28" aria-hidden="true"><rect x="23" y="0.5" width="10" height="4" rx="1.2" fill="#1f2937"/><path d="M3 20.5v-5.2c0-1.4.9-2.3 2.3-2.6l7.4-1.5 5.2-6c.8-.9 1.8-1.4 3-1.4h13.6c1.3 0 2.4.5 3.2 1.5l4.9 6.1 7.6 1.7c1.7.4 2.8 1.6 2.8 3.3v4.1c0 1-.6 1.5-1.5 1.5h-47c-.9 0-1.5-.6-1.5-1.5z" fill="#f5b301"/><path d="M19.6 6.3h7.2v5.2H15.2z M29.6 6.3h5.3l4.2 5.2h-9.5z" fill="#fff" opacity=".92"/><rect x="3" y="15.6" width="50" height="2.2" fill="#1f2937" opacity=".85"/><circle cx="15" cy="22" r="4.6" fill="#1f2937"/><circle cx="15" cy="22" r="1.7" fill="#e5e7eb"/><circle cx="42" cy="22" r="4.6" fill="#1f2937"/><circle cx="42" cy="22" r="1.7" fill="#e5e7eb"/></svg>';
function pgTaxi(text = "Getting the data…") { return `<div class="taxi" role="status"><div class="mis-road">${PG_CAB}</div><span>${pgEsc(text)}</span></div>`; }

// ── A small table to read ────────────────────────────────────────────────────

// The HTML of a table a page only shows: no filters, no actions, no phone cards. The same columns as pgRender's.
//   { columns, rows, empty, rowClass(row), cls }
function pgMini({ columns, rows, empty, rowClass, cls = "data-table" }) {
  return `<table class="${cls}"><thead><tr>${columns.map(col => `<th${col.number ? ' class="num"' : ""}>${col.head || pgEsc(col.name)}</th>`).join("")}</tr></thead><tbody>`
    + (rows.map(row => `<tr${rowClass && rowClass(row) ? ` class="${rowClass(row)}"` : ""}>${columns.map(col => pgTd(col, row)).join("")}</tr>`).join("")
      || `<tr><td colspan="${columns.length}" class="hr-empty">${pgEsc(empty)}</td></tr>`) + "</tbody></table>";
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
