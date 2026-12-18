"""Dalmia rate card in the MIS trip form (the user, 10 Dec 2026): spot rental by the PWC upgrade rule, airport transfers
by location and vehicle, the vehicle type from the vehicle master (own fleet) or the Model Name (hired)."""
from decimal import Decimal

import pytest

from app.database import SessionLocal
from app.models import EeeTaxiRateCard
from app.services.auth import get_password_hash
from app.services.dalmia_rates import DALMIA_RATE_ID, DalmiaRates, vehicle_type
from app.services.eee_taxi_mis import MisTrip
from app.services.eee_taxi_rates import get_edit_password_hash, set_edit_password_hash
from tests.test_eee_taxi_mis import ENDPOINT, _booked, client, headers  # noqa: F401  (fixtures)

HIRED = {"hired": "Yes", "driver_id": "", "driver_name": "Outside Driver", "driver_contact": "9811111111", "cab_no": "DL01AB1234"}


def _dalmia(**values) -> dict:
    return _booked(**{"date": "2026-12-10", "trip_end_date": "2026-12-10", "company_name": "Dalmia", **values})


def test_a_card_saved_before_the_night_charge_picks_up_200():
    """The live card has no night_charge key: it takes the default rather than needing a migration."""
    older = DalmiaRates().model_dump(mode="json")
    older.pop("night_charge")
    assert DalmiaRates.model_validate(older).night_charge == 200


def test_the_card_holds_the_sheet_figures():
    rates = DalmiaRates()
    assert rates.night_charge == 200          # 11 pm to 5 am, pick-up or drop (the user, 18 Dec 2026)
    assert [v.name for v in rates.vehicles] == ["BYD", "MGZS", "Tigor", "Citroen", "Non EV"]
    byd = rates.vehicle("BYD")
    assert (byd.rental_small, byd.rental_large, byd.extra_km_rate, byd.extra_hour_rate) == (1400, 2700, 20, 260)
    assert (byd.outstation_km_rate, byd.outstation_night) == (20, 260)
    assert rates.vehicle("MGZS").extra_km_rate == Decimal("17.9") and rates.vehicle("MGZS").outstation_night == 250
    assert rates.vehicle("Non EV").rental_small is None
    assert rates.airport_fare("Noida", "BYD") == 1500
    assert rates.airport_fare("South Delhi", "Tigor") == 500
    assert rates.airport_fare("Greater Noida", "Citroen") == 1400
    assert rates.airport_fare("Noida", "Non EV") is None


@pytest.mark.parametrize("make, kind", [("TIGOR-EV", "Tigor"), ("CITREON -EC3", "Citroen"), ("Citroen eC3", "Citroen"),
                                        ("BYD E6", "BYD"), ("MG ZS EV", "MGZS"), ("MGZS", "MGZS"), ("MG Hector", ""), ("MG Comet EV", ""),
                                        ("Honda City", ""), ("Innova Crysta", ""), ("", "")])
def test_vehicle_type_from_the_make(make, kind):
    assert vehicle_type(make) == kind


