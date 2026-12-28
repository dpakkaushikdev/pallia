// EEE-Taxi -> Masters -> Expense master (the user, 28 Dec 2026): the sub-categories an expense can be for, under
// their category, Operational Expense or Branch Expense; the same name may stand under both (app/services/eee_taxi_expense_master.py). The Expense Book's form offers the
// ones switched on, and can add one through emForm. Prefix em.
const EM_API = "/api/eee-taxi/expense-master";
const EM_PAGE = "masters.expenses";
const _em = { page: null, chip: "all" };
const EM_COLUMNS = [
  { key: "heading", name: "Category", card: "meta", cell: h => esc(emHeading(h.heading)) },
  { key: "name", name: "Sub-category", card: "main", cell: h => `<b>${esc(h.name)}</b>` },
  { key: "used", name: "Expenses under it", number: true, card: "side", cell: h => fmtNum(h.used), cardCell: h => (h.used ? `${fmtNum(h.used)} expense${h.used === 1 ? "" : "s"}` : "not used yet") },
  { key: "on", name: "Offered on the form", cell: h => (h.active ? "Yes" : "Switched off"), card: "line", cardCell: h => (h.active ? "" : "Switched off") },
];

function emHeading(key) { return ((_em.page ? _em.page.headings : []).find(h => h.key === key) || {}).name || ""; }
function emCan(act) { return eeeCan(EM_PAGE, act); }
function emSay(text, ok = false, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

async function emInit() {
  try { _em.page = await api(EM_API); }
  catch (error) { emSay("Could not load the expense master: " + error.message, false, () => emInit()); return; }
  emRender();
}
function emChip(chip) { _em.chip = chip; emRender(); }
function emRender() {
  if (!_em.page) return;
  const all = _em.page.heads, on = all.filter(h => h.active), q = $("#emSearch").value.trim().toLowerCase();
  const shown = all.filter(h => (_em.chip === "all" || (_em.chip === "off" ? !h.active : h.heading === _em.chip)) && (!q || h.name.toLowerCase().includes(q)));
  $("#emSub").textContent = `${on.length} sub-categories offered`;
  $("#emAdd").classList.toggle("hidden", !emCan("a"));
  pgChips("#emChips", [{ key: "all", label: "All", count: all.length }, ..._em.page.headings.map(h => ({ key: h.key, label: h.name, count: all.filter(x => x.heading === h.key).length })),
    ...(all.length > on.length ? [{ key: "off", label: "Switched off", count: all.length - on.length }] : [])], _em.chip, emChip);
  pgRender({ columns: EM_COLUMNS, head: "#emHead", body: "#emBody", table: "#emRows", list: "#emList", count: "#emCount", noun: "sub-categories",
    rows: () => shown, total: () => all.length, key: h => h.id, empty: "No sub-category matches.", rowClass: h => (h.active ? "" : "meta"),
    acts: isSuper() ? emActs : null });
}
// Changing what is kept is the super admin's; adding one is the Add tick.
function emActs(h) {
  return [pgAct("Edit", onAttr("emForm", h.id), "", h.name), pgAct(h.active ? "Switch off" : "Switch on", onAttr("emSwitch", h.id), "", h.name),
    !h.used && pgAct("Delete", onAttr("emDelete", h.id), "del", h.name)].filter(Boolean).join(" ");
}
function emSend(method, id, body) {
  return api(id ? `${EM_API}/${encodeURIComponent(id)}` : EM_API, { method, ...(body ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}) });
}
// Add (no id) or change one. then(category, name) is told what was added: the Expense Book's form puts it in its own list.
// under: the category already picked there.
async function emForm(id = "", then = null, under = "") {
  if (!_em.page) { try { _em.page = await api(EM_API); } catch (error) { emSay("Could not load the expense master: " + error.message); return; } }
  const head = _em.page.heads.find(h => h.id === id);
  rcModal({
    title: head ? "Edit sub-category" : "Add sub-category", okText: head ? "Save" : "Add",
    sub: head && head.used ? `A new name or category is carried to the ${fmtNum(head.used)} expense${head.used === 1 ? "" : "s"} under it.` : "",
    bodyHtml: `<label class="field" for="emHeading" style="margin-top:10px">Category *</label>
      <select id="emHeading"><option value="">Choose the category</option>${_em.page.headings.map(h => `<option value="${esc(h.key)}"${(head ? head.heading : under) === h.key ? " selected" : ""}>${esc(h.name)}</option>`).join("")}</select>
      <label class="field" for="emName" style="margin-top:10px">Sub-category *</label>
      <input type="text" id="emName" maxlength="60" value="${esc(head ? head.name : "")}" autocomplete="off">`,
    onOk: async () => {
      const body = { heading: $("#emHeading").value, name: $("#emName").value.trim(), active: head ? head.active : true };
      if (!body.heading) throw new Error("Choose the category.");
      if (!body.name) throw new Error("Type the name of the sub-category.");
      _em.page = await emSend(head ? "PUT" : "POST", id, body);
      emRender();
      emSay(head ? `${body.name} saved.` : `${body.name} added under ${emHeading(body.heading)}.`, true);
      if (then) then(body.heading, body.name.replace(/\s+/g, " "));
    },
  });
}
async function emSwitch(id) {
  const head = _em.page.heads.find(h => h.id === id);
  try { _em.page = await emSend("PUT", id, { heading: head.heading, name: head.name, active: !head.active }); }
  catch (error) { emSay(error.message); return; }
  emRender();
  emSay(`${head.name} is switched ${head.active ? "off: it is no longer offered" : "on"}.`, true);
}
function emDelete(id) {
  const head = _em.page.heads.find(h => h.id === id);
  mstConfirmDelete(`Delete ${head.name}?`, async () => { _em.page = await emSend("DELETE", id); emRender(); emSay(`${head.name} deleted.`, true); });
}
