"""HR salary sheet: pay for the hours a driver worked, from Truein's attendance summary."""
import io
import re
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.conftest import clear_drivers, seed_drivers
from app.database import SessionLocal
from app.main import app
from app.models import User, UserRole
from app.services import truein
from app.services.auth import get_password_hash
from app.services.eee_taxi_drivers import DriverRow
from app.services.eee_taxi_salary import salary_sheet

SHIFTS = [{"shiftCode": "ETS MORNING 8AM", "shiftName": "ETS MORNING 8AM ", "duration": "12:00"},
          {"shiftCode": "ETS Morning 9AM", "shiftName": "ETS Morning 9AM", "duration": "15:00"},
          {"shiftCode": "ETS Morning 8AM F", "shiftName": "ETS Morning 8AM F", "duration": "11:00"}]
NOV_1, NOV_10, NOV_30 = date(2026, 11, 1), date(2026, 11, 10), date(2026, 11, 30)


def _driver(truein_id="EEED/VK/9001", shift="ETS MORNING 8AM", gender="M", name="TEST DRIVER", joined="01/01/2024"):
    return DriverRow(name=name, truein_id=truein_id, shift=shift, gender=gender, status="Active", date_of_joining=joined)


def _attendance(emp_id="EEED/VK/9001", present=26, category="12 hours", hours=None, **more):
    """One person's summary. Unless ``hours`` is given they worked exactly their category's hours each day present."""
    if hours is None:
        a_day = int(re.search(r"\d+", category).group()) if re.search(r"\d+", category) else 12
        minutes = round(present * a_day * 60) if isinstance(present, (int, float)) else 0
        hours = f"{minutes // 60}:{minutes % 60:02d}"
    return {"emp_id": emp_id, "name": "TEST DRIVER", "present_days": present, "absent_days": 0,
            "worked_hours": hours, "category": category, "department": "TATA" if "/TP/" in emp_id else "ETS", **more}


def _one(present, driver=None, attendance=None, start=NOV_1, end=NOV_30, today=date(2026, 12, 1)):
    driver = driver or _driver()
    attendance = attendance or _attendance(emp_id=driver.truein_id, present=present)
    [row] = salary_sheet([attendance], [driver], SHIFTS, start, end, today)["rows"]
    return row


def test_a_12_hour_driver_present_every_working_day_gets_the_full_salary_and_the_attendance_incentive():
    row = _one(26)   # November has 30 days; a 12-hour driver has 4 weekly offs

    assert (row["shift_hours"], row["target_days"], row["base_salary"]) == (12, 26, 20000)
    assert (row["attendance_pay"], row["incentive"], row["incentive_status"], row["total"]) == (20000, 3000, "Earned", 23000)


def test_pay_is_by_the_hour_and_hours_short_of_the_days_present_are_not_paid():
    # HR's own example: a 15-hour driver has 22 days to work, so 330 hours for 20,000: 60.61 an hour.
    # Present 10 days he owes 150 hours; he worked 120, so he is paid for 120.
    row = _one(10, attendance=_attendance(present=10, category="15 hours", hours="120:00"))

    assert (row["month_hours"], row["hour_rate"], row["hours_due"], row["hours_paid"], row["hours_short"]) == (330, 60.61, 150, 120, 30)
    assert (row["attendance_pay"], row["ot_hours"], row["ot_pay"], row["total"]) == (7273, 0, 0, 7273)


def test_hours_beyond_those_of_the_days_present_are_overtime_at_60_an_hour():
    row = _one(10, attendance=_attendance(present=10, category="15 hours", hours="160:00"))   # 150 owed, 10 over

    assert (row["hours_paid"], row["attendance_pay"], row["ot_hours"], row["ot_pay"], row["total"]) == (150, 9091, 10, 600, 9691)
    assert row["hours_short"] == 0


def test_minutes_count_and_a_nips_driver_has_his_own_rate():
    row = _one(10, driver=_driver(truein_id="EEED/VK/NIPS/9002"),
               attendance=_attendance(emp_id="EEED/VK/NIPS/9002", present=10, hours="100:30"))

    assert (row["hour_rate"], row["hours_paid"], row["attendance_pay"]) == (67.31, 100.5, 6764)   # 21,000 / 312 x 100.5


def test_pay_is_for_the_days_present_only():
    row = _one(13)

    assert row["attendance_pay"] == 10000 and row["incentive"] == 0 and row["total"] == 10000
    assert row["incentive_status"] == "Not earned" and "13 days short" in row["incentive_note"]


def test_a_half_day_counts_as_half():
    assert _one(25.5)["attendance_pay"] == 19615   # 20,000 / 26 x 25.5, to the rupee


def test_a_15_hour_driver_has_8_weekly_offs_so_22_days_in_a_30_day_month():
    row = _one(22, attendance=_attendance(present=22, category="15 hours"))

    assert (row["shift_hours"], row["target_days"], row["attendance_pay"], row["incentive"]) == (15, 22, 20000, 3000)


def test_the_category_decides_the_hours_whatever_the_shift_says():
    on_a_15_hour_shift = _one(26, driver=_driver(shift="ETS Morning 9AM"))                   # category: 12 hours
    on_a_12_hour_shift = _one(22, attendance=_attendance(present=22, category="15 hours"))   # shift: 12 hours
    two_words = _one(26, attendance=_attendance(category="Other,12 hours"))

    assert (on_a_15_hour_shift["shift_hours"], on_a_15_hour_shift["target_days"], on_a_15_hour_shift["notes"]) == (12, 26, [])
    assert (on_a_12_hour_shift["shift_hours"], on_a_12_hour_shift["target_days"], on_a_12_hour_shift["notes"]) == (15, 22, [])
    assert (two_words["shift_hours"], two_words["notes"]) == (12, [])


def test_a_category_that_names_no_hours_falls_back_to_the_shift_and_says_so():
    from_shift = _one(22, driver=_driver(shift="ETS Morning 9AM"), attendance=_attendance(present=22, category="Other"))
    from_nothing = _one(26, driver=_driver(shift="NEW SHIFT"), attendance=_attendance(category="Contract"))

    assert (from_shift["shift_hours"], from_shift["target_days"]) == (15, 22)
    assert from_shift["notes"] == ["Truein category does not say the hours: the shift's 15 hours are used"]
    assert (from_nothing["shift_hours"], from_nothing["target_days"]) == (12, 26)
    assert from_nothing["notes"] == ["Neither the category nor the shift in Truein says the hours: 12 hours are taken"]


def test_targets_follow_the_length_of_the_month():
    december = dict(start=date(2026, 12, 1), end=date(2026, 12, 31), today=date(2027, 1, 2))

    assert _one(27, **december)["target_days"] == 27
    assert _one(23, attendance=_attendance(present=23, category="15 hours"), **december)["target_days"] == 23


def test_nips_drivers_have_a_base_of_21000():
    row = _one(26, driver=_driver(truein_id="EEED/VK/NIPS/9002"))

    assert (row["group"], row["base_salary"], row["attendance_pay"]) == ("NIPS", 21000, 21000)


def test_tata_play_drivers_get_1000_for_attendance():
    row = _one(26, driver=_driver(truein_id="EEED/TP/9003"))

    # 20,000 + 1,000 for attendance + 1,000 as a senior driver (joined over a year ago; no Trip Fare is asked of Tata Play)
    assert (row["group"], row["incentive"], row["senior"], row["total"]) == ("Tata Play", 1000, 1000, 22000)


