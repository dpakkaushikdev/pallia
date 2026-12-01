"""Missed punch-outs: an In with no Out after it, found in Truein's punch log."""
from datetime import date, datetime

import pytest

from app.services import truein
from app.services.eee_taxi_punches import missed_punch_outs

NOV_1, NOV_30 = date(2026, 11, 1), date(2026, 11, 30)
NOW = datetime(2026, 12, 1, 15, 0)
DRIVER = "EEEDVK9001"   # 'EEED/VK/9001' as the sheet keys it


def _punch(when, status, emp_id="EEED/VK/9001"):
    return {"empId": emp_id, "punchTime": when, "status": status, "punchType": "Regular"}


def _missed(punches, start=NOV_1, end=NOV_30, now=NOW):
    return missed_punch_outs(punches, start, end, now)


def test_an_in_followed_by_another_in_is_a_missed_punch_out():
    punches = [_punch("2026-11-17 10:04:54", "In"),
               _punch("2026-11-18 09:58:10", "In"), _punch("2026-11-18 22:01:00", "Out")]

    assert _missed(punches) == {DRIVER: [{"date": "2026-11-17", "in_time": "10:04"}]}


def test_a_day_with_its_in_and_out_is_not_reported_whatever_order_truein_sends_them_in():
    punches = [_punch("2026-11-18 22:01:00", "Out"), _punch("2026-11-17 21:00:00", "Out"),
               _punch("2026-11-18 09:58:10", "In"), _punch("2026-11-17 09:00:00", "In")]

    assert _missed(punches) == {}


def test_a_night_shift_that_clocks_out_after_midnight_is_not_missed():
    punches = [_punch("2026-11-30 20:32:57", "In"), _punch("2026-12-01 08:40:00", "Out")]

    assert _missed(punches) == {}


def test_the_latest_in_with_nothing_after_it_is_on_duty_until_truein_would_have_closed_it():
    on_duty = [_punch("2026-11-30 22:00:00", "In")]   # 17 hours before NOW: may still be driving
    closed_by_truein = [_punch("2026-11-30 20:00:00", "In")]   # 19 hours: Truein has closed it with no Out

    assert _missed(on_duty) == {}
    assert _missed(closed_by_truein) == {DRIVER: [{"date": "2026-11-30", "in_time": "20:00"}]}


def test_the_same_punch_sent_twice_counts_once():
    punches = [_punch("2026-11-23 20:11:17", "In"), _punch("2026-11-23 20:11:17", "In"),
               _punch("2026-11-24 08:00:00", "Out")]

    assert _missed(punches) == {}


def test_only_ins_inside_the_dates_are_reported():
    punches = [_punch("2026-10-31 09:00:00", "In"), _punch("2026-11-05 09:00:00", "In"),
               _punch("2026-11-12 09:00:00", "In"), _punch("2026-11-12 21:00:00", "Out")]

    assert _missed(punches, start=date(2026, 11, 1), end=date(2026, 11, 10)) == {
        DRIVER: [{"date": "2026-11-05", "in_time": "09:00"}]}
    assert _missed(punches, start=date(2026, 11, 6), end=date(2026, 11, 10)) == {}


def test_each_person_is_paired_on_their_own_and_ids_match_whatever_their_spelling():
    punches = [_punch("2026-11-05 09:00:00", "In", "eeed/vk-9001"), _punch("2026-11-05 09:30:00", "Out", "EEED/TP/9003"),
               _punch("2026-11-06 09:00:00", "IN", "EEED/VK/9001"), _punch("2026-11-06 21:00:00", "out", "EEED/VK/9001")]

    assert _missed(punches) == {DRIVER: [{"date": "2026-11-05", "in_time": "09:00"}]}


def test_punches_without_an_id_or_a_readable_time_are_left_out():
    punches = [_punch("2026-11-05 09:00:00", "In", ""), _punch("not a time", "In"), _punch(None, "In"),
               {"status": "In"}]

    assert _missed(punches) == {}


# ---- reading the punch log from Truein ----

def _fake_truein(monkeypatch, pages):
    asked = []

    def reply(method, path, headers, body=None):
        asked.append(path)
        return pages.pop(0)
    monkeypatch.setattr(truein, "_access_token", lambda: "token")
    monkeypatch.setattr(truein, "_request", reply)
    return asked


def _page(punches, more, last_uid):
    return {"code": 200, "data": {"punches": punches, "moreRows": more, "lastUid": last_uid}}


def test_the_punch_log_is_read_page_by_page_until_truein_says_there_is_no_more(monkeypatch):
    first, second = _punch("2026-11-05 09:00:00", "In"), _punch("2026-11-05 21:00:00", "Out")
    asked = _fake_truein(monkeypatch, [_page([first], True, 501), _page([second], False, 502)])

    punches = truein.fetch_punch_log(datetime(2026, 11, 1), datetime(2026, 11, 10, 23, 59, 59))

    assert punches == [first, second]
    assert "lastUid=0" in asked[0] and "lastUid=501" in asked[1]
    assert "from_time=2026-11-01+00%3A00%3A00" in asked[0] and "to_time=2026-11-10+23%3A59%3A59" in asked[0]


def test_dates_longer_than_truein_allows_in_one_go_are_read_in_parts(monkeypatch):
    asked = _fake_truein(monkeypatch, [_page([_punch("2026-12-05 09:00:00", "In")], False, 1),
                                       _page([_punch("2027-01-01 09:00:00", "Out")], False, 2)])

    punches = truein.fetch_punch_log(datetime(2026, 12, 1), datetime(2027, 1, 1, 23, 59, 59))   # 32 days

    assert len(punches) == 2 and len(asked) == 2
    assert "from_time=2026-12-01+00%3A00%3A00" in asked[0] and "to_time=2026-12-31+23%3A59%3A59" in asked[0]
    assert "from_time=2027-01-01+00%3A00%3A00" in asked[1] and "to_time=2027-01-01+23%3A59%3A59" in asked[1]


def test_a_punch_log_that_never_ends_is_an_error_not_half_a_month(monkeypatch):
    endless = [_page([_punch("2026-11-05 09:00:00", "In")], True, number) for number in range(1, 200)]
    _fake_truein(monkeypatch, endless)

    with pytest.raises(truein.TrueinError, match="too long"):
        truein.fetch_punch_log(datetime(2026, 11, 1), datetime(2026, 11, 10, 23, 59, 59))


def test_an_empty_page_while_truein_says_there_is_more_is_an_error_not_a_full_log(monkeypatch):
    _fake_truein(monkeypatch, [_page([_punch("2026-11-05 09:00:00", "In")], True, 501), _page([], True, 501)])

    with pytest.raises(truein.TrueinError, match="stopped part way"):
        truein.fetch_punch_log(datetime(2026, 11, 1), datetime(2026, 11, 10, 23, 59, 59))


def test_a_punch_log_that_takes_too_long_is_given_up_so_the_salary_sheet_still_comes(monkeypatch):
    clock = iter(range(0, 10_000, 20))   # every look at the clock is 20 seconds later
    monkeypatch.setattr(truein.time, "monotonic", lambda: next(clock))
    _fake_truein(monkeypatch, [_page([_punch("2026-11-05 09:00:00", "In")], True, number) for number in range(1, 30)])

    with pytest.raises(truein.TrueinError, match="too slow"):
        truein.fetch_punch_log(datetime(2026, 11, 1), datetime(2026, 11, 10, 23, 59, 59))
