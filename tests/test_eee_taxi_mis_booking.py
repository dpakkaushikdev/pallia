"""New trip rules of 8 Dec 2026: every booking field to open a trip, Dead Run for Decathlon, Capgemini fares."""
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.database import SessionLocal
from app.models import EeeTaxiMisTrip, EeeTaxiRateCard, User
from app.services.auth import get_password_hash
from app.services.capgemini_rates import CAPGEMINI_RATE_ID, CapgeminiRates
from app.services.eee_taxi_mis import MisTrip
from app.services.eee_taxi_rates import get_edit_password_hash, set_edit_password_hash
from tests.test_eee_taxi_mis import ENDPOINT, _booked, client, headers  # noqa: F401  (fixtures)


def _fields(trip: dict) -> dict:
    return {k: v for k, v in trip.items() if k in MisTrip.model_fields}


def test_opening_a_trip_by_hand_needs_every_booking_field(client, headers):
    bare = client.post(ENDPOINT, json={"date": "2026-12-09", "company_name": "Amazon"}, headers=headers)
    assert bare.status_code == 422
    assert bare.json()["detail"] == ("To open a trip fill in DS no/Route No, Guest Name, Driver Name, "
                                     "Driver ID, Driver Cont No, Cab No, Pickup Address, Pickup Zone, Pick up Time, "
                                     "Drop Location, Drop Zone.")
    # The form fills the ID and mobile when a name is picked; the server does not guess a driver from a name alone.
    no_id = client.post(ENDPOINT, json=_booked(driver_id="", driver_contact=""), headers=headers)
    assert no_id.status_code == 422 and no_id.json()["detail"] == "To open a trip fill in Driver ID, Driver Cont No."
    # With the ID, the master's name and mobile are filled in.
    opened = client.post(ENDPOINT, json=_booked(driver_name="test", driver_contact=""), headers=headers)
    assert opened.status_code == 201, opened.text
    assert (opened.json()["driver_name"], opened.json()["driver_contact"]) == ("TEST DRIVER", "9000000001")


def test_uber_and_rapido_keep_their_short_form(client, headers):
    day = {"date": "2026-12-09", "company_name": "Rapido", "driver_id": "EEED/VK/9001", "trip_fare": "900", "cab_no": "HR55ZZ0001"}
    assert client.post(ENDPOINT, json=day, headers=headers).status_code == 201


def test_a_rapido_day_needs_its_cab(client, headers):
    """The user, 10 Dec 2026: Cab No is compulsory on a Rapido day."""
    day = {"date": "2026-12-09", "company_name": "Rapido", "driver_id": "EEED/VK/9001", "trip_fare": "900"}
    missing = client.post(ENDPOINT, json=day, headers=headers)
    assert missing.status_code == 422 and missing.json()["detail"] == "To open a trip fill in Cab No."
    assert client.post(ENDPOINT, json=dict(day, cab_no="HR55ZZ0001"), headers=headers).status_code == 201
    again = client.post(ENDPOINT, json=dict(day, cab_no="HR55ZZ0001"), headers=headers)
    assert again.status_code == 409 and "already has a Rapido row" in again.json()["detail"]   # one a driver a day


def test_older_trips_can_still_be_closed_without_the_booking_fields(client, headers):
    with SessionLocal() as db:
        old = EeeTaxiMisTrip(source="manual", created_by="x", company_name="B2C", trip_date=date(2026, 12, 1),
                             data={"date": "2026-12-01", "company_name": "B2C", "guest_name": "Old Guest"},
                             created_at=datetime(2026, 12, 1, 5, 0))
        db.add(old)
        db.commit()
        trip_id = old.id
    body = {"date": "2026-12-01", "company_name": "B2C", "guest_name": "Old Guest", "trip_fare": "500",
            "drop_time": "10:00", "total_kms": "12"}
    closed = client.put(f"{ENDPOINT}/{trip_id}", json=body, headers=headers)
    assert closed.status_code == 200 and closed.json()["status"] == "Closed"


def test_hub_out_is_part_of_closing_and_not_copied_to_a_new_booking(client, headers):
    trip = client.post(ENDPOINT, json=_booked(hub_out="Vasant Kunj"), headers=headers).json()
    client.post(f"{ENDPOINT}/copy", json={"ids": [trip["id"]], "date": "2026-11-05"}, headers=headers)
    copy = client.get(ENDPOINT, params={"date_from": "2026-11-05"}, headers=headers).json()["trips"][0]
    assert copy["hub_out"] == "" and copy["guest_name"] == "Guest A"


