"""HR attendance register: each driver's status for every day of a month, as Truein counts it."""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDriverMaster, User, UserRole
from app.services import truein
from app.services.auth import get_password_hash
from app.services.eee_taxi_attendance import attendance_register
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_punches import punch_days

NOV_1, NOV_30 = date(2026, 11, 1), date(2026, 11, 30)
DEC_5 = date(2026, 12, 5)
ID = "EEED/VK/9001"


def _driver(truein_id=ID, name="TEST DRIVER", joined="01/01/2024"):
    return DriverRow(name=name, truein_id=truein_id, status="Active", date_of_joining=joined)


def _day(present, emp_id=ID, hours="12:00", **more):
    return {"emp_id": emp_id, "name": "TEST DRIVER", "present_days": present, "absent_days": 1 - present,
            "worked_hours": hours, "category": "12 hours", **more}


def _punch(when, status, emp_id=ID):
    return {"empId": emp_id, "punchTime": when, "status": status, "punchType": "Regular"}


def _month(values, start=NOV_1, **more):
    """Truein's answer for each day from ``start``: one present value a day for the test driver."""
    return {start + timedelta(days=n): [_day(value, **more)] for n, value in enumerate(values)}


def _register(daily, punches=(), drivers=None, start=NOV_1, today=DEC_5, now=None):
    now = now or datetime.combine(today, datetime.min.time()).replace(hour=12)
    return attendance_register(daily, None if punches is None else list(punches), drivers or [_driver()], start, today, now)


def test_each_day_shows_what_truein_counted_and_the_row_adds_them_up():
    sheet = _register(_month([1, 1, 0.5, 0] + [1] * 26))
    [row] = sheet["rows"]

    assert row["codes"][:5] == ["P", "P", "H", "A", "P"] and len(row["codes"]) == 30
    assert (row["present"], row["half_days"], row["absent"]) == (28.5, 1, 1)
    assert (sheet["month"], sheet["from"], sheet["to"], sheet["read_to"]) == ("2026-11", "2026-11-01", "2026-11-30", "2026-11-30")
    assert [day["weekday"] for day in sheet["days"][:2]] == ["Sun", "Mon"] and len(sheet["days"]) == 30
    assert (row["name"], row["truein_id"], row["group"]) == ("TEST DRIVER", ID, "VK")


def test_an_in_with_no_out_is_a_missed_punch_out_to_fix_in_truein():
    punches = [_punch("2026-11-03 08:41:00", "In"), _punch("2026-11-04 08:00:00", "In"), _punch("2026-11-04 20:00:00", "Out")]
    sheet = _register(_month([1, 1, 0, 1] + [1] * 26), punches)
    [row] = sheet["rows"]

    assert row["codes"][2] == "M" and row["fix"] == 1 and row["absent"] == 1
    assert row["info"]["3"]["flag"] == "fix" and row["info"]["3"]["in"] == "08:41"
    [fix] = sheet["corrections"]
    assert (fix["date"], fix["flag"], fix["kind"], fix["truein_id"]) == ("2026-11-03", "fix", "No punch-out", ID)
    assert "08:41" in fix["text"] and sheet["totals"]["fix"] == 1 and sheet["totals"]["fix_people"] == 1


def test_a_driver_on_duty_now_is_not_a_missed_punch_out_and_today_without_a_punch_is_not_absent_yet():
    today, now = date(2026, 11, 10), datetime(2026, 11, 10, 11, 0)
    on_duty = _register(_month([1] * 9 + [0]), [_punch("2026-11-10 08:00:00", "In")], today=today, now=now)
    not_in = _register(_month([1] * 9 + [0]), [], today=today, now=now)

    assert on_duty["rows"][0]["codes"][9] == "D" and on_duty["corrections"] == [] and on_duty["totals"]["in_today"] == 1
    assert not_in["rows"][0]["codes"][9] == "Y" and not_in["rows"][0]["absent"] == 0 and not_in["totals"]["in_today"] == 0
    assert on_duty["rows"][0]["codes"][10:] == [""] * 20 and on_duty["read_to"] == "2026-11-10"
    in_and_out = [_punch("2026-11-10 06:00:00", "In"), _punch("2026-11-10 10:30:00", "Out")]
    not_counted_yet = _register(_month([1] * 9 + [0]), in_and_out, today=today, now=now)
    assert not_counted_yet["rows"][0]["codes"][9] == "A" and not_counted_yet["corrections"] == []
    half_so_far = _register(_month([1] * 9 + [0.5]), [], today=today, now=now)
    assert half_so_far["rows"][0]["codes"][9] == "H" and half_so_far["corrections"] == []   # today is not over yet


