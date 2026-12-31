"""Dalmia rate card in the MIS trip form (the user, 10 Dec 2026): spot rental by the PWC upgrade rule, airport transfers
by location and vehicle, the vehicle type from the vehicle master (own fleet) or the Model Name (hired)."""
from decimal import Decimal

import pytest

from app.database import SessionLocal
from app.models import EeeTaxiMisTrip, EeeTaxiRateCard
from app.services.auth import get_password_hash
from app.services.dalmia_rates import DALMIA_RATE_ID, DalmiaRates, _upgraded
from app.services.eee_taxi_mis import MisTrip
from app.services.eee_taxi_rates import get_edit_password_hash, set_edit_password_hash
from tests.test_eee_taxi_mis import ENDPOINT, _booked, client, headers  # noqa: F401  (fixtures)

HIRED = {"hired": "Yes", "driver_id": "", "driver_name": "Outside Driver", "driver_contact": "9811111111", "cab_no": "DL01AB1234"}


def _dalmia(**values) -> dict:
    return _booked(**{"date": "2026-12-10", "trip_end_date": "2026-12-10", "company_name": "Dalmia", **values})


def test_a_card_saved_in_the_old_shape_is_read_into_the_new_one():
    """Before 18 Dec 2026 the card had two fixed packages, their hours and kms on the card and their fares on the
    vehicle rows. Nothing a user typed is lost, and the night charge and its window take their defaults."""
    old = {
        "small_hours": 4, "small_kms": 40, "large_hours": 8, "large_kms": 80,
        "vehicles": [{"name": "Tigor", "rental_small": "950", "rental_large": "1700", "extra_km_rate": "15",
                      "extra_hour_rate": "150", "outstation_km_rate": "15", "outstation_night": "200"}],
        "airport": [{"location": "Noida", "fares": {"Tigor": "1000"}}],
    }
    rates = DalmiaRates.model_validate(_upgraded(old))
    assert [(p.hours, p.kms) for p in rates.packages] == [(4, 40), (8, 80)]
    assert [str(p.fares["Tigor"]) for p in rates.packages] == ["950", "1700"]       # the typed fares are kept
    assert rates.vehicle("Tigor").makes == "TIGOR"                                  # the old code rule, now data
    assert (rates.night_charge, rates.night_from, rates.night_to) == (200, "23:00", "05:00")
    assert rates.airport_fare("Noida", "Tigor") == 1000


def test_the_card_holds_the_sheet_figures():
    rates = DalmiaRates()
    assert (rates.night_charge, rates.night_label) == (200, "23:00 to 05:00")   # pick-up or drop (18 Dec 2026)
    assert [v.name for v in rates.vehicles] == ["BYD", "MGZS", "Tigor", "Citroen", "Non EV"]
    byd = rates.vehicle("BYD")
    assert (byd.extra_km_rate, byd.extra_hour_rate, byd.outstation_km_rate, byd.outstation_night) == (20, 260, 20, 260)
    assert [(p.label, str(p.fares["BYD"])) for p in rates.packages] == [("4 hrs / 40 km", "1400"), ("8 hrs / 80 km", "2700")]
    assert rates.vehicle("MGZS").extra_km_rate == Decimal("17.9") and rates.vehicle("MGZS").outstation_night == 250
    assert rates.rental_packages("Non EV") == []
    assert rates.airport_fare("Noida", "BYD") == 1500
    assert rates.airport_fare("South Delhi", "Tigor") == 500
    assert rates.airport_fare("Greater Noida", "Citroen") == 1400
    assert rates.airport_fare("Noida", "Non EV") is None


@pytest.mark.parametrize("make, kind", [("TIGOR-EV", "Tigor"), ("CITREON -EC3", "Citroen"), ("Citroen eC3", "Citroen"),
                                        ("BYD E6", "BYD"), ("MG ZS EV", "MGZS"), ("MGZS", "MGZS"), ("MG Hector", ""), ("MG Comet EV", ""),
                                        ("Honda City", ""), ("Innova Crysta", ""), ("", "")])