@pytest.mark.parametrize("values, fare, package, note", [
    # Own fleet Tigor (TIGOR-EV in the vehicle master): 4 h 45 min and 45 km = 900 + 45 min x 2.50 + 5 km x 15
    ({"trip_type": "Rental", "drop_time": "13:45", "total_kms": "45"}, "1087.5", "900", "Dalmia Tigor rental 4 hrs / 40 km"),
    # The user's example: 1 h 10 min beyond 4 hrs on a Tigor is 150 + 10 x 2.50 = 175 (by the minute, not a rounded hour)
    ({"trip_type": "Rental", "drop_time": "14:10", "total_kms": "30"}, "1075", "900", "Dalmia Tigor rental 4 hrs / 40 km"),
    # 71 km reaches 8/80 as on PWC (upgrade at 61 km)
    ({"trip_type": "Rental", "drop_time": "14:00", "total_kms": "71"}, "1600", "1600", "Dalmia Tigor rental 8 hrs / 80 km"),
    # Night charge (the user, 18 Dec 2026): the drop at 01:00 is in 11 pm to 5 am, so 900 + 200
    ({"trip_type": "Rental", "pickup_time": "22:00", "drop_time": "01:00", "trip_end_date": "2026-12-11", "total_kms": "30"},
     "1100", "900", "Dalmia Tigor rental 4 hrs / 40 km with night charge"),
    # The pick-up alone in the window charges it too: 23:30 to 02:30 is 4 hrs / 40 km, 900 + 200
    ({"trip_type": "Rental", "pickup_time": "23:30", "drop_time": "02:30", "trip_end_date": "2026-12-11", "total_kms": "30"},
     "1100", "900", "Dalmia Tigor rental 4 hrs / 40 km with night charge"),
    # Neither end in the window: no night charge (19:00 to 22:00)
    ({"trip_type": "Rental", "pickup_time": "19:00", "drop_time": "22:00", "total_kms": "30"},
     "900", "900", "Dalmia Tigor rental 4 hrs / 40 km"),
    # 5 am sharp is morning, 11 pm sharp is night
    ({"trip_type": "Rental", "pickup_time": "05:00", "drop_time": "08:00", "total_kms": "30"},
     "900", "900", "Dalmia Tigor rental 4 hrs / 40 km"),
    ({"trip_type": "Rental", "pickup_time": "20:00", "drop_time": "23:00", "total_kms": "30"},
     "1100", "900", "Dalmia Tigor rental 4 hrs / 40 km with night charge"),
    # An airport transfer takes no night charge, whatever the hour
    ({"trip_type": "P2P", "pickup_zone": "Airport", "drop_zone": "Noida", "pickup_time": "23:30", "drop_time": "00:30",
      "trip_end_date": "2026-12-11", "total_kms": "40"}, "1000", "", "Dalmia airport transfer, Noida, Tigor"),
    # Hired MGZS: 1290 + 10 km x 17.9
    ({**HIRED, "vehicle_model": "MGZS", "trip_type": "Rental", "drop_time": "13:00", "total_kms": "50"},
     "1469", "1290", "Dalmia MGZS rental 4 hrs / 40 km"),
    # Airport transfer: the location comes from the zone of the other end when it is one of Dalmia's
    ({"trip_type": "P2P", "pickup_zone": "Airport", "drop_zone": "Noida", "drop_time": "10:30", "total_kms": "40"},
     "1000", "", "Dalmia airport transfer, Noida, Tigor"),
    ({**HIRED, "vehicle_model": "BYD", "trip_type": "P2P", "pickup_zone": "Delhi", "drop_zone": "Airport",
      "dalmia_location": "South Delhi", "drop_time": "10:00", "total_kms": "18"}, "900", "", "Dalmia airport transfer, South Delhi, BYD"),
])
def test_dalmia_trips_get_the_card_fare(client, headers, values, fare, package, note):
    body = _dalmia(**values)
    quoted = client.post(f"{ENDPOINT}/quote", json=body, headers=headers).json()
    assert (quoted["fare"], quoted["package"], quoted["note"]) == (fare, package, note)
    saved = client.post(ENDPOINT, json=body, headers=headers)
    assert saved.status_code == 201, saved.text
    trip = saved.json()
    assert (trip["trip_fare"], trip["package"], trip["status"]) == (fare, package, "Closed")
    assert trip["trip_type"] == values["trip_type"]


@pytest.mark.parametrize("values, says", [
    ({"trip_type": "P2P", "pickup_zone": "Delhi", "drop_zone": "Airport"}, "Choose the Dalmia location"),
    ({"trip_type": "P2P", "pickup_zone": "Gurgaon", "drop_zone": "Delhi"}, "airport transfers"),
    ({**HIRED, "vehicle_model": "Non EV", "trip_type": "Rental"}, "No Dalmia rental rate for Non EV"),
    ({**HIRED, "vehicle_model": "Non EV", "trip_type": "P2P", "pickup_zone": "Airport", "drop_zone": "Noida"}, "No Dalmia airport fare"),
])
def test_no_fare_when_the_card_has_none(client, headers, values, says):
    body = _dalmia(drop_time="11:00", total_kms="30", **values)
    quoted = client.post(f"{ENDPOINT}/quote", json=body, headers=headers).json()
    assert quoted["fare"] == "" and says in quoted["note"], quoted
    assert client.post(ENDPOINT, json=body, headers=headers).json()["trip_fare"] == ""   # typed by hand