def test_half_days_and_punched_but_absent_days_are_to_check():
    punches = [_punch("2026-11-02 08:00:00", "In"), _punch("2026-11-02 15:24:00", "Out"),
               _punch("2026-11-03 08:00:00", "In"), _punch("2026-11-03 11:12:00", "Out")]
    daily = _month([1, 0.5, 0] + [1] * 27)
    daily[date(2026, 11, 2)] = [_day(0.5, hours="7:24")]
    daily[date(2026, 11, 3)] = [_day(0, hours="3:12")]
    sheet = _register(daily, punches)
    [row] = sheet["rows"]

    assert row["codes"][1:3] == ["H", "A"] and (row["fix"], row["check"]) == (0, 2)
    assert row["info"]["2"] == {"in": "08:00", "out": "15:24", "hours": "7:24", "flag": "check", "note": "Half day: 7:24 hours worked."}
    assert row["info"]["3"]["flag"] == "check" and "counted absent" in row["info"]["3"]["note"]
    assert [item["kind"] for item in sheet["corrections"]] == ["Punched but absent", "Half day"]   # newest first


def test_what_must_be_fixed_is_listed_before_what_is_only_to_check_newest_day_first():
    punches = [_punch("2026-11-03 08:00:00", "In"), _punch("2026-11-20 08:00:00", "In")]
    sheet = _register(_month([1, 1, 0, 1, 0.5] + [1] * 14 + [0] + [1] * 9 + [0.5]), punches)

    assert [(item["flag"], item["day"]) for item in sheet["corrections"]] == [("fix", 20), ("fix", 3), ("check", 30), ("check", 5)]


def test_a_punch_on_a_day_truein_does_not_list_the_person_is_still_shown():
    daily = _month([1] * 30)
    daily[date(2026, 11, 12)] = []
    sheet = _register(daily, [_punch("2026-11-12 09:00:00", "In")])

    assert sheet["rows"][0]["codes"][11] == "M" and sheet["totals"]["fix"] == 1
    assert _register(daily)["rows"][0]["codes"][11] == "N"


def test_an_out_with_no_in_before_it_is_to_fix():
    sheet = _register(_month([1, 0] + [1] * 28), [_punch("2026-11-02 19:02:00", "Out")])

    assert sheet["rows"][0]["codes"][1] == "A"
    [fix] = sheet["corrections"]
    assert (fix["flag"], fix["kind"]) == ("fix", "Out with no In") and "19:02" in fix["text"]


def test_a_night_shift_that_ends_the_next_morning_is_one_whole_day():
    punches = [_punch("2026-11-30 20:00:00", "In"), _punch("2026-12-01 08:00:00", "Out")]
    sheet = _register(_month([1] * 30), punches)

    assert sheet["corrections"] == [] and sheet["rows"][0]["info"]["30"] == {"in": "20:00", "out": "08:00 next day", "hours": "12:00"}


def test_days_before_joining_and_after_leaving_are_not_absent():
    daily = _month([0, 0, 1, 1, 0, 0] + [0] * 24, last_working_day="2026-11-04")
    [row] = _register(daily, drivers=[_driver(joined="03/11/2026")])["rows"]

    assert row["codes"][:6] == ["N", "N", "P", "P", "N", "N"] and row["absent"] == 0


def test_a_punch_outside_the_joining_and_leaving_dates_is_still_shown():
    daily = _month([0, 1] + [0] * 28, last_working_day="2026-11-04")
    punches = [_punch("2026-11-01 09:00:00", "In"), _punch("2026-11-06 09:00:00", "In")]
    [row] = _register(daily, punches, drivers=[_driver(joined="03/11/2026")])["rows"]

    assert row["codes"][:7] == ["M", "P", "A", "A", "N", "M", "N"] and row["fix"] == 2


