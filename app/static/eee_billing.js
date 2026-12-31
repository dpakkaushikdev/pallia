// EEE-Taxi Billing: the invoice run (upload, calculate, review, generate), the USB signing through the local helper,
// the fare check and the downloads. Moved out of index.html on 24 Dec 2026 (Q-4).
// Declares only: $ and $$ are declared in index.html after every <script src>, so nothing here may run at load.

let _eetBatchId   = null;
let _eetPollTimer    = null;
let _eetCsvFile      = null;   // original File object, re-sent to /batch
let _eetCalcCsvBlob  = null;   // calculated CSV blob for download
let _eetCalcFilename = "calculated.csv";
let _eetProfile = "pwc";
let _eetPreviewAsk = 0;        // which reading of the review is the latest

function eetTogglePinField() {
  refreshDscTokens("eetPin");
  const isDummy = document.getElementById("eetSignModeDummy").checked;
  document.getElementById("eetPinGroup").style.display = isDummy ? "none" : "";
}

// Sign-out ends the run in this tab: the poll would otherwise go on for as long as the tab lives, and the next
// person to sign in here would drive the batch on with the PIN the last one typed.
function eetSignedOut() {
  clearInterval(_eetPollTimer);
  _eetPollTimer = null;
  eetResetSignState();
  _eetBatchId = null;
}

function eetReset() {
  clearInterval(_eetPollTimer);
  _eetPollTimer = null;
  eetResetSignState();
  _eetBatchId      = null;
  _eetCsvFile      = null;
  _eetCalcCsvBlob  = null;
  _eetCalcFilename = "calculated.csv";
  document.getElementById("eetCsvFile").value = "";
  document.getElementById("eetModifiedCsvFile").value = "";
  document.getElementById("eetPhase1Error").textContent = "";
  document.getElementById("eetPhase1").style.display = "";
  document.getElementById("eetPhase2").style.display = "none";
  document.getElementById("eetInvoiceList").innerHTML = "";
  document.getElementById("eetBatchMeta").style.display = "none";
  document.getElementById("eetFareCheck").innerHTML = "";
  _eetFareIssues = [];
  _eetReviewRows = [];
  _eetExcluded = new Set();
  document.getElementById("eetReview").innerHTML = "";
  eetUpdateReviewTotals();
  ["eetDownloadAllBtn","eetDownloadDocumentsBtn","eetDownloadDocumentsOnlyBtn"].forEach(id => {
    document.getElementById(id).style.display = "none";
  });
}

function eetDownloadCalcCsv() {
  if (!_eetCalcCsvBlob) return;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(_eetCalcCsvBlob);
  a.download = _eetCalcFilename;
  a.click();
  URL.revokeObjectURL(a.href);
}

function eetUploadAndCalculate() {
  const fileInput = document.getElementById("eetCsvFile");
  const errEl     = document.getElementById("eetPhase1Error");
  if (!fileInput.files.length) { errEl.textContent = "Please select a CSV file."; return; }

  errEl.textContent = "";
  const btn = document.querySelector("#eetPhase1 .btn");
  btn.disabled    = true;
  btn.textContent = "Calculating...";

  const fd = new FormData();
  fd.append("csv_file", fileInput.files[0]);

  fetch("/api/eee-taxi/calculate", { method: "POST", body: fd, headers: authHeaders() })
    .then(res => {
      btn.disabled    = false;
      btn.textContent = "Upload & Calculate";
      if (!res.ok) {
        return res.text().then(t => {
          try { const e = JSON.parse(t); errEl.textContent = e.detail || "Error calculating fares."; }
          catch { errEl.textContent = `Server error (${res.status}) — check server logs for details.`; }
        });
      }

      const total  = res.headers.get("X-Total-Count")  || "?";
      const p2p    = res.headers.get("X-P2P-Count")    || "0";
      const rental = res.headers.get("X-Rental-Count") || "0";
      _eetProfile = res.headers.get("X-Client-Profile") || "pwc";
      const cd     = res.headers.get("Content-Disposition") || "";
      _eetCalcFilename = cd.match(/filename="([^"]+)"/)?.[1] || "calculated.csv";
      _eetCsvFile = fileInput.files[0];

      return res.blob().then(blob => {
        _eetCalcCsvBlob = blob;
        const summary = document.getElementById("eetCalcSummary");
        summary.innerHTML =
          `<span style="color:#22c55e;font-weight:600;">Fares calculated — ${total} rows</span><br>` +
          `P2P: <b>${p2p}</b> &nbsp;|&nbsp; Rental: <b>${rental}</b><br>` +
          `Download the CSV to verify figures. Edit <b>Calc_Trip_Fare</b> if needed,<br>` +
          `then re-upload below — or proceed directly without changes.`;
        document.getElementById("eetPhase1").style.display = "none";
        document.getElementById("eetPhase2").style.display = "";
        eetRunFareCheck(_eetCsvFile);
        _eetExcluded = new Set();
        eetLoadPreview();
      });
    })
    .catch(e => {
      btn.disabled    = false;
      btn.textContent = "Upload & Calculate";
      errEl.textContent = "Error: " + e;
    });
}

