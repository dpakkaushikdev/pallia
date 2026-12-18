"""Truein (the attendance system): the staff list and a day's punches.

Truein reads its key from a header named exactly ``Subscription-key``. ``urllib``
rewrites header names to ``Subscription-Key``, and Truein then answers "You are
unauthorized" (the same reply it gives when no key is sent). ``http.client``
sends the name as written, so every call goes through it.

Limits seen on the live service: one staff-list call a minute, one punches call
every 40 seconds. Callers must not ask more often than that.
"""
from __future__ import annotations

import http.client
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from app.config import settings
from app.utils.clock import utcnow

HOST = "api.truein.com"
BASE_PATH = "/apis/ext/attendance/v1.0/"
TIMEOUT_SECONDS = 20
MAX_PAGES = 20


class TrueinError(Exception):
    """Truein could not be reached, or refused the request."""


def is_configured() -> bool:
    return bool(settings.truein_subscription_key)


def _get(endpoint: str, params: dict[str, str]) -> dict:
    if not is_configured():
        raise TrueinError("The Truein key is not set.")
    connection = http.client.HTTPSConnection(HOST, timeout=TIMEOUT_SECONDS)
    try:
        connection.request("GET", f"{BASE_PATH}{endpoint}?{urlencode(params)}",
                           headers={"Subscription-key": settings.truein_subscription_key,
                                    "Content-Type": "application/json"})
        body = json.loads(connection.getresponse().read().decode("utf-8", "replace"))
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise TrueinError(f"Truein could not be reached: {exc}") from exc
    finally:
        connection.close()
    if not isinstance(body, dict) or str(body.get("code")) != "200":
        message = body.get("message") if isinstance(body, dict) else body
        raise TrueinError(f"Truein said: {str(message)[:200]}")
    return body


def _all_pages(endpoint: str, params: dict[str, str]) -> list[dict]:
    """Every row of a list. Today's lists fit in one page; a second page inside the rate limit raises."""
    rows: list[dict] = []
    last_uid = "0"
    for _ in range(MAX_PAGES):
        body = _get(endpoint, {**params, "lastUid": last_uid})
        page = body.get("data") or []
        rows += [row for row in page if isinstance(row, dict)]
        if str(body.get("more_rows", body.get("moreRows", "0"))) != "1" or not page:
            break
        last_uid = str(body.get("last_uid") or "")
    return rows


def fetch_staff() -> list[dict]:
    """Everyone in Truein, active and inactive (``empId``, ``name``, ``mobile``, ``status``, ...)."""
    return _all_pages("getEmployeeDtls", {})


def fetch_punches(day: date) -> list[dict]:
    """Clock-ins of one day (``empid``, ``inTime``, ``outTime``; ``outTime`` is "-" until the person clocks out)."""
    return _all_pages("inOutDtls", {"from_date": day.isoformat(), "to_date": day.isoformat()})


# ---- Token APIs (sites, shifts, the attendance summary) ----
# These use Truein's second key pair: it is exchanged for a token that lasts a day by Truein's page, an hour by
# its reply; the token is kept for the shorter time, in this process only.

TOKEN_LIFE = timedelta(minutes=50)
SUMMARY_MAX_DAYS = 31
_token: tuple[str, datetime] | None = None
# A month of days is read side by side: without the lock, calls that find no token would each ask for one.
_token_lock = threading.Lock()


def has_timesheet_keys() -> bool:
    return bool(settings.truein_access_key_id and settings.truein_secret_access_key)


def _request(method: str, path: str, headers: dict[str, str], body: dict | None = None) -> dict:
    connection = http.client.HTTPSConnection(HOST, timeout=TIMEOUT_SECONDS)
    try:
        connection.request(method, path, body=json.dumps(body) if body is not None else None,
                           headers={"Content-Type": "application/json", **headers})
        reply = json.loads(connection.getresponse().read().decode("utf-8", "replace"))
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise TrueinError(f"Truein could not be reached: {exc}") from exc
    finally:
        connection.close()
    if not isinstance(reply, dict) or str(reply.get("code")) != "200":
        message = reply.get("message") if isinstance(reply, dict) else reply
        raise TrueinError(f"Truein said: {str(message)[:200]}")
    return reply


def _access_token() -> str:
    global _token
    if not has_timesheet_keys():
        raise TrueinError("The Truein attendance keys are not set.")
    with _token_lock:
        if _token and _token[1] > utcnow():
            return _token[0]
        reply = _request("POST", "/connect/token", {}, {
            "access_key_id": settings.truein_access_key_id, "secret_access_key": settings.truein_secret_access_key,
            "grant_type": "client_credentials"})
        data = reply.get("data")
        first = data[0] if isinstance(data, list) and data else data
        token = str(first.get("access_token") or "") if isinstance(first, dict) else ""
        if not token:
            raise TrueinError("Truein did not give an access token.")
        _token = (token, utcnow() + TOKEN_LIFE)
        return token


def _token_data(path: str, params: dict[str, str] | None = None) -> object:
    global _token
    query = f"?{urlencode(params)}" if params else ""
    try:
        return _request("GET", f"{path}{query}", {"Authorization": f"Bearer {_access_token()}"}).get("data")
    except TrueinError:
        _token = None   # a token Truein has dropped early must not be reused for the rest of its 50 minutes
        raise


def _token_get(path: str, params: dict[str, str] | None = None) -> list[dict]:
    data = _token_data(path, params)
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


