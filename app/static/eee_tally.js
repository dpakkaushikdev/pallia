// Tally export of the EEE-Taxi invoices. Moved out of index.html on 24 Dec 2026 (Q-4).
// Declares only: $ and $$ are declared in index.html after every <script src>, so nothing here may run at load.

// ── EEE-Taxi Tally export ─────────────────────────────────────────
let _tx = { items: [] };

function txShowMsg(text, ok, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }
function txMoney(v) { return fmtMoney(v, { places: 2, exact: true, symbol: "" }); }

function txStatus(i) {
  if (i.problem) return `<span class="tx-problem">${rcEsc(i.problem)}</span>`;
  if (i.exported_at) return `<span class="tx-done">Exported ${rcEsc(new Date(i.exported_at).toLocaleString("en-IN"))}</span>`;
  return `<span class="meta">Ready</span>`;
}

function txGroups() {
  const groups = new Map();
  for (const item of _tx.items) {
    if (!groups.has(item.batch_id)) groups.set(item.batch_id, []);
    groups.get(item.batch_id).push(item);
  }
  return [...groups.entries()].map(([id, items]) => ({ id, items: items.sort((a, b) => (a.invoice_no || "").localeCompare(b.invoice_no || "")) }));
}

function txRender() {
  const groups = txGroups();
  const rows = groups.map(({id, items}) => {
    const blocked = items.some(i => i.problem);
    const exported = items.every(i => i.exported_at);
    const first = items[0].invoice_no;
    const last = items[items.length - 1].invoice_no;
    const range = first === last ? first : `${first} - ${last}`;
    const total = items.reduce((sum, i) => sum + Number(i.total || 0), 0);
    const errors = [...new Set(items.filter(i => i.problem).map(i => i.problem))];
    const status = blocked ? `<span class="tx-problem">${rcEsc(errors.join("; "))}</span>` :
      exported ? `<span class="tx-done">Exported before</span>` : `<span class="meta">Ready</span>`;
    const date = items[0].invoice_date;
    const client = (items[0].client_profile || "pwc").toUpperCase();
    const creator = items[0].created_by || "-";
    return `<tr class="${blocked ? "blocked" : ""}">
      <td><input type="checkbox" data-batch="${rcEsc(id)}" ${blocked ? "disabled" : "checked"} onchange="txUpdate()" aria-label="Select batch ${rcEsc(range)}"></td>
      <td class="inv">${rcEsc(range)}</td>
      <td>${date ? rcEsc(new Date(date).toLocaleDateString("en-IN")) : "-"}</td>
      <td>${rcEsc(client)}</td>
      <td>${items.length}</td>
      <td class="num">${txMoney(total)}</td>
      <td>${rcEsc(creator)}</td><td>${status}</td>
    </tr>`;
  }).join("");
  $("#txTable tbody").innerHTML = rows;
  $("#txTable").classList.toggle("hidden", !groups.length);
  $("#txEmpty").classList.toggle("hidden", groups.length > 0);
  txUpdate();
}

function txSelected() {
  const batches = new Set([...$$("#txTable tbody input:checked")].map(c => c.dataset.batch));
  return _tx.items.filter(i => batches.has(i.batch_id));
}

function txUpdate() {
  const sel = txSelected();
  const groups = txGroups();
  const selectedGroups = new Set(sel.map(i => i.batch_id)).size;
  const total = sel.reduce((s, i) => s + Number(i.total || 0), 0);
  const blocked = _tx.items.filter(i => i.problem).length;
  const reexport = sel.filter(i => i.exported_at).length;
  let text = `${selectedGroups} of ${groups.length} batch${groups.length === 1 ? "" : "es"} selected (${sel.length} invoices) | INR ${txMoney(total)}`;
  if (blocked) text += ` | ${blocked} invoices need fixing first`;
  if (reexport) text += ` | ${reexport} already exported before`;
  $("#txSummary").textContent = text;
  $("#txDownload").disabled = sel.length === 0;
  const boxes = [...$$("#txTable tbody input:not(:disabled)")];
  $("#txAll").checked = boxes.length > 0 && boxes.every(b => b.checked);
}

function txToggleAll(on) {
  $$("#txTable tbody input:not(:disabled)").forEach(b => { b.checked = on; });
  txUpdate();
}

function txChosen() { return { client: $("#txClient").value, exported: $("#txIncludeExported").checked, from: $("#txFrom").value, to: $("#txTo").value }; }
async function txLoad() {
  txShowMsg("");
  pgBand("#txBand", { boxes: ["#txFrom", "#txTo"], label: "Invoice dates", quick: ["all", "month", "last"], blank: true, future: true, load: txLoad,
    shown: () => _tx.asked && [_tx.asked.from, _tx.asked.to], also: () => (_tx.asked ? _tx.asked.client.toUpperCase() + (_tx.asked.exported ? " · already exported too" : "") : ""),
    waiting: () => { const now = txChosen(); return now.client !== _tx.asked.client || now.exported !== _tx.asked.exported ? "the client or the exported ones" : ""; } });
  const asked = txChosen(), turn = pgBandStart("#txBand");
  const params = new URLSearchParams();
  params.set("client_profile", asked.client);
  if (asked.from) params.set("date_from", asked.from);
  if (asked.to) params.set("date_to", asked.to);
  if (asked.exported) params.set("include_exported", "true");
  $("#txSummary").textContent = "Loading…";
  try {
    const data = await api(`/api/eee-taxi/tally/preview?${params}`);
    if (!pgBandLast("#txBand", turn)) return;
    Object.assign(_tx, { items: data.invoices, asked });
    txRender();
  } catch (e) {
    _tx.items = [];
    txRender();
    txShowMsg("Could not load the invoices: " + e.message, false, () => txLoad());
  } finally { pgBandEnd("#txBand", turn); }
}

async function txExport() {
  const sel = txSelected();
  if (!sel.length) return;
  const again = sel.filter(i => i.exported_at);
  if (again.length && !await ask(`${again.length} of these were exported before. Tally will reject them if they are already in Tally ` +
      `("Prevent duplicates"). Download anyway?`, { title: "Exported before", okText: "Download anyway", danger: true })) return;
  const btn = $("#txDownload");
  btn.disabled = true;
  try {
    const res = await waitFetch("Making the Tally file…", "/api/eee-taxi/tally/export", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${authToken}` },
      body: JSON.stringify({ invoice_ids: sel.map(i => i.id) }),
    });
    if (res.status === 401) { logout(); return; }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || res.statusText);
    }
    const name = (res.headers.get("content-disposition") || "").match(/filename="([^"]+)"/);
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: name ? name[1] : "tally.xml" });
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    await txLoad();
    txShowMsg(`Downloaded ${sel.length} invoice${sel.length === 1 ? "" : "s"}. In Tally: Gateway of Tally → Import → Transactions → choose this file.`, true);
  } catch (e) {
    txShowMsg("Export failed: " + e.message, false);
  } finally {
    btn.disabled = txSelected().length === 0;
  }
}
