"""Decathlon rate card in the MIS trip form (the user, 10 Dec 2026): Km to Km, Airport Transfer and Rental packages by
Sedan or SUV, the night charge, and the hub rules of PWC and Decathlon rentals."""
from decimal import Decimal

import pytest

from app.database import SessionLocal
from app.models import EeeTaxiRateCard
from app.services.auth import get_password_hash
from app.services.decathlon_rates import (
    DECATHLON_RATE_ID, DecathlonRates, auto_package_kms, km_to_km, own_cab_class, rental, runs_at_night, store_name,
)
from app.services.eee_taxi_mis import MisTrip
from app.services.eee_taxi_rates import get_edit_password_hash, set_edit_password_hash
from tests.test_eee_taxi_mis import ENDPOINT, _booked, client, headers  # noqa: F401  (fixtures)

HIRED = {"hired": "Yes", "driver_id": "", "driver_name": "Outside Driver", "driver_contact": "9811111111", "cab_no": "DL01AB1234"}


def _decathlon(**values) -> dict:
    return _booked(**{"date": "2026-12-10", "trip_end_date": "2026-12-10", "company_name": "Decathlon",
                      "dead_run_kms": "5", **values})


def test_the_card_holds_the_list_figures():
    rates = DecathlonRates()
    assert rates.package_fares("Sedan") == [(4, 40, 900), (6, 60, 1300), (8, 80, 1750), (10, 100, 2250), (12, 120, 2750)]
    assert [fare for *_, fare in rates.package_fares("SUV")] == [1450, 2000, 2600, 3200, 3900]
    assert (rates.extra_km.sedan, rates.extra_km.suv, rates.extra_hour.sedan, rates.extra_hour.suv) == (15, 20, 165, 250)
    assert (rates.night.sedan, rates.night.suv) == (200, 300)
    assert [(s.up_to_km, s.sedan, s.suv) for s in rates.km_slabs][:2] == [(10, 300, 450), (15, 375, 550)]
    assert rates.airport_fare("Noida", "Sedan") == 1400 and rates.airport_fare("Noida", "SUV") == 1250
    assert rates.airport_fare("Delhi", "SUV") == 1500
    assert (rates.outstation_min_km, rates.outstation_km.suv, rates.outstation_charge.sedan) == (250, 22, 250)


@pytest.mark.parametrize("kms, fare, extra", [("10", "300", "0"), ("10.5", "375", "0"), ("25", "600", "0"),
                                              ("55", "900", "0"), ("62", "1005", "105")])
def test_km_to_km_slabs_and_beyond_the_last(kms, fare, extra):
    """The team billed 62 km as 900 + 7 x 15."""
    got = km_to_km(DecathlonRates(), "Sedan", Decimal(kms), False)
    assert (got.fare, got.extra_km) == (Decimal(fare), Decimal(extra))


@pytest.mark.parametrize("package, kms, minutes, fare", [
    (900, Decimal(64), 200, Decimal(1260)),     # the user's example: 64 km on 4/40 is 24 extra km
    (1300, Decimal(64), 200, Decimal(1360)),    # ... or on 6/60, 4 extra km
    (1300, Decimal(56), 400, Decimal(1465)),    # past trip: 6/60, 6 h 40 min, one hour begun = 165
    (2750, Decimal(159), 675, Decimal(3335)),   # past trip: 12/120 and 39 km x 15
])
def test_a_rental_is_billed_on_the_package_picked(package, kms, minutes, fare):
    got = rental(DecathlonRates(), "Sedan", Decimal(package), kms, minutes, False)
    assert (got.fare, got.base) == (fare, package)


@pytest.mark.parametrize("kms, package_kms", [("0", 40), ("59.9", 40), ("60", 60), ("79", 60), ("80", 80), ("99.5", 80),
                                               ("100", 100), ("119", 100), ("120", 120), ("200", 120)])
def test_the_package_is_picked_by_the_kms(kms, package_kms):
    """The user, 10 Dec 2026: under 60 km 4/40, 60 to 79 6/60, 80 to 99 8/80, 100 to 119 10/100, 120 and over 12/120."""
    assert auto_package_kms(Decimal(kms)) == package_kms


