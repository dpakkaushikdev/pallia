"""FastAPI application entrypoint.

Wires:
  * the routers in app/api, EEE-Taxi's behind the rights check
  * what every request passes through, outermost first: every_answer (its reference and the headers), throttle,
    capture_api_usage (the request log, and the answer when the code breaks)
  * /  (static UI)
"""
from __future__ import annotations

import mimetypes
import re
import time
import traceback
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from jose import jwt
from loguru import logger
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.concurrency import run_in_threadpool

from app import __version__
from app.services.auth import check_eee_right
from app.services.file_store import FileStoreError
from app.services.rate_limit import RateLimiter
from app.utils.assets import script_version
from app.api import admin_health as admin_health_api
from app.api import auth as auth_api
from app.api import cron as cron_api
from app.api import dashboard as dashboard_api
from app.api import eee_taxi as eee_taxi_api
from app.api import eee_taxi_documents as eee_taxi_documents_api
from app.api import eee_taxi_cost_centres as eee_taxi_cost_centres_api
from app.api import eee_taxi_clients as eee_taxi_clients_api
from app.api import eee_taxi_rates as eee_taxi_rates_api
from app.api import eee_taxi_tally as eee_taxi_tally_api
from app.api import eee_taxi_vehicles as eee_taxi_vehicles_api
from app.api import eee_taxi_drivers as eee_taxi_drivers_api
from app.api import eee_taxi_challans as eee_taxi_challans_api
from app.api import eee_taxi_fleet as eee_taxi_fleet_api
from app.api import eee_taxi_khata as eee_taxi_khata_api
from app.api import eee_taxi_gate as eee_taxi_gate_api
from app.api import eee_taxi_rental as eee_taxi_rental_api
from app.api import eee_taxi_expense_master as eee_taxi_expense_master_api
from app.api import eee_taxi_expenses as eee_taxi_expenses_api
from app.api import eee_taxi_about as eee_taxi_about_api
from app.api import eee_taxi_home as eee_taxi_home_api
from app.api import eee_taxi_masters as eee_taxi_masters_api
from app.api import eee_taxi_notifications as eee_taxi_notifications_api
from app.api import eee_taxi_driver_portal as eee_taxi_driver_portal_api
from app.api import eee_taxi_app_attendance as eee_taxi_app_attendance_api
from app.api import eee_taxi_maintenance as eee_taxi_maintenance_api
from app.api import eee_taxi_spares as eee_taxi_spares_api
from app.api import eee_taxi_driver_entries as eee_taxi_driver_entries_api
from app.api import eee_taxi_cash_collection as eee_taxi_cash_collection_api
from app.api import eee_taxi_assets as eee_taxi_assets_api
from app.api import eee_taxi_reports as eee_taxi_reports_api
from app.api import eee_taxi_revenue as eee_taxi_revenue_api
from app.api import eee_taxi_hiring as eee_taxi_hiring_api
from app.api import eee_taxi_hr as eee_taxi_hr_api
from app.api import eee_taxi_mis as eee_taxi_mis_api
from app.api import pallia_verification as pallia_verification_api
from app.api import rate_cards as rate_cards_api
from app.config import settings
from app.database import SessionLocal, init_db
from app.models import ApiUsageEvent, User
from app.utils.logging_config import setup_logging


THREADS = settings.worker_threads   # anyio's thread pool for sync endpoints and the usage log (its default is 40)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("Starting Pallia webapp v{}", __version__)
    settings.refuse_unsafe()
    settings.ensure_dirs()
    init_db()
    # Every plain `def` endpoint and the usage log run on anyio's thread pool, 40 threads by default. On 24 Dec
    # 2026 a flood of slow requests used them all, and every other request's session sat idle in a transaction
    # waiting for a thread. The limit per account is the real guard; this gives honest bursts more room.
    anyio.to_thread.current_default_thread_limiter().total_tokens = THREADS
    yield
    logger.info("Shutting down")


app = FastAPI(
    title="Pallia Trans Billing Automation",
    version=__version__,
    lifespan=lifespan,
)


# Every EEE-Taxi request is checked against the user's rights by page (app/services/eee_rights.py).
_EEE_RIGHTS = [Depends(check_eee_right)]

app.include_router(auth_api.router)
app.include_router(admin_health_api.router)
app.include_router(dashboard_api.router)
app.include_router(eee_taxi_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_documents_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_rates_api.router, dependencies=_EEE_RIGHTS)
app.include_router(rate_cards_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_cost_centres_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_clients_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_tally_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_vehicles_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_drivers_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_hr_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_hiring_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_challans_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_khata_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_gate_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_rental_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_expenses_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_expense_master_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_masters_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_home_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_about_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_notifications_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_fleet_api.router, dependencies=_EEE_RIGHTS)
# Intellicar's data push: no user behind it, a shared secret in a header instead (app/api/eee_taxi_fleet.py).
app.include_router(eee_taxi_fleet_api.push_router)
# Vercel's cron: no user behind it either, the CRON_SECRET it sends instead (app/api/cron.py, vercel.json).
app.include_router(cron_api.router)
app.include_router(eee_taxi_driver_portal_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_app_attendance_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_maintenance_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_spares_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_driver_entries_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_cash_collection_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_assets_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_revenue_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_reports_api.router, dependencies=_EEE_RIGHTS)
app.include_router(eee_taxi_mis_api.router, dependencies=_EEE_RIGHTS)
app.include_router(pallia_verification_api.router)