async function eetProceed() {
  if (!_eetCsvFile) { appSay("Please go back and upload a CSV first.", { tone: "err" }); return; }

  const reviewInput = document.getElementById("eetModifiedCsvFile");
  const invDate     = document.getElementById("eetInvDate").value;
  const suffix      = document.getElementById("eetStartSuffix").value;
  const signMode    = document.querySelector('input[name="eetSignMode"]:checked').value;
  const pin         = document.getElementById("eetPin").value;

  if (!invDate)               { appSay("Please select an invoice date.", { tone: "err" }); return; }
  const startSuffix = Number(suffix);
  if (!suffix || !Number.isInteger(startSuffix) || startSuffix < 1 || startSuffix > 9999) {
    appSay("Please enter a starting invoice suffix from 1 to 9999.", { tone: "err" }); return;
  }
  if (signMode === "usb" && !pin) { appSay("Please enter the DSC PIN for USB signing.", { tone: "err" }); return; }

  let tokenSerial = "";
  if (signMode === "usb") {
    try { tokenSerial = selectedDsc("eetPin"); }
    catch (error) { appSay(error.message, { tone: "err" }); return; }
  }
  const kept = eetKeptRows();
  if (!_eetReviewRows.length) { appSay("The trip check has not loaded yet. Wait a moment and try again.", { tone: "err" }); return; }
  if (!kept.length) { appSay("Every trip is removed. Undo at least one.", { tone: "err" }); return; }
  if (startSuffix + kept.length - 1 > 9999) { appSay("The invoice range cannot go above suffix 9999.", { tone: "err" }); return; }
  const firstNo = eetInvoiceNo(startSuffix), lastNo = eetInvoiceNo(startSuffix + kept.length - 1);
  const removedNote = _eetExcluded.size ? ` ${_eetExcluded.size} removed trip(s) will not be invoiced.` : "";
  if (!await ask(`Generate ${kept.length} invoice(s), numbered ${firstNo} to ${lastNo}?${removedNote}`,
      { title: "Generate invoices", okText: "Generate", danger: false })) return;

  // USB signing runs in this browser through the local helper, so make sure
  // it is reachable before the server starts generating anything.
  if (signMode === "usb" && !(await eetCheckHelper())) return;

  clearInterval(_eetPollTimer);
  _eetBatchId = null;
  eetResetSignState();
  _eetPin = signMode === "usb" ? pin : "";
  _eetTokenSerial = tokenSerial;
  document.getElementById("eetInvoiceList").innerHTML = "";
  ["eetDownloadAllBtn","eetDownloadDocumentsBtn","eetDownloadDocumentsOnlyBtn"].forEach(id => {
    document.getElementById(id).style.display = "none";
  });
  document.getElementById("eetBatchSummary").textContent = "Submitting batch...";
  document.getElementById("eetBatchMeta").style.display = "none";

  const fd = new FormData();
  fd.append("csv_file",     _eetCsvFile);
  fd.append("invoice_date", invDate);
  fd.append("start_suffix", suffix);
  fd.append("sign_mode",    signMode);
  if (reviewInput && reviewInput.files.length) {
    fd.append("calc_csv", reviewInput.files[0]);
  }
  fd.append("use_card_fare_rows", eetChosenCardFareRows());
  fd.append("exclude_rows", [..._eetExcluded].join(","));

  fetch("/api/eee-taxi/batch", { method: "POST", body: fd, headers: authHeaders() })
    .then(r => r.ok ? r.json() : r.json().then(e => Promise.reject(e.detail || "Error")))
    .then(d => {
      _eetBatchId = d.batch_id;
      document.getElementById("eetReview").innerHTML = "";
      const parts = ["Total: " + d.total_rows + " rows"];
      if (d.p2p_count)    parts.push("P2P: " + d.p2p_count);
      if (d.rental_count) parts.push("Rental: " + d.rental_count);
      const meta = document.getElementById("eetBatchMeta");
      meta.style.display = "";
      meta.textContent   = parts.join("  |  ");
      _eetPollTimer = setInterval(eetPollBatch, 2000);
      eetDriveBatch();
    })
    .catch(e => {
      document.getElementById("eetBatchSummary").textContent = "Not started — see the message.";
      appSay("Could not start the batch: " + (e && e.message ? e.message : e), { tone: "err" });
    });
}