def test_a_rental_with_no_package_picked_takes_the_one_of_its_kms():
    assert rental(DecathlonRates(), "Sedan", None, Decimal(64), 200, False).base == 1300
    assert rental(DecathlonRates(), "Sedan", Decimal(600), Decimal(45), 200, False).base == 900   # 600 is no package
    over = rental(DecathlonRates(), "Sedan", None, Decimal(130), 200, False)
    assert (over.base, over.extra_km, over.fare) == (2750, 150, 2900)     # 12/120 and 10 extra km x 15


@pytest.mark.parametrize("start, minutes, night", [(22 * 60 + 30, 40, True), (22 * 60, 59, False), (23 * 60, 0, True),
                                                   (4 * 60 + 30, 52, True), (5 * 60, 120, False), (8 * 60, 900, False), (8 * 60, 901, True),
                                                   (None, 0, False)])
def test_night_is_11_pm_to_5_am(start, minutes, night):
    assert runs_at_night(start, minutes) is night


@pytest.mark.parametrize("make", ["TIGOR-EV", "CITREON -EC3", "MG ZS EV", ""])
def test_every_own_cab_is_a_sedan(make):
    """The user, 10 Dec 2026: SUVs are hired; the own fleet (Tigor, Citroen) is all Sedan."""
    assert own_cab_class(make) == "Sedan"


@pytest.mark.parametrize("values, fare, package, note", [
    # Own fleet (TIGOR-EV in the vehicle master) is a Sedan
    ({"trip_type": "Km to Km", "drop_time": "09:40", "total_kms": "14"}, "375", "375", "Decathlon Sedan Km to Km, up to 15 km"),
    # Night: a 22:45 pick-up runs into 11 pm, 375 + 200
    ({"trip_type": "Km to Km", "pickup_time": "22:45", "drop_time": "23:28", "total_kms": "14"}, "575", "375",
     "Decathlon Sedan Km to Km, up to 15 km"),
    # Airport transfer: Ghaziabad is billed as Noida
    ({"trip_type": "Airport Transfer", "pickup_zone": "Ghaziabad", "drop_zone": "Airport", "drop_time": "10:30", "total_kms": "40"},
     "1400", "1400", "Decathlon Sedan airport transfer, Noida"),
    ({**HIRED, "vehicle_model": "SUV", "trip_type": "Airport Transfer", "pickup_zone": "Airport", "drop_zone": "Delhi",
      "drop_time": "10:00", "total_kms": "18"}, "1500", "1500", "Decathlon SUV airport transfer, Delhi"),
    # Rental, 8/80 picked: 8 h 30 min and 95 km on an SUV = 2600 + 15 km x 20 + 1 h x 250
    ({**HIRED, "vehicle_model": "suv", "trip_type": "Rental", "package": "2600", "drop_time": "17:30", "total_kms": "95"}, "3150", "2600",
     "Decathlon SUV rental 8 hrs / 80 km"),
])
def test_decathlon_trips_get_the_card_fare(client, headers, values, fare, package, note):
    body = _decathlon(**values)
    quoted = client.post(f"{ENDPOINT}/quote", json=body, headers=headers).json()
    assert (quoted["fare"], quoted["package"], quoted["note"]) == (fare, package, note)
    saved = client.post(ENDPOINT, json=body, headers=headers)
    assert saved.status_code == 201, saved.text
    trip = saved.json()
    assert (trip["trip_fare"], trip["package"], trip["status"], trip["trip_type"]) == (fare, package, "Closed", values["trip_type"])


@pytest.mark.parametrize("values, says", [
    ({"trip_type": "Airport Transfer", "pickup_zone": "Gurgaon", "drop_zone": "Delhi"}, "Airport at one end"),
    ({"trip_type": "Airport Transfer", "pickup_zone": "Bahadurgarh", "drop_zone": "Airport"}, "no airport fare for Bahadurgarh"),
    ({"trip_type": "Rental", "drop_time": ""}, "Needs Pick up Time"),
])
def test_no_fare_when_the_card_has_none(client, headers, values, says):
    body = _decathlon(**{"drop_time": "11:00", "total_kms": "30", **values})
    quoted = client.post(f"{ENDPOINT}/quote", json=body, headers=headers).json()
    assert quoted["fare"] == "" and says in quoted["note"], quoted