# Usage events are written BEFORE the answer goes out, never after it (23 Dec 2026). They used to go to a
# background thread so the response would not wait for analytics -- and on Vercel that is exactly wrong: an
# instance is frozen the moment it has answered, and a thread frozen halfway through its transaction left a
# database session "idle in transaction" through the pooler for as long as the instance slept (one was found
# 11 minutes into this logger's own SELECT on users, earlier eight of them, one mid-INSERT). The pooler has a
# handful of backends; enough frozen transactions and there were none left: a cold login waited 37 seconds for
# a connection, Vercel's log read "engine.raw_connection()" on static files, and the phones saw a bare 500.
# One session, one transaction, two cheap round trips in-region, awaited off the event loop; a failure is
# logged and never fails the request.

# Requests that are not user activity and are not worth a database write.
# The page itself, its service worker and the app link file are among them: with the pool full, the sign-in page
# must not wait on a connection it has no use for (the limiter leaves the same paths alone).
_UNTRACKED_PATHS = ("/healthz", "/static/", "/favicon.ico", "/sw.js", "/.well-known/")


def _caller(auth_header: str) -> str | None:
    """The e-mail in a bearer token, or None. The signature is checked, so a forged token names nobody."""
    if not auth_header.startswith("Bearer "):
        return None
    try:
        return jwt.decode(auth_header.split(" ", 1)[1], settings.auth_jwt_secret, algorithms=["HS256"]).get("sub")
    except Exception:
        return None


def _record_usage(auth_header: str, path: str, method: str, status_code: int, duration_ms: int,
                  request_id: str = "", error: str = "") -> None:
    email = _caller(auth_header)
    try:
        with SessionLocal() as db:  # type: ignore[call-arg]
            user_id = None
            if email:
                user_id = db.query(User.id).filter(User.email == email, User.is_active.is_(True)).scalar()
            db.add(ApiUsageEvent(user_id=user_id, path=path, method=method, status_code=status_code, duration_ms=duration_ms,
                                 request_id=request_id or None, error=error or None))
            db.commit()
    except Exception:
        logger.exception("Failed to record API usage event")


def _where_it_broke(exc: BaseException) -> str:
    """"KeyError in app/services/eee_taxi_mis.py:412 fill": the last line of our own code on the way down. The error's
    message is left out, as it can quote what was being saved."""
    ours = [frame for frame in traceback.extract_tb(exc.__traceback__) if f"{Path(__file__).parent}" in str(Path(frame.filename))]
    at = f" in app/{Path(ours[-1].filename).relative_to(Path(__file__).parent).as_posix()}:{ours[-1].lineno} {ours[-1].name}" if ours else ""
    return f"{type(exc).__name__}{at}"[:200]


@app.middleware("http")
async def capture_api_usage(request: Request, call_next):
    """The request log, and the answer when the code breaks (Q-7, 24 Dec 2026). An error nobody handled used to pass
    straight through here: plain text to the browser, no security headers, and no row, so the health job's count of
    server errors could not see the one kind that matters."""
    started = time.monotonic()
    path, request_id, error = request.url.path, request.state.request_id, ""
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.exception("Unhandled error on {} {}", request.method, path)
        error = _where_it_broke(exc)
        response = JSONResponse({"detail": f"Something went wrong on the server. If it happens again, tell the admin this reference: {request_id}.",
                                 "request_id": request_id}, status_code=500)
    if request.method != "OPTIONS" and path != "/" and not path.startswith(_UNTRACKED_PATHS):
        await run_in_threadpool(_record_usage, request.headers.get("Authorization", ""), path, request.method,
                                response.status_code, int((time.monotonic() - started) * 1000), request_id, error)
    return response


# The limit on one caller (app/services/rate_limit.py, 24 Dec 2026). Outside the request log on purpose: a refused request
# must cost no thread, no database connection and no log row. Static files, the page and the manifest are not
# API calls and are not counted. A signed-in caller is counted by account; a signed-out one by address, with
# five times the room, because a hub's WiFi puts a hundred drivers' phones behind one address and at 08:00 many
# of them sign in within the same minute.
limiter = RateLimiter(settings.rate_limit_per_minute)
limiter_signed_out = RateLimiter(settings.rate_limit_per_minute * 5)
_UNLIMITED_PATHS = ("/static/", "/favicon.ico", "/sw.js", "/.well-known/", "/healthz")


