"""Missed punch-outs: a driver clocked In and never clocked Out.

Truein closes such a day by itself ("Auto Out", sub-status MCO) with no hours and counts it absent, so the
driver loses the day's pay until HR corrects the punch in Truein. Checked on November 2026: the 19 Ins with
no Out in Truein's punch log were exactly the 19 days Truein marked this way, and all 19 were absent in its
summary. The punch log is used because, unlike Truein's own list of punch pairs, it has no one-call-a-minute
limit.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from app.services.eee_taxi_mis import id_key

# An In with nothing after it may be a driver still on duty. Truein closes it by itself after about 18 hours:
# in November 2026 the longest duty with its own Out was 16.9 hours, and Ins 18.4 hours old were already closed.
OPEN_IN_HOURS = 18
PUNCH_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
IN, OUT = "IN", "OUT"


def _when(text: object) -> datetime | None:
    try:
        return datetime.strptime(str(text or "").strip(), PUNCH_TIME_FORMAT)
    except ValueError:
        return None


def _by_person(punches: list[dict]) -> dict[str, list[tuple[datetime, str]]]:
    """Each person's punches in the order they happened, a punch sent twice kept once."""
    found: dict[str, set[tuple[datetime, str]]] = {}
    for punch in punches:
        key, when = id_key(str(punch.get("empId") or "")), _when(punch.get("punchTime"))
        status = str(punch.get("status") or "").strip().upper()
        if key and when and status in (IN, OUT):
            found.setdefault(key, set()).add((when, status))
    # At the same second an In comes before an Out, so the two still make a pair.
    return {key: sorted(mine, key=lambda punch: (punch[0], punch[1] != IN)) for key, mine in found.items()}


def missed_punch_outs(punches: list[dict], start: date, end: date, now: datetime) -> dict[str, list[dict]]:
    """Ins from ``start`` to ``end`` with no Out after them, by person (``id_key`` of the Truein ID).

    ``punches`` must run past ``end`` by a day, or a night shift's Out is not seen. ``now`` is the time in
    India, as the punch times are.
    """
    still_open = timedelta(hours=OPEN_IN_HOURS)
    missed: dict[str, list[dict]] = {}
    for key, mine in _by_person(punches).items():
        for (when, status), after in zip(mine, [*mine[1:], None]):
            if status != IN or not start <= when.date() <= end:
                continue
            if after is None and now - when < still_open:
                continue
            if after is not None and after[1] != IN:
                continue
            missed.setdefault(key, []).append({"date": when.date().isoformat(), "in_time": f"{when:%H:%M}"})
    return missed