def test_hours_beyond_the_months_own_hours_are_overtime_too():
    one_day_more = _one(27)   # 26 days x 12 hours = 312 is the month; the 27th day's 12 hours are overtime
    long_month = _one(26, attendance=_attendance(present=26, category="15 hours", hours="371:30"))   # 330 is the month

    assert (one_day_more["hours_paid"], one_day_more["attendance_pay"], one_day_more["ot_hours"], one_day_more["ot_pay"]) == (312, 20000, 12, 720)
    assert one_day_more["total"] == 20000 + 720 + 3000
    assert (long_month["hours_due"], long_month["attendance_pay"], long_month["ot_hours"], long_month["ot_pay"]) == (330, 20000, 41.5, 2490)


def test_part_of_a_month_pays_those_days_and_says_whether_the_incentive_is_still_on_track():
    on_track = _one(8, end=NOV_10, today=date(2026, 11, 15))    # 2 days off out of the 4 allowed
    missed = _one(5, end=NOV_10, today=date(2026, 11, 15))      # 5 days off already

    assert (on_track["days_in_range"], on_track["attendance_pay"], on_track["incentive"]) == (10, 6154, 0)
    assert on_track["incentive_status"] == "On track" and missed["incentive_status"] == "Missed"
    assert on_track["total"] == 6154


def test_a_range_that_does_not_start_on_the_1st_cannot_judge_the_incentive():
    row = _one(3, start=date(2026, 11, 10), end=date(2026, 11, 12), today=date(2026, 11, 15))

    assert (row["days_in_range"], row["attendance_pay"], row["incentive_status"]) == (3, 2308, "Full month needed")


def test_on_the_last_day_itself_the_month_is_not_over_so_nothing_is_decided_yet():
    today = date(2026, 11, 30)
    one_short = _one(25, end=NOV_30, today=today)   # 25 so far; today's punch may still make it 26
    already_out = _one(22, end=NOV_30, today=today)

    assert salary_sheet([], [], SHIFTS, NOV_1, NOV_30, today)["full_month"] is False
    assert (one_short["incentive_status"], one_short["incentive"]) == ("On track", 0)
    assert already_out["incentive_status"] == "Missed"
    assert _one(25, end=NOV_30, today=date(2026, 12, 1))["incentive_status"] == "Not earned"   # decided the next day


def test_a_person_listed_under_two_sites_keeps_the_attendance_with_more_days():
    rows = salary_sheet([_attendance(present=0), _attendance(present=26)], [_driver()], SHIFTS, NOV_1, NOV_30,
                        date(2026, 12, 1))["rows"]

    assert len(rows) == 1 and rows[0]["attendance_pay"] == 20000 and "two sites" in rows[0]["to_check"]


def test_odd_ids_and_shifts_are_still_paid_and_noted():
    no_slashes = _one(26, driver=_driver(truein_id="EEED9005"))
    ten_hours = _one(26, attendance=_attendance(present=26, category="10 hours"))
    not_a_number = _one(0, attendance=_attendance(present="nan"))

    assert (no_slashes["group"], no_slashes["attendance_pay"]) == ("Driver", 20000)
    assert ten_hours["target_days"] == 26 and "No rule for 10 hours" in ten_hours["to_check"]
    assert not_a_number["attendance_pay"] == 0


def test_things_hr_should_look_at_are_noted_on_the_row():
    no_gender = _one(20, driver=_driver(gender=""))
    unknown_shift = _one(20, driver=_driver(shift="NEW SHIFT"))   # the category gives the hours, so the shift is not needed
    not_in_master = salary_sheet([_attendance(emp_id="EEED/VK/9999")], [], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1))["rows"][0]

    assert no_gender["notes"] == ["Gender is blank in Truein"]
    assert unknown_shift["shift_hours"] == 12 and unknown_shift["notes"] == []
    assert not_in_master["notes"] == ["Not in the driver master"] and not_in_master["target_days"] == 26


def test_staff_who_are_not_drivers_show_attendance_but_no_salary():
    row = _one(20, driver=_driver(truein_id="EEECO9004"))

    assert row["group"] == "Staff" and row["base_salary"] is None and row["total"] is None


def test_daily_rental_and_part_time_drivers_are_not_on_the_hourly_salary():
    rental = _one(20, attendance=_attendance(present=20, category="Other", department="Daily Rental"))
    part_time = _one(20, attendance=_attendance(present=20, category="Other", department="Part Time"))   # MIS not read
    by_category = _one(20, attendance=_attendance(present=20, category="Part-time"))
    sheet = salary_sheet([_attendance(present=26), _attendance(emp_id="EEED/VK/9010", present=20, department="Daily Rental")],
                         [_driver(), _driver(truein_id="EEED/VK/9010", name="RENTAL")], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1))

    assert rental["total"] is None and rental["attendance_pay"] is None and "pays us" in rental["no_salary"]
    assert rental["notes"] == [] and rental["present_days"] == 20   # attendance still shows; the hours are of no concern
    assert part_time["total"] is None and "MIS could not be read" in part_time["no_salary"]
    assert by_category["total"] is None and by_category["pay_kind"] == "Part Time"
    assert _one(20)["no_salary"] == "" and "Staff" in _one(20, driver=_driver(truein_id="EEECO9004"))["no_salary"]
    assert (sheet["totals"]["drivers"], sheet["totals"]["total"]) == (1, 23000)


def test_a_part_time_driver_is_paid_35_percent_of_his_trip_fare_in_the_mis_and_nothing_else():
    revenue = {"EEEDVK9001": {"fare": 40001.0, "trips": 31}, "EEEDVK9020": {"fare": 90000.0, "trips": 60}}
    sheet = salary_sheet([_attendance(present=26, category="Other", department="Part Time"),
                          _attendance(emp_id="EEED/VK/9020", present=26)],
                         [_driver(), _driver(truein_id="EEED/VK/9020", name="SALARIED")], SHIFTS, NOV_1, NOV_30,
                         date(2026, 12, 1), revenue=revenue)
    part_time, salaried = sorted(sheet["rows"], key=lambda row: row["truein_id"])
    no_trips = salary_sheet([_attendance(present=5, department="Part Time")], [_driver()], SHIFTS, NOV_1, NOV_30,
                            date(2026, 12, 1), revenue={})["rows"][0]

    assert (part_time["trip_fare"], part_time["mis_trips"], part_time["revenue_share"], part_time["total"]) == (40001, 31, 14000, 14000)
    assert (part_time["no_salary"], part_time["base_salary"], part_time["ot_pay"], part_time["incentive"]) == ("", None, 0, 0)
    assert (salaried["trip_fare"], salaried["revenue_share"], salaried["senior"], salaried["total"]) == (90000, None, 2000, 28000)   # with 3,000 as the only driver in the top revenue list
    assert (part_time["quality"], part_time["senior"]) == (0, 0)   # 35% is all a part-time driver gets
    assert (no_trips["revenue_share"], no_trips["total"], no_trips["no_salary"]) == (0, 0, "")
    assert sheet["revenue_read"] is True and (sheet["totals"]["revenue_share"], sheet["totals"]["total"]) == (14000, 42000)


def _full_month(present=26, driver=None, fare=None, challans=None, category="12 hours", **dates):
    """One driver's row for November with the MIS and the challan register read."""
    driver = driver or _driver()
    key = driver.truein_id.replace("/", "")
    revenue = {key: {"fare": float(fare), "trips": 40}} if fare is not None else {}
    sheet = salary_sheet([_attendance(emp_id=driver.truein_id, present=present, category=category)], [driver], SHIFTS,
                         dates.get("start", NOV_1), dates.get("end", NOV_30), dates.get("today", date(2026, 12, 1)),
                         revenue=revenue, challans={key: challans or []})
    return sheet["rows"][0]


