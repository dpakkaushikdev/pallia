// Admin -> Health (24 Dec 2026): what the app records of itself, for an admin alone. Two mornings running nobody
// could sign in and the signature -- the pooler full of sessions idle in a transaction, one account sending 500
// requests a minute -- was in the database all along with nobody looking. One read (GET /api/admin/health), drawn
// on the page standard: cards, then requests by minute, requests by account, the slow requests, the stuck sessions,
// the pool and the jobs. Nothing here changes anything. Uses $, api, pgCards, pgEsc, pgNum, hrMoney from the others.
const HL_API = "/api/admin/health";
let _hl = { data: null, started: false };

function hlInit() {
  if (!_hl.started) _hl.started = true;
  hlLoad();
}
function hlSay(text, retry = null) { appSay(text, { tone: retry ? "err" : "info", action: retry ? { label: "Retry", fn: retry } : null }); }
function hlWhen(iso) { return iso ? whenText(iso, { seconds: true }) : "–"; }
function hlMs(ms) { return ms == null ? "–" : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`; }

async function hlLoad() {
  $("#hlPane").classList.add("mis-loading");
  try {
    _hl.data = await api(HL_API);
    hlRender();
    hlSay("");
  } catch (error) { hlSay("Could not read the app's health: " + error.message, () => hlLoad()); }
  finally { $("#hlPane").classList.remove("mis-loading"); }
}

function hlRender() {
  const d = _hl.data;
  if (!d) return;
  const busiest = d.by_account[0];
  const stuck = d.stuck;
  const slow = d.slow.length;
  $("#hlSub").textContent = `As of ${hlWhen(d.at)} · ${d.requests_5_min} requests in the last 5 minutes`;
  pgCards("#hlCards", [
    { key: "requests", label: "Requests, 5 min", value: pgNum(d.requests_5_min), tone: "lead",
      note: d.errors_5_min ? `${d.errors_5_min} server errors` : "No server errors" },
    { key: "busiest", label: "Busiest account", value: busiest ? pgNum(busiest.requests) : "0",
      note: busiest ? `${busiest.email}${busiest.requests >= d.limits.flood_per_5_min ? " · flooding" : ""}` : "Nobody in 5 minutes",
      tone: busiest && busiest.requests >= d.limits.flood_per_5_min ? "bad" : "" },
    { key: "stuck", label: "Stuck sessions", value: stuck.available ? pgNum(stuck.count) : "–",
      note: stuck.available ? (stuck.count ? `idle in transaction over ${d.limits.stuck_seconds} s` : `${stuck.pooled_now} pooled sessions, none stuck`) : stuck.reason,
      tone: stuck.count ? "bad" : "" },
    { key: "pool", label: "Pool in use", value: `${d.pool.checkedout ?? "–"} / ${(d.pool.size ?? 0) + Math.max(0, d.pool.overflow ?? 0)}`,
      note: "connections of this instance" },
    { key: "slow", label: "Slow requests, 1 h", value: pgNum(slow), note: `over ${hlMs(d.limits.slow_ms)}`, tone: slow ? "warn" : "" },
    { key: "warnings", label: "Warnings sent", value: pgNum(d.warnings.length), note: d.warnings.length ? `last ${hlWhen(d.warnings[0].at)}` : "none recorded" },
  ]);
  // A card a table: [column name, cell, number?] a column.
  const card = (title, rows, empty, columns, rowClass) => `<div class="card hl-card"><div class="card-title">${title}</div><div class="ed-table-wrap">`
    + pgMini({ rows, empty, rowClass, columns: columns.map(([name, cell, number]) => ({ name, cell, number: !!number })) }) + "</div></div>";
  const cut = text => `<span class="cut" title="${pgEsc(text || "")}">${pgEsc(text || "")}</span>`, request = one => `${pgEsc(one.method)} ${pgEsc(one.path)}`;
  $("#hlBody").innerHTML =
    card("Requests by minute, last hour", d.by_minute, "Nothing in the last hour.", [["Minute (UTC)", l => pgEsc(l.minute)], ["Requests", l => pgNum(l.requests), 1],
      ["Errors", l => (l.errors ? `<b class="ch-no">${l.errors}</b>` : "0"), 1], ["Slowest", l => hlMs(l.slowest_ms), 1]])
    + card("Requests by account, last 5 minutes", d.by_account, "Nobody in the last 5 minutes.", [
      ["Account", a => `<b>${pgEsc(a.email)}</b>${a.name ? `<span class="hr-sub">${pgEsc(a.name)}${a.driver ? " · driver" : ""}</span>` : ""}`],
      ["Requests", a => pgNum(a.requests), 1], ["Errors", a => String(a.errors || 0), 1], ["Mostly", a => `${pgEsc(a.top_path)} <span class="meta">×${a.top_path_count}</span>`],
    ], a => (a.requests >= d.limits.flood_per_5_min ? "hr-flag" : ""))
    + card(`Slow requests, last hour (over ${hlMs(d.limits.slow_ms)})`, d.slow, "None.", [["When", s => hlWhen(s.at)], ["Request", request], ["Status", s => String(s.status)], ["Took", s => hlMs(s.duration_ms), 1]])
    + card("Failed requests, last 24 hours", d.failed, "None.", [["When", f => hlWhen(f.at)], ["Request", request], ["Status", f => String(f.status)],
      ["Reference", f => `<code>${pgEsc(f.request_id || "–")}</code>`], ["Where it broke", f => pgEsc(f.error || "–")]])
    + card("Database sessions idle in a transaction", stuck.available ? stuck.sessions : [], stuck.available ? `None over ${d.limits.stuck_seconds} s. ${stuck.pooled_now} pooled sessions in all.` : `Not available: ${stuck.reason}`, [
      ["PID", s => String(s.pid)], ["Idle for", s => `${s.idle_s} s`, 1], ["Transaction age", s => `${s.xact_s} s`, 1], ["Last query", s => cut(s.query)]])
    + card("Scheduled jobs", d.jobs, "No job has run yet.", [["Job", j => `<b>${pgEsc(j.name)}</b>`], ["Started", j => hlWhen(j.started_at)], ["Finished", j => hlWhen(j.finished_at)], ["Note", j => cut(j.note)]])
    + card("Warnings the health job sent", d.warnings, "None so far.", [["When", w => hlWhen(w.at)], ["Warning", w => `<b>${pgEsc(w.title)}</b>`], ["Detail", w => pgEsc(w.text)]])
    + `<p class="meta">This instance's pool: ${pgEsc(d.pool.description || "")}. The request log is kept ${d.limits.keep_log_days} days.</p>`;
}
