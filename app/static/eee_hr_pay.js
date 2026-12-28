// EEE-Taxi -> HR -> Salary: submitting a month, what was paid of it, and paying what is still due (the user, 28 Dec 2026).
// HR downloads the sheet, fills Salary Paid and Remarks, and gives it back on submitting; the server says what that would
// do before anything is kept (eee_taxi_salary_payments.settle). The rest of the page is eee_hr.js.

const _hp = { check: null, asked: 0 };
const HP_API = "/api/eee-taxi/hr/salary";

function hpMonth() { return _hr.sheet.from.slice(0, 7); }
function hpCount(n, one = "driver") { return `${fmtNum(n)} ${n === 1 ? one : one + "s"}`; }

// ── The month submitted: who is still due, and what was paid to them since ──

const HP_DUE_COLUMNS = [
  { key: "name", name: "Driver", card: "main", cell: row => `<b>${hrEsc(row.name)}</b>${hrSub(row.truein_id)}` },
  { key: "net", name: "Net pay", number: true, card: "meta", foot: "sum", values: row => [row.net_pay], cell: row => hrMoney(row.net_pay), cardCell: row => `Net pay ${hrMoney(row.net_pay)}` },
  { key: "paid", name: "Salary paid", number: true, card: "meta", values: row => [row.salary_paid], cell: row => hrMoney(row.salary_paid), cardCell: row => `Paid ${hrMoney(row.salary_paid)}` },
  { key: "later", name: "Due paid later", card: "line", cell: row => (row.payments || []).map(hpPaid).join("") || "–", cardCell: row => (row.payments || []).map(hpPaid).join("") },
  { key: "due", name: "Due amount", number: true, card: "side", cell: row => (row.salary_due ? `<b>${hrMoney(row.salary_due)}</b>` : '<span class="hr-pill earned">Paid</span>') },
  { key: "remark", name: "Remarks", card: "line", cell: row => hrEsc(row.paid_remark || "") || "–", cardCell: row => hrEsc(row.paid_remark || "") },
];

function hpPaid(one) {
  return `<span class="hp-paid">${hrMoney(one.amount)} on ${hrEsc(hrDayText(one.paid_on))}${one.remark ? ` · ${hrEsc(one.remark)}` : ""}
    <button type="button" class="btn secondary xs" ${onAttr("hpOpenProof", `/payments/${one.id}/proof`)} data-el>Proof</button>${eeeCan("hr.salary", "d")
      ? ` <button type="button" class="btn secondary xs dc-del" ${onAttr("hpDelete", one.id, one.amount)}>Delete</button>` : ""}</span>`;
}

function hpRender(sheet) {
  const rows = sheet.submission ? sheet.rows.filter(row => row.salary_due || (row.payments || []).length) : [], t = sheet.totals;
  $("#hrDuePane").hidden = !rows.length;
  if (rows.length) {
    const left = rows.filter(row => row.salary_due).length;
    $("#hrDueTitle").textContent = left ? `Salary still due: ${hrMoney(t.salary_due)} to ${hpCount(left)}` : "Every due is paid";
    pgRender({ name: "", body: "#hrDueBody", table: "#hrDueRows", head: "#hrDueHead", list: "#hrDueList", columns: HP_DUE_COLUMNS, noun: "drivers",
      key: row => row.truein_id, rows: () => rows, empty: "",
      acts: row => (row.salary_due && eeeCan("hr.salary", "e") ? pgAct("Pay due", onAttr("hpPay", row.truein_id), "go", `of ${row.name}`) : "") });
  }
  const others = sheet.dues || [];
  $("#hrDues").hidden = !others.length;
  $("#hrDues").innerHTML = others.map(one => `<b>${hrMonthText(one.month)}: ${hrMoney(one.due)} salary still due</b>
    <button type="button" class="btn secondary xs" ${onAttr("hpOpenMonth", one.month)}>Open ${hrMonthText(one.month)}</button>`).join("");
}

function hpOpenMonth(month) {
  pgBandSet("#hrBand", [`${month}-01`, shiftDay(`${shiftDay(`${month}-28`, 4).slice(0, 7)}-01`, -1)]);
  hrLoad();
}

