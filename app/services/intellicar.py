"""Intellicar (the trackers fitted in the cabs): where a vehicle is, how far it ran, and its battery.

The standard API, https://docs.intellicar.in/standard-api. Everything is a POST of JSON to
``apiplatform.intellicar.in``, the token goes in the body of every call, and every time is **UTC epoch
milliseconds**. A reply is ``{"status": "SUCCESS" | "FAILURE", "data": ..., "err": ..., "msg": ...}``.

**Intellicar counts the calls**, and the counting is per vehicle per day, not per account:

    history calls   24 a vehicle a day   (a GPS trail, a distance, a battery history)
    latest calls   720 a vehicle a day   (where it is now)
    at most 3 calls a second, 400 ms apart

So a page must never ask for one vehicle's history in a loop. ``distance_bulk`` asks for the whole fleet in a
single call and is the one to use for a day's running; ``_space`` below keeps the 400 ms on its own.
"""
from __future__ import annotations

import http.client
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from app.config import settings
from app.utils.clock import utcnow

TIMEOUT_SECONDS = 30
TOKEN_LIFE = timedelta(days=10)        # Intellicar says about 15 days; asked for again well before that
CALL_GAP_SECONDS = 0.4                 # "Keep at least 400ms delay between each API call"
HISTORY_CALLS_A_DAY = 24               # a vehicle a day, for the callers to respect
LATEST_CALLS_A_DAY = 720

_token: tuple[str, datetime] | None = None
_token_lock = threading.Lock()
_last_call = 0.0
_call_lock = threading.Lock()


class IntellicarError(Exception):
    """Intellicar could not be reached, or refused the request."""


def is_configured() -> bool:
    return bool(settings.intellicar_username and settings.intellicar_password)


def epoch_ms(when: datetime) -> int:
    """A time as Intellicar wants it. A time with no zone is taken as UTC, as the rest of the app keeps it."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return int(when.timestamp() * 1000)


def from_epoch_ms(value: object) -> datetime | None:
    """One of Intellicar's times back, in UTC, or None when it is missing or not a time."""
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).replace(tzinfo=None)
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _space() -> None:
    """Hold the 400 ms Intellicar asks for between calls, however many threads are calling."""
    global _last_call
    with _call_lock:
        wait = CALL_GAP_SECONDS - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def _post(path: str, body: dict) -> dict:
    """One call. Raises IntellicarError on anything but a SUCCESS reply."""
    host = urlparse(settings.intellicar_base_url).netloc or urlparse(settings.intellicar_base_url).path
    _space()
    connection = http.client.HTTPSConnection(host, timeout=TIMEOUT_SECONDS)
    try:
        connection.request("POST", path, body=json.dumps(body), headers={"Content-Type": "application/json"})
        reply = connection.getresponse()
        status, text = reply.status, reply.read().decode("utf-8", "replace")
    except (OSError, http.client.HTTPException) as exc:
        raise IntellicarError(f"Intellicar could not be reached: {exc}") from exc
    finally:
        connection.close()
    if status == 429:
        raise IntellicarError("Intellicar is refusing more calls just now (its daily limit for this vehicle).")
    if status == 401:
        raise IntellicarError("Intellicar refused the sign-in: check the username and password.")
    try:
        answer = json.loads(text)
    except ValueError as exc:
        raise IntellicarError(f"Intellicar sent something that is not JSON: {text[:160]}") from exc
    if not isinstance(answer, dict) or str(answer.get("status", "")).upper() != "SUCCESS":
        said = (answer.get("msg") or answer.get("err") or text) if isinstance(answer, dict) else text
        raise IntellicarError(f"Intellicar said: {str(said)[:200]}")
    return answer


def token(force: bool = False) -> str:
    """The token every other call carries. Kept in this process for TOKEN_LIFE and asked for again after."""
    global _token
    if not is_configured():
        raise IntellicarError("The Intellicar username and password are not set on the server.")
    with _token_lock:
        if _token and not force and _token[1] > utcnow():
            return _token[0]
        answer = _post("/api/standard/gettoken",
                       {"username": settings.intellicar_username, "password": settings.intellicar_password})
        data = answer.get("data") or {}
        got = str(data.get("token") or "") if isinstance(data, dict) else ""
        if not got:
            raise IntellicarError("Intellicar did not give a token.")
        _token = (got, utcnow() + TOKEN_LIFE)
        return got