def _challan(offence="OVER SPEED", amount=2000):
    return {"challan_no": "X1", "offence": offence, "amount": amount, "date": "2026-11-12"}


def test_the_quality_incentive_needs_the_attendance_incentive_and_a_month_without_challans():
    clean = _full_month()
    with_challan = _full_month(challans=[_challan()])
    absent_too_much = _full_month(present=20)
    tata_play = _full_month(driver=_driver(truein_id="EEED/TP/9003"))

    assert (clean["quality_status"], clean["quality"], clean["quality_note"], clean["challans"]) == ("Earned", 2000, "No challans", 0)
    assert clean["total"] == 20000 + 3000 + 2000
    assert (with_challan["quality_status"], with_challan["quality"], with_challan["quality_note"]) == ("Not earned", 0, "1 challan debited this month")
    assert with_challan["total"] == 23000 and with_challan["challans"] == 1
    assert (absent_too_much["quality"], absent_too_much["quality_note"]) == (0, "Attendance incentive not earned")
    assert tata_play["quality"] == 1000


def test_a_parking_challan_of_up_to_500_does_not_cost_the_quality_incentive():
    let_off = _full_month(challans=[_challan("Improper Parking", 500)])
    dear_parking = _full_month(challans=[_challan("No Parking", 1000)])
    cheap_but_not_parking = _full_month(challans=[_challan("Violating stop line", 500)])
    both = _full_month(challans=[_challan("Improper Parking", 500), _challan(), _challan("Red Light Jumping", 5000)])

    assert (let_off["quality"], let_off["quality_note"]) == (2000, "1 parking challan of up to 500 let off")
    assert dear_parking["quality"] == 0 and cheap_but_not_parking["quality"] == 0
    assert (both["quality"], both["quality_note"]) == (0, "2 challans debited this month")


def test_the_senior_incentive_needs_a_year_of_service_and_for_all_but_tata_play_65000_of_trip_fare():
    senior = _full_month(fare=65000)
    just_short = _full_month(fare=64999)
    new_joiner = _full_month(driver=_driver(joined="15/12/2025"), fare=90000)
    a_year_to_the_day = _full_month(driver=_driver(joined="30/11/2025"), fare=90000)
    tata_play = _full_month(driver=_driver(truein_id="EEED/TP/9003"), fare=0)
    tata_play_new = _full_month(driver=_driver(truein_id="EEED/TP/9003", joined="2026-06-01"), fare=0)
    no_date = _full_month(driver=_driver(joined=""), fare=90000)

    assert (senior["senior_status"], senior["senior"], senior["senior_note"]) == ("Earned", 2000, "Trip Fare 65,000")
    assert (just_short["senior"], just_short["senior_note"]) == (0, "Trip Fare 64,999 of 65,000")
    assert (new_joiner["senior"], new_joiner["senior_note"]) == (0, "Joined less than a year ago")
    assert a_year_to_the_day["senior"] == 2000
    assert (tata_play["senior"], tata_play_new["senior"], no_date["senior_note"]) == (1000, 0, "No date of joining")
    assert senior["total"] == 20000 + 3000 + 2000 + 2000 + 3000   # attendance, quality, senior, and top revenue as the only driver


def test_a_tata_play_senior_driver_also_needs_20_days_present_in_the_month():
    tp = _driver(truein_id="EEED/TP/9003")
    twenty, nineteen_half = _full_month(present=20, driver=tp, fare=0), _full_month(present=19.5, driver=tp, fare=0)

    assert (twenty["senior_status"], twenty["senior"]) == ("Earned", 1000)
    assert (nineteen_half["senior_status"], nineteen_half["senior"], nineteen_half["senior_note"]) == ("Not earned", 0, "19.5 of 20 days present")
    assert _full_month(present=10, fare=90000)["senior"] == 2000   # the days are asked of Tata Play drivers only


def test_a_tata_play_driver_gets_35_percent_of_his_trip_fare_on_top_of_the_salary():
    row = _full_month(driver=_driver(truein_id="EEED/TP/9003"), fare=10001)
    vk = _full_month(fare=10001)

    assert (row["trip_fare"], row["revenue_share"]) == (10001, 3500)
    assert row["total"] == 20000 + 1000 + 1000 + 1000 + 3500   # salary, attendance, quality, senior, 35%
    assert vk["revenue_share"] is None


def test_part_of_a_month_decides_no_incentive_and_what_cannot_be_read_is_said_not_guessed():
    part = _full_month(present=8, end=NOV_10, today=date(2026, 11, 15), fare=90000)
    unread = salary_sheet([_attendance(present=26)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1))
    row = unread["rows"][0]

    assert (part["quality_status"], part["senior_status"], part["quality"], part["senior"]) == ("Full month needed", "Full month needed", 0, 0)
    assert (unread["challans_read"], unread["revenue_read"]) == (False, False)
    assert (row["quality_status"], row["senior_status"], row["challans"], row["total"]) == ("Not known", "Not known", None, 23000)


def _ranked(fares, start=NOV_1, end=NOV_30, read=True, **departments):
    """November for drivers 9001, 9002, ... with these fares, all in ETS unless ``departments`` (d9002="TATA") says."""
    ids = [f"EEED/VK/{9001 + at}" for at in range(len(fares))]
    people = [_attendance(emp_id=truein_id, department=departments.get(f"d{truein_id[-4:]}", "ETS")) for truein_id in ids]
    revenue = {truein_id.replace("/", ""): {"fare": float(fare), "trips": 10} for truein_id, fare in zip(ids, fares)}
    sheet = salary_sheet(people, [_driver(truein_id=truein_id, name=truein_id) for truein_id in ids], SHIFTS, start, end,
                         date(2026, 12, 1), revenue=revenue if read else None, challans={})
    return sheet, {row["truein_id"][-4:]: row for row in sheet["rows"]}


def test_the_three_ets_and_adhoc_drivers_with_the_most_revenue_get_3000_2000_and_1000():
    sheet, rows = _ranked([50000, 90000, 70000, 60000, 99000, 99000], d9002="ADHOC", d9005="TATA", d9006="Part Time")

    assert [(rows[key]["top_status"], rows[key]["top"], rows[key]["top_note"]) for key in ("9002", "9003", "9004", "9001")] == [
        ("Earned", 3000, "1st of 4 by revenue"), ("Earned", 2000, "2nd of 4 by revenue"),
        ("Earned", 1000, "3rd of 4 by revenue"), ("Not earned", 0, "4th of 4 by revenue")]
    # Not of the ETS or ADHOC department: no place in the list, whatever the revenue.
    assert [(rows[key]["top_status"], rows[key]["top"]) for key in ("9005", "9006")] == [("", 0), ("", 0)]
    assert sheet["totals"]["top"] == 6000
    assert rows["9002"]["total"] == 20000 + 3000 + 2000 + 2000 + 3000   # salary, attendance, quality, senior, top revenue


def test_drivers_level_on_revenue_share_the_place_and_no_revenue_earns_nothing():
    _, level = _ranked([80000, 90000, 80000, 70000])
    _, idle = _ranked([40000, 0, 0])

    assert [level[key]["top"] for key in ("9002", "9001", "9003", "9004")] == [3000, 2000, 2000, 0]
    assert level["9004"]["top_note"] == "4th of 4 by revenue"
    assert (idle["9001"]["top"], idle["9002"]["top"], idle["9002"]["top_note"]) == (3000, 0, "No revenue in the MIS")


