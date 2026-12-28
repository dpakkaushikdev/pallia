// Invoice History: the generated invoices, their download, signing state and removal. Moved out of index.html on 24 Dec 2026 (Q-4).
// Declares only: $ and $$ are declared in index.html after every <script src>, so nothing here may run at load.

// ── EEE-Taxi cost centres (Masters page) ──────────────────────────
// EEE-Taxi invoice history
let _historyInvoices = [];
let _historyPage = 1;
let _historyPages = 1;
let _historySelected = new Set();
let _historyBusy = false;
let _historyAsked = null;   // the dates and client last asked for: what every page of the list is of

function historySelectionUpdate() {
  const count = _historySelected.size;
  $("#histSelectedCount").textContent = `${count} selected`;
  $("#histSelectAll").checked = count > 0 && count === _historyInvoices.length;
  $("#histSelectAll").indeterminate = count > 0 && count < _historyInvoices.length;
  $("#histDownloadSelected").disabled = _historyBusy || !count || _historyInvoices.some(i => _historySelected.has(i.id) && i.status !== "done");
  $("#histDeleteSelected").classList.toggle("hidden", !eeeCan("billing.history", "d"));
  $("#histDeleteSelected").disabled = _historyBusy || !count;
}
function historySelect(id, checked) {
  if (checked instanceof Element) checked = checked.checked;
  if (checked) _historySelected.add(id); else _historySelected.delete(id);
  historySelectionUpdate();
}
function historySelectAll(checked) {
  _historySelected = new Set(checked ? _historyInvoices.map(i => i.id) : []);
  document.querySelectorAll(".hist-select").forEach(el => el.checked = checked);
  historySelectionUpdate();
}
async function historyDownloadSelected() {
  const ids = [..._historySelected];
  if (!ids.length || _historyBusy) return;
  _historyBusy = true; historySelectionUpdate();
  try {
    const response = await waitFetch("Getting the invoices…", "/api/eee-taxi/tally/history/download", {method:"POST", headers:{Authorization:`Bearer ${authToken}`, "Content-Type":"application/json"}, body:JSON.stringify({invoice_ids:ids})});
    if (!response.ok) { const error = await response.json(); throw new Error(error.detail || "Download failed"); }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement("a"); link.href = url; link.download = "selected_invoices.zip"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch(e) { historyShowMsg(e.message, false); }
  finally { _historyBusy = false; historySelectionUpdate(); }
}
async function historyDeleteSelected() {
  const ids = [..._historySelected];
  if (!eeeCan("billing.history", "d") || !ids.length || _historyBusy) return;
  if (!await ask(`Delete ${ids.length} selected invoice records and saved PDFs? This cannot be undone and does not delete vouchers in Tally.`,
      { title: "Delete invoice records", okText: "Delete", danger: true })) return;
  _historyBusy = true; historySelectionUpdate();
  let deleted = 0;
  try {
    for (const id of ids) { await api(`/api/eee-taxi/tally/invoices/${encodeURIComponent(id)}`, {method:"DELETE"}); deleted++; }
    if (deleted === _historyInvoices.length && _historyPage > 1) _historyPage--;
    await historyLoad(); historyShowMsg(`Deleted ${deleted} invoice records.`, true);
  } catch(e) { await historyLoad(); historyShowMsg(`Deleted ${deleted} records. ${e.message}`, false); }
  finally { _historyBusy = false; historySelectionUpdate(); }
}

function historyShowMsg(text, ok, retry = null) { appSay(text, { tone: ok ? "ok" : "err", action: retry ? { label: "Retry", fn: retry } : null }); }

function historyMoney(value) { return fmtMoney(value, { places: 2, exact: true, symbol: "" }); }

function historyRender() {
  const statusLabels = { pending: "Pending", generating: "Generating", awaiting_signature: "Awaiting signature", done: "Signed / complete", failed: "Failed" };
  const rows = _historyInvoices.map(i => `<tr>
    <td><input type="checkbox" class="hist-select" aria-label="Select invoice ${rcEsc(i.invoice_no || i.id)}" ${onAttr("historySelect", i.id)} data-on="change" data-el></td>
    <td>${i.created_at ? rcEsc(new Date(i.created_at).toLocaleString("en-IN")) : "—"}</td>
    <td>${rcEsc((i.client_profile || "pwc").toUpperCase())}</td>
    <td class="inv">${rcEsc(i.invoice_no || "Not assigned")}</td>
    <td>${i.invoice_date ? rcEsc(new Date(i.invoice_date + "T00:00:00").toLocaleDateString("en-IN")) : "—"}</td>
    <td>${rcEsc(i.route_no || "—")}${i.guest_name ? `<div class="meta">${rcEsc(i.guest_name)}</div>` : ""}</td>
    <td>${rcEsc(i.entity_name || "—")}</td>
    <td class="inv">${rcEsc(i.car_no || "—")}</td>
    <td>${i.booking_type === "rental" ? "Rental" : i.booking_type === "p2p" ? "Point to point" : "—"}</td>
    <td class="num">${historyMoney(i.total)}</td>
    <td>${rcEsc(statusLabels[i.status] || i.status || "Unknown")}${i.error_message ? `<div class="tx-problem">${rcEsc(i.error_message)}</div>` : ""}</td>
    <td>${rcEsc(i.created_by || "—")}</td>
    <td>${i.exported_at ? `Exported ${rcEsc(new Date(i.exported_at).toLocaleString("en-IN"))}` : "Not exported"}</td>
    <td>${i.status === "done" ? `<button class="btn secondary sm" ${onAttr("downloadWithAuth", `/api/eee-taxi/batch/${encodeURIComponent(i.batch_id)}/invoice/${encodeURIComponent(i.id)}/download`, i.invoice_no || "invoice.pdf")}>Download</button>` : "—"}</td>
    ${eeeCan("billing.history", "d") ? `<td><button class="btn secondary sm" ${onAttr("historyDelete", i.id)}>Delete</button></td>` : ""}
  </tr>`).join("");
  $("#histAdminHead").classList.toggle("hidden", !eeeCan("billing.history", "d"));
  $("#histTable tbody").innerHTML = rows;
  $("#histTable").classList.toggle("hidden", !_historyInvoices.length);
  $("#histEmpty").classList.toggle("hidden", _historyInvoices.length > 0);
  $("#histSummary").textContent = `${_historyInvoices.length} invoice record${_historyInvoices.length === 1 ? "" : "s"} on this page`;
  $("#histPageLabel").textContent = `Page ${_historyPage} of ${_historyPages}`;
  $("#histPrev").disabled = _historyPage <= 1;
  $("#histNext").disabled = _historyPage >= _historyPages;
  $("#histPager").classList.toggle("hidden", _historyPages <= 1);
  historySelectionUpdate();
}

function historyBand() {
  pgBand("#histBand", { boxes: ["#histFrom", "#histTo"], label: "Invoices made", quick: ["all", "today", "month", "last"], blank: true, load: () => historyLoad(true),
    shown: () => _historyAsked && [_historyAsked.from, _historyAsked.to], also: () => (_historyAsked ? _historyAsked.client.toUpperCase() : ""),
    waiting: () => (_historyAsked.client !== $("#histClient").value ? "the client" : "") });
}

async function historyLoad(resetPage = false) {
  if (!$("#histClient")) return;
  historyBand();
  if (resetPage) _historyPage = 1;
  const asked = resetPage || !_historyAsked ? { client: $("#histClient").value, from: $("#histFrom").value, to: $("#histTo").value } : _historyAsked;
  const turn = pgBandStart("#histBand");
  _historySelected.clear();
  historyShowMsg("");
  $("#histSummary").textContent = "Loading…";
  const params = new URLSearchParams();
  if (asked.client) params.set("client_profile", asked.client);
  if (asked.from) params.set("created_from", asked.from);
  if (asked.to) params.set("created_to", asked.to);
  params.set("page", String(_historyPage));
  try {
    const data = await api(`/api/eee-taxi/tally/history?${params}`);
    if (!pgBandLast("#histBand", turn)) return;
    _historyAsked = asked;
    _historyInvoices = data.invoices || [];
    _historyPages = data.pages || 1;
    historyRender();
  } catch (e) {
    _historyInvoices = [];
    historyRender();
    historyShowMsg("Could not load the invoice history: " + e.message, false, () => historyLoad(resetPage));
  } finally { pgBandEnd("#histBand", turn); }
}

function historyPage(delta) {
  const next = _historyPage + delta;
  if (next < 1 || next > _historyPages) return;
  _historyPage = next;
  historyLoad();
}

async function historyDelete(id) {
  const item = _historyInvoices.find(i => i.id === id);
  if (!item) return;
  const tallyNote = item.exported_at ? " This app cannot delete a voucher already imported into Tally." : "";
  if (!await ask(`Delete ${item.invoice_no || "this invoice record"}? Its saved PDF and app record will be deleted. This cannot be undone.${tallyNote}`,
      { title: "Delete invoice record", okText: "Delete", danger: true })) return;
  try {
    await api(`/api/eee-taxi/tally/invoices/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (_historyInvoices.length === 1 && _historyPage > 1) _historyPage--;
    await historyLoad();
    historyShowMsg(`Deleted ${item.invoice_no || "invoice record"}.`, true);
  } catch (e) {
    historyShowMsg("Could not delete invoice: " + e.message, false);
  }
}