def test_weekly_offs_and_leave_show_when_truein_marks_them():
    daily = _month([1] * 30)
    daily[date(2026, 11, 8)] = [_day(0, weekly_off_days=1)]
    daily[date(2026, 11, 9)] = [_day(0, leave_days=1)]
    daily[date(2026, 11, 10)] = [_day(0, holiday_days=1)]

    assert _register(daily)["rows"][0]["codes"][7:10] == ["O", "L", "PH"]


def test_without_the_punch_log_the_days_still_show_and_the_sheet_says_so():
    sheet = _register(_month([1, 0, 0.5] + [1] * 27), punches=None)

    assert sheet["punches_read"] is False and sheet["rows"][0]["codes"][:3] == ["P", "A", "H"]
    assert [item["kind"] for item in sheet["corrections"]] == ["Half day"]
    assert _register(_month([1] * 30))["punches_read"] is True


def test_people_are_listed_by_name_and_a_person_under_two_sites_keeps_the_better_day():
    daily = {NOV_1: [_day(0), _day(1), _day(1, emp_id="EEED/TP/9002")]}
    sheet = _register(daily, drivers=[_driver(), _driver("EEED/TP/9002", name="A DRIVER")], today=NOV_1,
                      now=datetime(2026, 11, 1, 23, 0))

    assert [(row["name"], row["group"], row["codes"][0]) for row in sheet["rows"]] == [
        ("A DRIVER", "Tata Play", "P"), ("TEST DRIVER", "VK", "P")]
    assert sheet["totals"]["people"] == 2 and sheet["totals"]["in_today"] == 2


def test_punch_days_pairs_breaks_into_one_day_and_spots_orphans():
    punches = [_punch("2026-11-05 08:00:00", "In"), _punch("2026-11-05 12:00:00", "Out"),
               _punch("2026-11-05 12:30:00", "In"), _punch("2026-11-05 20:00:00", "Out"),
               _punch("2026-11-05 20:05:00", "Out"), _punch("2026-10-31 20:00:00", "In"), _punch("2026-11-01 08:00:00", "Out")]
    days = punch_days(punches, NOV_1, NOV_30, datetime(2026, 12, 5, 12, 0))["EEEDVK9001"]

    assert days[date(2026, 11, 5)] == {"in": "08:00", "out": "20:00", "state": "paired", "orphan_out": "20:05"}
    assert date(2026, 11, 1) not in days   # the Out of a shift that began the day before belongs to that day


# ---- reading a month from Truein, a day at a time ----

def test_daily_summaries_ask_every_day_of_every_site_and_group_the_rows_by_day(monkeypatch):
    asked = []

    def fake(path, params=None):
        if path.endswith("getClientSites"):
            return [{"siteCode": "S1"}, {"siteCode": "S2"}]
        asked.append((params["fromDate"], params["toDate"], params["siteCode"]))
        return [{"emp_id": ID, "present_days": 1}] if params["siteCode"] == "S1" else []

    monkeypatch.setattr(truein, "_token_get", fake)

    daily = truein.fetch_daily_summaries(date(2026, 11, 1), date(2026, 11, 3))

    assert sorted(asked) == [(f"2026-11-0{n}", f"2026-11-0{n}", site) for n in (1, 2, 3) for site in ("S1", "S2")]
    assert list(daily) == [date(2026, 11, 1), date(2026, 11, 2), date(2026, 11, 3)]
    assert all(rows == [{"emp_id": ID, "present_days": 1}] for rows in daily.values())
    with pytest.raises(truein.TrueinError):
        truein.fetch_daily_summaries(date(2026, 11, 1), date(2026, 12, 2))


def test_daily_summaries_fail_as_a_whole_when_one_day_cannot_be_read(monkeypatch):
    def fake(path, params=None):
        if path.endswith("getClientSites"):
            return [{"siteCode": "S1"}]
        if params["fromDate"] == "2026-11-02":
            raise truein.TrueinError("Truein said: no")
        return []

    monkeypatch.setattr(truein, "_token_get", fake)

    with pytest.raises(truein.TrueinError):
        truein.fetch_daily_summaries(date(2026, 11, 1), date(2026, 11, 3))