def test_the_top_revenue_incentive_waits_for_the_whole_month_and_for_the_mis():
    _, part = _ranked([50000, 90000], end=NOV_10)
    _, unread = _ranked([50000, 90000], read=False)
    tata_play = _full_month(driver=_driver(truein_id="EEED/TP/9003"), fare=90000)

    assert (part["9002"]["top_status"], part["9002"]["top"], part["9002"]["top_note"]) == ("Full month needed", 0, "Now 1st of 2 by revenue")
    assert (unread["9001"]["top_status"], unread["9001"]["top"], unread["9001"]["top_note"]) == ("Not known", 0, "The MIS could not be read")
    assert (tata_play["top_status"], tata_play["top"]) == ("", 0)   # a Tata Play driver is on the 35%, not in this list


def test_totals_add_up_and_a_range_across_two_months_is_refused():
    drivers = [_driver(), _driver(truein_id="EEED/TP/9003", name="SECOND")]
    sheet = salary_sheet([_attendance(present=26), _attendance(emp_id="EEED/TP/9003", present=13)], drivers, SHIFTS,
                         NOV_1, NOV_30, date(2026, 12, 1))

    assert sheet["totals"] == {"drivers": 2, "attendance_pay": 30000, "ot_pay": 0, "revenue_share": 0, "quality": 0, "senior": 0, "top": 0,
                               "incentive": 3000, "hr_grant": 0, "hr_grant_drivers": 0, "adjustment": 0, "adjustment_drivers": 0, "total": 33000, "challan_debit": 0, "debit": 0, "credit": 0, "debit_penalty": 0, "debit_operation_advance": 0, "salary_advance": 0,
                               "maintenance_debit": 0, "uniform_debit": 0, "arrear": 0, "cash_mmt": 0, "cash_uber": 0,
                               "cash_rapido": 0, "room_charge": 0, "recoverable": 0, "hold": 0, "to_pay": 33000, "to_recover": 0, "net_pay": 33000, "to_check": 0,
                               "missed_punches": 0}
    with pytest.raises(ValueError, match="one month"):
        salary_sheet([], [], SHIFTS, date(2026, 10, 25), date(2026, 11, 5), date(2026, 12, 1))


def test_a_missed_punch_out_is_noted_on_the_driver_and_counted():
    missed = {"EEEDVK9001": [{"date": "2026-11-06", "in_time": "14:06"}, {"date": "2026-11-17", "in_time": "10:04"}]}

    sheet = salary_sheet([_attendance(present=24)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1), missed)
    row = sheet["rows"][0]

    assert row["missed_punches"] == missed["EEEDVK9001"] and row["missed_punch_days"] == "6 Nov, 17 Nov"
    assert "No punch-out on 6 Nov, 17 Nov: counted absent in Truein until corrected" in row["notes"]
    assert sheet["missed_punches_read"] is True
    assert (sheet["totals"]["missed_punches"], sheet["totals"]["to_check"]) == (2, 1)
    assert row["attendance_pay"] == 18462   # pay stays on Truein's own days and hours: the sheet only points the punch out


def test_a_sheet_made_without_the_punch_log_says_so_and_flags_nobody():
    sheet = salary_sheet([_attendance(present=24)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1))
    read_but_clean = salary_sheet([_attendance(present=24)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1), {})

    assert sheet["missed_punches_read"] is False and read_but_clean["missed_punches_read"] is True
    for made in (sheet, read_but_clean):
        assert made["rows"][0]["missed_punches"] == [] and made["rows"][0]["missed_punch_days"] == ""
        assert made["rows"][0]["notes"] == [] and made["totals"]["missed_punches"] == 0


# ---- the HR page's API ----

HR = "/api/eee-taxi/hr/salary"


def _user(email, role, permissions):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True,
                    permissions=permissions))
        db.commit()


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(truein, "has_timesheet_keys", lambda: True)
    monkeypatch.setattr(truein, "fetch_shifts", lambda: SHIFTS)
    monkeypatch.setattr(truein, "fetch_timesheet_summary", lambda start, end: [_attendance(present=8)])
    monkeypatch.setattr(truein, "fetch_punch_log", lambda start, end: [])
    with TestClient(app) as c:
        with SessionLocal() as db:
            clear_drivers(db)
            seed_drivers(db, [_driver().model_dump()])
            db.commit()
        yield c
        with SessionLocal() as db:
            clear_drivers(db)
            db.query(User).filter(User.email.like("salary-%@test.com")).delete(synchronize_session=False)
            db.commit()


def _headers(client, email, role=UserRole.USER, permissions=("eee_taxi", "eee_hr")):
    _user(email, role, list(permissions))
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def test_the_salary_sheet_needs_the_hr_permission(client):
    assert client.get(HR, params={"from": "2026-11-01", "to": "2026-11-10"}).status_code == 401
    billing_only = _headers(client, "salary-billing@test.com", permissions=("eee_taxi",))
    assert client.get(HR, params={"from": "2026-11-01", "to": "2026-11-10"}, headers=billing_only).status_code == 403


def test_an_hr_only_user_belongs_to_eee_taxi_and_reads_the_sheet(client):
    headers = _headers(client, "salary-hr@test.com", permissions=("eee_hr",))

    me = client.get("/api/auth/me", headers=headers).json()
    reply = client.get(HR, params={"from": "2026-11-01", "to": "2026-11-10"}, headers=headers)

    assert me["rights"]["hr.salary"] == "sae"
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["from"] == "2026-11-01" and body["to"] == "2026-11-10" and body["full_month"] is False
    assert body["rows"][0]["truein_id"] == "EEED/VK/9001" and body["rows"][0]["attendance_pay"] == 6154


def test_bad_dates_are_refused_with_a_plain_message(client):
    headers = _headers(client, "salary-hr@test.com")

    two_months = client.get(HR, params={"from": "2026-10-25", "to": "2026-11-05"}, headers=headers)
    backwards = client.get(HR, params={"from": "2026-11-10", "to": "2026-11-01"}, headers=headers)
    future = client.get(HR, params={"from": "2099-01-01", "to": "2099-01-05"}, headers=headers)

    assert two_months.status_code == 400 and "one month" in two_months.json()["detail"]
    assert backwards.status_code == 400 and future.status_code == 400


def test_a_truein_failure_is_reported_not_shown_as_an_empty_sheet(client, monkeypatch):
    def refuse(start, end):
        raise truein.TrueinError("Truein said: Too many requests")
    monkeypatch.setattr(truein, "fetch_timesheet_summary", refuse)

    reply = client.get(HR, params={"from": "2026-11-01", "to": "2026-11-10"}, headers=_headers(client, "salary-hr@test.com"))

    assert reply.status_code == 502 and "Too many requests" in reply.json()["detail"]


def test_a_to_date_after_today_is_read_up_to_today(client, monkeypatch):
    from app.services.eee_taxi_mis_query import ist_today
    asked = {}
    monkeypatch.setattr(truein, "fetch_timesheet_summary",
                        lambda start, end: asked.update(end=end) or [_attendance(present=1)])
    today = ist_today()
    month_end = today.replace(day=28)   # every month has a 28th; when today is past it, nothing is clamped
    headers = _headers(client, "salary-hr@test.com")

    reply = client.get(HR, params={"from": today.replace(day=1).isoformat(), "to": max(today, month_end).isoformat()},
                       headers=headers)

    assert reply.status_code == 200, reply.text
    assert asked["end"] <= today and reply.json()["to"] == asked["end"].isoformat()