@app.middleware("http")
async def throttle(request: Request, call_next):
    path = request.url.path
    if request.method == "OPTIONS" or path == "/" or path.startswith(_UNLIMITED_PATHS):
        return await call_next(request)
    who = _caller(request.headers.get("Authorization", ""))
    if who:
        gate, key = limiter, f"user:{who}"
    else:
        address = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (request.client.host if request.client else "")
        gate, key = limiter_signed_out, f"ip:{address}"
    allowed, wait = gate.allow(key)
    if not allowed:
        logger.warning("Rate limit: {} refused on {} {}", key, request.method, path)
        return JSONResponse({"detail": f"Too many requests from this {'account' if who else 'address'}: {gate.per_minute} a minute at most. "
                                       f"Wait {wait} seconds. If the page keeps asking by itself, reload it and tell the admin."},
                            status_code=429, headers={"Retry-After": str(wait)})
    return await call_next(request)


@app.middleware("http")
async def every_answer(request: Request, call_next):
    """Outermost, so every answer has it, a 429 and a 500 included: the request's own reference, on every line the
    request logs and in X-Request-ID, and the security headers (18 Dec 2026: no sniffing of a file's type, the pages
    framed only by the site itself, no full address leaking to other sites; Vercel adds HSTS by itself)."""
    request.state.request_id = uuid.uuid4().hex[:12]
    with logger.contextualize(request_id=request.state.request_id):
        response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


@app.exception_handler(PoolTimeoutError)
async def database_busy(_: Request, exc: PoolTimeoutError):
    """No connection could be had in the pool's wait (app/database.py): say so and let go, rather than hold the
    function until the pooler recovers. The client retries; a frozen function would not have helped it."""
    logger.error("Database pool exhausted: {}", str(exc)[:200])
    return JSONResponse({"detail": "The database is busy right now. Wait a few seconds and try again."},
                        status_code=503, headers={"Retry-After": "5"})


@app.exception_handler(FileStoreError)
async def storage_unreachable(_: Request, exc: FileStoreError):
    """A file route that did not catch it itself: the file store could not be read or written just now. Said as that,
    with a 503, and not as an error nobody handled."""
    logger.warning("File storage: {}", str(exc)[:200])
    return JSONResponse({"detail": "The file could not be read from storage just now. Try again in a minute."}, status_code=503)


# --- Static UI ---
STATIC_DIR = Path(__file__).parent / "static"
mimetypes.add_type("application/manifest+json", ".webmanifest")   # the app's manifest, else served as octet-stream
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# "/static/eee_mis.js?v=20261218-4": the version a script tag carries. It is replaced by a hash of the file's own
# bytes when the page is served, so a changed script is fetched afresh without anyone bumping a number by hand, and
# an unchanged one stays cached for a year (18 Dec 2026; the tags in index.html keep a date as a placeholder).
_VERSION_TAG = re.compile(rb"(/static/([A-Za-z0-9_./-]+\.(?:js|css))\?v=)[A-Za-z0-9._-]+")
_index_cache: dict = {}


def _versioned_index() -> bytes:
    source = STATIC_DIR / "index.html"
    html = source.read_bytes()
    names = sorted({match.group(2).decode() for match in _VERSION_TAG.finditer(html)})
    files = [STATIC_DIR / name for name in names]
    stamp = (source.stat().st_mtime_ns, *(path.stat().st_mtime_ns if path.is_file() else 0 for path in files))
    if _index_cache.get("stamp") == stamp:
        return _index_cache["html"]
    # script_version is what anything else asking "which version is this browser running?" must use, so the
    # answers agree: the MIS compares its own tag with /mis/lookups' page_version (app/utils/assets.py).
    versions = {name: script_version(name, STATIC_DIR).encode() for name, path in zip(names, files) if path.is_file()}
    out = _VERSION_TAG.sub(lambda m: m.group(1) + versions[m.group(2).decode()] if m.group(2).decode() in versions else m.group(0), html)
    _index_cache.update(stamp=stamp, html=out)
    return out


@app.get("/")
def index():
    """Serve the single-page UI, each script tagged with a hash of its file (``_versioned_index``)."""
    # Serverless builds can give files identical timestamps. FileResponse's
    # size/timestamp ETag then stays unchanged after a same-length UI edit.
    return Response(_versioned_index(), media_type="text/html", headers={"Cache-Control": "no-store"})


@app.get("/sw.js")
def service_worker():
    """The service worker at the root, so its scope is the whole site (a file under /static would only cover /static)."""
    return Response((STATIC_DIR / "sw.js").read_bytes(), media_type="application/javascript",
                    headers={"Cache-Control": "no-cache"})


@app.get("/.well-known/assetlinks.json")
def asset_links():
    """The Android app's claim on this site (Digital Asset Links).

    The APK (a Trusted Web Activity, ``android/`` in the repo) opens this site full screen only while Chrome finds
    its signing key's SHA-256 fingerprint here. Keep the fingerprints of **both** the key we sign with and, when
    the app is ever put on the Play Store, Google's own signing key, or the browser bar comes back.
    """
    return Response((STATIC_DIR / "assetlinks.json").read_bytes(), media_type="application/json",
                    headers={"Cache-Control": "public, max-age=3600"})


@app.get("/healthz")
def healthz():
    return {"status": "ok", "version": __version__}
