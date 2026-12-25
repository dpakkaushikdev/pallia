"""The trip form's memory (Q-13, 25 Dec 2026): each client's own places and guests are offered, an empty zone comes from
the address, the clients booked lately stand first in the list, and Repeat last trip starts from the last booking."""
import json
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from app.database import SessionLocal
from app.models import EeeTaxiMisTrip
from app.services.eee_taxi_mis_memory import client_memory
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_mis_zones import guess_zone
from tests.conftest import make_user
from tests.test_eee_taxi_mis import ENDPOINT, _booked, client, headers  # noqa: F401  (fixtures)

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")


def _day(back=0):
    return (ist_today() - timedelta(days=back)).isoformat()


def _trips(*rows):
    with SessionLocal() as db:
        for number, (company, back, data) in enumerate(rows):
            day = ist_today() - timedelta(days=back)
            db.add(EeeTaxiMisTrip(source="sheet", created_by="x", company_name=company, trip_date=day, route_no=f"M{number}",
                                  data={"date": day.isoformat(), "company_name": company, **data}))
        db.commit()


def _ride(guest, pickup, pickup_zone, drop, drop_zone):
    return {"guest_name": guest, "pickup_address": pickup, "pickup_zone": pickup_zone, "drop_location": drop, "drop_zone": drop_zone}


# ── what the server remembers ────────────────────────────────────────────────

def test_a_clients_places_come_the_most_used_first_with_their_zone_and_its_guests_with_their_own(client, headers):
    _trips(("EY", 1, _ride("Asha Rao", "Tower B, Cyber City", "gurugram", "T3 , IGI Airport", "Airport")),
           ("EY", 2, _ride("ASHA  RAO", "Tower-B Cyber City", "Gurgaon", "Golf View, Sector 42", "Gurgaon")),
           ("EY", 3, _ride("Dev Nair", "Tower B, Cyber City", "Gurgaon", "Golf View, Sector 42", "8/80")),
           ("EY", 400, _ride("Long Ago", "Old Office", "Delhi", "", "")),
           ("PWC", 1, _ride("Someone Else", "Other Client's Place", "Delhi", "", "")))
    got = client.get(f"{ENDPOINT}/places", params={"company": "ey"}, headers=headers)
    assert got.status_code == 200, got.text
    places, guests = got.json()["places"], got.json()["guests"]
    assert places == [["Tower B, Cyber City", "Gurgaon", 3], ["Golf View, Sector 42", "Gurgaon", 2], ["T3 , IGI Airport", "Airport", 1]]
    assert guests == [["Asha Rao", [0, 2, 1]], ["Dev Nair", [0, 1]]]   # one guest however typed; the latest first


def test_a_place_filed_under_two_zones_offers_none(client, headers):
    _trips(*[("EY", back, _ride("", "Aerocity", zone, "", "")) for back, zone in enumerate(["Delhi", "Airport", "Delhi"], 1)])
    with SessionLocal() as db:
        assert client_memory(db, "EY")["places"] == [["Aerocity", "", 3]]


@pytest.mark.parametrize("company", ["Uber", "Rapido", "Others", ""])
def test_a_platform_and_a_one_off_client_have_no_places(client, headers, company):
    assert client.get(f"{ENDPOINT}/places", params={"company": company}, headers=headers).json() == {"places": [], "guests": []}


def test_the_lookups_say_what_this_person_booked_last(client, headers):
    assert client.get(f"{ENDPOINT}/lookups", headers=headers).json()["mine"] == {"clients": [], "last": None}
    _trips(("Decathlon", 0, _ride("Not Mine", "X", "Delhi", "Y", "Delhi")))
    for company, guest in (("EY", "First"), ("B2C", "Second"), ("EY", "Third")):
        made = client.post(ENDPOINT, json=_booked(date=_day(1), company_name=company, guest_name=guest), headers=headers)
        assert made.status_code == 201, made.text
    mine = client.get(f"{ENDPOINT}/lookups", headers=headers).json()["mine"]
    assert mine["clients"] == ["EY", "B2C"]
    last = mine["last"]
    assert (last["guest_name"], last["pickup_time"], last["date"]) == ("Third", "09:00", _day(1))
    # Another DS number, driver and cab nearly every time: they are not carried.
    assert not {"route_no", "driver_name", "driver_id", "driver_contact", "cab_no", "trip_fare"} & set(last)


def test_a_person_without_the_mis_reads_no_places(client, headers):
    make_user("guard-places@test.com", role="user", permissions=["eee_taxi", "r:ops.gate=sa"])
    login = client.post("/api/auth/login", json={"email": "guard-places@test.com", "password": "Password123"}).json()
    other = {"Authorization": "Bearer " + login["access_token"]}
    assert client.get(f"{ENDPOINT}/places", params={"company": "EY"}, headers=other).status_code == 403
    assert client.post(f"{ENDPOINT}/zone", json={"address": "Cyber City"}, headers=other).status_code == 403


# ── the zone of an address ───────────────────────────────────────────────────

@pytest.mark.parametrize("address, zone", [
    ("DLF Cyber City, Tower C", "Gurgaon"), ("Paschim Vihar", "Delhi"), ("C-12 Vasant Kunj", "Delhi"), ("Terminal 1D", "Airport"),
    ("T-3 arrivals", "Airport"), ("Shipra Sun City, Indirapuram", ""),   # two cities' names: nobody guesses
    ("Vaishali Colony, Dwarka, New Delhi", "Delhi"),                     # a city in the address wins over a locality
    ("Dwarka Expressway, Sector 113", ""), ("Hotel in Aerocity", ""), ("Sector 21", ""),
    ("Surajkund Road", "Faridabad"), ("Kaushambi", "Ghaziabad"),
])
def test_a_locality_gives_the_zone_only_when_it_is_one_citys(address, zone):
    assert guess_zone(address) == zone