function hpPay(trueinId) {
  const row = _hr.sheet.rows.find(one => one.truein_id === trueinId), month = hpMonth();
  rcModal({ title: `Pay the due of ${row.name}`, sub: `${hrMonthText(month)} salary: ${hrMoney(row.salary_due)} is still due.`, okText: "Save payment",
    bodyHtml: `<label class="field" for="hpProof">Proof of payment (PDF or photo, up to 4 MB)</label>
      <input type="file" id="hpProof" accept=".pdf,application/pdf,image/png,image/jpeg,image/webp">`,
    fields: [{ id: "amount", label: "Amount paid", type: "number", value: row.salary_due }, { id: "paid_on", label: "Paid on", type: "date", value: "" },
      { id: "remark", label: "Remark (optional)", type: "text", value: "" }],
    onOk: async values => {
      const picked = $("#hpProof").files[0], amount = Number(values.amount);
      if (!Number.isInteger(amount) || amount < 1 || amount > row.salary_due) throw new Error(`Enter whole rupees, up to ${hrMoney(row.salary_due)}.`);
      if (!values.paid_on) throw new Error("Pick the date it was paid on.");
      if (values.paid_on > hrToday()) throw new Error("The payment date cannot be after today.");
      if (!picked) throw new Error("Attach the proof of payment: a PDF or a photo.");
      const file = await dcFit(picked);
      if (file.size > DC_MAX_BYTES) throw new Error("The proof of payment must be 4 MB or smaller.");
      const form = new FormData();
      Object.entries({ month, truein_id: trueinId, amount, paid_on: values.paid_on, remark: values.remark.trim(), proof: file }).forEach(([key, value]) => form.append(key, value));
      await api(`${HP_API}/payments`, { method: "POST", body: form });
      await hrLoad();
      hrSay(`${hrMoney(amount)} paid to ${row.name} on ${hrDayText(values.paid_on)}. ${amount < row.salary_due ? `${hrMoney(row.salary_due - amount)} is still due.` : "Nothing more is due."}`, true);
    } });
}

async function hpDelete(id, amount) {
  if (!(await ask(`Delete this payment of ${hrMoney(amount)}? The amount is due again.`, { title: "Delete the payment", okText: "Delete", danger: true }))) return;
  try {
    await api(`${HP_API}/payments/${id}`, { method: "DELETE" });
    await hrLoad();
    hrSay("Payment deleted.", true);
  } catch (error) { hrSay(error.message); }
}

async function hpOpenProof(path, button) {
  const tab = window.open("", "_blank");
  button.disabled = true;
  try {
    const response = await waitFetch("Opening the file…", HP_API + path, { headers: authHeaders() });
    if (!response.ok) throw new Error("Could not open the proof of payment.");
    const url = URL.createObjectURL(await response.blob());
    if (tab) tab.location.href = url; else window.location.assign(url);
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (error) { if (tab) tab.close(); hrSay(error.message); }
  finally { button.disabled = false; }
}

// ── Holding back some of a salary ───────────────────────────────────────────
// The rest is paid with the month. What is held is due once the month is submitted, and paid any day after.

function hpHoldCell(row) {
  const shown = row.hold ? `<b>${hrMoney(row.hold)}</b>${hrSub(row.hold_text, "hr-nosalary")}` : "–";
  if (!hrGrantOpenMonth() || !(row.net_pay > 0) || !eeeCan("hr.salary", "e")) return shown;
  return `${shown} <button type="button" class="btn secondary xs" ${onAttr("hpHold", row.truein_id)} aria-label="${row.hold ? "Change what is held of" : "Hold salary of"} ${hrEsc(row.name)}">${row.hold ? "Change" : "Hold"}</button>${row.hold
    ? ` <button type="button" class="btn secondary xs" ${onAttr("hpRelease", row.truein_id)} aria-label="Release the hold of ${hrEsc(row.name)}">Release</button>` : ""}`;
}

function hpHoldSend(path, row, amount, remark) {
  return api(`${HP_API}/holds${path}`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ month: hpMonth(), truein_id: row.truein_id, amount, remark }) });
}

