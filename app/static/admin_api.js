// The API Dashboard (Admin): Surepass usage by day and by account. Moved out of index.html on 24 Dec 2026 (Q-4).
// Declares only: $ and $$ are declared in index.html after every <script src>, so nothing here may run at load.

// ── API Dashboard ─────────────────────────────────────────────────────────────

let _apiAsked = null;   // the dates the figures on screen are of
function initApiDashboard() {
  const first = !_apiAsked;
  pgBand("#apiBand", { boxes: ["#apiDateFrom", "#apiDateTo"], quick: ["week", "thirty", "month", "last"], load: refreshApiDashboard, shown: () => _apiAsked });
  if (first) pgBandSet("#apiBand", PG_QUICK.week[1](istToday()));
  refreshApiDashboard();
}

async function refreshApiDashboard() {
  const from = $("#apiDateFrom").value, to = $("#apiDateTo").value, turn = pgBandStart("#apiBand");
  try {
    const data = await api(`/api/dashboard/external-apis?date_from=${from}&date_to=${to}`);
    if (!pgBandLast("#apiBand", turn)) return;
    _apiAsked = [from, to];
    const totalCalls = data.by_api.reduce((s, a) => s + a.total_calls, 0);
    const totalOk = data.by_api.reduce((s, a) => s + a.successful, 0);
    const totalFailed = data.by_api.reduce((s, a) => s + a.failed, 0);
    const successRate = totalCalls > 0 ? Math.round((totalOk / totalCalls) * 100) : 100;

    // Stat cards
    $("#apiStatGrid").innerHTML = [
      { label: "Total API Calls", value: totalCalls, cls: "accent" },
      { label: "Successful", value: totalOk, cls: "ok" },
      { label: "Failed", value: totalFailed, cls: totalFailed > 0 ? "warn" : "" },
      { label: "Success Rate", value: successRate + "%", cls: successRate >= 90 ? "ok" : "warn" },
    ].map(s => `<div class="stat-card"><div class="stat-label">${s.label}</div><div class="stat-value ${s.cls}">${s.value}</div></div>`).join("");

    // Bar chart (calls per day)
    const maxCount = Math.max(...data.by_day.map(d => d.count), 1);
    $("#apiDayChart").innerHTML = data.by_day.length
      ? data.by_day.map(d => {
          const pct = Math.max((d.count / maxCount) * 100, d.count > 0 ? 2 : 0);
          return `<div class="bar-row">
            <div class="bar-label">${d.date.slice(5)}</div>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
            <div class="bar-count">${d.count}</div>
          </div>`;
        }).join("")
      : `<div class="meta" style="padding:16px;">No API calls in this date range.</div>`;

    // By API table
    $("#apiByApiTable tbody").innerHTML = data.by_api.map(a => `<tr>
      <td><strong>${rcEsc(a.api_name)}</strong></td>
      <td class="meta">${rcEsc(a.model || "–")}</td>
      <td>${a.total_calls}</td>
      <td style="color:var(--ok)">${a.successful}</td>
      <td style="color:${a.failed > 0 ? 'var(--err)' : 'var(--muted)'}">${a.failed}</td>
      <td class="meta">${a.avg_duration_ms != null ? a.avg_duration_ms + " ms" : "–"}</td>
      <td>₹${Number(a.estimated_charged || 0).toFixed(2)}</td>
    </tr>`).join("") || `<tr><td colspan="7" class="meta" style="padding:12px;">No API calls recorded in this date range.</td></tr>`;

    // Recent calls
    $("#apiRecentTable tbody").innerHTML = data.recent.map(r => `<tr>
      <td class="meta">${r.created_at}</td>
      <td><strong>${rcEsc(r.api_name)}</strong></td>
      <td class="meta">${rcEsc(r.model || "–")}</td>
      <td><span class="badge ${r.success ? 'confirmed' : 'failed'}">${r.success ? "OK" : "FAIL"}</span></td>
      <td class="meta">${r.duration_ms != null ? r.duration_ms + " ms" : "–"}</td>
      <td>${r.charge_amount != null ? `₹${Number(r.charge_amount).toFixed(2)}` : "Rate not set"}</td>
      <td class="meta" style="max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${rcEsc(r.error_message || '')}">${rcEsc(r.error_message || "–")}</td>
    </tr>`).join("") || `<tr><td colspan="7" class="placeholder">No recent calls.</td></tr>`;

    $("#apiUserCallsTable tbody").innerHTML = (data.by_user || []).map(user => `<tr>
      <td><strong>${rcEsc(user.full_name || user.email)}</strong><div class="meta">${rcEsc(user.email)}</div></td>
      <td>${user.total_calls}</td><td style="color:var(--ok)">${user.successful}</td>
      <td style="color:${user.failed ? 'var(--err)' : 'var(--muted)'}">${user.failed}</td>
      <td>₹${Number(user.estimated_charged || 0).toFixed(2)}</td>
    </tr>`).join("") || `<tr><td colspan="5" class="placeholder">No Surepass calls recorded in this date range.</td></tr>`;
  } catch(e) {
    console.error("api dashboard", e);
    const message = "Could not load API usage. Check the selected date range and try again.";
    appSay(message, { tone: "err", action: { label: "Retry", fn: () => refreshApiDashboard() } });
    $("#apiStatGrid").innerHTML = `<div class="card meta" role="alert">${message}</div>`;
    $("#apiByApiTable tbody").innerHTML = `<tr><td colspan="7" class="placeholder">${message}</td></tr>`;
    $("#apiRecentTable tbody").innerHTML = `<tr><td colspan="7" class="placeholder">${message}</td></tr>`;
    $("#apiUserCallsTable tbody").innerHTML = `<tr><td colspan="5" class="placeholder">${message}</td></tr>`;
  } finally { pgBandEnd("#apiBand", turn); }
}