def test_decathlon_needs_dead_run_to_close_from_8_december(client, headers):
    done = {"drop_time": "10:00", "total_kms": "20", "trip_fare": "500", "trip_end_date": "2026-12-08"}
    trip = client.post(ENDPOINT, json=_booked(date="2026-12-08", company_name="Decathlon", **done), headers=headers).json()
    assert trip["status"] == "Open" and trip["missing"] == ["Dead Run Kms"]
    assert client.get(ENDPOINT, params={"view": "open"}, headers=headers).json()["total"] == 1
    closed = client.put(f"{ENDPOINT}/{trip['id']}", json=dict(_fields(trip), dead_run_kms="6"), headers=headers).json()
    assert closed["status"] == "Closed"
    assert client.get(ENDPOINT, params={"view": "open"}, headers=headers).json()["total"] == 0
    # Older Decathlon trips and other clients close without it.
    older = client.post(ENDPOINT, json=_booked(date="2026-12-07", company_name="Decathlon", **done), headers=headers).json()
    other = client.post(ENDPOINT, json=_booked(date="2026-12-08", company_name="Amazon", **done), headers=headers).json()
    assert older["status"] == other["status"] == "Closed"


@pytest.mark.parametrize("pickup, drop, kms, guard, fare", [
    ("Noida", "Delhi", "", False, "1200"),        # Noida or Ghaziabad at either end: 1200 whatever the kms
    ("Delhi", "Ghaziabad", "90", True, "1550"),
    ("Gurgaon", "Gurgaon", "25", False, "850"),
    ("Gurgaon", "Gurgaon", "25.5", False, "900"),
    ("Gurgaon", "Delhi", "60", True, "1250"),
    ("Gurgaon", "Delhi", "61", False, None),      # above 60 km: typed by hand
    ("Gurgaon", "Delhi", "", False, None),        # kms not in yet
    ("Greater Noida", "Delhi", "10", False, "850"),
])
def test_capgemini_fare_rules(pickup, drop, kms, guard, fare):
    got = CapgeminiRates().fare(pickup, drop, kms, guard)
    assert got == (Decimal(fare) if fare else None)


def test_capgemini_trip_gets_the_master_fare_and_guard_route_only_on_capgemini(client, headers):
    trip = client.post(ENDPOINT, json=_booked(company_name="Capgemini", guard_route="Yes", total_kms="20",
                                              drop_time="10:00"), headers=headers).json()
    assert (trip["trip_fare"], trip["total_trip_fare"], trip["status"]) == ("1200", "1200", "Closed")   # 850 + 350
    typed = client.post(ENDPOINT, json=_booked(company_name="Capgemini", total_kms="20", trip_fare="999"), headers=headers).json()
    assert typed["trip_fare"] == "999"
    far = client.post(ENDPOINT, json=_booked(company_name="Capgemini", total_kms="75"), headers=headers).json()
    assert far["trip_fare"] == ""
    other = client.post(ENDPOINT, json=_booked(company_name="Amazon", guard_route="Yes"), headers=headers).json()
    assert other["guard_route"] == "" and other["trip_fare"] == ""


