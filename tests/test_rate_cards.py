"""The rate card registry, its endpoints and its change history, and the one fare dispatcher (Q-9, 24 Dec 2026)."""
from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.rate_cards import FORMER
from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiRateCard, EeeTaxiRateCardChange
from app.services.eee_taxi_mis import parse_trip
from app.services.eee_taxi_mis_fares import ENGINES, fill_fare, quote
from app.services.mongodb_rates import MongoRateList
from app.services.rate_cards import cards, differences, read_card
from tests.conftest import make_user

ROOT = Path(__file__).resolve().parent.parent
URL = "/api/eee-taxi/rate-cards"
KEYS = ["pwc", "ey", "mongo", "capgemini", "dalmia", "decathlon"]


def _signed_in(client, email, **user):
    make_user(email, **user)
    login = client.post("/api/auth/login", json={"email": email, "password": "Password123"})
    assert login.status_code == 200, login.text
    return {"Authorization": "Bearer " + login.json()["access_token"]}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            before = {row.id: (row.rates, row.updated_by, row.updated_at) for row in db.query(EeeTaxiRateCard)}
            db.query(EeeTaxiRateCardChange).delete()
            for row in db.query(EeeTaxiRateCard):   # each card starts from the code's figures, whatever ran before
                card = next(card for card in cards().values() if card.rate_id == row.id)
                row.rates = card.write(card.default())
            db.commit()
        yield c
        with SessionLocal() as db:   # and leaves the rows as it found them
            for row in db.query(EeeTaxiRateCard):
                if row.id in before:
                    row.rates, row.updated_by, row.updated_at = before[row.id]
            db.query(EeeTaxiRateCardChange).delete()
            db.commit()


@pytest.fixture(scope="module")
def admin(client):
    return _signed_in(client, "rates-admin@test.com")


def test_every_client_with_a_card_is_in_the_registry_and_in_the_dispatcher():
    assert list(cards()) == KEYS
    assert {engine.card.key for engine in ENGINES.values()} == set(KEYS)
    assert all(engine.card is cards()[engine.card.key] and engine.card.client == client for client, engine in ENGINES.items())
    assert len({card.rate_id for card in cards().values()}) == len(KEYS)


@pytest.mark.parametrize("key", KEYS)
def test_a_card_saved_as_it_was_read_changes_nothing(client, admin, key):
    """What goes out comes back in: the page's own round trip, for all six, at the new address and the former one."""
    got = client.get(f"{URL}/{key}", headers=admin)
    assert got.status_code == 200, got.text
    saved = client.put(f"{URL}/{key}", json={"rates": got.json()["rates"]}, headers=admin)
    assert saved.status_code == 200, saved.text
    assert saved.json()["rates"] == got.json()["rates"]
    former = next(path for path, card in FORMER.items() if card == key)
    # A page opened before the change still asks the former address, and sends the password box it had.
    assert client.get(f"/api/eee-taxi{former}", headers=admin).json()["rates"] == got.json()["rates"]
    assert client.put(f"/api/eee-taxi{former}", json={"edit_password": "x", "rates": got.json()["rates"]}, headers=admin).status_code == 200
    saves = client.get(f"{URL}/{key}/history", headers=admin).json()["saves"]
    assert [save["changes"] for save in saves] == [[], []] and saves[0]["by"] == "rates-admin@test.com"


def test_a_save_keeps_who_when_and_what_changed(client, admin):
    rates = client.get(f"{URL}/decathlon", headers=admin).json()["rates"]
    rates["packages"][0]["sedan"] = "950"
    rates["stores"].append("Saket")
    rates["km_slabs"].pop()
    assert client.put(f"{URL}/decathlon", json={"rates": rates}, headers=admin).status_code == 200
    body = client.get(f"{URL}/decathlon/history", headers=admin).json()
    assert body["client"] == "Decathlon"
    newest = body["saves"][0]
    assert newest["by"] == "rates-admin@test.com" and newest["at"].endswith("Z")
    assert newest["changes"] == [
        {"what": "Packages: 4 hrs / 40 km, Sedan", "was": "900", "now": "950"},
        {"what": "Km slabs: up to 55 km", "was": "sedan 900, suv 1200", "now": None},
        {"what": "Stores: Saket", "was": None, "now": "Saket"},
    ]
    with SessionLocal() as db:   # the whole card as it stood after the save rides with the line
        line = db.query(EeeTaxiRateCardChange).filter_by(rate_id=cards()["decathlon"].rate_id).order_by(EeeTaxiRateCardChange.id.desc()).first()
        assert line.rates == db.get(EeeTaxiRateCard, line.rate_id).rates


def test_a_refused_save_changes_nothing_and_leaves_no_line(client, admin):
    before = client.get(f"{URL}/capgemini", headers=admin).json()["rates"]
    lines = len(client.get(f"{URL}/capgemini/history", headers=admin).json()["saves"])
    refused = client.put(f"{URL}/capgemini", json={"rates": {**before, "flat_zones": ["Mars"]}}, headers=admin)
    # The same shape FastAPI gives a body it checked itself, which is what the page's request helper reads.
    assert refused.status_code == 422 and refused.json()["detail"][0]["loc"] == ["body", "rates", "flat_zones"]
    assert "Mars" in refused.json()["detail"][0]["msg"]
    assert client.get(f"{URL}/capgemini", headers=admin).json()["rates"] == before
    assert len(client.get(f"{URL}/capgemini/history", headers=admin).json()["saves"]) == lines
    assert client.get(f"{URL}/amazon", headers=admin).status_code == 404