def fetch_site_codes() -> list[str]:
    """Truein's sites. The summary must be asked for one site at a time, or its day counts go wrong."""
    return [str(site.get("siteCode") or "") for site in _token_get("/ext/v1/client-site/getClientSites") if site.get("siteCode")]


def fetch_shifts() -> list[dict]:
    """Shift definitions (``shiftCode``, ``shiftName``, ``duration`` as "12:00", ...)."""
    return _token_get("/ext/v1/shift/getShifts")


def fetch_timesheet_summary(start: date, end: date) -> list[dict]:
    """One row per person for the dates, both included (at most 31 days): ``emp_id``, ``present_days``,
    ``absent_days``, ``worked_hours`` ("41:42"), ``category``... People with no attendance are included."""
    if end < start or (end - start).days + 1 > SUMMARY_MAX_DAYS:
        raise TrueinError("Truein gives an attendance summary for at most 31 days at a time.")
    rows: list[dict] = []
    for site in fetch_site_codes() or [""]:
        rows += _summary(start, end, site)
    return rows


def _summary(start: date, end: date, site: str) -> list[dict]:
    params = {"fromDate": start.isoformat(), "toDate": end.isoformat(), "includeAbsent": "1"}
    return _token_get("/ext/v1/timesheet/getTimesheetSummary", {**params, "siteCode": site} if site else params)


# Truein has no list of each person's status day by day that can be read for a month: its daily log takes one
# date a call and only a few calls a minute. The summary has no such limit, and asked for a single day it gives
# that day's count (1, 0.5 or 0). Checked on November 2026: the 30 days added up to the month's own summary
# for all 101 people, and the 60 calls took under 3 seconds, eight at a time.
DAILY_SUMMARY_WORKERS = 8
# Past this the days not yet asked for are given up, so the page gets a plain "too slow" and not the server's
# own time limit cutting the request off.
DAILY_SUMMARY_MAX_SECONDS = 20


def fetch_daily_summaries(start: date, end: date) -> dict[date, list[dict]]:
    """The summary of each single day from ``start`` to ``end`` (at most 31 days), by day. Fails as a whole."""
    if end < start or (end - start).days + 1 > SUMMARY_MAX_DAYS:
        raise TrueinError("Truein gives an attendance summary for at most 31 days at a time.")
    sites = fetch_site_codes() or [""]   # also gets the token before the calls below run side by side
    days = [start + timedelta(days=number) for number in range((end - start).days + 1)]
    jobs = [(day, site) for day in days for site in sites]
    give_up_at = time.monotonic() + DAILY_SUMMARY_MAX_SECONDS

    def one_day(job: tuple[date, str]) -> list[dict]:
        if time.monotonic() > give_up_at:
            raise TrueinError("Truein is too slow to read a month of attendance just now.")
        return _summary(job[0], job[0], job[1])

    with ThreadPoolExecutor(DAILY_SUMMARY_WORKERS) as pool:
        replies = list(pool.map(one_day, jobs))
    by_day: dict[date, list[dict]] = {day: [] for day in days}
    for (day, _), rows in zip(jobs, replies):
        by_day[day] += rows
    return by_day


PUNCH_LOG_MAX_DAYS = 31
PUNCH_LOG_MAX_PAGES = 40
# A month is about four pages and four seconds. Past this the reader gives up, so the page that asked gets
# an answer without the punch log before the server's own time limit cuts the whole request off.
PUNCH_LOG_MAX_SECONDS = 25
PUNCH_LOG_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _punch_log_part(start: datetime, end: datetime, give_up_at: float) -> list[dict]:
    punches: list[dict] = []
    last_uid = "0"
    for _ in range(PUNCH_LOG_MAX_PAGES):
        if time.monotonic() > give_up_at:
            raise TrueinError("Truein's punch log is too slow to read just now.")
        data = _token_data("/ext/v1/time-tracking/getPunchLog", {
            "lastUid": last_uid, "from_time": start.strftime(PUNCH_LOG_TIME_FORMAT),
            "to_time": end.strftime(PUNCH_LOG_TIME_FORMAT)})
        data = data if isinstance(data, dict) else {}
        page = [punch for punch in data.get("punches") or [] if isinstance(punch, dict)]
        punches += page
        if str(data.get("moreRows")).lower() not in ("true", "1"):
            return punches
        # Half a log would make every driver's last In look like a missed punch-out: never pass one on.
        if not page:
            raise TrueinError("Truein's punch log stopped part way through.")
        last_uid = str(data.get("lastUid") or "")
    raise TrueinError("Truein's punch log for these dates is too long to read.")


def fetch_punch_log(start: datetime, end: datetime) -> list[dict]:
    """Every punch from ``start`` to ``end``, one row per In or Out: ``empId``, ``punchTime``
    ("2026-11-17 10:04:54", India time), ``status`` ("In" / "Out"). Truein gives 31 days at a time, so longer
    dates are read in parts. A punch HR corrects in Truein shows here the next time it is read."""
    punches: list[dict] = []
    part_start = start
    give_up_at = time.monotonic() + PUNCH_LOG_MAX_SECONDS
    while part_start <= end:
        part_end = min(end, part_start + timedelta(days=PUNCH_LOG_MAX_DAYS) - timedelta(seconds=1))
        punches += _punch_log_part(part_start, part_end, give_up_at)
        part_start = part_end + timedelta(seconds=1)
    return punches
