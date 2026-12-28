// Pallia Trans: Invoice Signing and Accounts Signing, entirely in the browser against PalliaSignHelper on this PC;
// the DSC pickers (dscInit, called from Boot). Moved out of index.html on 24 Dec 2026 (Q-4).
// Declares only: $ and $$ are declared in index.html after every <script src>, so nothing here may run at load.

const SIGN_HELPER_URL = "http://127.0.0.1:7777";

// Every PDF goes to PalliaSignHelper as base64, so this turns the bytes into a string in 8 KB runs
// (String.fromCharCode on a whole megabyte-long array blows the call stack).
// It lived in the Pallia billing block and went out with the LR bot on 19 Dec 2026 while four callers
// stayed behind, so from that day **every EEE-Taxi invoice signed with the DSC failed** with
// "_arrayBufferToBase64 is not defined", and the numbers of the failed batch were spent.
// tests/test_static_page_ids.py::test_every_helper_the_page_calls_is_defined is the guard.
// Signing is Add on its page: with See alone the page opens and nothing can be signed. The PDFs never reach the server.
function signRights() {
  $("#btnSignInvoiceZip").hidden = !eeeCan("sign.invoices", "a");
  $("#btnReviewAccountsPdfs").hidden = !eeeCan("sign.accounts", "a");
}

function _arrayBufferToBase64(buffer) {
  let binary = "";
  const bytes = new Uint8Array(buffer);
  for (let i = 0; i < bytes.length; i += 8192) {
    binary += String.fromCharCode(...bytes.subarray(i, Math.min(i + 8192, bytes.length)));
  }
  return btoa(binary);
}

const dscFields = {
  // pinInput was the deleted single-PDF Pallia billing form's box; its row threw on every load.
  zipSignPin: "pallia-billing",
  accountsSignPin: "pallia-accounts", eetPin: "eee"
};
function dscInit() {   // the DSC pickers under the three PIN boxes, and the two signing modals' close-on-backdrop (called from Boot)
  for (const [inputId, profile] of Object.entries(dscFields)) {
  const row = document.createElement("div");
  row.style.margin = "12px 0";
  const label = document.createElement("label");
  label.textContent = "DSC for " + {"pallia-billing":"Pallia Billing", "pallia-accounts":"Pallia Accounts", eee:"EEE"}[profile];
  label.htmlFor = inputId + "Token";
  const select = document.createElement("select");
  select.id = inputId + "Token";
  select.style.width = "100%";
  select.append(new Option("Refresh to select a connected DSC", ""));
  const refresh = document.createElement("button");
  refresh.type = "button";
  refresh.className = "btn sm";
  refresh.textContent = "Refresh DSC list";
  refresh.onclick = () => refreshDscTokens(inputId);
  select.onchange = () => localStorage.setItem("dsc-device-" + profile, select.value);
  row.append(label, select, refresh);
  document.getElementById(inputId).after(row);
  }
  [["#zipSignModal", closeZipSignModal], ["#accountsSignModal", closeAccountsSignModal]].forEach(([id, close]) =>
    $(id).addEventListener("click", event => { if (event.target === event.currentTarget) close(); }));
}

