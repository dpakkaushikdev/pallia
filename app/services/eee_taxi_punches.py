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
PAIRED, OPEN, MISSED = "paired", "open", "missed"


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
    missed: dict[str, list[dict]] = {}
    for key, mine in _by_person(punches).items():
        for (when, status), after in zip(mine, [*mine[1:], None]):
            if status == IN and start <= when.date() <= end and _in_state(when, after, now) == MISSED:
                missed.setdefault(key, []).append({"date": when.date().isoformat(), "in_time": f"{when:%H:%M}"})
    return missed


def _in_state(when: datetime, after: tuple[datetime, str] | None, now: datetime) -> str:
    """What became of an In: paired with the Out after it, still open (on duty), or never clocked out."""
    if after is None:
        return OPEN if now - when < timedelta(hours=OPEN_IN_HOURS) else MISSED
    return PAIRED if after[1] == OUT else MISSED


_STATE_RANK = {PAIRED: 0, OPEN: 1, MISSED: 2}


def punch_days(punches: list[dict], start: date, end: date, now: datetime) -> dict[str, dict[date, dict]]:
    """Each person's punches by the day the duty began, for the attendance register.

    A day is ``{"in", "out", "state", "orphan_out"}``: the first In ("08:41"), the last Out that closed an In of
    that day ("20:00", or "08:00 next day" for a night shift), ``state`` paired / open / missed (a missed In wins
    over the rest of the day), and ``orphan_out`` for an Out with no In before it. ``punches`` must begin a day
    before ``start`` and run a day past ``end``, as for ``missed_punch_outs``.
    """
    days: dict[str, dict[date, dict]] = {}
    for key, mine in _by_person(punches).items():
        before = ""
        for (when, status), after in zip(mine, [*mine[1:], None]):
            previous, before = before, status
            if not start <= when.date() <= end or (status == OUT and previous == IN):
                continue
            day = days.setdefault(key, {}).setdefault(when.date(), {"in": "", "out": "", "state": "", "orphan_out": ""})
            if status == OUT:
                day["orphan_out"] = day["orphan_out"] or f"{when:%H:%M}"
                continue
            state = _in_state(when, after, now)
            out = ""
            if state == PAIRED:
                out = f"{after[0]:%H:%M}" + (" next day" if after[0].date() > when.date() else "")
            if not day["state"] or _STATE_RANK[state] > _STATE_RANK[day["state"]]:
                first_in = day["in"] if state == PAIRED and day["in"] else f"{when:%H:%M}"
                day.update({"in": first_in, "state": state, "out": out})
            elif state == PAIRED and day["state"] == PAIRED:
                day["out"] = out
    return days