def test_capgemini_rates_are_edited_by_anyone_with_edit(client, headers):
    url = f"{ENDPOINT}/capgemini-rates"
    rates = client.get(url, headers=headers).json()["rates"]
    assert rates == {"flat_zones": ["Noida", "Ghaziabad"], "flat_fare": "1200", "guard_fare": "350",
                     "slabs": [{"up_to_km": "25", "fare": "850"}, {"up_to_km": "60", "fare": "900"}]}
    asked = client.post(f"{ENDPOINT}/quote", json={"date": "2026-12-09", "company_name": "Capgemini", "pickup_zone": "Noida",
                                                 "guard_route": "Yes"}, headers=headers).json()
    assert asked["fare"] == "1550" and "night_charge" not in asked   # the card has no extras, so what was typed there stays
    with SessionLocal() as db:
        had_rate_card = db.get(EeeTaxiRateCard, 1) is not None
        password_before = get_edit_password_hash(db)
        set_edit_password_hash(db, get_password_hash("masters123"))
    try:
        changed = dict(rates, flat_fare="1300", flat_zones=["noida", "Greater Noida"])
        saved = client.put(url, json={"rates": changed}, headers=headers)
        assert saved.status_code == 200 and saved.json()["rates"]["flat_zones"] == ["Noida", "Greater Noida"]
        trip = client.post(ENDPOINT, json=_booked(company_name="Capgemini", pickup_zone="Greater Noida"), headers=headers).json()
        assert trip["trip_fare"] == "1300"
        bad_zone = dict(rates, flat_zones=["Mars"])
        assert client.put(url, json={"rates": bad_zone}, headers=headers).status_code == 422
        falling = dict(rates, slabs=[{"up_to_km": "60", "fare": "900"}, {"up_to_km": "25", "fare": "850"}])
        assert client.put(url, json={"rates": falling}, headers=headers).status_code == 422
    finally:   # other test files expect the masters password and rate rows as they found them
        with SessionLocal() as db:
            db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == CAPGEMINI_RATE_ID).delete()
            card = db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == 1)
            card.update({"edit_password_hash": password_before}) if had_rate_card else card.delete()
            db.commit()


def test_trip_end_date_is_needed_to_close_from_8_december(client, headers):
    done = {"drop_time": "10:00", "total_kms": "20", "trip_fare": "500"}
    trip = client.post(ENDPOINT, json=_booked(date="2026-12-08", **done), headers=headers).json()
    assert trip["status"] == "Open" and trip["missing"] == ["Trip End Date"]
    older = client.post(ENDPOINT, json=_booked(date="2026-12-07", **done), headers=headers).json()
    assert older["status"] == "Closed"     # trips before the rule keep the old one


def test_a_closed_duty_is_not_reopened_by_emptying_a_closing_field(client, headers):
    done = {"drop_time": "10:00", "total_kms": "20", "trip_fare": "500", "trip_end_date": "2026-12-09"}
    trip = client.post(ENDPOINT, json=_booked(date="2026-12-09", **done), headers=headers).json()
    assert trip["status"] == "Closed"
    emptied = client.put(f"{ENDPOINT}/{trip['id']}", json=dict(_fields(trip), trip_end_date=""), headers=headers)
    assert emptied.status_code == 422 and emptied.json()["detail"] == "This duty is closed: Trip End Date cannot be left empty."
    assert client.put(f"{ENDPOINT}/{trip['id']}", json=dict(_fields(trip), toll="50"), headers=headers).status_code == 200


def test_driver_hours_come_from_the_duration_and_are_needed_to_close(client, headers):
    done = {"pickup_time": "09:00", "drop_time": "09:35", "trip_end_date": "2026-12-09", "total_kms": "20", "trip_fare": "500"}
    trip = client.post(ENDPOINT, json=_booked(date="2026-12-09", **done), headers=headers).json()
    assert (trip["trip_duration"], trip["driver_hours"], trip["status"]) == ("00:35", "2", "Closed")   # 35 min up to 1, plus 1
    typed = client.post(ENDPOINT, json=_booked(date="2026-12-09", driver_hours="4", **done), headers=headers).json()
    assert typed["driver_hours"] == "4"
    day = {"date": "2026-12-09", "company_name": "Rapido", "driver_id": "EEED/VK/9001", "trip_fare": "900", "cab_no": "HR55ZZ0001"}
    rapido = client.post(ENDPOINT, json=day, headers=headers).json()
    assert rapido["status"] == "Open" and rapido["missing"] == ["Driver Hours"]