def test_the_rights_are_the_rate_cards_page(client):
    see = _signed_in(client, "rates-see@test.com", role="user", permissions=["eee_taxi", "r:masters.rates=s"])
    other = _signed_in(client, "rates-none@test.com", role="user", permissions=["eee_taxi", "r:mis.trips=sae"])
    rates = client.get(f"{URL}/ey", headers=other).json()["rates"]   # any EEE-Taxi user may read a card: the forms need it
    for path in (f"{URL}/ey", "/api/eee-taxi/ey/rates"):
        assert client.put(path, json={"rates": rates}, headers=see).status_code == 403
        assert client.put(path, json={"rates": rates}, headers=other).status_code == 403
    assert client.get(f"{URL}/ey/history", headers=see).status_code == 200
    assert client.get(f"{URL}/ey/history", headers=other).status_code == 403
    assert client.get(f"{URL}/ey").status_code == 401


def test_differences_read_as_a_person_would_say_them():
    was = {"night_charge": "200.00", "routes": [{"from_area": "Gurgaon", "to_area": "Airport", "fare": "900"}],
           "airport": [{"location": "South Delhi", "fares": {"Tigor": "500"}}], "night": None}
    now = {"night_charge": "200", "routes": [{"from_area": "Gurgaon", "to_area": "Airport", "fare": "950"},
                                             {"from_area": "Noida", "to_area": "Airport", "fare": "1200"}],
           "airport": [{"location": "South Delhi", "fares": {"Tigor": "550", "MGZS": "900"}}], "night": ""}
    assert differences(was, now) == [   # 200.00 and 200 are one figure; an empty box and none are one too
        {"what": "Routes: Gurgaon to Airport, fare", "was": "900", "now": "950"},
        {"what": "Routes: Noida to Airport", "was": None, "now": "fare 1200"},
        {"what": "Airport: South Delhi, fares, Tigor", "was": "500", "now": "550"},
        {"what": "Airport: South Delhi, fares, MGZS", "was": None, "now": "900"},
    ]


def test_a_mongodb_trip_with_no_fare_is_never_given_one_by_a_save(client):
    """A trip the report left without a fare is a cab no guest boarded, or a zone not on the list."""
    with SessionLocal() as db:
        trip = parse_trip({"date": "2026-12-10", "company_name": "MongoDB", "pickup_zone": "Gurgaon", "drop_zone": "Delhi", "remarks": "Login 09:00"})
        assert fill_fare(db, trip).trip_fare == ""
        assert quote(db, trip).fare == read_card(db, cards()["mongo"]).fare_for("Gurgaon")   # the login end's zone
        logout = trip.model_copy(update={"remarks": "Logout 18:00"})
        assert quote(db, logout).fare == read_card(db, cards()["mongo"]).fare_for("Delhi")


def test_the_costliest_zone_is_billed_and_an_unknown_one_stops_the_fare():
    rates = MongoRateList()
    assert rates.costliest(["Gurgaon", "", "Delhi", "gurgaon"]) == ("Delhi", Decimal(1145), [])
    assert rates.costliest(["Gurgaon", "Jaipur"]) == ("Gurgaon", None, ["Jaipur"])
    assert rates.costliest(["", ""]) == ("", None, [])


def test_a_capgemini_fare_leaves_the_typed_extras_alone(client):
    with SessionLocal() as db:
        trip = parse_trip({"date": "2026-12-10", "company_name": "Capgemini", "pickup_zone": "Noida", "extra_km_charges": "40", "guard_route": "Yes"})
        filled = fill_fare(db, trip)
        assert (filled.trip_fare, filled.extra_km_charges) == ("1550", "40")
        assert fill_fare(db, trip.model_copy(update={"trip_fare": "999"})).trip_fare == "999"


def test_only_the_registry_writes_a_rate_card():
    """One module reads and writes the rows; a second copy of the save would leave its changes out of the history."""
    for path in (ROOT / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name in ("rate_cards.py", "models.py") and path.parent.name in ("services", "app"):
            continue
        assert not re.search(r"\.rates\s*=[^=]|EeeTaxiRateCard\(", text), f"{path.name} writes a rate card itself"
    for name in ("eee_mis.js", "eee_rates.js", "eee_capgemini.js", "eee_dalmia.js", "eee_decathlon.js"):
        text = (ROOT / "app" / "static" / name).read_text(encoding="utf-8")
        assert not [path for path in FORMER if f'"/api/eee-taxi{path}"' in text], f"{name} still asks a former address"


def test_a_master_is_being_edited_by_its_own_flag_and_never_by_a_password():
    """The masters lost their password on 18 Dec 2026 and five rate pages still asked whether one was there, so their
    Edit button did nothing until 24 Dec 2026."""
    for name in ("eee_mis.js", "eee_rates.js", "eee_capgemini.js", "eee_dalmia.js", "eee_decathlon.js", "eee_vehicles.js"):
        text = (ROOT / "app" / "static" / name).read_text(encoding="utf-8")
        assert not re.search(r"\b_\w+\.password\b|edit_password|mstUnlock", text), f"{name} still goes by the masters password"
    for name, prefix in (("eee_mis.js", "mg"), ("eee_rates.js", "ey"), ("eee_capgemini.js", "cg"), ("eee_dalmia.js", "dl"), ("eee_decathlon.js", "dt")):
        text = (ROOT / "app" / "static" / name).read_text(encoding="utf-8")
        start = text[text.index(f"function {prefix}StartEdit()"):]
        assert f"_{prefix}.editing = true;" in start[:start.index("\n}")], f"{prefix}StartEdit does not open the page for editing"