def test_model_name_is_needed_for_a_hired_dalmia_cab_only(client, headers):
    missing = client.post(ENDPOINT, json=_dalmia(**HIRED), headers=headers)
    assert missing.status_code == 422 and missing.json()["detail"] == "To open a trip fill in Model Name."
    assert client.post(ENDPOINT, json=_booked(**HIRED), headers=headers).status_code == 201      # not Dalmia
    unknown = client.post(ENDPOINT, json=_dalmia(**HIRED, vehicle_model="Innova"), headers=headers)
    assert unknown.status_code == 422 and "Model Name" in unknown.json()["detail"]
    # A pipeline booking still waiting for its cab and driver waits for the model too.
    waiting = _dalmia(hired="Yes", driver_id="", driver_name="", driver_contact="", cab_no="")
    assert client.post(ENDPOINT, params={"pipeline": "true"}, json=waiting, headers=headers).status_code == 201


def test_own_fleet_takes_the_model_from_the_vehicle_master(client, headers):
    trip = client.post(ENDPOINT, json=_dalmia(vehicle_model="BYD"), headers=headers).json()
    assert trip["vehicle_model"] == "Tigor"     # the master's make, not what was sent
    other = client.post(ENDPOINT, json=_booked(vehicle_model="BYD", dalmia_location="Noida", trip_type="Rental"), headers=headers).json()
    assert (other["vehicle_model"], other["dalmia_location"], other["trip_type"]) == ("", "", "")


def test_lookups_carry_the_dalmia_lists(client, headers):
    got = client.get(f"{ENDPOINT}/lookups", headers=headers).json()
    assert got["dalmia"]["vehicles"] == ["BYD", "MGZS", "Tigor", "Citroen", "Non EV"]
    assert got["dalmia"]["locations"][:2] == ["Gurgaon", "Noida"] and len(got["dalmia"]["locations"]) == 10
    assert got["dalmia"]["cab_models"] == {"HR55ZZ0001": "Tigor"}
    tigor = [p for p in got["rate_packages"]["Dalmia"] if p["vehicle"] == "Tigor"]
    assert [p["fare"] for p in tigor] == [900, 1600]


def test_copy_keeps_the_model_and_location(client, headers):
    trip = client.post(ENDPOINT, json=_dalmia(**HIRED, vehicle_model="BYD", dalmia_location="Noida"), headers=headers).json()
    client.post(f"{ENDPOINT}/copy", json={"ids": [trip["id"]], "date": "2026-11-05"}, headers=headers)
    copy = client.get(ENDPOINT, params={"date_from": "2026-11-05"}, headers=headers).json()["trips"][0]
    assert (copy["vehicle_model"], copy["dalmia_location"]) == ("BYD", "Noida")


def test_dalmia_rates_are_edited_with_the_masters_password(client, headers):
    url = f"{ENDPOINT}/dalmia-rates"
    rates = client.get(url, headers=headers).json()["rates"]
    assert rates == DalmiaRates().model_dump(mode="json")
    with SessionLocal() as db:
        had_rate_card = db.get(EeeTaxiRateCard, 1) is not None
        password_before = get_edit_password_hash(db)
        set_edit_password_hash(db, get_password_hash("masters123"))

    def put(changed):
        return client.put(url, json={"edit_password": "masters123", "rates": changed}, headers=headers)

    def with_tigor(**values):
        return dict(rates, vehicles=[dict(v, **values) if v["name"] == "Tigor" else v for v in rates["vehicles"]])

    try:
        changed = with_tigor(rental_small="950")
        assert client.put(url, json={"edit_password": "wrong", "rates": changed}, headers=headers).status_code == 403
        assert put(changed).status_code == 200
        quoted = client.post(f"{ENDPOINT}/quote", json=_dalmia(trip_type="Rental", drop_time="12:00", total_kms="30"), headers=headers)
        assert quoted.json()["fare"] == "950"
        assert put(with_tigor(rental_small="950", rental_large="950")).status_code == 422         # the larger package costs more
        assert put(with_tigor(rental_small="2000")).status_code == 422
        assert put(dict(rates, small_kms=100)).status_code == 422                                 # 4 hrs / 100 km is not smaller
        assert put(with_tigor(rental_large=None)).status_code == 422           # half a rental rate
        assert put(with_tigor(rental_small="950.5")).status_code == 422        # package fares are whole rupees
        renamed = dict(rates, vehicles=[dict(v, name="Innova") if v["name"] == "Tigor" else v for v in rates["vehicles"]])
        assert put(renamed).status_code == 422
        # The night charge is the master's (the user, 18 Dec 2026): changed here, it changes what a night rental bills.
        night = dict(trip_type="Rental", pickup_time="23:30", drop_time="02:30", trip_end_date="2026-12-11", total_kms="30")
        assert put(dict(rates, night_charge="350")).status_code == 200
        assert client.post(f"{ENDPOINT}/quote", json=_dalmia(**night), headers=headers).json()["fare"] == "1250"
        assert put(dict(rates, night_charge="0")).status_code == 200          # 0 turns it off
        quoted = client.post(f"{ENDPOINT}/quote", json=_dalmia(**night), headers=headers).json()
        assert (quoted["fare"], quoted["night_charge"]) == ("900", "0")
        assert put(dict(rates, night_charge="-5")).status_code == 422
    finally:   # other test files expect the masters password and rate rows as they found them
        with SessionLocal() as db:
            db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == DALMIA_RATE_ID).delete()
            card = db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == 1)
            card.update({"edit_password_hash": password_before}) if had_rate_card else card.delete()
            db.commit()