@pytest.mark.parametrize("values, fare, package, note", [
    # EY P2P: 45 charged minutes x 1.5 + 20 km x 21 = 487.5 (above the 322 minimum)
    ({"company_name": "EY", "trip_type": "p2p", "drop_time": "10:00", "total_kms": "20"}, "487.5", "", "EY P2P by minutes and km"),
    ({"company_name": "EY", "trip_type": "P2P", "drop_time": "09:20", "total_kms": "2"}, "322", "", "EY P2P by minutes and km (minimum fare)"),
    # EY rental run 5 h 30 min: the hours reach 6/60 (1300), nothing extra; a package typed in is not used
    ({"company_name": "EY", "trip_type": "Rental", "package": "1800", "drop_time": "14:30", "total_kms": "30"}, "1300", "1300", "EY rental 6/60"),
    # The user's trip: 20:00 to 23:37 and 71 km reach 8/80 (1800), plus the night charge
    ({"company_name": "EY", "trip_type": "Rental", "pickup_time": "20:00", "drop_time": "23:37", "total_kms": "71"}, "2050", "1800", "EY rental 8/80"),
    # PWC rental 4/40 run 4 h 45 min and 45 km: 950 + 1 extra hour 200 + 5 km x 17
    ({"company_name": "PWC", "trip_type": "Rental", "drop_time": "13:45", "total_kms": "45"}, "1235", "950", "PWC rental 4 hrs / 40 km"),
])
def test_ey_and_pwc_trips_get_the_invoice_fare(client, headers, values, fare, package, note):
    body = _booked(date="2026-12-09", trip_end_date="2026-12-09", **values)
    quoted = client.post(f"{ENDPOINT}/quote", json=body, headers=headers).json()
    assert (quoted["fare"], quoted["package"], quoted["note"]) == (fare, package, note)
    saved = client.post(ENDPOINT, json=body, headers=headers).json()
    assert saved["trip_fare"] == fare and saved["trip_type"] in ("P2P", "Rental") and saved["status"] == "Closed"
    assert saved["package"] == package     # the package fare, as the invoice uploader reads it


def test_p2p_keeps_no_rental_package_and_other_clients_have_no_trip_type(client, headers):
    body = _booked(company_name="EY", trip_type="P2P", package="900", drop_time="10:00", total_kms="20", trip_fare="500")
    assert client.post(ENDPOINT, json=body, headers=headers).json()["package"] == ""   # else the invoice reads a rental
    kms_missing = _booked(company_name="EY", trip_type="Rental", drop_time="10:00")
    assert client.post(f"{ENDPOINT}/quote", json=kms_missing, headers=headers).json()["fare"] == ""
    other = client.post(ENDPOINT, json=_booked(company_name="Amazon", trip_type="Rental"), headers=headers).json()
    assert other["trip_type"] == ""
    packages = client.get(f"{ENDPOINT}/lookups", headers=headers).json()["rate_packages"]
    assert [p["fare"] for p in packages["EY"]] == [900, 1300, 1800] and len(packages["PWC"]) == 2


def test_quote_reads_a_trip_as_the_list_gives_it(client, headers):
    """Close duty sends the listed trip back (id, status, issues, ...): the quote still works it out."""
    trip = client.post(ENDPOINT, json=_booked(date="2026-12-08", company_name="EY", pickup_time="20:00"), headers=headers).json()
    body = dict(trip, trip_type="P2P", drop_time="21:34", trip_end_date="2026-12-08", total_kms="21")
    quoted = client.post(f"{ENDPOINT}/quote", json=body, headers=headers)
    assert quoted.status_code == 200 and quoted.json()["fare"] != "", quoted.text


# ---- A pipeline booking may wait for its cab and driver (the dispatchers, 9 Dec 2026) -------------------------------------

_NO_CREW = {"driver_name": "", "driver_id": "", "driver_contact": "", "cab_no": ""}
_CLOSING = {"trip_fare": "500", "drop_time": "10:00", "total_kms": "12", "trip_end_date": "2026-12-20", "driver_hours": "2"}


def _piped(client, headers, **values):
    return client.post(ENDPOINT, json=_booked(**{"date": "2026-12-20", **_NO_CREW, **values}),
                       params={"pipeline": "true"}, headers=headers)


def test_a_pipeline_booking_need_not_name_its_cab_and_driver(client, headers):
    booked = _piped(client, headers)
    assert booked.status_code == 201, booked.text
    assert booked.json()["in_pipeline"] is True and booked.json()["driver_name"] == ""
    # The other booking fields are still needed.
    bare = _piped(client, headers, guest_name="", pickup_time="")
    assert bare.status_code == 422 and bare.json()["detail"] == "To open a trip fill in Guest Name, Pick up Time."
    # Outside the pipeline the cab and driver are needed as before.
    plain = client.post(ENDPOINT, json=_booked(date="2026-12-20", **_NO_CREW), headers=headers)
    assert plain.status_code == 422
    assert plain.json()["detail"] == "To open a trip fill in Driver Name, Driver ID, Driver Cont No, Cab No."