function eetPollBatch() {
  if (!_eetBatchId) return;
  fetch("/api/eee-taxi/batch/" + _eetBatchId, { headers: authHeaders() })
    .then(r => r.ok ? r.json() : null)
    .then(d => {
      if (!d) return;
      _eetLastInvoices = d.invoices || [];
      eetRenderSummary(d);
      eetRenderInvoices(d.invoices);
      const stalled = (d.invoices || []).some(i =>
        i.status === "pending" ||
        (i.status === "awaiting_signature" && !_eetSignAttempted.has(i.id)));
      if (stalled && !_eetDriving && !_eetSignHalted) eetDriveBatch();
      const finished = ["completed","partial","failed"].includes(d.status);
      if (finished) {
        clearInterval(_eetPollTimer);
        _eetPollTimer = null;
        if (d.status !== "failed") {
          document.getElementById("eetDownloadAllBtn").style.display = "";
          document.getElementById("eetDownloadDocumentsBtn").style.display = "";
          document.getElementById("eetDownloadDocumentsOnlyBtn").style.display = "";

        }
      }
    })
    .catch(() => {});
}

function eetRenderSummary(d) {
  const label = { pending:"Pending", processing:"Generating invoices...",
    awaiting_signature:"Signing with USB token...",
    completed:"Completed", partial:"Partially done", failed:"Failed" };
  const awaiting = d.awaiting ? ", " + d.awaiting + " to sign" : "";
  document.getElementById("eetBatchSummary").innerHTML =
    "<b>" + (label[d.status] || d.status) + "</b> &mdash; " +
    d.done + " done, " + d.failed + " failed" + awaiting + " of " + d.total_rows + " total";
}

function eetRenderInvoices(invoices) {
  const list = document.getElementById("eetInvoiceList");
  list.innerHTML = "";
  (invoices || []).forEach(inv => {
    const statusColor = { pending:"#888", generating:"#f59e0b", awaiting_signature:"#f59e0b",
      done:"#22c55e", failed:"#ef4444" };
    const color = statusColor[inv.status] || "#888";
    const statusText = inv.id === _eetSignCurrent ? "signing..."
      : inv.status === "awaiting_signature" ? "to sign" : inv.status;
    const typeTag = inv.booking_type
      ? `<span style="font-size:10px;background:${inv.booking_type==='rental'?'#7c3aed':'#0284c7'};
             color:#fff;border-radius:3px;padding:1px 5px;margin-left:6px;vertical-align:middle;">
           ${inv.booking_type.toUpperCase()}
         </span>`
      : "";
    const dlBtn = (inv.status === "done" && inv.has_signed_pdf)
      ? `<button class="btn secondary sm"
           ${onAttr("eetDownloadOne", inv.id)} style="font-size:11px;padding:3px 10px;">
           Download
         </button>`
      : "";
    const errHtml = inv.error_message
      ? `<div style="font-size:11px;color:#ef4444;margin-top:3px;
                     white-space:nowrap;overflow:hidden;text-overflow:ellipsis;"
              title="${rcEsc(inv.error_message)}">
           ${rcEsc(inv.error_message)}
         </div>`
      : "";
    const card = document.createElement("div");
    card.style.cssText =
      "background:var(--surface2);border-radius:8px;padding:10px 14px;" +
      "border-left:3px solid " + color + ";display:flex;justify-content:space-between;" +
      "align-items:center;gap:10px;";
    card.innerHTML =
      `<div style="min-width:0;flex:1;">
         <div style="font-size:13px;font-weight:600;color:var(--text);">
           ${rcEsc(inv.invoice_no || ("Row " + inv.row_index))}${typeTag}
         </div>
         <div style="font-size:11px;color:var(--text-dim);white-space:nowrap;
                     overflow:hidden;text-overflow:ellipsis;">
           ${inv.route_no ? rcEsc(inv.route_no) + " · " : ""}${rcEsc(inv.entity_name || inv.client_gstin || "")}
         </div>
         ${errHtml}
       </div>
       <div style="display:flex;align-items:center;gap:10px;flex-shrink:0;">
         <span style="font-size:11px;color:${color};font-weight:600;text-transform:uppercase;">
           ${statusText}
         </span>
         ${dlBtn}
       </div>`;
    list.appendChild(card);
  });
}

