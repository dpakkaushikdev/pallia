"""The app's own health, read off what it already records (24 Dec 2026).

Two mornings running nobody could sign in, and both times the signature was in plain sight minutes before: the
pooler full of sessions "idle in transaction", and, on the second, one account sending 500 requests a minute. Nobody
was looking. This reads the request log (``api_usage_events``, which now carries how long each request took) and the
database's own view of its sessions, for an admin's Health page (``snapshot``) and for a job every five minutes
(``check``) that tells every admin, through the in-app bell, the moment either passes a line. Everything here is
read-only but the pruning of the log and the notes it leaves.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import engine
from app.models import ApiUsageEvent, EeeTaxiNotification, User, UserRole
from app.services import eee_taxi_jobs as jobs
from app.services.eee_taxi_notifications import KINDS, notify_user, response
from app.utils.clock import utcnow

STUCK_SECONDS = settings.health_stuck_seconds          # a session idle in a transaction this long is one a frozen or starved request left behind
FLOOD_PER_5_MIN = settings.health_flood_per_5_min       # one account past this in five minutes is a loop or a script, not a person
SLOW_MS = settings.health_slow_ms              # a request slower than this is worth a line on the page
ERRORS_PER_5_MIN = settings.health_errors_per_5_min       # server errors in five minutes worth a warning
KEEP_LOG_DAYS = settings.health_keep_log_days          # the request log is pruned behind this
REMIND_MINUTES = 30         # the same warning is not repeated to the admins sooner than this
HEALTH_KIND = "health"
MINUTES_ON_PAGE = 60
BY_ACCOUNT_MINUTES = 5
FAILED_HOURS = 24
TOP = 12


def _utc(at: datetime) -> str:
    """Live's column carries a time zone and a new database's does not: the page gets one shape, in UTC."""
    return at.replace(tzinfo=None).isoformat(timespec="seconds") + "Z"


def _minute(at: datetime) -> str:
    return at.strftime("%H:%M")


def requests_by_minute(db: Session, minutes: int = MINUTES_ON_PAGE, now: datetime | None = None) -> list[dict]:
    """One line a minute, newest first: requests, server errors, the slowest request. Grouped here, not in SQL,
    so SQLite and Postgres read alike; an hour of the log is a few thousand small rows at most."""
    now = now or utcnow()
    since = now - timedelta(minutes=minutes)
    rows = db.query(ApiUsageEvent.created_at, ApiUsageEvent.status_code, ApiUsageEvent.duration_ms).filter(ApiUsageEvent.created_at >= since).all()
    by: dict[str, dict] = {}
    for at, status, took in rows:
        line = by.setdefault(_minute(at), {"minute": _minute(at), "requests": 0, "errors": 0, "slowest_ms": 0})
        line["requests"] += 1
        if status >= 500:
            line["errors"] += 1
        if took and took > line["slowest_ms"]:
            line["slowest_ms"] = took
    return sorted(by.values(), key=lambda line: line["minute"], reverse=True)


def requests_by_account(db: Session, minutes: int = BY_ACCOUNT_MINUTES, now: datetime | None = None) -> list[dict]:
    """Who is calling, busiest first, over the last ``minutes``; a signed-out caller is one line."""
    now = now or utcnow()
    since = now - timedelta(minutes=minutes)
    rows = db.query(ApiUsageEvent.user_id, ApiUsageEvent.path, ApiUsageEvent.status_code).filter(ApiUsageEvent.created_at >= since).all()
    counts: dict[str | None, dict] = defaultdict(lambda: {"requests": 0, "errors": 0, "paths": defaultdict(int)})
    for user_id, path, status in rows:
        line = counts[user_id]
        line["requests"] += 1
        line["errors"] += status >= 500
        line["paths"][path] += 1
    names = {}
    if any(key for key in counts):
        for user in db.query(User).filter(User.id.in_([key for key in counts if key])).all():
            names[user.id] = {"email": user.email, "name": user.full_name or "", "driver": bool(user.driver_id)}
    out = []
    for user_id, line in counts.items():
        who = names.get(user_id, {"email": "(signed out)", "name": "", "driver": False})
        top_path = max(line["paths"].items(), key=lambda item: item[1])
        out.append({"user_id": user_id, **who, "requests": line["requests"], "errors": line["errors"],
                    "top_path": top_path[0], "top_path_count": top_path[1]})
    return sorted(out, key=lambda line: line["requests"], reverse=True)


def slow_requests(db: Session, minutes: int = MINUTES_ON_PAGE, now: datetime | None = None, most: int = TOP) -> list[dict]:
    now = now or utcnow()
    since = now - timedelta(minutes=minutes)
    rows = (db.query(ApiUsageEvent).filter(ApiUsageEvent.created_at >= since, ApiUsageEvent.duration_ms >= SLOW_MS)
            .order_by(ApiUsageEvent.duration_ms.desc()).limit(most).all())
    return [{"at": _utc(row.created_at), "path": row.path, "method": row.method,
             "status": row.status_code, "duration_ms": row.duration_ms} for row in rows]


def failed_requests(db: Session, hours: int = FAILED_HOURS, now: datetime | None = None, most: int = TOP) -> list[dict]:
    """The latest server errors with the reference the user was shown and where the code broke. Vercel's own log is a
    live tail that forgets, so this is the only place a reference can be looked up afterwards."""
    now = now or utcnow()
    rows = (db.query(ApiUsageEvent).filter(ApiUsageEvent.created_at >= now - timedelta(hours=hours), ApiUsageEvent.status_code >= 500)
            .order_by(ApiUsageEvent.created_at.desc()).limit(most).all())
    return [{"at": _utc(row.created_at), "path": row.path, "method": row.method, "status": row.status_code,
             "request_id": row.request_id or "", "error": row.error or ""} for row in rows]


def stuck_sessions(db: Session) -> dict:
    """The pooler's sessions idle in a transaction longer than STUCK_SECONDS, which is what both outage mornings
    looked like from the database. Postgres only; on SQLite there is no pooler and nothing to read."""
    if engine.dialect.name != "postgresql":
        return {"available": False, "reason": "not Postgres", "count": 0, "sessions": []}
    try:
        rows = db.execute(text("""
            select pid, extract(epoch from now() - state_change)::int as idle_s, extract(epoch from now() - xact_start)::int as xact_s,
                   left(coalesce(query, ''), 90) as query
            from pg_stat_activity
            where datname = current_database() and state = 'idle in transaction'
              and now() - state_change > make_interval(secs => :secs)
            order by state_change""" ), {"secs": STUCK_SECONDS}).fetchall()
        total = db.execute(text("select count(*) from pg_stat_activity where datname = current_database() and application_name = 'Supavisor'")).scalar()
        db.rollback()   # a read of pg_stat_activity is not worth a transaction left open behind it
        return {"available": True, "count": len(rows), "pooled_now": int(total or 0),
                "sessions": [{"pid": pid, "idle_s": idle, "xact_s": xact, "query": query} for pid, idle, xact, query in rows]}
    except Exception as exc:   # pragma: no cover - a pooler that refuses the catalogue is reported, never raised
        db.rollback()
        return {"available": False, "reason": str(exc)[:160], "count": 0, "sessions": []}


def pool_status() -> dict:
    pool = engine.pool
    out = {"description": pool.status()}
    for name in ("size", "checkedin", "checkedout", "overflow"):
        method = getattr(pool, name, None)
        if callable(method):
            try:
                out[name] = method()
            except Exception:   # pragma: no cover
                pass
    return out


def recent_warnings(db: Session, most: int = TOP) -> list[dict]:
    rows = (db.query(EeeTaxiNotification).filter(EeeTaxiNotification.kind == HEALTH_KIND)
            .order_by(EeeTaxiNotification.created_at.desc()).limit(most * 4).all())
    seen, out = set(), []
    for note in rows:   # one line a warning, however many admins it went to
        key = (note.title, note.created_at.replace(second=0, microsecond=0))
        if key in seen:
            continue
        seen.add(key)
        out.append(response(note))
    return out[:most]


def snapshot(db: Session, now: datetime | None = None) -> dict:
    """Everything the Health page shows, in one read."""
    now = now or utcnow()
    by_minute = requests_by_minute(db, now=now)
    last5 = [line for line in by_minute[:BY_ACCOUNT_MINUTES]]
    return {
        "at": now.isoformat(timespec="seconds") + "Z",
        "limits": {"stuck_seconds": STUCK_SECONDS, "flood_per_5_min": FLOOD_PER_5_MIN, "slow_ms": SLOW_MS,
                   "errors_per_5_min": ERRORS_PER_5_MIN, "keep_log_days": KEEP_LOG_DAYS},
        "requests_5_min": sum(line["requests"] for line in last5),
        "errors_5_min": sum(line["errors"] for line in last5),
        "by_minute": by_minute,
        "by_account": requests_by_account(db, now=now),
        "slow": slow_requests(db, now=now),
        "failed": failed_requests(db, now=now),
        "stuck": stuck_sessions(db),
        "pool": pool_status(),
        "jobs": jobs.last_runs(db),
        "warnings": recent_warnings(db),
    }


def findings(db: Session, now: datetime | None = None) -> list[dict]:
    """What is wrong right now, each as a title and a line of detail. Empty when all is well."""
    now = now or utcnow()
    found = []
    stuck = stuck_sessions(db)
    if stuck["count"]:
        oldest = max(session["idle_s"] for session in stuck["sessions"])
        found.append({"like": "% stuck idle in transaction",
                      "title": f"{stuck['count']} database session{'s' if stuck['count'] > 1 else ''} stuck idle in transaction",
                      "text": f"The oldest for {oldest // 60} min {oldest % 60} s. This is how the app looked the mornings of 23 and 24 Dec 2026 before "
                              "nobody could sign in. Open Admin, Health."})
    for line in requests_by_account(db, now=now):
        if line["requests"] >= FLOOD_PER_5_MIN:
            found.append({"like": f"{line['email']} sent % requests in %",
                          "title": f"{line['email']} sent {line['requests']} requests in {BY_ACCOUNT_MINUTES} minutes",
                          "text": f"Most of them {line['top_path']} ({line['top_path_count']}). A page in a loop, or a script. "
                                  "Their requests are being limited; ask them to close and reopen the app."})
    errors = sum(line["errors"] for line in requests_by_minute(db, minutes=BY_ACCOUNT_MINUTES, now=now))
    if errors >= ERRORS_PER_5_MIN:
        found.append({"like": "% server errors in %",
                      "title": f"{errors} server errors in {BY_ACCOUNT_MINUTES} minutes",
                      "text": "Requests are failing with 500 or 503. Open Admin, Health, and Vercel's logs."})
    return found


def _already_told(db: Session, like: str, now: datetime) -> bool:
    """Told of this kind of trouble in the last REMIND_MINUTES. By the title's shape and not its words: the count in it
    changes every five minutes, and matched whole, an hour's flood was twelve notes an admin where two were meant."""
    since = now - timedelta(minutes=REMIND_MINUTES)
    return db.query(EeeTaxiNotification.id).filter(EeeTaxiNotification.kind == HEALTH_KIND, EeeTaxiNotification.title.like(like),
                                                   EeeTaxiNotification.created_at >= since).first() is not None


def prune_log(db: Session, now: datetime | None = None) -> int:
    now = now or utcnow()
    cutoff = now - timedelta(days=KEEP_LOG_DAYS)
    gone = db.query(ApiUsageEvent).filter(ApiUsageEvent.created_at < cutoff).delete(synchronize_session=False)
    db.commit()
    return int(gone or 0)


def check(db: Session, now: datetime | None = None) -> dict:
    """The job: look, tell the admins what is new, prune the log. Each warning goes once in REMIND_MINUTES."""
    assert HEALTH_KIND in KINDS
    now = now or utcnow()
    found = findings(db, now=now)
    admins = db.query(User).filter(User.role == UserRole.ADMIN, User.is_active.is_(True)).all()
    told = 0
    for finding in found:
        if _already_told(db, finding["like"], now):
            continue
        for admin in admins:
            notify_user(db, admin.id, HEALTH_KIND, finding["title"], finding["text"])
            told += 1
        logger.warning("Health: {} -- {}", finding["title"], finding["text"])
    db.commit()
    pruned = prune_log(db, now=now)
    return {"findings": [finding["title"] for finding in found], "told": told, "pruned": pruned}