def test_a_pipeline_booking_is_saved_again_and_given_its_cab_and_driver_later(client, headers):
    trip = _piped(client, headers).json()
    edited = client.put(f"{ENDPOINT}/{trip['id']}", json={**_fields(trip), "pickup_time": "06:30"}, headers=headers)
    assert edited.status_code == 200 and edited.json()["in_pipeline"] is True
    assigned = client.put(f"{ENDPOINT}/{trip['id']}", headers=headers,
                          json={**_fields(trip), "driver_id": "EEED/VK/9001", "cab_no": "HR55ZZ0001"})
    assert assigned.status_code == 200, assigned.text
    assert (assigned.json()["driver_name"], assigned.json()["cab_no"]) == ("TEST DRIVER", "HR55ZZ0001")


def test_a_pipeline_booking_cannot_close_or_leave_the_pipeline_without_its_cab_and_driver(client, headers):
    trip = _piped(client, headers).json()
    closed = client.put(f"{ENDPOINT}/{trip['id']}", json={**_fields(trip), **_CLOSING}, headers=headers)
    assert closed.status_code == 422
    assert closed.json()["detail"] == "Before closing the duty fill in Driver Name, Driver ID, Driver Cont No, Cab No."
    removed = client.post(f"{ENDPOINT}/pipeline", json={"ids": [trip["id"]], "in_pipeline": False}, headers=headers)
    assert removed.status_code == 422
    assert removed.json()["detail"] == ("Guest A of 20/12/2026 still needs Driver Name, Driver ID, Driver Cont No, Cab No. "
                                        "Assign the cab and driver first, or delete the trip if the booking is cancelled.")
    listed = client.get(ENDPOINT, params={"view": "pipeline", "pipeline_from": "2026-12-01"}, headers=headers).json()
    assert [t["id"] for t in listed["trips"]] == [trip["id"]]
    # With the cab and driver in, it can leave the pipeline and be closed.
    crew = {"driver_id": "EEED/VK/9001", "driver_name": "TEST DRIVER", "driver_contact": "9000000001", "cab_no": "HR55ZZ0001"}
    client.put(f"{ENDPOINT}/{trip['id']}", json={**_fields(trip), **crew}, headers=headers)
    removed = client.post(f"{ENDPOINT}/pipeline", json={"ids": [trip["id"]], "in_pipeline": False}, headers=headers)
    assert removed.status_code == 200 and removed.json() == {"changed": 1}
    closed = client.put(f"{ENDPOINT}/{trip['id']}", json={**_fields(trip), **crew, **_CLOSING}, headers=headers)
    assert closed.status_code == 200 and closed.json()["status"] == "Closed"


def test_a_trip_out_of_the_pipeline_cannot_have_its_cab_and_driver_emptied(client, headers):
    trip = client.post(ENDPOINT, json=_booked(date="2026-12-20"), headers=headers).json()
    emptied = client.put(f"{ENDPOINT}/{trip['id']}", json={**_fields(trip), **_NO_CREW}, headers=headers)
    assert emptied.status_code == 422


def test_a_pipeline_booking_waiting_for_its_cab_and_driver_is_not_under_needs_fixing(client, headers):
    waiting = _piped(client, headers).json()
    assert waiting["issues"] == []
    wrong_cab = _piped(client, headers, cab_no="HR55XX9999").json()   # a cab it names must still be a real one
    assert wrong_cab["issues"] == ["Cab HR55XX9999 not in vehicle master"]
    page = client.get(ENDPOINT, params={"date_from": "2026-12-20", "date_to": "2026-12-20", "view": "fix"},
                      headers=headers).json()
    assert [t["id"] for t in page["trips"]] == [wrong_cab["id"]]
    assert page["summary"]["need_fixing"] == 1