let _eetPin = "";
let _eetTokenSerial = "";
let _eetDriving = false;        // generate/sign driver currently running
let _eetSignHalted = false;     // stopped on wrong PIN / missing token / helper down
let _eetSignCurrent = null;     // invoice id being signed right now
let _eetSignAttempted = new Set();
let _eetLastInvoices = [];

function eetResetSignState() {
  _eetPin = ""; _eetDriving = false; _eetSignHalted = false; _eetSignCurrent = null;
  _eetSignAttempted = new Set(); _eetLastInvoices = [];
  eetSetSignNote("");
}

function eetSetSignNote(html, kind) {
  const el = document.getElementById("eetSignNote");
  if (!el) return;
  if (!html) { el.style.display = "none"; el.innerHTML = ""; return; }
  el.style.display = "";
  el.style.color = kind === "err" ? "#b91c1c" : kind === "ok" ? "#15803d" : "var(--text)";
  el.innerHTML = html;
}

async function eetCheckHelper() {
  try {
    const r = await fetch(`${SIGN_HELPER_URL}/health`, { signal: AbortSignal.timeout(2500) });
    if (!r.ok) throw new Error("not ok");
    const h = await r.json().catch(() => ({}));
    if (!h.supports_sig_box) {
      appSay("PalliaSignHelper.exe on this PC is an older version. Install the latest PalliaSignHelper.exe, then try again.",
             { tone: "err", stay: true });
      return false;
    }
    return true;
  } catch (_) {
    appSay("Signing helper is not running. Start PalliaSignHelper.exe on this PC (it sits in the system tray), "
           + "plug in the DSC token, then click Proceed again.", { tone: "err", stay: true });
    return false;
  }
}

function eetFatalSignError(msg) { const e = new Error(msg); e.fatal = true; return e; }