def test_the_sheet_downloads_as_excel_with_numbers_that_add_up(client):
    headers = _headers(client, "salary-hr@test.com")

    reply = client.get(HR + "/export", params={"from": "2026-11-01", "to": "2026-11-10"}, headers=headers)

    assert reply.status_code == 200, reply.text
    assert reply.headers["content-disposition"].startswith('attachment; filename="Salary_2026-11-01_to_2026-11-10')
    rows = list(load_workbook(io.BytesIO(reply.content)).active.iter_rows(values_only=True))
    header = rows[0]
    assert rows[1][header.index("Truein ID")] == "EEED/VK/9001"
    assert rows[1][header.index("Pay for hours")] == 6154    # a number, so Excel can add the column
    assert (rows[1][header.index("Pay per hour")], rows[1][header.index("OT pay")]) == (64.1, 0)


def test_the_sheet_flags_a_missed_punch_out_read_from_the_day_after_too(client, monkeypatch):
    asked = {}

    def punch_log(start, end):
        asked.update(start=start, end=end)
        return [{"empId": "EEED/VK/9001", "punchTime": "2026-11-06 14:06:15", "status": "In"},
                {"empId": "EEED/VK/9001", "punchTime": "2026-11-07 09:00:00", "status": "In"},
                {"empId": "EEED/VK/9001", "punchTime": "2026-11-07 21:00:00", "status": "Out"}]
    monkeypatch.setattr(truein, "fetch_punch_log", punch_log)
    headers = _headers(client, "salary-hr@test.com")

    body = client.get(HR, params={"from": "2026-11-01", "to": "2026-11-10"}, headers=headers).json()
    excel = client.get(HR + "/export", params={"from": "2026-11-01", "to": "2026-11-10"}, headers=headers)

    # The day after the dates is read as well: a night shift's Out falls there.
    assert (asked["start"], asked["end"]) == (datetime(2026, 11, 1), datetime(2026, 11, 11, 23, 59, 59))
    assert body["missed_punches_read"] is True and body["totals"]["missed_punches"] == 1
    assert body["rows"][0]["missed_punches"] == [{"date": "2026-11-06", "in_time": "14:06"}]
    rows = list(load_workbook(io.BytesIO(excel.content)).active.iter_rows(values_only=True))
    assert rows[1][rows[0].index("Missed punch-outs")] == "6 Nov"


def test_the_sheet_still_comes_when_the_punch_log_cannot_be_read(client, monkeypatch):
    def refuse(start, end):
        raise truein.TrueinError("Truein said: Too many requests")
    monkeypatch.setattr(truein, "fetch_punch_log", refuse)

    reply = client.get(HR, params={"from": "2026-11-01", "to": "2026-11-10"}, headers=_headers(client, "salary-hr@test.com"))

    assert reply.status_code == 200, reply.text
    assert reply.json()["missed_punches_read"] is False and reply.json()["rows"][0]["attendance_pay"] == 6154


def test_the_sheet_reads_each_drivers_trip_fare_from_the_mis(client):
    from app.models import EeeTaxiMisTrip

    def trip(number, driver_id, fare, day="2026-11-05", hired=""):
        return EeeTaxiMisTrip(id=f"salary-test-{number}", company_name="MMT", trip_date=date.fromisoformat(day), source="manual",
                              created_by="test", data={"driver_id": driver_id, "trip_fare": fare, "hired": hired})

    with SessionLocal() as db:
        db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.like("salary-test-%")).delete(synchronize_session=False)
        db.add_all([trip(1, "EEED/VK/9001", "1000"), trip(2, "eeed-vk-9001", "500.50"), trip(3, "EEED/VK/9001", ""),
                    trip(4, "EEED/VK/9001", "700", day="2026-11-20"), trip(5, "Innova", "9000", hired="Yes"),
                    trip(6, "EEED/VK/9002", "300")])
        db.commit()
    try:
        row = client.get(HR, params={"from": "2026-11-01", "to": "2026-11-10"}, headers=_headers(client, "salary-hr@test.com")).json()["rows"][0]
    finally:
        with SessionLocal() as db:
            db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.id.like("salary-test-%")).delete(synchronize_session=False)
            db.commit()

    # Trips of the dates only, the ID read whatever its punctuation, an empty fare as nothing, hired cabs left out.
    assert (row["truein_id"], row["trip_fare"], row["mis_trips"]) == ("EEED/VK/9001", 1500.5, 3)


def _png() -> bytes:
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(out, format="PNG")
    return out.getvalue()


def test_challans_of_the_debit_month_come_off_the_pay_and_a_submitted_month_stays_as_it_was(client, monkeypatch):
    from app.models import EeeTaxiChallan, EeeTaxiSalaryMonth
    hr = _headers(client, "salary-hr@test.com")
    admin = _headers(client, "salary-admin@test.com", role=UserRole.ADMIN)
    month = {"from": "2026-10-01", "to": "2026-10-31"}
    with SessionLocal() as db:
        db.query(EeeTaxiChallan).delete()
        db.query(EeeTaxiSalaryMonth).delete()
        for number, debit_month in (("C1", "2026-10"), ("C2", "2026-10"), ("C3", "2026-11")):
            db.add(EeeTaxiChallan(challan_no=number, vehicle_no="DL52GD9001", amount=500, driver_id="EEED/VK/9001",
                                  driver_name="TEST DRIVER", debit_month=debit_month, created_by="t"))
        db.commit()
    try:
        live = client.get(HR, params=month, headers=hr).json()
        row = live["rows"][0]
        assert (row["challan_debit"], row["net_pay"], live["can_submit"], live["submission"]) == (1000, row["total"] - 1000, True, None)

        no_proof = client.post(f"{HR}/submit", data={"month": "2026-10"}, headers=hr)
        too_soon = client.post(f"{HR}/submit", data={"month": "2026-12"}, files={"proof": ("bank.png", _png())}, headers=hr)
        done = client.post(f"{HR}/submit", data={"month": "2026-10"}, files={"proof": ("bank.png", _png())}, headers=hr)
        assert no_proof.status_code == 422 and too_soon.status_code == 400
        assert done.status_code == 200, done.text
        assert done.json()["challans_debited"] == 2 and done.json()["submission"]["submitted_by"] == "salary-hr@test.com"

        # Attendance changed in Truein afterwards: the submitted salary does not move.
        monkeypatch.setattr(truein, "fetch_timesheet_summary", lambda start, end: [_attendance(present=1)])
        kept = client.get(HR, params=month, headers=hr).json()
        assert kept["rows"][0]["net_pay"] == row["net_pay"] and kept["submission"]["id"] == done.json()["submission"]["id"]
        assert client.post(f"{HR}/submit", data={"month": "2026-10"}, files={"proof": ("bank.png", _png())}, headers=hr).status_code == 409
        proof = client.get(f"{HR}/submissions/{kept['submission']['id']}/proof", headers=hr)
        assert proof.status_code == 200 and proof.headers["content-type"].startswith("image/")
        with SessionLocal() as db:
            assert sorted((c.challan_no, c.driver_debit) for c in db.query(EeeTaxiChallan)) == [("C1", True), ("C2", True), ("C3", False)]

        # Only an admin reopens; the challans are given back and the sheet follows Truein again.
        assert client.post(f"{HR}/reopen", json={"month": "2026-10", "reason": "wrong OT"}, headers=hr).status_code == 403
        reopened = client.post(f"{HR}/reopen", json={"month": "2026-10", "reason": "wrong OT"}, headers=admin)
        assert reopened.status_code == 200 and reopened.json()["challans_given_back"] == 2
        again = client.get(HR, params=month, headers=hr).json()
        assert again["submission"] is None and again["rows"][0]["present_days"] == 1
        with SessionLocal() as db:
            assert not any(c.driver_debit for c in db.query(EeeTaxiChallan))
            assert [r.status for r in db.query(EeeTaxiSalaryMonth)] == ["reopened"]
    finally:
        with SessionLocal() as db:
            db.query(EeeTaxiChallan).delete()
            db.query(EeeTaxiSalaryMonth).delete()
            db.commit()


