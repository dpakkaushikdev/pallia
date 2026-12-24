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
  const table = (heads, rows, empty) => `<div class="ed-table-wrap"><table class="data-table"><thead><tr>${heads.map(h => `<th>${h}</th>`).join("")}</tr></thead>
    <tbody>${rows.join("") || `<tr><td colspan="${heads.length}" class="hr-empty">${empty}</td></tr>`}</tbody></table></div>`;
  const card = (title, body) => `<div class="card hl-card"><div class="card-title">${title}</div>${body}</div>`;
  $("#hlBody").innerHTML =
    card("Requests by minute, last hour", table(["Minute (UTC)", "Requests", "Errors", "Slowest"],
      d.by_minute.map(l => `<tr><td>${pgEsc(l.minute)}</td><td class="num">${pgNum(l.requests)}</td><td class="num">${l.errors ? `<b class="ch-no">${l.errors}</b>` : "0"}</td><td class="num">${hlMs(l.slowest_ms)}</td></tr>`), "Nothing in the last hour."))
    + card("Requests by account, last 5 minutes", table(["Account", "Requests", "Errors", "Mostly"],
      d.by_account.map(a => `<tr${a.requests >= d.limits.flood_per_5_min ? ' class="hr-flag"' : ""}><td><b>${pgEsc(a.email)}</b>${a.name ? `<span class="hr-sub">${pgEsc(a.name)}${a.driver ? " · driver" : ""}</span>` : ""}</td>
        <td class="num">${pgNum(a.requests)}</td><td class="num">${a.errors || "0"}</td><td>${pgEsc(a.top_path)} <span class="meta">×${a.top_path_count}</span></td></tr>`), "Nobody in the last 5 minutes."))
    + card(`Slow requests, last hour (over ${hlMs(d.limits.slow_ms)})`, table(["When", "Request", "Status", "Took"],
      d.slow.map(s => `<tr><td>${hlWhen(s.at)}</td><td>${pgEsc(s.method)} ${pgEsc(s.path)}</td><td>${s.status}</td><td class="num">${hlMs(s.duration_ms)}</td></tr>`), "None."))
    + card("Failed requests, last 24 hours", table(["When", "Request", "Status", "Reference", "Where it broke"],
      d.failed.map(f => `<tr><td>${hlWhen(f.at)}</td><td>${pgEsc(f.method)} ${pgEsc(f.path)}</td><td>${f.status}</td><td><code>${pgEsc(f.request_id || "–")}</code></td><td>${pgEsc(f.error || "–")}</td></tr>`), "None."))
    + card("Database sessions idle in a transaction", stuck.available
      ? table(["PID", "Idle for", "Transaction age", "Last query"], stuck.sessions.map(s => `<tr><td>${s.pid}</td><td class="num">${s.idle_s} s</td><td class="num">${s.xact_s} s</td><td class="cut" title="${pgEsc(s.query)}">${pgEsc(s.query)}</td></tr>`), `None over ${d.limits.stuck_seconds} s. ${stuck.pooled_now} pooled sessions in all.`)
      : `<p class="meta">Not available: ${pgEsc(stuck.reason)}</p>`)
    + card("Scheduled jobs", table(["Job", "Started", "Finished", "Note"],
      d.jobs.map(j => `<tr><td><b>${pgEsc(j.name)}</b></td><td>${hlWhen(j.started_at)}</td><td>${hlWhen(j.finished_at)}</td><td class="cut" title="${pgEsc(j.note || "")}">${pgEsc(j.note || "")}</td></tr>`), "No job has run yet."))
    + card("Warnings the health job sent", table(["When", "Warning", "Detail"],
      d.warnings.map(w => `<tr><td>${hlWhen(w.at)}</td><td><b>${pgEsc(w.title)}</b></td><td>${pgEsc(w.text)}</td></tr>`), "None so far."))
    + `<p class="meta">This instance's pool: ${pgEsc(d.pool.description || "")}. The request log is kept ${d.limits.keep_log_days} days.</p>`;
}