def test_the_zone_of_an_address_is_asked_in_the_body_and_never_in_the_address_bar(client, headers):
    asked = client.post(f"{ENDPOINT}/zone", json={"address": "Flat 9, Rohini"}, headers=headers)
    assert asked.status_code == 200 and asked.json() == {"zone": "Delhi"}
    assert client.get(f"{ENDPOINT}/zone", params={"address": "Flat 9, Rohini"}, headers=headers).status_code in (404, 405)


# ── the form ─────────────────────────────────────────────────────────────────

def _node(body):
    read = lambda name: (STATIC / name).read_text(encoding="utf-8")  # noqa: E731
    script = ("const $ = () => null, $$ = () => []; const MIS_PLATFORMS = ['Uber', 'Rapido']; let _mis = {};\n"
              + read("util.js") + "\n" + read("eee_mis_places.js") + "\n" + body)
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


@needs_node
def test_what_the_boxes_offer():
    got = _node("""
      const places = [["IGI Airport, T3", "Airport", 9], ["Tower B, Cyber City", "Gurgaon", 5], ["Cyber Hub", "Gurgaon", 2], ["Old Cyber Cafe", "Delhi", 1]];
      console.log(JSON.stringify([
        mpFind(places, ""),                    // nothing typed: the most used first
        mpFind(places, "", [2]),               // a guest's own place leads
        mpFind(places, "cyber"),               // what starts with the word, then the most used
        mpFind(places, "cyber", [3]),
        mpFind(places, "city tower"),          // the words in any order
        mpFind(places, "tower b cyber city"),  // the box already says it
        mpFind(places, "nowhere"),
      ]));""")
    assert got == [[0, 1, 2, 3], [2, 0, 1, 3], [2, 1, 3], [3, 2, 1], [1], [], []]


@needs_node
def test_a_booking_joins_the_memory_at_once():
    got = _node("""
      _mis = { lookups: { companies: ["B2C", "EY", "PWC"], mine: { clients: ["PWC"], last: null } }, memory: { EY: { places: [["Tower B", "Gurgaon", 5]], guests: [["Dev", [0]], ["Asha", [0]]] } } };
      const trip = { company_name: "EY", guest_name: "asha", pickup_address: "New Place", pickup_zone: "Delhi", drop_location: "tower b", drop_zone: "Gurgaon", date: "2026-12-25" };
      mpBooked(trip);
      mpBooked({ company_name: "Uber", date: "2026-12-25" });   // a platform's day is no booking to repeat
      console.log(JSON.stringify({ memory: _mis.memory.EY, clients: _mis.lookups.mine.clients, last: _mis.lookups.mine.last.guest_name, options: mpClientOptions("") }));""")
    assert got["memory"]["places"] == [["Tower B", "Gurgaon", 6], ["New Place", "Delhi", 1]]
    assert got["memory"]["guests"] == [["Asha", [1, 0]], ["Dev", [0]]]
    assert got["clients"] == ["EY", "PWC"] and got["last"] == "asha"
    # The clients booked lately lead the list, and the box still opens blank.
    assert got["options"].index("EY") < got["options"].index("B2C") and "selected" not in got["options"]


@needs_node
def test_a_zone_a_person_chose_is_never_overwritten():
    got = _node("""
      const zone = (value, auto = "") => ({ value, dataset: { auto } }), after = (one, says) => { mpSays(one, says); return [one.value, one.dataset.auto, ...mpZoneHint(one)]; };
      console.log(JSON.stringify([after(zone(""), "Delhi"), after(zone("Noida", "1"), "Delhi"), after(zone("Noida", "1"), ""),
        after(zone("Noida"), "Delhi"), after(zone("Noida"), "Noida"), after(zone("Greater Noida"), "Noida")]));""")
    told = "From the address. Change it if it is wrong."
    assert got == [["Delhi", "1", told, True], ["Delhi", "1", told, True], ["", "", "", True],
                   ["Noida", "", "The address looks like Delhi", False], ["Noida", "", "", True], ["Greater Noida", "", "", True]]


def test_a_saved_trip_closes_the_form_and_the_next_one_starts_from_new_trip():
    """The user, 25 Dec 2026: "i dont think we need save and add another do we , user can just press save or cancel"."""
    form = (STATIC / "eee_mis.js").read_text(encoding="utf-8")
    form = form[form.index("function misOpenForm"):form.index("function misShortcut")]
    assert "data-cancel" in form and 'type="submit"' in form
    assert "add another" not in form and "data-again" not in form


def test_repeat_last_trip_leaves_the_ds_number_the_driver_and_the_cab():
    page, places = ((STATIC / name).read_text(encoding="utf-8") for name in ("index.html", "eee_mis_places.js"))
    assert 'id="misRepeat"' in page and "misRepeatLast()" in page
    repeat = places[places.index("function misRepeatLast"):]
    assert '"guest_name"' in repeat and '"pickup_time"' in repeat
    for key in ("route_no", "driver_name", "driver_id", "driver_contact", "cab_no"):
        assert f'"{key}"' not in repeat