def test_the_dispatcher_is_whoever_creates_the_trip_and_cannot_be_changed(client, headers):
    # The user, 10 Dec 2026: "Dispatcher name should be auto filled the user who creating the trip ... it should
    # be uneditable".
    with SessionLocal() as db:
        db.query(User).filter(User.email == "mis@test.com").one().full_name = "Sanjay Kumar"
        db.commit()
    try:
        empty = client.post(ENDPOINT, json=_booked(dispatcher_name=""), headers=headers)
        booking = _booked(dispatcher_name="Desk Two")
        typed = client.post(ENDPOINT, json=booking, headers=headers)
        edited = client.put(f"{ENDPOINT}/{typed.json()['id']}", json={**booking, "dispatcher_name": "Someone Else"}, headers=headers)
    finally:
        with SessionLocal() as db:
            db.query(User).filter(User.email == "mis@test.com").one().full_name = None
            db.commit()

    assert empty.status_code == 201 and empty.json()["dispatcher_name"] == "Sanjay Kumar"
    assert typed.status_code == 201 and typed.json()["dispatcher_name"] == "Sanjay Kumar"   # a typed name is not taken
    assert edited.status_code == 200 and edited.json()["dispatcher_name"] == "Sanjay Kumar"  # nor changed on an edit


def test_a_hired_driver_s_contact_is_a_ten_digit_mobile(client, headers):
    hired = {"hired": "Yes", "driver_id": "", "driver_name": "Outside Driver"}

    short = client.post(ENDPOINT, json=_booked(**hired, driver_contact="12345"), headers=headers)
    good = client.post(ENDPOINT, json=_booked(**hired, driver_contact="+91 98100 12345"), headers=headers)

    assert short.status_code == 422 and "10-digit" in short.json()["detail"]
    assert good.status_code == 201 and good.json()["driver_contact"] == "9810012345"


def test_an_own_fleet_driver_keeps_the_master_s_mobile_whatever_is_typed(client, headers):
    made = client.post(ENDPOINT, json=_booked(driver_contact="xcfgsdg"), headers=headers)

    assert made.status_code == 201 and made.json()["driver_contact"] == "9000000001"


@pytest.mark.parametrize("plate", ["3245", "HR55AM9641INNOVA", "T0526DL92700", "DL1ZC5740"])
def test_a_cab_number_not_like_xx12xx1234_is_refused_hired_or_not(client, headers, plate):
    # The user, 10 Dec 2026: "even if cab is Hired there should be data validation ... XX12XX1234 is the format".
    hired = client.post(ENDPOINT, json=_booked(hired="Yes", driver_id="", driver_name="Outside Driver",
                                               driver_contact="9810012345", cab_no=plate), headers=headers)
    own = client.post(ENDPOINT, json=_booked(cab_no=plate), headers=headers)

    assert hired.status_code == 422 and "XX12XX1234" in hired.json()["detail"]
    assert own.status_code == 422 and "XX12XX1234" in own.json()["detail"]


def test_a_cab_number_is_written_without_spaces_in_capitals(client, headers):
    made = client.post(ENDPOINT, json=_booked(hired="Yes", driver_id="", driver_name="Outside Driver",
                                              driver_contact="9810012345", cab_no="hr 55 am-9641"), headers=headers)

    assert made.status_code == 201 and made.json()["cab_no"] == "HR55AM9641"


def test_a_half_filled_close_is_saved_and_stays_open(client, headers):
    """The user, 10 Dec 2026: drop time and kms typed before the fare is known are saved; the duty stays Open."""
    trip = client.post(ENDPOINT, json=_booked(date="2026-12-09"), headers=headers).json()
    part = dict(_fields(trip), drop_time="10:41", trip_end_date="2026-12-09", start_odometer="150527", end_odometer="150618")
    saved = client.put(f"{ENDPOINT}/{trip['id']}", json=part, headers=headers)
    assert saved.status_code == 200, saved.text
    assert (saved.json()["status"], saved.json()["total_kms"], saved.json()["missing"]) == ("Open", "91", ["Trip Fare"])