async function refreshDscTokens(inputId) {
  const select = document.getElementById(inputId + "Token");
  select.disabled = true;
  try {
    const health = await fetch(`${SIGN_HELPER_URL}/health`, {signal: AbortSignal.timeout(5000)});
    if (!health.ok || !(await health.json()).supports_signer_profiles) throw new Error("Update PalliaSignHelper to v1.14.0 for signer restrictions.");
    const profile = dscFields[inputId];
    const response = await fetch(`${SIGN_HELPER_URL}/tokens?profile=${encodeURIComponent(profile)}`, {signal: AbortSignal.timeout(15000)});
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Update the signing helper to v1.11.0.");
    const saved = localStorage.getItem("dsc-device-" + dscFields[inputId]);
    const requiredSigner = {eee: "JISHNU NANDA", "pallia-billing": "VINOD", "pallia-accounts": "RAMASHANKAR SHARMA"}[profile];
    select.replaceChildren(new Option(`Select ${requiredSigner} DSC`, ""));
    for (const token of result.tokens) {
      const option = new Option(`${token.signer_name} (${token.serial})${token.eligible ? "" : " — for another signing flow"}`, token.serial);
      option.disabled = !token.eligible;
      select.append(option);
    }
    const eligible = result.tokens.filter(token => token.eligible);
    if (saved && eligible.some(token => token.serial === saved)) select.value = saved;
    else if (eligible.length === 1) select.value = eligible[0].serial;
    if (!eligible.length) select.options[0].textContent = `Connect ${requiredSigner} DSC and refresh`;
  } catch (error) {
    select.replaceChildren(new Option(error.message, ""));
  } finally { select.disabled = false; }
}

function selectedDsc(inputId) {
  const select = document.getElementById(inputId + "Token");
  if (select.disabled || !select.value) throw new Error("Select the intended DSC device before signing.");
  return select.value;
}

function openZipSignModal() {
  refreshDscTokens("zipSignPin");
  const file = $("#palliaInvoiceZip").files[0];
  const status = $("#zipSignStatus");
  if (!file) { status.textContent = "Choose a ZIP file first."; return; }
  if (!file.name.toLowerCase().endsWith(".zip")) { status.textContent = "Choose a .zip archive."; return; }
  status.textContent = "";
  $("#zipSignPin").value = "";
  $("#zipSignModalStatus").textContent = "";
  $("#zipSignModal").classList.remove("hidden");
  $("#zipSignPin").focus();
}

function closeZipSignModal() { $("#zipSignModal").classList.add("hidden"); }

async function signInvoiceZip() {
  const file = $("#palliaInvoiceZip").files[0];
  const pin = $("#zipSignPin").value;
  const status = $("#zipSignModalStatus");
  const button = $("#btnZipSignConfirm");
  if (!file || !pin) { status.textContent = "Select a ZIP and enter the DSC PIN."; return; }
  button.disabled = true;
  status.textContent = "Connecting to PalliaSignHelper…";
  try {
    const health = await fetch(`${SIGN_HELPER_URL}/health`, { signal: AbortSignal.timeout(2500) });
    if (!health.ok) throw new Error("PalliaSignHelper is not responding.");
    const helper = await health.json();
    const version = (helper.version || "0").split(".").map(part => parseInt(part, 10) || 0);
    if (version[0] < 1 || (version[0] === 1 && version[1] < 13)) throw new Error("Update PalliaSignHelper.exe to version 1.13.0 or newer for Mahindra and Tata footer placement.");
    status.textContent = "Starting DSC signing…";
    const response = await fetch(`${SIGN_HELPER_URL}/sign-zip`, {
      method: "POST", headers: { "Content-Type": "application/zip", "X-DSC-PIN": pin, "X-DSC-Token": selectedDsc("zipSignPin") }, body: file,
      signal: AbortSignal.timeout(10 * 60 * 1000)
    });
    if (!response.ok) {
      let detail = `Signing failed (${response.status}).`;
      try { detail = (await response.json()).detail || detail; } catch (e) { console.warn("sign-zip reply was not JSON", e); }
      throw new Error(detail);
    }
    const { job_id: jobId } = await response.json();
    closeZipSignModal();
    await followZipSigningJob(jobId, file);
  } catch (error) {
    status.textContent = error.name === "TimeoutError" ? "Timed out while starting ZIP signing." : error.message;
  } finally {
    button.disabled = false;
    $("#zipSignPin").value = "";
  }
}

function escapeZipFilename(value) { return esc(value); }

function resetZipInvoiceReview() {
  $("#zipInvoiceReview").classList.add("hidden");
  $("#zipInvoiceReview").innerHTML = "";
  $("#zipSignStatus").textContent = "";
}