def test_vehicle_model_and_location_are_spelled_as_on_the_card():
    trip = MisTrip(date="2026-12-10", company_name="Dalmia", vehicle_model="mgzs", dalmia_location="south delhi")
    assert (trip.vehicle_model, trip.dalmia_location) == ("MGZS", "South Delhi")


def test_a_rental_booked_before_model_name_was_kept_still_gets_its_package(client, headers):
    """The user, 10 Dec 2026: Package shows the rental's package fare (an own Tigor, 56 km in 3 h 07 min)."""
    body = _dalmia(trip_type="Rental", pickup_time="18:00", drop_time="21:07", total_kms="56")
    body.pop("vehicle_model", None)
    quoted = client.post(f"{ENDPOINT}/quote", json=body, headers=headers).json()
    assert (quoted["fare"], quoted["package"], quoted["extra_km_charges"]) == ("1140", "900", "240")
    assert client.post(ENDPOINT, json=body, headers=headers).json()["package"] == "900"


def test_dalmia_extra_time_is_by_the_minute(client, headers):
    """The user, 10 Dec 2026: 1 h 10 min extra on a Tigor = 150 + 10 x (150 / 60) = 175; on a BYD 260 + 43.33."""
    tigor = client.post(f"{ENDPOINT}/quote", json=_dalmia(trip_type="Rental", drop_time="14:10", total_kms="30"), headers=headers).json()
    assert (tigor["extra_time_charges"], tigor["fare"]) == ("175", "1075")
    byd = _dalmia(**HIRED, vehicle_model="BYD", trip_type="Rental", drop_time="14:10", total_kms="30")
    assert client.post(f"{ENDPOINT}/quote", json=byd, headers=headers).json()["extra_time_charges"] == "303.33"


def test_the_zone_list_of_a_client_is_its_rate_card_places(client, headers):
    """The user, 17 Dec 2026: "drop down should always reference the masters". Dalmia prices airport transfers by its
    own ten locations, five of them parts of Delhi, so those are its Pickup and Drop Zone list."""
    got = client.get(f"{ENDPOINT}/lookups", headers=headers).json()
    dalmia = got["zones_by_client"]["Dalmia"]
    assert dalmia[0] == "Airport" and dalmia[1:] == got["dalmia"]["locations"]
    assert {"North Delhi", "East Delhi", "South Delhi", "West Delhi", "Central Delhi"} <= set(dalmia)
    assert list(got["zones_by_client"]) == ["Dalmia"]        # the others' cards already price by the MIS zones
    assert "Delhi" in got["zones"] and "South Delhi" not in got["zones"]


def test_a_delhi_part_as_the_zone_names_the_location_and_prices_the_trip(client, headers):
    """Picking South Delhi as the drop zone fills the Dalmia location by itself and the card's fare follows."""
    made = client.post(ENDPOINT, json=_dalmia(**HIRED, vehicle_model="Tigor", trip_type="P2P", pickup_zone="Airport",
                                              drop_zone="South Delhi", drop_location="Saket", drop_time="10:00",
                                              total_kms="18"), headers=headers)
    assert made.status_code == 201, made.text
    trip = made.json()
    assert trip["drop_zone"] == "South Delhi" and trip["dalmia_location"] == "South Delhi"
    assert trip["trip_fare"] == "500"        # the card's Tigor fare for South Delhi