def test_vehicle_type_from_the_make(make, kind):
    """The make keywords are rows on the card now, so a new model is added there and not in code."""
    assert DalmiaRates().vehicle_for_make(make) == kind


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


def test_a_new_vehicle_package_location_and_night_window_need_no_code(client, headers):
    """The user, 18 Dec 2026: "everything should be dynamic so that we dont need to change code each time"."""
    url = f"{ENDPOINT}/dalmia-rates"
    rates = client.get(url, headers=headers).json()["rates"]
    with SessionLocal() as db:
        had_rate_card = db.get(EeeTaxiRateCard, 1) is not None
        password_before = get_edit_password_hash(db)
        set_edit_password_hash(db, get_password_hash("masters123"))
    try:
        grown = dict(
            rates,
            # a model the fleet did not have, matched to the vehicle master by its own keywords
            vehicles=[*rates["vehicles"], {"name": "Innova", "makes": "INNOVA, CRYSTA", "extra_km_rate": "18",
                                           "extra_hour_rate": "200"}],
            # a third package, reached from the 8/80 one at 10 hrs or 121 km
            packages=[rates["packages"][0], dict(rates["packages"][1], upgrade_minutes=600, upgrade_kms=121),
                      {"hours": 12, "kms": 120, "fares": {"Tigor": "2200", "Innova": "3000"}}],
            airport=[*rates["airport"], {"location": "Jaipur", "fares": {"Tigor": "4500"}}],
            night_from="22:00", night_to="06:00",
        )
        assert client.put(url, json={"rates": grown}, headers=headers).status_code == 200

        # the new package: a Tigor of 11 hrs and 130 km reaches 12/120, plus 10 km over at 15
        long_trip = _dalmia(trip_type="Rental", pickup_time="09:00", drop_time="20:00", total_kms="130")
        quoted = client.post(f"{ENDPOINT}/quote", json=long_trip, headers=headers).json()
        assert (quoted["fare"], quoted["package"]) == ("2350", "2200"), quoted
        assert quoted["note"] == "Dalmia Tigor rental 12 hrs / 120 km"
        # the new location, offered as a zone and priced
        lookups = client.get(f"{ENDPOINT}/lookups", headers=headers).json()
        assert "Jaipur" in lookups["zones_by_client"]["Dalmia"] and "Innova" in lookups["dalmia"]["vehicles"]
        airport = _dalmia(trip_type="P2P", pickup_zone="Airport", drop_zone="Jaipur", drop_time="13:00", total_kms="260")
        assert client.post(f"{ENDPOINT}/quote", json=airport, headers=headers).json()["fare"] == "4500"
        # the new vehicle, on a hired cab
        hired = _dalmia(**HIRED, vehicle_model="Innova", trip_type="Rental", drop_time="12:00", total_kms="50")
        assert client.post(f"{ENDPOINT}/quote", json=hired, headers=headers).json()["note"].startswith("Dalmia Innova rental")
        # the new night window: 21:00 to 21:45 is no longer night, 22:30 is (22:00 sharp would be, as its start counts)
        early = _dalmia(trip_type="Rental", pickup_time="21:00", drop_time="21:45", total_kms="30")
        assert client.post(f"{ENDPOINT}/quote", json=early, headers=headers).json()["night_charge"] == "0"
        late = _dalmia(trip_type="Rental", pickup_time="22:30", drop_time="23:30", total_kms="30")
        assert client.post(f"{ENDPOINT}/quote", json=late, headers=headers).json()["night_charge"] == "200"
    finally:
        with SessionLocal() as db:
            db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == DALMIA_RATE_ID).delete()
            card = db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == 1)
            card.update({"edit_password_hash": password_before}) if had_rate_card else card.delete()
            db.commit()