function updateZipInvoiceStatuses(files) {
  files.forEach((file, index) => {
    const cell = $(`#zipInvoiceStatus${index}`);
    if (!cell) return;
    cell.textContent = file.status + (file.error ? ` — ${file.error}` : "");
    cell.className = file.status === "Signed" ? "text-ok" : file.status === "Failed" ? "text-err" : "meta";
    if (file.status === "Signing") cell.innerHTML = `<span class="spinner"></span> Signing`;
  });
}

function renderZipInvoiceReview(files) {
  const review = $("#zipInvoiceReview");
  review.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:8px;"><strong>${files.length} invoice PDF${files.length === 1 ? "" : "s"} found</strong><button class="btn sm" onclick="openZipSignModal()">Sign PDFs with DSC</button></div><div style="max-height:360px;overflow:auto;border:1px solid var(--line,#e2e8f0);border-radius:8px;"><table class="data-table"><thead><tr><th>Invoice file</th><th>Status</th></tr></thead><tbody>${files.map((file, index) => `<tr><td>${escapeZipFilename(file.filename)}</td><td id="zipInvoiceStatus${index}" class="meta">Ready</td></tr>`).join("")}</tbody></table></div>`;
  review.classList.remove("hidden");
}

async function inspectInvoiceZip() {
  const file = $("#palliaInvoiceZip").files[0];
  const button = $("#btnSignInvoiceZip");
  const status = $("#zipSignStatus");
  if (!file) { status.textContent = "Choose a ZIP file first."; return; }
  if (!file.name.toLowerCase().endsWith(".zip")) { status.textContent = "Choose a .zip archive."; return; }
  button.disabled = true;
  status.textContent = "Reading the ZIP and listing invoice PDFs…";
  try {
    const health = await fetch(`${SIGN_HELPER_URL}/health`, { signal: AbortSignal.timeout(2500) });
    if (!health.ok) throw new Error("PalliaSignHelper is not responding.");
    const helper = await health.json();
    const version = (helper.version || "0").split(".").map(part => parseInt(part, 10) || 0);
    if (version[0] < 1 || (version[0] === 1 && version[1] < 13)) throw new Error("Update PalliaSignHelper.exe to version 1.13.0 or newer for Mahindra and Tata footer placement.");
    const response = await fetch(`${SIGN_HELPER_URL}/sign-zip/inspect`, {
      method: "POST", headers: { "Content-Type": "application/zip" }, body: file,
      signal: AbortSignal.timeout(2 * 60 * 1000)
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || `Could not inspect ZIP (${response.status}).`);
    renderZipInvoiceReview(result.files);
    status.textContent = "Review the invoice list, then start DSC signing.";
  } catch (error) {
    status.textContent = error.name === "TimeoutError" ? "ZIP inspection timed out." : error.message;
  } finally {
    button.disabled = false;
  }
}

async function followZipSigningJob(jobId, sourceFile) {
  const status = $("#zipSignStatus");
  status.textContent = "DSC signing started. Keep this page open to follow each invoice.";
  try {
    let result;
    for (let attempt = 0; attempt < 1800; attempt++) {
      await new Promise(resolve => setTimeout(resolve, 700));
      const response = await fetch(`${SIGN_HELPER_URL}/sign-zip/${jobId}`, { signal: AbortSignal.timeout(10000) });
      result = await response.json();
      if (!response.ok) throw new Error(result.detail || "Could not read signing progress.");
      updateZipInvoiceStatuses(result.files || []);
      if (result.state === "complete") break;
      if (result.state === "failed") throw new Error(result.error || "An invoice could not be signed.");
    }
    if (!result || result.state !== "complete") throw new Error("Signing is taking longer than expected. The helper may still be working; refresh progress by inspecting and starting again only after it finishes.");
    const download = await fetch(`${SIGN_HELPER_URL}/sign-zip/${jobId}/download`, { signal: AbortSignal.timeout(2 * 60 * 1000) });
    if (!download.ok) {
      let detail = `Could not download the signed ZIP (${download.status}).`;
      try { detail = (await download.json()).detail || detail; } catch (e) { console.warn("signed ZIP reply was not JSON", e); }
      throw new Error(detail);
    }
    const signedZip = await download.blob();
    const url = URL.createObjectURL(signedZip);
    const link = document.createElement("a");
    link.href = url; link.download = sourceFile.name.replace(/\.zip$/i, "") + "_signed.zip";
    document.body.appendChild(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 30000);
    status.textContent = "All invoice PDFs are signed. The signed ZIP was downloaded; the source archive is unchanged.";
  } catch (error) {
    status.textContent = error.message;
  }
}

let accountsZipGroups = [];
function resetAccountsPdfReview() {
  accountsPdfItems.forEach(item => { if (item.downloadUrl) URL.revokeObjectURL(item.downloadUrl); });
  accountsZipGroups.forEach(group => { if (group.downloadUrl) URL.revokeObjectURL(group.downloadUrl); });
  accountsPdfItems = [];
  accountsZipGroups = [];
  $("#accountsZipDownloads").innerHTML = "";
  $("#accountsPdfReview").innerHTML = "";
  $("#accountsPdfReview").classList.add("hidden");
  $("#accountsPdfStatus").textContent = "";
  $("#accountsPdfSummary").textContent = "";
  $("#accountsPdfSummary").classList.add("hidden");
}

function showAccountsPdfSummary() {
  const signed = accountsPdfItems.filter(item => item.status === "Signed").length;
  const unsigned = accountsPdfItems.filter(item => item.status !== "Signed");
  const unsignedPdfs = unsigned.filter(item => item.kind !== "archive").length;
  const rejectedArchives = unsigned.length - unsignedPdfs;
  const summary = $("#accountsPdfSummary");
  summary.textContent = `${signed} PDF${signed === 1 ? "" : "s"} signed. ${unsignedPdfs} PDF${unsignedPdfs === 1 ? "" : "s"} not signed.`;
  if (rejectedArchives) summary.textContent += ` ${rejectedArchives} ZIP file${rejectedArchives === 1 ? "" : "s"} could not be reviewed.`;
  if (unsigned.length) {
    summary.textContent += "\nFiles not signed:\n" + unsigned.map(item => `${accountsPdfItemName(item)} — ${item.error || "Signing stopped before this file was processed."}`).join("\n");
  }
  summary.classList.remove("hidden");
}

function renderAccountsPdfReview() {
  const review = $("#accountsPdfReview");
  const readyCount = accountsPdfItems.filter(item => item.status === "Ready").length;
  const rows = accountsPdfItems.map((item, index) => {
    const status = item.status === "Signing" ? `<span class="spinner"></span> Signing`
      : `${escapeZipFilename(item.status)}${item.error ? ` — ${escapeZipFilename(item.error)}` : ""}${item.placement ? `<div class="meta" style="font-size:11px;">${escapeZipFilename(item.placement)}</div>` : ""}`;
    const download = item.downloadUrl
      ? `<a class="btn secondary sm" href="${item.downloadUrl}" download="${escapeZipFilename(item.signedName)}">Download Signed</a>` : "";
    const cls = item.status === "Signed" ? "text-ok" : item.status === "Failed" ? "text-err" : "meta";
    return `<tr><td>${escapeZipFilename(accountsPdfItemName(item))}</td><td id="accountsPdfStatus${index}" class="${cls}">${status}</td><td>${download}</td></tr>`;
  }).join("");
  review.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:8px;"><strong>${accountsPdfItems.length} file${accountsPdfItems.length === 1 ? "" : "s"} reviewed</strong><button class="btn sm" ${readyCount && !accountsPdfSigning ? "" : "disabled"} onclick="openAccountsSignModal()">Sign ${readyCount} Ready PDF${readyCount === 1 ? "" : "s"} with DSC</button></div><div style="max-height:360px;overflow:auto;border:1px solid var(--line,#e2e8f0);border-radius:8px;"><table class="data-table"><thead><tr><th>PDF file</th><th>Status / signature placement</th><th>Action</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  review.classList.remove("hidden");
}

async function inspectAccountsPdfs() {
  const files = Array.from($("#accountsPdfFiles").files || []);
  const button = $("#btnReviewAccountsPdfs");
  const status = $("#accountsPdfStatus");
  resetAccountsPdfReview();
  if (!files.length) { status.textContent = "Select one or more PDF or ZIP files from Downloads."; return; }
  if (files.some(file => !/\.(pdf|zip)$/i.test(file.name))) { status.textContent = "Select PDF or ZIP files only."; return; }
  if (files.length > 50 || files.reduce((sum, file) => sum + file.size, 0) > 100 * 1024 * 1024) {
    status.textContent = "Select no more than 50 files or 100 MB total."; return;
  }
  button.disabled = true;
  $("#accountsPdfFiles").disabled = true;
  status.textContent = "Checking Pallia footer lines and calculating each signature position…";
  try {
    const health = await fetch(`${SIGN_HELPER_URL}/health`, { signal: AbortSignal.timeout(2500) });
    if (!health.ok) throw new Error("PalliaSignHelper is not responding.");
    const helper = await health.json();
    const version = (helper.version || "0").split(".").map(part => parseInt(part, 10) || 0);
    if (version[0] < 1 || (version[0] === 1 && version[1] < 8)) throw new Error("Update PalliaSignHelper.exe to version 1.8.0 or newer for single-page Accounts PDF signing.");
    if (files.some(file => /\.zip$/i.test(file.name)) && version[0] === 1 && version[1] < 10) throw new Error("Update PalliaSignHelper.exe to version 1.10.0 or newer for Accounts ZIP signing and downloads.");
    let expandedPdfBytes = 0;
    for (const file of files) {
      if (/\.zip$/i.test(file.name)) {
        status.textContent = `Reviewing PDFs inside ${file.name}...`;
        try {
          const response = await fetch(`${SIGN_HELPER_URL}/accounts-zip/inspect`, {
            method: "POST", headers: { "Content-Type": "application/zip", "X-Manifest-Only": "true" }, body: file,
            signal: AbortSignal.timeout(2 * 60 * 1000)
          });
          const result = await response.json();
          if (!response.ok) throw new Error(result.detail || `Could not inspect ${file.name}.`);
          if (accountsPdfItems.length + result.files.length > 50 || expandedPdfBytes + result.pdf_bytes_total > 100 * 1024 * 1024) throw new Error("Select files containing no more than 50 PDFs or 100 MB of PDFs in total.");
          expandedPdfBytes += result.pdf_bytes_total;
          const group = { file, items: [] };
          for (const entry of result.files) {
            const filename = entry.filename.replace(/\\/g, "/").split("/").pop();
            const item = { file: { name: filename }, zipGroup: group, archiveEntry: entry.filename, displayName: `${file.name} / ${entry.filename}`, status: entry.status, error: entry.error, signatureBox: entry.signature_box };
            group.items.push(item);
            accountsPdfItems.push(item);
          }
          accountsZipGroups.push(group);
        } catch (error) {
          accountsPdfItems.push({ file, kind: "archive", status: "Failed", error: error.message });
        }
        renderAccountsPdfReview();
        continue;
      }
      const item = { file, status: "Checking footer" };
      accountsPdfItems.push(item);
      renderAccountsPdfReview();
      try {
        expandedPdfBytes += file.size;
        if (accountsPdfItems.length > 50 || expandedPdfBytes > 100 * 1024 * 1024) throw new Error("Select files containing no more than 50 PDFs or 100 MB of PDFs in total.");
        const pdfB64 = _arrayBufferToBase64(await file.arrayBuffer());
        const response = await fetch(`${SIGN_HELPER_URL}/inspect-pdf`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pdf_b64: pdfB64 }), signal: AbortSignal.timeout(60000)
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || `Could not inspect ${file.name}.`);
        item.signatureBox = result.signature_box;
        item.status = "Ready";
        item.placement = `Signature box: ${item.signatureBox.map(value => Number(value).toFixed(0)).join(", ")}`;
      } catch (error) {
        item.status = "Failed";
        item.error = error.message;
      }
      renderAccountsPdfReview();
    }
    const ready = accountsPdfItems.filter(item => item.status === "Ready").length;
    status.textContent = `${ready} PDF${ready === 1 ? "" : "s"} have both footer lines and are ready to sign. Others need fixing before signing.`;
    if (!ready) showAccountsPdfSummary();
  } catch (error) {
    status.textContent = error.name === "TimeoutError" ? "Timed out while checking the local signing helper." : error.message;
  } finally {
    button.disabled = false;
    $("#accountsPdfFiles").disabled = false;
  }
}

function openAccountsSignModal() {
  refreshDscTokens("accountsSignPin");
  if (!accountsPdfItems.some(item => item.status === "Ready")) return;
  $("#accountsSignPin").value = "";
  $("#accountsSignModalStatus").textContent = "";
  $("#accountsSignModal").classList.remove("hidden");
  $("#accountsSignPin").focus();
}

function closeAccountsSignModal() { $("#accountsSignModal").classList.add("hidden"); }

function renderAccountsZipDownloads() {
  $("#accountsZipDownloads").innerHTML = accountsZipGroups.map(group => {
    const name = escapeZipFilename(group.file.name);
    if (group.error) return `<div class="text-err">${name}: ${escapeZipFilename(group.error)}</div>`;
    if (!group.downloadUrl) return "";
    const signed = group.items.filter(item => item.status === "Signed").length;
    return `<div style="margin-bottom:10px;"><a class="btn secondary" href="${group.downloadUrl}" download="${escapeZipFilename(group.downloadName)}">Download ${escapeZipFilename(group.downloadName)}</a><div class="meta">${name}: ${signed} PDFs signed, ${group.items.length - signed} PDFs not signed. Unsigned originals and a summary are included.</div></div>`;
  }).join("");
}

async function signAccountsZip(group, pin, tokenSerial) {
  group.error = "";
  $("#accountsPdfStatus").textContent = `Signing ${group.file.name}… Keep the DSC token connected.`;
  try {
    const response = await fetch(`${SIGN_HELPER_URL}/accounts-zip`, {
      method: "POST", headers: { "Content-Type": "application/zip", "X-DSC-PIN": pin, "X-DSC-Token": tokenSerial }, body: group.file,
      signal: AbortSignal.timeout(2 * 60 * 1000)
    });
    const started = await response.json();
    if (!response.ok) throw new Error(started.detail || "Could not start Accounts ZIP signing.");
    let result;
    for (let attempt = 0; attempt < 1800; attempt++) {
      const status = await fetch(`${SIGN_HELPER_URL}/sign-zip/${started.job_id}`, { signal: AbortSignal.timeout(10000) });
      result = await status.json();
      if (!status.ok) throw new Error(result.detail || "Could not read ZIP signing progress.");
      for (const entry of result.files) {
        const item = group.items.find(item => item.archiveEntry === entry.filename);
        if (item) { item.status = entry.status; item.error = entry.error; }
      }
      renderAccountsPdfReview();
      if (result.state === "failed") throw new Error(result.error || "Accounts ZIP signing failed.");
      if (result.state === "complete") break;
      await new Promise(resolve => setTimeout(resolve, 700));
    }
    if (result.state !== "complete") throw new Error("ZIP signing is still running. Keep the helper open and review again after it finishes.");
    const download = await fetch(`${SIGN_HELPER_URL}/sign-zip/${started.job_id}/download`, { signal: AbortSignal.timeout(2 * 60 * 1000) });
    if (!download.ok) throw new Error("Signing finished, but the ZIP download failed.");
    if (group.downloadUrl) URL.revokeObjectURL(group.downloadUrl);
    group.downloadUrl = URL.createObjectURL(await download.blob());
    const signed = group.items.some(item => item.status === "Signed");
    group.downloadName = group.file.name.replace(/\.zip$/i, "") + (signed ? "_signed.zip" : "_processed.zip");
    renderAccountsZipDownloads();
    return Boolean(result.signing_stopped);
  } catch (error) {
    group.error = error.message;
    group.items.filter(item => ["Ready", "Signing"].includes(item.status)).forEach(item => {
      item.status = "Failed"; item.error = error.message;
    });
    renderAccountsZipDownloads();
    return true;
  }
}

async function signAccountsPdfs() {
  const pin = $("#accountsSignPin").value;
  const modalStatus = $("#accountsSignModalStatus");
  const button = $("#btnAccountsSignConfirm");
  if (!pin) { modalStatus.textContent = "Enter the DSC token PIN."; return; }
  let tokenSerial;
  try { tokenSerial = selectedDsc("accountsSignPin"); }
  catch (error) { modalStatus.textContent = error.message; return; }
  button.disabled = true;
  accountsPdfSigning = true;
  $("#accountsPdfFiles").disabled = true;
  $("#btnReviewAccountsPdfs").disabled = true;
  const readyItems = accountsPdfItems.filter(item => item.status === "Ready" && !item.zipGroup);
  let signingStopped = false;
  closeAccountsSignModal();
  for (const item of readyItems) {
    item.status = "Signing";
    renderAccountsPdfReview();
    $("#accountsPdfStatus").textContent = `Signing ${accountsPdfItemName(item)}… Keep the DSC token connected.`;
    try {
      const pdfB64 = _arrayBufferToBase64(await item.file.arrayBuffer());
      const response = await fetch(`${SIGN_HELPER_URL}/sign`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pdf_b64: pdfB64, pin, token_serial: tokenSerial, signing_profile: "pallia-accounts", sig_box: item.signatureBox, require_signature_anchors: true }),
        signal: AbortSignal.timeout(2 * 60 * 1000)
      });
      const result = await response.json();
      if (!response.ok) {
        item.status = "Failed";
        item.error = result.detail || `Signing failed (${response.status}).`;
        renderAccountsPdfReview();
        if (response.status === 401 || response.status === 503 || response.status === 409) { signingStopped = true; break; }
        continue;
      }
      item.status = "Signed";
      item.signedName = item.file.name.replace(/\.pdf$/i, "") + "_signed.pdf";
      item.downloadUrl = URL.createObjectURL(accountsPdfBlob(result.signed_pdf_b64));
    } catch (error) {
      item.status = "Failed";
      item.error = error.name === "TimeoutError" ? "Signing timed out." : error.message;
      renderAccountsPdfReview();
      if (error.name === "TypeError" || error.name === "TimeoutError") { signingStopped = true; break; }
    }
    renderAccountsPdfReview();
  }
  for (const group of accountsZipGroups) {
    if (signingStopped) break;
    if (group.items.some(item => item.status === "Ready")) signingStopped = await signAccountsZip(group, pin, tokenSerial);
  }
  const signed = accountsPdfItems.filter(item => item.status === "Signed").length;
  $("#accountsPdfStatus").textContent = `${signed} PDF${signed === 1 ? "" : "s"} signed. Download your ZIPs below, or standalone signed PDFs from the table.`;
  showAccountsPdfSummary();
  $("#accountsSignPin").value = "";
  accountsPdfSigning = false;
  $("#accountsPdfFiles").disabled = false;
  $("#btnReviewAccountsPdfs").disabled = false;
  renderAccountsPdfReview();
  button.disabled = false;
}