def test_trip_types_belong_to_their_client(client, headers):
    wrong = client.post(ENDPOINT, json=_decathlon(trip_type="P2P"), headers=headers)
    assert wrong.status_code == 422 and "not a Decathlon trip type" in wrong.json()["detail"]
    assert client.post(ENDPOINT, json=_booked(company_name="PWC", trip_type="Km to Km"), headers=headers).status_code == 422
    assert MisTrip(date="2026-12-10", company_name="Decathlon", trip_type="km to km").trip_type == "Km to Km"
    assert MisTrip(date="2026-12-10", company_name="Amazon", trip_type="Airport Transfer").trip_type == ""


def test_model_name_sedan_or_suv(client, headers):
    missing = client.post(ENDPOINT, json=_decathlon(**HIRED), headers=headers)
    assert missing.status_code == 422 and missing.json()["detail"] == "To open a trip fill in Model Name."
    wrong = client.post(ENDPOINT, json=_decathlon(**HIRED, vehicle_model="Tigor"), headers=headers)
    assert wrong.status_code == 422 and "Model Name" in wrong.json()["detail"]
    own = client.post(ENDPOINT, json=_decathlon(vehicle_model="SUV"), headers=headers).json()
    assert own["vehicle_model"] == "Sedan"     # the master's make, not what was sent


def test_hub_rules_of_pwc_and_decathlon(client, headers):
    """The user, 10 Dec 2026: a PWC or Decathlon rental's Hub In is "20km hub to hub"; PWC has no Hub Out; Decathlon's
    Hub Out is its store, spelled as on the list."""
    pwc = client.post(ENDPOINT, json=_booked(company_name="PWC", trip_type="Rental", hub_out="Vasant Kunj", hub_in="x"),
                      headers=headers).json()
    assert (pwc["hub_in"], pwc["hub_out"]) == ("20km hub to hub", "")
    pwc_p2p = client.post(ENDPOINT, json=_booked(company_name="PWC", trip_type="P2P", hub_in="Gate 2"), headers=headers).json()
    assert pwc_p2p["hub_in"] == "Gate 2"
    dec = client.post(ENDPOINT, json=_decathlon(trip_type="Rental", hub_out="mall of  india"), headers=headers).json()
    assert (dec["hub_in"], dec["hub_out"]) == ("20km hub to hub", "Mall Of India")
    km = client.post(ENDPOINT, json=_decathlon(trip_type="Km to Km", hub_out="Sector 18 store"), headers=headers).json()
    assert (km["hub_in"], km["hub_out"]) == ("", "Sector 18 store")
    assert store_name("SELECT CITY") == "Select City"


def test_lookups_carry_the_decathlon_lists(client, headers):
    got = client.get(f"{ENDPOINT}/lookups", headers=headers).json()
    assert got["decathlon"]["vehicles"] == ["Sedan", "SUV"]
    assert got["decathlon"]["cab_models"] == {"HR55ZZ0001": "Sedan"}
    assert "Vasant Kunj" in got["decathlon"]["stores"]
    assert got["trip_types"]["Decathlon"] == ["Km to Km", "Airport Transfer", "Rental"]
    assert got["hub_to_hub"] == {"note": "20km hub to hub", "clients": ["PWC", "Decathlon"]}
    suv = [p["fare"] for p in got["rate_packages"]["Decathlon"] if p["vehicle"] == "SUV"]
    assert suv == [1450, 2000, 2600, 3200, 3900]