def test_dalmia_rates_are_edited_by_anyone_with_edit(client, headers):
    url = f"{ENDPOINT}/dalmia-rates"
    rates = client.get(url, headers=headers).json()["rates"]
    assert rates == DalmiaRates().model_dump(mode="json")
    with SessionLocal() as db:
        had_rate_card = db.get(EeeTaxiRateCard, 1) is not None
        password_before = get_edit_password_hash(db)
        set_edit_password_hash(db, get_password_hash("masters123"))

    def put(changed):
        return client.put(url, json={"rates": changed}, headers=headers)

    def with_vehicle(**values):
        return dict(rates, vehicles=[dict(v, **values) if v["name"] == "Tigor" else v for v in rates["vehicles"]])

    def with_package(at, **values):
        return dict(rates, packages=[dict(p, **values) if i == at else p for i, p in enumerate(rates["packages"])])

    def fare_of(at, name, fare):
        return with_package(at, fares=dict(rates["packages"][at]["fares"], **{name: fare}))

    try:
        changed = fare_of(0, "Tigor", "950")
        assert put(changed).status_code == 200
        quoted = client.post(f"{ENDPOINT}/quote", json=_dalmia(trip_type="Rental", drop_time="12:00", total_kms="30"), headers=headers)
        assert quoted.json()["fare"] == "950"
        assert put(with_package(1, hours=4, kms=40)).status_code == 422         # the larger package covers more
        assert put(fare_of(0, "Tigor", "950.5")).status_code == 422             # package fares are whole rupees
        assert put(fare_of(0, "Tigor", "0")).status_code == 422
        both = dict(rates, vehicles=[dict(v, name="BYD") for v in rates["vehicles"][:2]] + rates["vehicles"][2:])
        assert put(both).status_code == 422                                     # one row a vehicle type
        twice = dict(rates, airport=[dict(rates["airport"][0]), dict(rates["airport"][0])] + rates["airport"][2:])
        assert put(twice).status_code == 422                                    # one row a location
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
    # The other cards' zones: tests/test_eee_taxi_mis_card_zones.py. The MIS's own are for a client without a card, and EY.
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


def test_a_trip_saved_under_a_name_the_card_no_longer_has_still_opens(client, headers):
    """A vehicle type or a location is renamed and removed on the Masters page; a trip saved under the old name must
    still be listed and edited, and only a name somebody types now is held to the card."""
    made = client.post(ENDPOINT, json=_dalmia(**HIRED, vehicle_model="BYD", dalmia_location="Noida"), headers=headers).json()
    with SessionLocal() as db:
        row = db.get(EeeTaxiMisTrip, made["id"])
        row.data = {**row.data, "vehicle_model": "Innova", "dalmia_location": "Jaipur"}     # as the card once had them
        db.commit()
    listed = client.get(ENDPOINT, headers=headers, params={"date_from": "2026-12-10", "date_to": "2026-12-10"})
    assert listed.status_code == 200
    kept = next(trip for trip in listed.json()["trips"] if trip["id"] == made["id"])
    assert (kept["vehicle_model"], kept["dalmia_location"]) == ("Innova", "Jaipur")

    body = {key: kept[key] for key in _dalmia(**HIRED)} | {"vehicle_model": "Innova", "dalmia_location": "Jaipur"}
    same = client.put(f"{ENDPOINT}/{made['id']}", json={**body, "remarks": "checked"}, headers=headers)
    assert same.status_code == 200 and same.json()["vehicle_model"] == "Innova"            # left as it was: not refused
    typed = client.put(f"{ENDPOINT}/{made['id']}", json={**body, "vehicle_model": "Fortuner"}, headers=headers)
    assert typed.status_code == 422 and "Model Name" in typed.json()["detail"]             # typed now: held to the card
    place = client.put(f"{ENDPOINT}/{made['id']}", json={**body, "vehicle_model": "BYD", "dalmia_location": "Pune"}, headers=headers)
    assert place.status_code == 422 and "Dalmia location" in place.json()["detail"]
    assert MisTrip(**{**body, "vehicle_model": "Fortuner"}).vehicle_model == "Fortuner"    # reading never raises