def test_tata_play_or_vk_follows_the_department_and_a_code_that_disagrees_is_noted(monkeypatch):
    from app.services import eee_taxi_salary
    tp_code = _driver(truein_id="EEED/TP/9003")
    on_ets = _one(26, driver=tp_code, attendance=_attendance(emp_id="EEED/TP/9003", present=26, department="ETS"))
    vk_on_tata = _one(26, attendance=_attendance(present=26, department="TATA"))
    nips_on_tata = _one(26, driver=_driver(truein_id="EEED/VK/NIPS/9005"),
                        attendance=_attendance(emp_id="EEED/VK/NIPS/9005", present=26, department="TATA"))

    assert (on_ets["group"], on_ets["incentive"]) == ("VK", 3000)
    assert "Driver code says Tata Play, department ETS: paid as VK" in on_ets["notes"]
    assert (vk_on_tata["group"], vk_on_tata["incentive"]) == ("Tata Play", 1000)
    assert nips_on_tata["group"] == "NIPS"   # NIPS stays by the code

    monkeypatch.setattr(eee_taxi_salary, "GROUP_BY_DEPARTMENT", False)   # the way back: by the code alone
    by_code = _one(26, driver=tp_code, attendance=_attendance(emp_id="EEED/TP/9003", present=26, department="ETS"))
    assert (by_code["group"], by_code["incentive"]) == ("Tata Play", 1000)


def test_a_part_time_driver_is_paid_the_share_set_in_the_driver_master():
    revenue = {"EEEDVK9001": {"fare": 40000.0, "trips": 31}, "EEEDVK9002": {"fare": 40000.0, "trips": 20}}
    sheet = salary_sheet([_attendance(present=26, category="Other", department="Part Time"),
                          _attendance(emp_id="EEED/VK/9002", present=26, category="Other", department="Part Time")],
                         [_driver().model_copy(update={"part_time_share": 38}), _driver(truein_id="EEED/VK/9002", name="USUAL")],
                         SHIFTS, NOV_1, NOV_30, date(2026, 12, 1), revenue=revenue)
    at_38, at_35 = sorted(sheet["rows"], key=lambda row: row["truein_id"])

    assert (at_38["share_percent"], at_38["revenue_share"], at_38["total"]) == (38, 15200, 15200)
    assert (at_35["share_percent"], at_35["revenue_share"], at_35["total"]) == (35, 14000, 14000)


def test_the_part_time_share_defaults_to_35_and_stays_between_1_and_100():
    assert DriverRow(name="A").part_time_share == 35
    assert DriverRow(name="A", part_time_share="").part_time_share == 35
    assert DriverRow(name="A", part_time_share="38%").part_time_share == 38
    for wrong in (0, 101, "abc"):
        with pytest.raises(ValueError):
            DriverRow(name="A", part_time_share=wrong)


def _entry(number, amount_type, reason, amount, driver_id="EEED/VK/9001"):
    return {"id": f"e{number}", "amount_type": amount_type, "reason": reason, "amount": amount, "date": "2026-11-05", "driver": driver_id}


def test_the_months_debits_and_credits_come_off_and_go_on_the_pay():
    entries = {"EEEDVK9001": [_entry(1, "Debit", "No Uniform", 200), _entry(2, "Debit", "Salary Advance", 2500),
                              _entry(3, "Debit", "Duty Declined", -1000), _entry(4, "Credit", "Arrear", 600)],
               "EEEDVK9010": [_entry(5, "Debit", "Late Reporting", 200)],   # Daily Rental: no salary to take it from
               "EEEDVK9999": [_entry(6, "Credit", "Arrear", 300)]}          # not on the sheet
    from app.services.eee_taxi_mis import id_key
    assert id_key("EEED/VK/9001") == "EEEDVK9001"   # the keys above are the sheet's own

    sheet = salary_sheet([_attendance(present=26), _attendance(emp_id="EEED/VK/9010", present=20, department="Daily Rental")],
                         [_driver(), _driver(truein_id="EEED/VK/9010", name="RENTAL")], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1),
                         entries=entries)

    paid = next(row for row in sheet["rows"] if row["truein_id"] == "EEED/VK/9001")
    rental = next(row for row in sheet["rows"] if row["truein_id"] == "EEED/VK/9010")
    assert (paid["debit"], paid["credit"], paid["net_pay"]) == (1700, 600, paid["total"] - 1700 + 600)
    assert paid["debit_list"] == "No Uniform (200), Salary Advance (2500), Duty Declined (-1000)" and paid["credit_list"] == "Arrear (600)"
    assert (rental["debit"], rental["net_pay"]) == (200, None)
    assert (sheet["totals"]["debit"], sheet["totals"]["credit"], sheet["totals"]["net_pay"]) == (1700, 600, paid["net_pay"])
    assert sheet["entries_left"] == {"count": 2, "ids": ["e5", "e6"], "debit": 200, "credit": 300}


def test_a_penalty_marked_in_the_master_costs_the_quality_incentive_and_a_minus_entry_does_not_take_it_back():
    def sheet_for(*entries):
        return salary_sheet([_attendance(present=26)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1), challans={},
                            entries={"EEEDVK9001": list(entries)})["rows"][0]

    def entry(number, reason, amount, quality, amount_type="Debit"):
        return {**_entry(number, amount_type, reason, amount), "quality": quality}

    clean = sheet_for(entry(1, "No Uniform", 200, False), entry(2, "Salary Advance", 2500, False))
    fined = sheet_for(entry(1, "Duty Declined", 1000, True), entry(2, "No Uniform", 200, False))
    taken_back = sheet_for(entry(1, "Duty Declined", 1000, True), entry(2, "Duty Declined", -1000, True))

    assert (clean["quality_status"], clean["quality"], clean["penalties"]) == ("Earned", 2000, 0)
    assert (fined["quality_status"], fined["quality"], fined["penalties"]) == ("Not earned", 0, 1)
    assert fined["quality_note"] == "1 penalty this month: Duty Declined (1000)" and fined["debit"] == 1200
    # A wrong penalty is removed by an admin: a minus entry lowers the Debit but does not give the incentive back.
    assert (taken_back["quality_status"], taken_back["quality"], taken_back["debit"]) == ("Not earned", 0, 0)