def test_decathlon_rates_are_edited_by_anyone_with_edit(client, headers):
    url = f"{ENDPOINT}/decathlon-rates"
    rates = client.get(url, headers=headers).json()["rates"]
    assert rates == DecathlonRates().model_dump(mode="json")
    with SessionLocal() as db:
        had_rate_card = db.get(EeeTaxiRateCard, 1) is not None
        password_before = get_edit_password_hash(db)
        set_edit_password_hash(db, get_password_hash("masters123"))

    def put(changed):
        return client.put(url, json={"rates": changed}, headers=headers)

    try:
        slabs = [dict(rates["km_slabs"][0], sedan="320")] + rates["km_slabs"][1:]
        changed = dict(rates, km_slabs=slabs)
        assert put(changed).status_code == 200
        quoted = client.post(f"{ENDPOINT}/quote", json=_decathlon(trip_type="Km to Km", drop_time="09:30", total_kms="8"),
                             headers=headers)
        assert quoted.json()["fare"] == "320"
        assert put(dict(rates, km_slabs=list(reversed(rates["km_slabs"])))).status_code == 422       # slabs in order
        assert put(dict(rates, packages=list(reversed(rates["packages"])))).status_code == 422       # packages in order
        assert put(dict(rates, airport=rates["airport"] + rates["airport"][:1])).status_code == 422   # one row a location
        assert [row["location"] for row in rates["airport"]] == ["Gurgaon", "Noida", "Faridabad", "Delhi"]
        assert put(dict(rates, airport=rates["airport"][:3])).status_code == 200                      # rows are added and removed
        delhi = _decathlon(trip_type="Airport Transfer", pickup_zone="Airport", drop_zone="Delhi")
        assert client.post(f"{ENDPOINT}/quote", json=delhi, headers=headers).json()["note"] == "Decathlon has no airport fare for Delhi: type the fare."
    finally:   # other test files expect the masters password and rate rows as they found them
        with SessionLocal() as db:
            db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == DECATHLON_RATE_ID).delete()
            card = db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == 1)
            card.update({"edit_password_hash": password_before}) if had_rate_card else card.delete()
            db.commit()


def test_the_stores_of_the_hub_out_list_live_in_the_master(client, headers):
    """The user, 17 Dec 2026: "if we have a master for something make sure the drop down for that should reference
    the master only". Decathlon's Hub Out stores are part of its rate card, not a list in the code."""
    url = f"{ENDPOINT}/decathlon-rates"
    card = client.get(url, headers=headers).json()
    assert card["rates"]["stores"][0] == "Vasant Kunj" and len(card["rates"]["stores"]) == 7
    assert client.get(f"{ENDPOINT}/lookups", headers=headers).json()["decathlon"]["stores"] == card["rates"]["stores"]
    with SessionLocal() as db:
        had_rate_card = db.get(EeeTaxiRateCard, 1) is not None
        password_before = get_edit_password_hash(db)
        set_edit_password_hash(db, get_password_hash("masters123"))
    try:
        rates = {**card["rates"], "stores": [" Decathlon Noida 62 ", "Vasant Kunj", "vasant kunj", ""]}
        saved = client.put(url, json={"rates": rates}, headers=headers)
        assert saved.status_code == 200, saved.text
        assert saved.json()["rates"]["stores"] == ["Decathlon Noida 62", "Vasant Kunj"]   # trimmed, one spelling of each
        assert client.get(f"{ENDPOINT}/lookups", headers=headers).json()["decathlon"]["stores"] == ["Decathlon Noida 62", "Vasant Kunj"]
        # A trip keeps the master's spelling of a store; a place the master no longer has is kept as typed.
        trip = client.post(ENDPOINT, json=_decathlon(trip_type="Km to Km", hub_out="decathlon noida 62",
                                                     drop_time="09:30", total_kms="8"), headers=headers)
        assert trip.status_code == 201, trip.text
        assert trip.json()["hub_out"] == "Decathlon Noida 62"
        gone = client.post(ENDPOINT, json=_decathlon(trip_type="Km to Km", hub_out="Dwarka City",
                                                     drop_time="09:30", total_kms="8"), headers=headers)
        assert gone.status_code == 201 and gone.json()["hub_out"] == "Dwarka City"
    finally:   # other test files expect the masters password and rate rows as they found them
        with SessionLocal() as db:
            db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == DECATHLON_RATE_ID).delete()
            kept = db.query(EeeTaxiRateCard).filter(EeeTaxiRateCard.id == 1)
            kept.update({"edit_password_hash": password_before}) if had_rate_card else kept.delete()
            db.commit()