async function eetSignOne(inv) {
  const base = "/api/eee-taxi/batch/" + _eetBatchId + "/invoice/" + inv.id;
  async function signPdf(pdfB64) {
    let signRes;
    try {
      signRes = await fetch(`${SIGN_HELPER_URL}/sign`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pdf_b64: pdfB64, pin: _eetPin, token_serial: _eetTokenSerial, signing_profile: "eee", sig_box: inv.sig_box || null }),
      });
    } catch (_) {
      throw eetFatalSignError("Signing helper stopped responding. Start PalliaSignHelper.exe and click Retry.");
    }
    if (signRes.status === 409) { const err = await signRes.json(); throw eetFatalSignError(err.detail); }
    if (signRes.status === 401) throw eetFatalSignError("Incorrect DSC PIN. Correct the PIN above and click Retry.");
    if (signRes.status === 503) throw eetFatalSignError("USB token not found. Plug in the DSC pendrive and click Retry.");
    if (!signRes.ok) {
      const err = await signRes.json().catch(() => ({}));
      throw new Error(err.detail || "Signing failed.");
    }
    const { signed_pdf_b64 } = await signRes.json();
    return Uint8Array.from(atob(signed_pdf_b64), c => c.charCodeAt(0));
  }
  async function fetchUnsigned(query) {
    const res = await fetch(base + "/unsigned" + query, { headers: authHeaders() });
    if (res.status === 401) { logout(); throw eetFatalSignError("Session expired. Log in again."); }
    if (!res.ok) throw new Error("Could not fetch the unsigned PDF from the server.");
    return res;
  }
  const invoiceRes = await fetchUnsigned("?invoice_only=true");
  const hasDocuments = invoiceRes.headers.get("X-Has-Supporting-Documents") === "true";
  const invoiceBytes = await signPdf(_arrayBufferToBase64(await invoiceRes.arrayBuffer()));
  let combinedBytes = invoiceBytes;
  if (hasDocuments) {
    const combinedRes = await fetchUnsigned("");
    combinedBytes = await signPdf(_arrayBufferToBase64(await combinedRes.arrayBuffer()));
  }
  const fd = new FormData();
  fd.append("file", new Blob([combinedBytes], { type: "application/pdf" }), "signed.pdf");
  fd.append("invoice_file", new Blob([invoiceBytes], { type: "application/pdf" }), "invoice_signed.pdf");
  const up = await fetch(base + "/signed", { method: "POST", headers: authHeaders(), body: fd });
  if (!up.ok) {
    const err = await up.json().catch(() => ({}));
    throw new Error(err.detail || "Upload of the signed PDF failed.");
  }
}

// The browser drives the whole batch: generate one invoice, sign it, repeat.
// The server cannot do this on its own, because work started in a background
// thread stops the moment a serverless instance is suspended after a response.
async function eetDriveBatch() {
  if (_eetDriving || !_eetBatchId) return;
  _eetDriving = true;
  const batchId = _eetBatchId;

  try {
    while (_eetBatchId === batchId) {
      const res = await fetch("/api/eee-taxi/batch/" + batchId, { headers: authHeaders() });
      if (!res.ok) break;
      const d = await res.json();
      _eetLastInvoices = d.invoices || [];
      eetRenderSummary(d);
      eetRenderInvoices(d.invoices);

      // 1. Generate anything still pending, one invoice per request.
      if ((d.invoices || []).some(i => i.status === "pending")) {
        if (!_eetSignHalted) {
          eetSetSignNote(`<span class="spinner"></span> Generating invoices &mdash; ` +
                         `${d.done + d.failed + (d.awaiting || 0)} of ${d.total_rows} ready.`);
        }
        const g = await fetch("/api/eee-taxi/batch/" + batchId + "/generate-next",
                              { method: "POST", headers: authHeaders() });
        if (g.status === 401) { logout(); break; }
        if (!g.ok) {
          const err = await g.json().catch(() => ({}));
          eetSetSignNote("Generation failed: " + (err.detail || g.status), "err");
          break;
        }
        continue;
      }

      // 2. Sign the next invoice waiting for the USB token.
      if (d.sign_mode === "usb" && !_eetSignHalted && _eetPin) {
        const next = (d.invoices || []).find(
          i => i.status === "awaiting_signature" && !_eetSignAttempted.has(i.id));
        if (next) {
          eetSetSignNote(`<span class="spinner"></span> Signing with the USB token &mdash; keep it connected.`);
          _eetSignCurrent = next.id;
          eetRenderInvoices(_eetLastInvoices);
          try {
            await eetSignOne(next);
            _eetSignAttempted.add(next.id);
          } catch (e) {
            if (e.fatal) {
              _eetSignHalted = true;
              eetSetSignNote(
                `${e.message}<br>
                 <button class="btn secondary sm" style="margin-top:6px;font-size:11px;padding:3px 10px;"
                         onclick="eetRetrySigning()">Retry signing</button>`, "err");
              break;
            }
            _eetSignAttempted.add(next.id);
            const fd = new FormData();
            fd.append("error", e.message || "Signing failed.");
            await fetch("/api/eee-taxi/batch/" + batchId + "/invoice/" + next.id + "/sign-failed",
                        { method: "POST", headers: authHeaders(), body: fd }).catch(e => console.warn("sign-failed note not sent", e));
          } finally {
            _eetSignCurrent = null;
          }
          continue;
        }
      }

      break;   // nothing left this pass
    }
  } catch (e) {
    eetSetSignNote("Stopped: " + (e.message || e), "err");
  } finally {
    _eetDriving = false;
    if (!_eetSignHalted) eetSetSignNote("");
    if (_eetBatchId === batchId) eetPollBatch();
  }
}