// From a driver's row, or from Hold salary beside Submit salary, where the driver is picked first.
function hpHold(trueinId) {
  const payable = _hr.sheet.rows.filter(one => one.net_pay > 0), known = payable.find(one => one.truein_id === trueinId);
  const chosen = () => known || payable.find(one => one.truein_id === (driverPicked($("#hpHoldDriver")) || {}).id);
  rcModal({ title: known ? `Hold salary of ${known.name}` : "Hold salary", okText: "Hold",
    sub: `${hrMonthText(hpMonth())}. What is held stays due and can be paid any day after the month is submitted.`,
    bodyHtml: `${known ? "" : `<div class="hp-who"><label class="field" for="hpHoldDriver">Driver</label>${driverPickMarkup('<input type="text" id="hpHoldDriver" placeholder="Type a name" autocomplete="off" />', "hpHoldDriverList")}</div>`}
      <div class="hp-sums" id="hpHoldSums"></div>`,
    fields: [{ id: "amount", label: "Amount to hold", type: "number", value: known && known.hold || "" }, { id: "remark", label: "Why it is held", type: "text", value: known && known.hold_note ? known.hold_note.remark : "" }],
    onOk: async values => {
      const row = chosen(), amount = Number(values.amount), remark = values.remark.trim();
      if (!row) throw new Error("Pick the driver from the list.");
      if (!Number.isInteger(amount) || amount < 1 || amount > row.net_pay) throw new Error(`Enter whole rupees, up to ${hrMoney(row.net_pay)}.`);
      if (remark.length < 5) throw new Error("Write why the salary is held.");
      await hpHoldSend("", row, amount, remark);
      await hrLoad();
      hrSay(`${hrMoney(amount)} of ${row.name} is on hold. ${hrMoney(row.net_pay - amount)} is to pay now.`, true);
    } });
  const form = $("#hpHoldSums").closest(".modal"), amount = form.querySelector("[data-f=amount]");
  const sums = () => {
    const row = chosen(), held = Math.min(Math.max(Number(amount.value) || 0, 0), row ? row.net_pay : 0);
    $("#hpHoldSums").innerHTML = row ? [["Net pay", row.net_pay], ["Hold", held], ["To pay now", row.net_pay - held]].map(([label, value]) => `<span>${label} <b>${hrMoney(value)}</b></span>`).join("") : "";
  };
  amount.addEventListener("input", sums);
  sums();
  if (known) return;
  const box = $("#hpHoldDriver");
  driverPick(box, { drivers: () => payable.map(row => ({ id: row.truein_id, name: row.name, mobile: row.mobile, net: row.net_pay })),
    label: driver => `${driver.name} (${driver.id})`, show: driver => ({ ...driverPickShow(driver), tag: hrMoney(driver.net) }) });
  box.addEventListener("change", () => {   // one already held opens on what is held
    const row = chosen();
    form.querySelector("[data-err]").textContent = "";
    if (row && row.hold) { amount.value = row.hold; form.querySelector("[data-f=remark]").value = row.hold_note.remark; }
    sums();
  });
}

async function hpRelease(trueinId) {
  const row = _hr.sheet.rows.find(one => one.truein_id === trueinId);
  if (!(await ask(`Release the ${hrMoney(row.hold)} held of ${row.name}? The full Net pay is then to pay.`, { title: "Release the hold", okText: "Release" }))) return;
  try {
    await hpHoldSend("/release", row, 0, "");
    await hrLoad();
    hrSay(`Nothing of ${row.name} is on hold now.`, true);
  } catch (error) { hrSay(error.message); }
}

// ── The department a driver had that month ──────────────────────────────────
// Truein keeps today's alone: a driver on rent since December was still paid for November.

function hpDepartment(row) {
  const said = row.department_set ? hrSub(`Set for this month · ${row.truein_department || "none"} in Truein now`) : "";
  if (!hrGrantOpenMonth() || !(row.department_set || ["Daily Rental", "Part Time"].includes(row.pay_kind))) return said;
  return `${said} <button type="button" class="btn secondary xs" ${onAttr("hpDepartmentOpen", row.truein_id)}
    aria-label="Department of ${hrEsc(row.name)} in this month">Department that month</button>`;
}

function hpDepartmentOpen(trueinId) {
  const row = _hr.sheet.rows.find(one => one.truein_id === trueinId), same = `As in Truein (${row.truein_department || "none"})`;
  const all = [...new Set(_hr.sheet.rows.filter(one => one.group !== "Staff").map(one => one.truein_department))].filter(one => one && one !== row.truein_department).sort();
  rcModal({ title: `Department of ${row.name}`, sub: `In ${hrMonthText(hpMonth())}. The month's pay goes by it.`, okText: "Save",
    fields: [{ id: "department", label: "Department that month", options: [same, ...all], value: row.department_set ? row.department : same }],
    onOk: async values => {
      await api(`${HP_API}/department`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ month: hpMonth(), truein_id: trueinId, department: values.department === same ? "" : values.department }) });
      hrLoad();
    } });
}

// ── Submitting: checked first, then kept ────────────────────────────────────