def test_daily_summaries_give_up_when_truein_is_too_slow(monkeypatch):
    clock = iter(range(0, 10000, 15))   # every look at the clock is 15 seconds later
    monkeypatch.setattr(truein.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(truein, "_token_get", lambda path, params=None: [{"siteCode": "S1"}] if path.endswith("getClientSites") else [])

    with pytest.raises(truein.TrueinError, match="too slow"):
        truein.fetch_daily_summaries(date(2026, 11, 1), date(2026, 11, 30))


# ---- the HR page's API ----

API = "/api/eee-taxi/hr/attendance"


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(truein, "has_timesheet_keys", lambda: True)
    monkeypatch.setattr(truein, "fetch_daily_summaries",
                        lambda start, end: {start + timedelta(days=n): [_day(1)] for n in range((end - start).days + 1)})
    monkeypatch.setattr(truein, "fetch_punch_log", lambda start, end: [])
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(EeeTaxiDriverMaster).delete()
            db.add(EeeTaxiDriverMaster(id=1, rows=[_driver().model_dump()]))
            db.commit()
        yield c
        with SessionLocal() as db:
            db.query(EeeTaxiDriverMaster).delete()
            db.query(User).filter(User.email.like("attendance-%@test.com")).delete(synchronize_session=False)
            db.commit()


def _headers(client, email, permissions=("eee_hr",)):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=UserRole.USER, is_active=True,
                    permissions=list(permissions)))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def test_the_register_needs_the_hr_permission(client):
    assert client.get(API, params={"month": "2026-11"}).status_code == 401
    billing_only = _headers(client, "attendance-billing@test.com", permissions=("eee_taxi",))
    assert client.get(API, params={"month": "2026-11"}, headers=billing_only).status_code == 403


def test_the_register_for_a_past_month_reads_the_whole_month_and_the_days_around_it_for_punches(client, monkeypatch):
    asked = {}
    monkeypatch.setattr(truein, "fetch_punch_log", lambda start, end: asked.update(start=start, end=end) or [])

    reply = client.get(API, params={"month": "2026-10"}, headers=_headers(client, "attendance-hr@test.com"))

    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert (body["month"], body["read_to"], len(body["days"])) == ("2026-10", "2026-10-31", 31)
    assert body["rows"][0]["codes"] == ["P"] * 31 and body["truein_url"] == "https://dashboard.truein.com/account/login"
    assert asked == {"start": datetime(2026, 9, 30), "end": datetime(2026, 11, 1, 23, 59, 59)}


def test_this_month_is_read_up_to_today_only(client, monkeypatch):
    asked = {}
    monkeypatch.setattr(truein, "fetch_daily_summaries", lambda start, end: asked.update(end=end) or {start: [_day(1)]})
    today = ist_today()

    body = client.get(API, params={"month": f"{today:%Y-%m}"}, headers=_headers(client, "attendance-hr@test.com")).json()

    assert asked["end"] == today and body["read_to"] == today.isoformat()


def test_a_month_that_is_not_a_month_or_has_not_begun_is_refused_plainly(client):
    headers = _headers(client, "attendance-hr@test.com")
    later = (ist_today().replace(day=1) + timedelta(days=40)).strftime("%Y-%m")

    assert client.get(API, params={"month": "2026-13"}, headers=headers).status_code == 400
    assert client.get(API, params={"month": "November"}, headers=headers).status_code == 400
    reply = client.get(API, params={"month": later}, headers=headers)
    assert reply.status_code == 400 and "not begun" in reply.json()["detail"]


def test_truein_refusing_is_a_plain_message_and_a_lost_punch_log_still_gives_the_register(client, monkeypatch):
    headers = _headers(client, "attendance-hr@test.com")

    def refuse(start, end):
        raise truein.TrueinError("Truein said: no")

    monkeypatch.setattr(truein, "fetch_punch_log", refuse)
    without_punches = client.get(API, params={"month": "2026-10"}, headers=headers)
    monkeypatch.setattr(truein, "fetch_daily_summaries", refuse)
    without_truein = client.get(API, params={"month": "2026-10"}, headers=headers)

    assert without_punches.status_code == 200 and without_punches.json()["punches_read"] is False
    assert without_truein.status_code == 502 and "Truein" in without_truein.json()["detail"]