function eetRetrySigning() {
  const pin = document.getElementById("eetPin").value;
  if (pin) _eetPin = pin;
  if (!_eetPin) { appSay("Enter the DSC PIN first.", { tone: "err" }); return; }
  try { _eetTokenSerial = selectedDsc("eetPin"); }
  catch (error) { appSay(error.message, { tone: "err" }); return; }
  _eetSignHalted = false;
  eetSetSignNote(`<span class="spinner"></span> Retrying...`);
  if (!_eetPollTimer) _eetPollTimer = setInterval(eetPollBatch, 2000);
  eetDriveBatch();
}

function eetDownloadOne(invoiceId) {
  if (!_eetBatchId) return;
  downloadWithAuth("/api/eee-taxi/batch/" + _eetBatchId + "/invoice/" + invoiceId + "/download", "invoice.pdf");
}

function eetDownloadAll()    { if (_eetBatchId) downloadWithAuth("/api/eee-taxi/batch/" + _eetBatchId + "/download-all", "eee_taxi_invoices.zip"); }
function eetDownloadDocuments()    { if (_eetBatchId) downloadWithAuth("/api/eee-taxi/batch/" + _eetBatchId + "/download-all?with_documents=true", "eee_taxi_with_documents.zip"); }
function eetDownloadDocumentsOnly() { if (_eetBatchId) downloadWithAuth("/api/eee-taxi/batch/" + _eetBatchId + "/download-documents", "eee_taxi_documents.zip"); }

// Today (India's) as the default invoice date, once, at boot.
function eetInitDate() {
  const el = document.getElementById("eetInvDate");
  if (el && !el.value) el.value = istToday();
}

// ── EEE-Taxi billing: P2P fare check ──────────────────────────────
let _eetFareIssues = [];

async function eetRunFareCheck(file) {
  const box = $("#eetFareCheck");
  _eetFareIssues = [];
  box.innerHTML = "";
  if (_eetProfile === "ey") {
    box.innerHTML = '<div class="extraction-note ok">EY fares are calculated from time and kilometres. Calc_Trip_Fare excludes toll, parking and GST.</div>';
    return;
  }
  const fd = new FormData();
  fd.append("csv_file", file);
  try {
    const data = await api("/api/eee-taxi/fare-check", { method: "POST", body: fd });
    _eetFareIssues = data.issues;
    eetRenderFareCheck(data);
  } catch (e) {
    box.innerHTML = `<div class="extraction-note err" style="white-space:pre-line;display:block;">Fare check failed: ${rcEsc(e.message)}</div>`;
  }
}