def test_submitting_the_salary_marks_the_months_entries_debited_and_locks_them(client):
    import json

    from app.models import EeeTaxiDriverEntry, EeeTaxiSalaryMonth
    hr = _headers(client, "salary-hr@test.com")
    admin = _headers(client, "salary-admin@test.com", role=UserRole.ADMIN)
    month, api = {"from": "2026-11-01", "to": "2026-11-30"}, "/api/eee-taxi/driver-entries"

    def entry(number, amount_type, reason, amount, day, driver_id="EEED/VK/9001"):
        return EeeTaxiDriverEntry(id=f"salary-entry-{number}", entry_at=datetime(2026, *day, 10, 0), branch="Vasant Kunj", driver_id=driver_id,
                                  driver_name="TEST DRIVER", amount_type=amount_type, sub_type="Not Fixed", reason_code="1020" if amount_type == "Debit" else "1023",
                                  reason=reason, amount=amount, created_by="t")

    def form(day):
        return {"data": json.dumps({"entry_date": day, "branch": "Vasant Kunj", "driver_id": "EEED/VK/9001", "reason_code": "1020",
                                    "amount": 700, "remarks": ""})}

    def wipe():
        with SessionLocal() as db:
            db.query(EeeTaxiDriverEntry).delete()   # the test owns November 2026: no entry of another test may be in it
            db.query(EeeTaxiSalaryMonth).delete()
            db.commit()

    wipe()
    with SessionLocal() as db:
        db.add_all([entry(1, "Debit", "Maintenance", 700, (11, 5)), entry(2, "Credit", "Arrear", 300, (11, 30)),
                    entry(3, "Debit", "Maintenance", 900, (12, 1)), entry(4, "Debit", "Maintenance", 400, (11, 9), driver_id="EEED/VK/9999"),
                    entry(5, "Debit", "Maintenance", 250, (10, 31))])
        db.commit()
    try:
        row = client.get(HR, params=month, headers=hr).json()["rows"][0]
        assert (row["debit"], row["arrear"], row["credit"], row["net_pay"]) == (700, 300, 0, row["total"] - 700 + 300)

        def listed():
            return {found["id"][-1]: found["status"] for found in client.get(api, headers=hr).json()["rows"] if found["id"].startswith("salary-entry-")}

        # October and earlier were paid before the web app: Debited from the start. The rest wait for their salary.
        assert listed() == {"1": "open", "2": "open", "3": "open", "4": "open", "5": "settled"}
        done = client.post(f"{HR}/submit", data={"month": "2026-11"}, files={"proof": ("bank.png", _png())}, headers=hr)
        assert done.status_code == 200 and (done.json()["entries_settled"], done.json()["entries_recoverable"]) == (2, 1), done.text
        # November's entries of a paid driver are settled; one whose driver is not on the sheet is to be recovered.
        assert listed() == {"1": "settled", "2": "settled", "3": "open", "4": "recoverable", "5": "settled"}

        changed = client.put(f"{api}/salary-entry-1", data=form("2026-11-05"), headers=hr)
        removed = client.delete(f"{api}/salary-entry-1", headers=hr)   # an admin may, since 16 Dec 2026; HR has no Delete on the page
        moved_in = client.put(f"{api}/salary-entry-3", data=form("2026-11-20"), headers=hr)
        too_old = client.put(f"{api}/salary-entry-3", data=form("2026-10-20"), headers=hr)
        assert changed.status_code == 400 and "salary of November 2026, which is closed" in changed.json()["detail"]
        assert removed.status_code == 403 and client.put(f"{api}/salary-entry-4", data=form("2026-11-09"), headers=hr).status_code == 400
        assert moved_in.status_code == 400 and "has been submitted, so a debit or credit can no longer be entered for November 2026" in moved_in.json()["detail"]
        assert too_old.status_code == 400 and "paid before the web app" in too_old.json()["detail"]

        reopened = client.post(f"{HR}/reopen", json={"month": "2026-11", "reason": "wrong OT"}, headers=admin)
        assert reopened.status_code == 200 and reopened.json()["entries_given_back"] == 3
        assert listed() == {"1": "open", "2": "open", "3": "open", "4": "open", "5": "settled"}
        assert client.put(f"{api}/salary-entry-1", data=form("2026-11-05"), headers=hr).status_code == 200
    finally:
        wipe()


def test_the_driver_room_charge_is_for_the_days_present_and_comes_off_the_pay():
    def room(present, category="12 hours", charge=1500, **more):
        driver = _driver().model_copy(update={"room_charge": charge})
        sheet = salary_sheet([_attendance(present=present, category=category, **more)], [driver], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1))
        return sheet["rows"][0], sheet["totals"]

    full, totals = room(26)        # November, 12 hours: 26 days to work
    half, _ = room(13)
    more_days, _ = room(28)        # never more than the month's charge
    fifteen, _ = room(11, "15 hours")   # 15 hours: 22 days to work in November
    nobody, _ = room(26, charge=0)
    rental, _ = room(20, department="Daily Rental")

    assert (full["room_charge"], full["net_pay"], totals["room_charge"]) == (1500, full["total"] - 1500, 1500)
    assert (half["room_charge"], more_days["room_charge"], fifteen["room_charge"]) == (750, 1500, 750)
    assert (nobody["room_charge"], nobody["net_pay"]) == (0, nobody["total"])
    assert (rental["room_charge"], rental["net_pay"]) == (0, None)   # no salary from us to take it from


def test_the_driver_room_charge_is_a_whole_amount_and_empty_means_none():
    assert DriverRow(name="A").room_charge == 0
    assert DriverRow(name="A", room_charge="").room_charge == 0
    assert DriverRow(name="A", room_charge="Rs 1,500").room_charge == 1500
    with pytest.raises(ValueError):
        DriverRow(name="A", room_charge=-5)


@pytest.mark.parametrize("first, last, days_12, days_15", [
    (date(2026, 11, 1), date(2026, 11, 30), 26, 22),   # 30 days
    (date(2026, 12, 1), date(2026, 12, 31), 27, 23),   # 31 days
    (date(2027, 2, 1), date(2027, 2, 28), 24, 20),     # February
    (date(2028, 2, 1), date(2028, 2, 29), 25, 21),     # February of a leap year
])
def test_the_days_of_the_month_decide_the_days_to_work_everywhere(first, last, days_12, days_15):
    after = last + timedelta(days=1)

    def row(category, days, present):
        driver = _driver().model_copy(update={"room_charge": 1500})
        return salary_sheet([_attendance(present=present, category=category)], [driver], SHIFTS, first, last, after)["rows"][0]

    for category, hours, days in (("12 hours", 12, days_12), ("11 hours", 11, days_12), ("15 hours", 15, days_15)):
        full, half = row(category, days, days), row(category, days, days / 2)
        # Days to work, the month's hours, the pay of an hour, the attendance incentive and the room charge all follow.
        assert (full["target_days"], full["month_hours"]) == (days, days * hours)
        assert full["hour_rate"] == round(20000 / (days * hours), 2)
        assert (full["attendance_pay"], full["incentive_status"], full["room_charge"]) == (20000, "Earned", 1500)
        assert (half["attendance_pay"], half["incentive_status"], half["room_charge"]) == (10000, "Not earned", 750)


def test_salary_advance_and_maintenance_debit_are_columns_of_their_own_beside_the_debit():
    entries = {"EEEDVK9001": [{**_entry(1, "Debit", "No Uniform", 200), "kind": "penalty"},
                              {**_entry(2, "Debit", "Salary Advance", 2500), "kind": "salary_advance"},
                              {**_entry(3, "Debit", "Operation Advance", 270), "kind": "operation_advance"},
                              {**_entry(4, "Debit", "Maintenance", 3000), "kind": "maintenance"},
                              {**_entry(6, "Debit", "Uniform & Kit", 1600), "kind": "uniform"},
                              {**_entry(8, "Debit", "MMT Cash Pending", 900), "kind": "cash_mmt"},
                              {**_entry(9, "Debit", "Uber Cash Pending", 1200), "kind": "cash_uber"},
                              {**_entry(10, "Debit", "Rapido Cash Pending", 300), "kind": "cash_rapido"},
                              {**_entry(11, "Credit", "Uber Cash Pending", 500), "kind": "cash_uber"},
                              {**_entry(5, "Credit", "Arrear", 600), "kind": "arrear"},
                              {**_entry(7, "Credit", "Adjustment Against A Wrong Entry", 150), "kind": "credit"}]}

    sheet = salary_sheet([_attendance(present=26)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1), entries=entries)
    row, totals = sheet["rows"][0], sheet["totals"]

    for found in (row, totals):
        # Debit is the debits of Driver Debit Credit: the penalty and the operation advance.
        assert (found["debit"], found["debit_penalty"], found["debit_operation_advance"]) == (470, 200, 270)
        assert (found["salary_advance"], found["maintenance_debit"], found["uniform_debit"], found["credit"]) == (2500, 3000, 1600, 150)
        assert found["arrear"] == 600   # an arrear has its own column, apart from the other credits
        assert (found["cash_mmt"], found["cash_uber"], found["cash_rapido"]) == (900, 700, 300)   # cash not handed in, less cash handed in beyond, a column a platform
    assert (row["debit_list"], row["salary_advance_list"], row["maintenance_debit_list"]) == (
        "No Uniform (200), Operation Advance (270)", "Salary Advance (2500)", "Maintenance (3000)")
    assert row["uniform_debit_list"] == "Uniform & Kit (1600)"
    assert row["net_pay"] == row["total"] - 470 - 2500 - 3000 - 1600 - 900 - 700 - 300 + 600 + 150