function hrSubmitOpen() {
  const sheet = _hr.sheet;
  if (!sheet || !sheet.can_submit) return;
  $("#hrSubmitTitle").textContent = `Submit ${hrMonthText(hpMonth())} salary`;
  $("#hrSubmitFile").value = $("#hrSubmitSheet").value = "";
  $("#hrSubmitMessage").textContent = "";
  $("#hrSubmitModal").classList.remove("hidden");
  $("#hrSubmitFile").focus();
  hpCheck();
}

function hrSubmitClose() { $("#hrSubmitModal").classList.add("hidden"); _hp.asked += 1; }

function hpForm() {
  const form = new FormData(), sheet = $("#hrSubmitSheet").files[0];
  form.append("month", hpMonth());
  if (sheet) form.append("paid", sheet);
  return form;
}

async function hpCheck() {
  const turn = ++_hp.asked;
  _hp.check = null;
  $("#hrSubmitSave").disabled = true;
  $("#hrSubmitMessage").textContent = "";
  $("#hrSubmitCheck").innerHTML = appTaxi("Checking the salary…");
  try {
    const found = await api(`${HP_API}/submit/check`, { method: "POST", body: hpForm() });
    if (turn !== _hp.asked) return;
    _hp.check = found;
    $("#hrSubmitCheck").innerHTML = hpCheckHtml(found);
    $("#hrSubmitSave").disabled = found.problems.length > 0;
  } catch (error) {
    if (turn !== _hp.asked) return;
    $("#hrSubmitCheck").innerHTML = "";
    $("#hrSubmitMessage").textContent = error.message;
  }
}

function hpCheckHtml(found) {
  const t = found.totals, who = { name: "Driver", cell: row => `<b>${hrEsc(row.name)}</b>${hrSub(row.truein_id)}` };
  const money = (name, field) => ({ name, number: true, cell: row => (row[field] == null ? "Blank" : hrMoney(row[field])) });
  const list = (title, rows, columns) => (rows.length ? `<h4>${title}</h4><div class="ed-table-wrap">${pgMini({ columns: [who, ...columns], rows })}</div>` : "");
  return `<div class="hp-sums"><span>Net pay <b>${hrMoney(t.net_pay)}</b></span><span>Salary paid <b>${hrMoney(t.salary_paid + t.paid_later)}</b><small>${hpCount(t.paid_drivers)}${found.from_sheet ? "" : found.due.length ? ", less the holds" : ", in full"}</small></span>
      <span>Still due <b>${hrMoney(t.salary_due)}</b><small>${hpCount(found.due.length)}</small></span><span>To recover <b>${hrMoney(t.to_recover)}</b><small>${hpCount(found.recover.length)}</small></span></div>
    ${found.problems.length ? `<div class="hp-problems"><b>To put right first</b><ul>${found.problems.map(one => `<li>${hrEsc(one)}</li>`).join("")}</ul></div>` : ""}
    ${list("Stays due, to be paid later", found.due, [money("Net pay", "net_pay"), money("Paid", "salary_paid"), money("Due", "amount"), { name: "Remarks", cell: row => hrEsc(row.remark) || "–" }])}
    ${list("Below zero: comes off the next salary", found.recover, [money("Net pay", "net_pay"), money("To recover", "amount")])}
    ${list("Net pay differs from your sheet: the app's is kept", found.differs, [money("Your sheet", "theirs"), money("App", "net")])}`;
}

async function hrSubmitSave() {
  const picked = $("#hrSubmitFile").files[0], say = text => { $("#hrSubmitMessage").textContent = text || ""; };
  if (!_hp.check || _hp.check.problems.length) return;
  if (!picked) { say("Attach the proof of payment: a PDF or a photo."); return; }
  const file = await dcFit(picked);
  if (file.size > DC_MAX_BYTES) { say("The proof of payment must be 4 MB or smaller."); return; }
  const form = hpForm();
  form.append("proof", file);
  form.append("checked", _hp.check.totals.net_pay);
  $("#hrSubmitSave").disabled = true;
  say("Submitting…");
  try {
    const saved = await api(`${HP_API}/submit`, { method: "POST", body: form });
    hrSubmitClose();
    _hr.sheet = saved;
    hrRender();
    hrSay(`Submitted. ${hpCount(saved.challans_debited, "challan")} and ${saved.entries_settled} debit credit entries are marked taken; ${saved.entries_recoverable} left Recoverable.`, true);
  } catch (error) { say(error.message); $("#hrSubmitSave").disabled = false; }
}