function eetRenderFareCheck(data) {
  const box = $("#eetFareCheck");
  if (!data.p2p_count) { box.innerHTML = ""; return; }
  if (!data.issues.length) {
    box.innerHTML = `<div class="extraction-note ok">All ${data.p2p_count} point-to-point fares match the rate card.</div>`;
    return;
  }
  const mism = data.issues.filter(i => i.status === "mismatch").length;
  const noRoute = data.issues.length - mism;
  const rows = data.issues.map(i => `<tr>
      <td>${rcEsc(i.row)}</td><td>${rcEsc(i.date)}</td><td>${rcEsc(i.guest_name)}</td>
      <td>${rcEsc(i.pickup_zone || "–")} → ${rcEsc(i.drop_zone || "–")}</td>
      <td style="text-align:right;">₹${rcEsc(i.csv_fare)}</td>
      <td style="text-align:right;">${i.card_fare ? "₹" + rcEsc(i.card_fare) : "–"}</td>
      <td>${i.status === "mismatch"
        ? `<label style="display:flex;gap:6px;align-items:center;cursor:pointer;"><input type="checkbox" class="eet-card-pick" value="${rcEsc(i.row)}" style="width:auto;"> Use card fare</label>`
        : `<span class="meta">${rcEsc(i.message)}</span>`}</td>
    </tr>`).join("");
  box.innerHTML = `<div class="card" style="border-color:#fde68a;">
      <div class="card-title" style="justify-content:space-between;flex-wrap:wrap;">
        <span>⚠ Fare check — ${data.issues.length} of ${data.p2p_count} point-to-point trips need a look</span>
        ${mism ? `<label style="font-size:13px;font-weight:500;display:flex;gap:6px;align-items:center;cursor:pointer;"><input type="checkbox" id="eetCardPickAll" style="width:auto;"> Use card fare for all ${mism} mismatches</label>` : ""}
      </div>
      <p class="meta" style="margin:-8px 0 12px;">Invoices use the <b>CSV fare</b> unless you tick “Use card fare”. ${noRoute ? `${noRoute} trip(s) match no rate-card route and keep the CSV fare.` : ""}</p>
      <div style="max-height:320px;overflow:auto;">
        <table class="data-table"><thead><tr><th>Row</th><th>Date</th><th>Guest</th><th>Pickup → Drop zone</th><th style="text-align:right;">CSV fare</th><th style="text-align:right;">Card fare</th><th>Bill at</th></tr></thead>
        <tbody>${rows}</tbody></table>
      </div>
    </div>`;
  const all = $("#eetCardPickAll");
  if (all) all.onchange = () => { $$(".eet-card-pick").forEach(c => { c.checked = all.checked; }); eetLoadPreview(); };
  $$(".eet-card-pick").forEach(c => { c.onchange = eetLoadPreview; });
}

// ── EEE-Taxi review: check trips before they get invoice numbers ──────────
// Numbers are given only to the trips kept here, one after another, so a
// removed trip never leaves a gap in the DL/HO series.
let _eetReviewRows = [];
let _eetExcluded = new Set();

function eetFinancialYear(isoDate) {
  const d = isoDate ? new Date(isoDate + "T00:00:00") : new Date();
  const y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1;
  return `${String(y).slice(2)}-${String(y + 1).slice(2)}`;
}
function eetInvoiceNo(n) { return `${_eetProfile === "ey" ? "HR" : "DL"}/HO/${eetFinancialYear($("#eetInvDate").value)}/${String(n).padStart(4, "0")}`; }
function eetKeptRows() { return _eetReviewRows.filter(r => !_eetExcluded.has(r.row_index)); }

async function eetLoadPreview() {
  if (!_eetCsvFile) return;
  const box = $("#eetReview");
  box.innerHTML = `<div class="meta" style="margin-bottom:10px;">Checking trips…</div>`;
  const fd = new FormData();
  fd.append("csv_file", _eetCsvFile);
  const mod = $("#eetModifiedCsvFile");
  if (mod && mod.files.length) fd.append("calc_csv", mod.files[0]);
  fd.append("use_card_fare_rows", eetChosenCardFareRows());
  const asked = ++_eetPreviewAsk;   // a tick pressed while this one is being read asks again: the older answer is dropped
  try {
    const data = await api("/api/eee-taxi/preview", { method: "POST", body: fd });
    if (asked !== _eetPreviewAsk) return;
    _eetReviewRows = data.rows;
    const known = new Set(_eetReviewRows.map(r => r.row_index));
    _eetExcluded = new Set([..._eetExcluded].filter(i => known.has(i)));
    eetRenderReview();
  } catch (e) {
    if (asked !== _eetPreviewAsk) return;
    _eetReviewRows = [];
    box.innerHTML = `<div class="extraction-note err" style="display:block;white-space:pre-line;">Could not check the trips: ${rcEsc(e.message)}</div>`;
    eetUpdateReviewTotals();
  }
}