# ---- HR grants of the attendance incentive (the user, 9 Dec 2026) ----

GRANT = {"remark": "24 of 26 days, revenue done, approved by HR", "by": "hr@test.com", "at": "2026-12-09T10:00"}


def test_an_hr_grant_pays_a_missed_attendance_incentive_and_the_quality_incentive_follows():
    driver = _driver()
    attendance = _attendance(present=24)
    plain = salary_sheet([attendance], [driver], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1), challans={})
    granted = salary_sheet([attendance], [driver], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1), challans={},
                           grants={"EEEDVK9001": GRANT})
    [before], [after] = plain["rows"], granted["rows"]

    assert (before["incentive_status"], before["incentive"], before["quality"], before["can_grant"]) == ("Not earned", 0, 0, True)
    assert (after["incentive_status"], after["incentive"], after["quality"]) == ("Earned", 3000, 2000)
    assert "Granted by HR" in after["incentive_note"] and GRANT["remark"] in after["incentive_grant_text"]
    assert after["total"] == before["total"] + 5000
    assert (granted["totals"]["hr_grant"], granted["totals"]["hr_grant_drivers"]) == (3000, 1)


def test_a_grant_does_not_beat_a_challan_and_changes_nothing_for_a_driver_who_earned_it():
    challan = {"id": "c1", "offence": "Red light", "amount": 1000}
    [short] = salary_sheet([_attendance(present=24)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1),
                           challans={"EEEDVK9001": [challan]}, grants={"EEEDVK9001": GRANT})["rows"]
    [full] = salary_sheet([_attendance(present=26)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1),
                          challans={}, grants={"EEEDVK9001": GRANT})["rows"]

    assert (short["incentive"], short["quality"]) == (3000, 0)
    assert full["incentive_grant"] is None and full["incentive_note"] == "26 of 26 days"


def test_hr_grants_and_withdraws_with_a_remark_and_the_grant_outlives_a_new_read_of_truein(client):
    from app.models import EeeTaxiSalaryGrant
    with SessionLocal() as db:
        db.query(EeeTaxiSalaryGrant).delete()
        db.commit()
    hr, billing = _headers(client, "salary-hr@test.com"), _headers(client, "salary-billing@test.com", permissions=("eee_taxi",))
    body = {"month": "2026-11", "truein_id": "EEED/VK/9001", "remark": "Short by 2 days, revenue target met"}
    month = {"from": "2026-11-01", "to": "2026-11-30"}

    no_remark = client.post(f"{HR}/grants", json={**body, "remark": ""}, headers=hr)
    not_hr = client.post(f"{HR}/grants", json=body, headers=billing)
    this_month = client.post(f"{HR}/grants", json={**body, "month": "2099-01"}, headers=hr)
    made = client.post(f"{HR}/grants", json=body, headers=hr)
    first = client.get(HR, params=month, headers=hr).json()
    again = client.get(HR, params=month, headers=hr).json()   # Truein read again: the grant stays
    gone = client.post(f"{HR}/grants/withdraw", json=body, headers=hr)
    after = client.get(HR, params=month, headers=hr).json()

    assert no_remark.status_code == 400 and "remark" in no_remark.json()["detail"]
    assert not_hr.status_code == 403 and this_month.status_code == 400
    assert made.status_code == 200, made.text
    for sheet in (first, again):
        assert sheet["rows"][0]["incentive"] == 3000 and sheet["totals"]["hr_grant"] == 3000
        assert "revenue target met" in sheet["rows"][0]["incentive_grant_text"]
    assert gone.status_code == 200 and after["rows"][0]["incentive"] == 0 and after["totals"]["hr_grant"] == 0


# ---- HR's adjustment of the final salary (the user, 9 Dec 2026) ----

def test_an_adjustment_is_the_last_step_of_the_net_pay_with_its_remark():
    adjustment = {"amount": -750, "remark": "Fuel short, agreed with the driver", "by": "hr@test.com", "at": "2026-12-09T11:00"}
    plain = salary_sheet([_attendance(present=26)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1))
    adjusted = salary_sheet([_attendance(present=26)], [_driver()], SHIFTS, NOV_1, NOV_30, date(2026, 12, 1),
                            adjustments={"EEEDVK9001": adjustment})
    [before], [after] = plain["rows"], adjusted["rows"]

    assert (before["adjustment"], after["adjustment"]) == (0, -750)
    assert after["net_pay"] == before["net_pay"] - 750 and after["total"] == before["total"]
    assert "Fuel short" in after["adjustment_text"] and "hr@test.com" in after["adjustment_text"]
    assert (adjusted["totals"]["adjustment"], adjusted["totals"]["adjustment_drivers"]) == (-750, 1)


def test_hr_adjusts_with_a_remark_changes_and_removes_and_the_adjustment_outlives_a_new_read(client):
    from app.models import EeeTaxiSalaryAdjustment
    with SessionLocal() as db:
        db.query(EeeTaxiSalaryAdjustment).delete()
        db.commit()
    hr, billing = _headers(client, "salary-hr@test.com"), _headers(client, "salary-billing@test.com", permissions=("eee_taxi",))
    url, month = f"{HR}/adjustments", {"from": "2026-11-01", "to": "2026-11-30"}
    body = {"month": "2026-11", "truein_id": "EEED/VK/9001", "amount": 1200, "remark": "Extra airport duty on 14 Nov"}
    plain = client.get(HR, params=month, headers=hr).json()["rows"][0]["net_pay"]

    no_remark = client.post(url, json={**body, "remark": ""}, headers=hr)
    zero = client.post(url, json={**body, "amount": 0}, headers=hr)
    not_hr = client.post(url, json=body, headers=billing)
    made = client.post(url, json=body, headers=hr)
    first = client.get(HR, params=month, headers=hr).json()
    changed = client.post(url, json={**body, "amount": -300, "remark": "Corrected: uniform damage"}, headers=hr)
    again = client.get(HR, params=month, headers=hr).json()
    removed = client.post(f"{url}/remove", json=body, headers=hr)
    after = client.get(HR, params=month, headers=hr).json()

    assert no_remark.status_code == 400 and "remark" in no_remark.json()["detail"]
    assert zero.status_code == 400 and not_hr.status_code == 403
    assert made.status_code == 200 and first["rows"][0]["net_pay"] == plain + 1200 and first["totals"]["adjustment"] == 1200
    assert changed.status_code == 200 and again["rows"][0]["net_pay"] == plain - 300
    assert "uniform damage" in again["rows"][0]["adjustment_text"]
    assert removed.status_code == 200 and after["rows"][0]["net_pay"] == plain and after["totals"]["adjustment"] == 0