def test_correcting_a_pickup_time_onto_another_trips_time_is_refused_then_allowed(client, headers):
    """The user, 18 Dec 2026: a time typed PM for AM could not be corrected, and the refusal read as if it meant
    the trip being edited. It now names the other trip, and Save anyway sends allow_duplicate."""
    route = "99/19314493"
    first = client.post(ENDPOINT, json=_booked(date="2026-12-17", company_name="Dalmia", route_no=route,
                                               guest_name="Guest Early", pickup_time="01:15",
                                               vehicle_model="Tigor"), headers=headers)
    assert first.status_code == 201, first.text
    wrong = client.post(ENDPOINT, json=_booked(date="2026-12-17", company_name="Dalmia", route_no=route,
                                               guest_name="Guest Late", pickup_time="13:15",
                                               vehicle_model="Tigor"), headers=headers).json()
    fixed = dict(_fields(wrong), pickup_time="01:15")
    refused = client.put(f"{ENDPOINT}/{wrong['id']}", json=fixed, headers=headers)
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert detail.startswith("Another trip is already entered")    # the page keys Save anyway off this
    assert "01:15" in detail and "Guest Early" in detail           # it names the other trip, not this one
    saved = client.put(f"{ENDPOINT}/{wrong['id']}?allow_duplicate=true", json=fixed, headers=headers)
    assert saved.status_code == 200 and saved.json()["pickup_time"] == "01:15"
    # A new booking is still refused outright: only an edit offers the way round.
    again = client.post(ENDPOINT, json=_booked(date="2026-12-17", company_name="Dalmia", route_no=route,
                                               pickup_time="01:15", vehicle_model="Tigor"), headers=headers)
    assert again.status_code == 409


def _signed_in(client, admin, email, rights):
    """An EEE-Taxi user with the given rights by page, signed in."""
    client.post("/api/auth/register", headers=admin, json={
        "email": email, "password": "Password123", "role": "user", "rights": rights})
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123"})
    assert login.status_code == 200, login.text
    return {"Authorization": "Bearer " + login.json()["access_token"]}


def test_a_dispatcher_deletes_an_open_trip_but_not_a_closed_one(client, headers):
    """The user, 18 Dec 2026: an open booking is the dispatcher's to cancel; a closed duty takes the Delete tick."""
    desk = _signed_in(client, headers, "mis-desk@test.com", {"mis.trips": "sae"})
    opened = client.post(ENDPOINT, json=_booked(), headers=headers).json()
    closed = client.post(ENDPOINT, json=_booked(drop_time="10:00", total_kms="12", trip_fare="500"), headers=headers).json()
    assert opened["status"] == "Open" and closed["status"] == "Closed"
    refused = client.post(f"{ENDPOINT}/delete", json={"ids": [opened["id"], closed["id"]]}, headers=desk)
    assert refused.status_code == 403 and "1 of the trips chosen is closed" in refused.json()["detail"]
    assert client.get(ENDPOINT, headers=headers).json()["total"] == 2      # nothing was deleted
    assert client.post(f"{ENDPOINT}/delete", json={"ids": [opened["id"]]}, headers=desk).json()["deleted"] == 1
    # The Delete tick deletes a closed duty, as an admin does.
    remover = _signed_in(client, headers, "mis-remover@test.com", {"mis.trips": "saed"})
    assert client.post(f"{ENDPOINT}/delete", json={"ids": [closed["id"]]}, headers=remover).json()["deleted"] == 1


def test_a_drop_before_the_pickup_is_refused(client, headers):
    """The user, 10 Dec 2026: a drop time before the pick-up is a typing mistake."""
    def early(end_date):
        return _booked(date="2026-12-09", pickup_time="18:00", drop_time="09:07", trip_end_date=end_date, total_kms="56")
    refused = client.post(ENDPOINT, json=early("2026-12-09"), headers=headers)
    assert refused.status_code == 422 and "before the Pick up Time" in refused.json()["detail"]
    # Over midnight with the next day as the end date is fine, as is a drop time with no end date yet (next day).
    assert client.post(ENDPOINT, json=early("2026-12-10"), headers=headers).status_code == 201
    assert client.post(ENDPOINT, json=early(""), headers=headers).status_code == 201


def test_driver_hours_are_kept_as_a_number_however_they_are_typed():
    """The form takes 4:30 as well as 4.5, and every sum of the column is the database's, which fails on text."""
    from app.services.eee_taxi_mis import MisTrip
    day = {"date": "2026-12-10", "company_name": "Rapido", "driver_name": "Someone", "cab_no": "HR55ZZ0001"}
    assert MisTrip(**day, driver_hours="4:30").driver_hours == "4.5"
    assert MisTrip(**day, driver_hours="4:37").driver_hours == "4.62"
    assert MisTrip(**day, driver_hours="6.25").driver_hours == "6.25"
    assert MisTrip(**day, driver_hours="").driver_hours == ""
    for junk in ("#N/A", "4:75", "four"):
        with pytest.raises(ValueError):
            MisTrip(**day, driver_hours=junk)