function eetRenderReview() {
  const rows = _eetReviewRows.map(r => {
    const out = _eetExcluded.has(r.row_index);
    const warn = r.warnings.length
      ? `<div class="tx-problem" style="font-family:inherit;font-size:11.5px;margin-top:3px;white-space:normal;">${r.warnings.map(rcEsc).join("<br>")}</div>` : "";
    return `<tr class="${out ? "removed" : ""} ${r.warnings.length ? "warn" : ""}">
      <td class="inv">${rcEsc(r.route_no || "—")}${r.eng_code ? `<div class="meta">Eng Code: ${rcEsc(r.eng_code)}</div>` : ""}${warn}</td>
      <td>${rcEsc(new Date(r.trip_date + "T00:00:00").toLocaleDateString("en-IN"))}</td>
      <td>${r.document_count ? `<span class="text-ok">Available</span><div class="meta">${r.document_count} file${r.document_count === 1 ? "" : "s"}</div>` : '<span class="meta">NA</span>'}${(r.missing_documents || []).length ? `<div class="meta" style="color:var(--err);font-size:11px;">Missing: ${rcEsc(r.missing_documents.join(", "))}</div>` : ""}</td>
      <td>${rcEsc(r.guest_name)}<div class="meta" style="font-size:11px;">${rcEsc(r.entity_name)}</div></td>
      <td>${r.booking_type === "rental" ? "Rental" : "P2P"}</td>
      <td class="inv">${rcEsc(r.car_no)}</td>
      <td class="num">${txMoney(r.fare)}</td>
      <td class="num">${txMoney(r.toll)}</td>
      <td class="num">${txMoney(r.gst)}</td>
      <td class="num"><b>${txMoney(r.total)}</b></td>
      <td><button class="btn secondary sm" ${onAttr("eetToggleRow", r.row_index)}>${out ? "Undo" : "Remove"}</button></td>
    </tr>`;
  }).join("");
  const warned = _eetReviewRows.filter(r => r.warnings.length).length;
  $("#eetReview").innerHTML = `<div class="card" style="padding:14px 16px;margin-bottom:12px;">
      <div class="card-title" style="justify-content:space-between;flex-wrap:wrap;gap:8px;">
        <span>Review trips before numbering</span><span class="meta" id="eetReviewTotals"></span>
      </div>
      ${warned ? `<p class="tx-problem" style="margin:-6px 0 10px;">${warned} trip(s) have something to check (shown in red). Remove them, or fix the CSV and upload it again.</p>` : ""}
      <div style="overflow:auto;"><table class="data-table" id="eetReviewTable"><thead><tr>
        <th>DS no / Route No</th><th>Date</th><th>Document</th><th>Guest / Client</th><th>Type</th><th>Car</th>
        <th style="text-align:right;">Fare (₹)</th><th style="text-align:right;">Toll (₹)</th>
        <th style="text-align:right;">GST (₹)</th><th style="text-align:right;">Total (₹)</th><th></th>
      </tr></thead><tbody>${rows}</tbody></table></div>
    </div>`;
  eetUpdateReviewTotals();
}

function eetToggleRow(rowIndex) {
  if (_eetExcluded.has(rowIndex)) _eetExcluded.delete(rowIndex); else _eetExcluded.add(rowIndex);
  eetRenderReview();
}

function eetUpdateReviewTotals() {
  const kept = eetKeptRows();
  const sum = kept.reduce((s, r) => s + Number(r.total), 0);
  const totals = $("#eetReviewTotals");
  if (totals) totals.textContent = `${kept.length} of ${_eetReviewRows.length} trips kept · ₹${txMoney(sum)}`;
  const suffixText = $("#eetStartSuffix").value.trim();
  const start = Number(suffixText);
  const validSuffix = !!suffixText && Number.isInteger(start) && start >= 1 && start <= 9999;
  const validRange = validSuffix && start + kept.length - 1 <= 9999;
  const range = $("#eetNumberRange");
  if (range) range.textContent = !validSuffix
    ? "Enter a starting invoice suffix from 1 to 9999 to continue."
    : !validRange
      ? "This batch would exceed invoice suffix 9999. Enter a lower starting number."
      : kept.length ? `Invoices ${eetInvoiceNo(start)} to ${eetInvoiceNo(start + kept.length - 1)}` : "Remove no trips to generate.";
  const btn = $("#eetProceedBtn");
  if (btn) btn.disabled = !kept.length || !validRange;
  if (btn) btn.textContent = kept.length
    ? `Confirm & Generate ${kept.length} Invoice${kept.length === 1 ? "" : "s"}` : "Confirm & Generate Invoices";
}

function eetChosenCardFareRows() {
  return [...$$(".eet-card-pick")].filter(c => c.checked).map(c => c.value).join(",");
}