def _call(path: str, body: dict | None = None) -> object:
    """A call with the token, asking for a new token once if the old one has been dropped."""
    global _token
    try:
        return _post(path, {**(body or {}), "token": token()}).get("data")
    except IntellicarError as exc:
        if "sign-in" not in str(exc) and "token" not in str(exc).lower():
            raise
        _token = None
        return _post(path, {**(body or {}), "token": token(force=True)}).get("data")


# ---- what is on the account ----

def list_vehicles() -> list[str]:
    """Every vehicle number the account can see."""
    data = _call("/api/standard/listvehicles")
    if not isinstance(data, list):
        return []
    return [str(row.get("vehicleno") or "").strip() for row in data
            if isinstance(row, dict) and row.get("vehicleno")]


def vehicle_info(vehicle_no: str) -> dict:
    """What Intellicar holds about one vehicle: its type, model and the groups it is in."""
    data = _call("/api/standard/getvehicleinfo", {"vehicleno": vehicle_no})
    return data if isinstance(data, dict) else {}


def devices_of(vehicle_no: str) -> list[str]:
    """The tracker ids fitted to a vehicle."""
    data = _call("/api/standard/getdeviceforvehicle", {"vehicleno": vehicle_no})
    if not isinstance(data, list):
        return []
    return [str(row.get("deviceid") or "") for row in data if isinstance(row, dict) and row.get("deviceid")]


# ---- where it is ----

def last_location(vehicle_no: str) -> dict:
    """Where the vehicle is now: lat, lng, speed, heading, ignition, the battery of the tracker and of the
    vehicle, and ``commtime``, when the tracker last spoke. A "latest" call: 720 a vehicle a day."""
    data = _call("/api/standard/getlastgpsstatus", {"vehicleno": vehicle_no})
    return data if isinstance(data, dict) else {}


def gps_history(vehicle_no: str, start: datetime, end: datetime) -> list[dict]:
    """The GPS trail between two times (UTC). A "history" call: only 24 a vehicle a day, so ask for a whole
    day at once and keep what comes back rather than asking again."""
    data = _call("/api/standard/getgpshistory",
                 {"vehicleno": vehicle_no, "starttime": epoch_ms(start), "endtime": epoch_ms(end)})
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []


# ---- how far it ran ----

def distance_travelled(vehicle_no: str, start: datetime, end: datetime) -> dict:
    """One vehicle between two times: ``distance``, ``startodo`` and ``endodo``, where it started and ended,
    and when the ignition last went on and off. A "history" call."""
    data = _call("/api/standard/getdistancetravelled",
                 {"vehicleno": vehicle_no, "starttime": epoch_ms(start), "endtime": epoch_ms(end)})
    return data if isinstance(data, dict) else {}


def distance_bulk(start: datetime, end: datetime, vehicles: list[str] | None = None) -> dict[str, float]:
    """**The whole fleet in one call**: how far each vehicle ran between two times, by vehicle number.

    This is the call a page should use for a day's running. Asking vehicle by vehicle would spend the 24
    history calls a vehicle a day in a single screen.
    """
    body: dict = {"starttime": epoch_ms(start), "endtime": epoch_ms(end)}
    if vehicles:
        body["vehicleno"] = vehicles
    data = _call("/api/standard/getdistancebulk", body)
    if not isinstance(data, list):
        return {}
    found: dict[str, float] = {}
    for row in data:
        if not isinstance(row, dict) or not row.get("vehicleno"):
            continue
        try:
            found[str(row["vehicleno"]).strip()] = float(row.get("distance") or 0)
        except (TypeError, ValueError):
            continue
    return found


# ---- the battery of an electric cab ----

def latest_can(vehicle_no: str) -> dict:
    """The battery now of an electric cab: ``soc`` (how full), temperature, voltage and current. A "latest"
    call. Intellicar's standard API has no charging flag and no range: those are worked out from the SOC."""
    data = _call("/api/standard/getlatestcan", {"vehicleno": vehicle_no})
    return data if isinstance(data, dict) else {}


def battery_history(vehicle_no: str, start: datetime, end: datetime) -> list[dict]:
    """The battery between two times: ``soc``, ``soh`` (its health), temperature, voltage, charge cycles.
    A "history" call. A charge shows as the SOC climbing."""
    data = _call("/api/standard/getbatterymetricshistory",
                 {"vehicleno": vehicle_no, "starttime": epoch_ms(start), "endtime": epoch_ms(end)})
    return [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
