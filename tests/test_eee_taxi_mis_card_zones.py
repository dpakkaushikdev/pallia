"""The zones of a client's trips are its rate card's own (the user, 25 Dec 2026: "make sure where there is rate master zone is
from the mentioned zone in master because rate is going to be calculated on master"), and a master is never drawn over an
edit under way."""
import json
import re
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.database import SessionLocal
from app.models import EeeTaxiRateCard, EeeTaxiRateCardChange
from app.services.decathlon_rates import DecathlonRates
from app.services.eee_taxi_mis_zones import canonical_zone, named_zones
from app.services.mongodb_rates import MongoRateList
from app.services.rate_cards import read_cards
from tests.test_eee_taxi_mis import ENDPOINT, _booked, client, headers  # noqa: F401  (fixtures)

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
URL = "/api/eee-taxi/rate-cards"
UP = "Noida/Gr. Noida/Ghaziabad"      # MongoDB's own name for three places
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")


@pytest.fixture()
def save(client, headers):
    """Changes a card on its page, as an admin does; every card is put back afterwards."""
    with SessionLocal() as db:
        before = {row.id: (row.rates, row.updated_by, row.updated_at) for row in db.query(EeeTaxiRateCard)}

    def change(key, how):
        rates = client.get(f"{URL}/{key}", headers=headers).json()["rates"]
        how(rates)
        return client.put(f"{URL}/{key}", json={"rates": rates}, headers=headers)

    yield change
    with SessionLocal() as db:
        for row in db.query(EeeTaxiRateCard):
            if row.id in before:
                row.rates, row.updated_by, row.updated_at = before[row.id]
            else:
                db.delete(row)
        db.query(EeeTaxiRateCardChange).delete()
        db.commit()


def _lookups(client, headers):
    return client.get(f"{ENDPOINT}/lookups", headers=headers).json()


def _quote(client, headers, **trip):
    return client.post(f"{ENDPOINT}/quote", json=_booked(**trip), headers=headers).json()


# ── the list of a client is its master's ─────────────────────────────────────

def test_every_zone_the_form_offers_is_one_the_clients_master_bills(client, headers):
    offered = _lookups(client, headers)["zones_by_client"]
    assert list(offered) == ["PWC", "MongoDB", "Capgemini", "Dalmia", "Decathlon"]   # EY's card names no zone at all
    with SessionLocal() as db:
        card = read_cards(db)
    assert offered["MongoDB"] == [canonical_zone(row.zone) for row in card["MongoDB"].zones]
    assert all(card["MongoDB"].fare_for(zone) for zone in offered["MongoDB"])
    assert offered["Dalmia"] == ["Airport"] + [canonical_zone(row.location) for row in card["Dalmia"].airport]
    assert offered["Capgemini"] == _lookups(client, headers)["zones"]                # its master shows them all, ticked or not
    pwc = card["PWC"]
    named = {canonical_zone(name) for row in pwc.zone_areas for name in (row.zone, row.area)}
    assert set(offered["PWC"]) == named | {canonical_zone(end) for route in pwc.routes for end in (route.from_area, route.to_area)}
    assert all(pwc.area_for_zone(zone) for zone in offered["PWC"]) and len(set(offered["PWC"])) == len(offered["PWC"])
    decathlon = card["Decathlon"]
    assert offered["Decathlon"] == ["Airport"] + [zone for row in decathlon.airport for zone in (row.location, *named_zones(row.covers))]
    assert all(decathlon.airport_row(zone) for zone in offered["Decathlon"][1:])


@pytest.mark.parametrize("key, company, row, zone, trip, fare", [
    ("mongo", "MongoDB", ("zones", {"zone": "Jaipur", "covers": "ajmer", "fare": "5000"}), "Jaipur",
     {"pickup_zone": "Ajmer", "drop_zone": "Gurgaon"}, "5000"),
    ("decathlon", "Decathlon", ("airport", {"location": "bahadurgarh", "covers": "Sonipat", "sedan": "1000", "suv": "1500"}), "Bahadurgarh",
     {"trip_type": "Airport Transfer", "pickup_zone": "Sonipat", "drop_zone": "Airport"}, "1000"),
    ("pwc", "PWC", ("zone_areas", {"zone": "Gr. Gurgaon", "area": "Gurgaon"}), "Gr Gurgaon",
     {"trip_type": "P2P", "pickup_zone": "Gr Gurgaon", "drop_zone": "Airport"}, "950"),
])
def test_a_zone_added_on_the_master_is_offered_and_billed_with_no_change_in_code(client, headers, save, key, company, row, zone, trip, fare):
    before = _lookups(client, headers)["zones_by_client"][company]
    assert zone not in before and _quote(client, headers, company_name=company, **trip)["fare"] in ("", "725")   # MongoDB's other end
    where, added = row
    assert save(key, lambda rates: rates[where].append(added)).status_code == 200
    assert zone in _lookups(client, headers)["zones_by_client"][company]
    assert _quote(client, headers, company_name=company, **trip)["fare"] == fare
    assert save(key, lambda rates: rates[where].pop()).status_code == 200
    assert _lookups(client, headers)["zones_by_client"][company] == before


def test_what_the_form_is_told_about_each_clients_zones(client, headers):
    rules = _lookups(client, headers)["zone_rules"]
    assert {client: rule["types"] for client, rule in rules.items()} == {
        "": [], "PWC": ["P2P"], "MongoDB": [""], "Capgemini": [""], "Dalmia": ["P2P"], "Decathlon": ["Airport Transfer"]}
    assert rules[""]["typed"]["ggn"] == rules["PWC"]["typed"]["gurugram"] == "Gurgaon"
    assert rules["MongoDB"]["typed"]["ghaziabad"] == rules["MongoDB"]["typed"]["gzb"] == UP
    assert "jaipur" not in rules["MongoDB"]["typed"] and "bahadurgarh" not in rules["PWC"]["typed"]
    # The note is what the name does not say: Noida's row lists its three places in its name already.
    assert rules["MongoDB"]["notes"][UP] == "Rs 1,445" and rules["MongoDB"]["notes"]["NCR (Ex UP)"] == "Rs 1,050 · Faridabad, Bahadurgarh"
    assert rules["Decathlon"]["notes"]["Ghaziabad"] == "billed as Noida" and "Noida" not in rules["Decathlon"]["notes"]


# ── the zone of an address, by the card's own name ───────────────────────────

@pytest.mark.parametrize("company, address, zone", [
    ("MongoDB", "House 4, Sector 21, Faridabad", "NCR (Ex UP)"), ("MongoDB", "Gaur City, Ghaziabad 201009", UP),
    ("PWC", "House 4, Sector 21, Faridabad", "Faridabad"), ("Decathlon", "Gaur City, Ghaziabad 201009", "Ghaziabad"),
    ("PWC", "Main Bazar, Bahadurgarh", ""),                          # not on PWC's card
    ("Dalmia", "Block C, Paschim Vihar, New Delhi", ""),             # five parts of Delhi are on Dalmia's: nobody guesses which
    ("EY", "House 4, Sector 21, Faridabad", "Faridabad"), ("", "House 4, Sector 21, Faridabad", "Faridabad"),
])
def test_an_address_gives_the_zone_as_the_clients_card_names_it(client, headers, company, address, zone):
    assert client.post(f"{ENDPOINT}/zone", json={"address": address, "company": company}, headers=headers).json() == {"zone": zone}


def test_a_booking_left_without_a_zone_gets_the_cards_and_a_typed_one_stays(client, headers):
    ends = {"pickup_address": "House 4, Sector 21, Faridabad", "drop_location": "Gaur City, Ghaziabad 201009"}
    made = client.post(ENDPOINT, json=_booked(company_name="MongoDB", pickup_zone="", drop_zone="", **ends), headers=headers)
    assert made.status_code == 201, made.text
    assert (made.json()["pickup_zone"], made.json()["drop_zone"]) == ("NCR (Ex UP)", UP)
    typed = client.post(ENDPOINT, json=_booked(company_name="MongoDB", pickup_zone="Jaipur", drop_zone="ghz", **ends), headers=headers).json()
    assert (typed["pickup_zone"], typed["drop_zone"]) == ("Jaipur", "Ghaziabad")     # a cab is booked at any hour: nothing is refused
    assert _quote(client, headers, company_name="MongoDB", pickup_zone="ghz", drop_zone="Gurgaon")["fare"] == "1445"


@pytest.mark.parametrize("typed, zone", [("Ghz", "Ghaziabad"), ("GAZAIABAD", "Ghaziabad"), ("Gurgoan", "Gurgaon"),
                                         ("dehli", "Delhi"), ("Grater Noida", "Greater Noida"), ("Fraidabad", "Faridabad")])
def test_the_spellings_the_team_types(typed, zone):
    """Capgemini's Ghaziabad is a flat fare, which "Ghz" and "Gazaiabad" missed."""
    assert canonical_zone(typed) == zone


# ── the cards ────────────────────────────────────────────────────────────────

def _mongo(*rows):
    return MongoRateList.model_validate({"zones": [dict(zip(("zone", "fare", "covers"), row)) for row in rows]})


def test_a_card_saved_before_there_was_a_covers_box_starts_with_the_places_it_billed():
    old = _mongo((UP, "1445"), ("NCR (Ex UP)", "1050"), ("Delhi", "1145"))
    assert [row.covers for row in old.zones] == ["Noida, Greater Noida, Ghaziabad", "Faridabad, Bahadurgarh", ""]
    assert (old.fare_for("Ghaziabad"), old.fare_for("gzb"), old.fare_for("Faridabad"), old.fare_for("Jaipur")) == (1445, 1445, 1050, None)
    assert _mongo(("NCR (Ex UP)", "1050"), ("Faridabad", "900")).fare_for("Faridabad") == 900    # a row of its own wins
    assert _mongo(("NCR (Ex UP)", "1050", ""),).fare_for("Faridabad") is None                    # a box somebody cleared stays empty
    assert old.costliest(["Delhi", "ghaziabad"]) == (UP, Decimal(1445), [])                      # and the report's zone is the list's own
    was = [{"location": place, "sedan": "900", "suv": "1200"} for place in ("Gurgaon", "Noida")]
    assert [row.covers for row in DecathlonRates.model_validate({"airport": was}).airport] == ["Gr Gurgaon", "Greater Noida, Ghaziabad"]


def test_a_place_on_two_rows_is_refused():
    with pytest.raises(ValidationError, match="'Faridabad' is on two rows, NCR and Delhi: only one of them can bill it."):
        _mongo(("NCR", "1050", "Faridabad"), ("Delhi", "1145", "faridabad"))
    row = {"sedan": "900", "suv": "1200"}
    for airport, why in (([{"location": "Noida", **row}, {"location": "noida", **row}], "'Noida' has two airport rows"),
                         ([{"location": "Airport", **row}], "named for the other end"), ([{"location": " ", **row}], "needs its location"),
                         ([{"location": "Delhi", "covers": "Noida", **row}, {"location": "Noida", **row}], "'Noida' is on two rows")):
        with pytest.raises(ValidationError, match=why):
            DecathlonRates.model_validate({"airport": airport})


def test_a_card_that_cannot_be_read_does_not_stop_the_other_clients(client, headers, save):
    with SessionLocal() as db:
        row = db.get(EeeTaxiRateCard, 3)
        row.rates = {"zones": [{"zone": "Delhi", "fare": "1"}, {"zone": "New Delhi", "fare": "2"}]}    # one place at two fares
        db.commit()
    assert client.get(ENDPOINT, headers=headers).status_code == 200
    got = _lookups(client, headers)
    assert "MongoDB" not in got["zones_by_client"] and got["zones_by_client"]["PWC"]


# ── the pages ────────────────────────────────────────────────────────────────

def _node(names, body, stubs="", find="() => null"):
    script = f"const $ = {find}, $$ = () => [];\n{stubs}\n" + "\n".join((STATIC / name).read_text(encoding="utf-8") for name in names) + "\n" + body
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


@needs_node
def test_the_boxes_offer_and_name_the_zones_of_the_clients_card(client, headers):
    sent = {key: _lookups(client, headers)[key] for key in ("zones", "zones_by_client", "zone_rules")}
    got = _node(["util.js", "eee_mis_places.js"], """
      const offers = (client, typed) => mpZoneFind(mpZones(client), typed);
      const told = (client, trip_type, zone) => { said = []; mpZoneControls(form, { company_name: client, trip_type, pickup_zone: zone }, ""); return said[0][1]; };
      console.log(JSON.stringify({
        all: offers("MongoDB", ""), covers: offers("MongoDB", "farid"), short: offers("PWC", "ggn"), mis: offers("MMT", ""), nothing: offers("PWC", "jaipur"),
        named: [["MongoDB", "Ghaziabad"], ["MongoDB", "Jaipur"], ["PWC", "New Delhi"], ["Dalmia", "Delhi"], ["EY", "ggn"], ["EY", "Jaipur"], ["", ""]].map(one => mpNamed(...one)),
        told: [["PWC", "P2P", "Jaipur"], ["PWC", "Rental", "Jaipur"], ["PWC", "", "Jaipur"], ["MongoDB", "", "Jaipur"], ["MongoDB", "", "Noida"], ["EY", "P2P", "Jaipur"]].map(one => told(...one)),
      }));""", "const MIS_PLATFORMS = ['Uber', 'Rapido']; let _mis = { lookups: " + json.dumps(sent) + " }, said = [];"
                 "const misHint = (form, key, text) => said.push([key, text || '']), form = { querySelector: () => ({ value: '', dataset: {} }) };")
    assert got["all"] == sent["zones_by_client"]["MongoDB"] and got["mis"] == sent["zones"]
    assert got["covers"] == ["NCR (Ex UP)"] and got["short"][0] == "Gurgaon" and got["nothing"] == []
    assert got["named"] == [UP, "", "Delhi", "", "Gurgaon", "Jaipur", ""]
    off = "Not on {}'s rate card: choose one of its zones from the list"
    assert got["told"] == [off.format("PWC"), "", off.format("PWC"), off.format("MongoDB"), "", ""]     # a rental is not priced by the zone


@needs_node
def test_a_fare_a_card_filled_in_goes_when_the_client_is_changed():
    got = _node(["util.js", "eee_mis.js"], """
      const form = auto => { const boxes = { trip_fare: "1950", package: "1800", extra_km_charges: "150", total_kms: "90" };
        const made = Object.fromEntries(Object.entries(boxes).map(([key, value]) => [key, { value, dataset: key === "trip_fare" ? { auto } : {} }]));
        return { made, querySelector: text => made[text.match(/data-m="(\\w+)"/)[1]] || null }; };
      const after = auto => { const one = form(auto); misUnquote(one); return [...Object.values(one.made).map(box => box.value), one.made.trip_fare.dataset.auto]; };
      console.log(JSON.stringify([after("quote"), after("0")]));""")
    assert got == [["", "", "", "90", "1"], ["1950", "1800", "150", "90", "0"]]      # one that was typed stays


@needs_node
def test_mongodbs_fare_is_told_and_never_filled_in():
    """A MongoDB trip without a fare is a cab no guest boarded: opening it to add a remark must not bill it."""
    got = _node(["util.js", "eee_mis.js"], """
      globalThis.api = async () => ({ fare: "1145", note: "its card", package: "" });
      misRecalc = () => {};
      const priced = async (client, value) => {
        const fare = { value, dataset: { auto: value ? "saved" : "1" } }, form = { isConnected: true, dataset: {}, querySelector: text => text.includes("trip_fare") ? fare : null };
        misFormValues = () => ({ company_name: client, date: "2026-12-25" });
        misQuoteSoon(form, {}); await new Promise(done => setTimeout(done, 330));
        return [fare.value, form.dataset.quoteNote];
      };
      (async () => console.log(JSON.stringify([await priced("MongoDB", ""), await priced("MongoDB", "1145"), await priced("Capgemini", "")])))();""")
    assert got == [["", "Rate card says 1145 (its card). Type it in if the cab is billed."], ["1145", "Rate card says 1145 (its card)."],
                   ["1145", "its card. Type over it to change."]]


@needs_node
def test_a_master_is_never_drawn_over_an_edit_under_way():
    """Until 25 Dec 2026 the answer of a read that began before Edit was pressed put the saved figures back over what had
    been typed by then."""
    got = _node(["util.js", "eee_rates.js"], """
      let answer, state = { saved: null, editing: false };
      const shown = [], said = [], urls = new Set(), taken = [];
      appSay = (text, how) => said.push([text, !!(how && how.action)]);
      globalThis.api = url => new Promise((yes, no) => { urls.add(url); answer = { yes, no }; });
      globalThis.mstDashTake = figures => taken.push(figures);   // the strip over the master rides on the same request (Q-15)
      const read = () => mstRead("xx", () => state, "/x", "the figures", data => { shown.push(data); state.saved = data; }, () => 0);
      (async () => {
        const out = {};
        let one = read(); out.waits = boxes.xxEdit.disabled; answer.no(new Error("no line")); await one;
        out.failed = [boxes.xxMeta.textContent, boxes.xxEdit.disabled, ...said];
        one = read(); answer.yes("first"); await one; out.first = [shown.at(-1), boxes.xxEdit.disabled];
        one = read(); state.editing = true; answer.yes("late"); await one; out.typed = shown.at(-1);   // Edit pressed while it was on its way
        answer = null; await read(); out.asked = answer !== null;                                      // and nothing is asked during an edit
        state.editing = false; one = read(); state = { saved: null, editing: false };
        answer.yes("PWC's, after EY was chosen"); await one; out.other = shown.at(-1);
        one = read(); answer.yes({ rates: 1, figures: { cards: {} } }); await one; out.figures = [[...urls], taken.at(-1), taken.length];
        console.log(JSON.stringify(out));
      })();""", "const boxes = { xxEdit: { disabled: false }, xxMeta: { textContent: 'Loading...' } };", "text => boxes[text.slice(1)]")
    assert got == {"waits": True, "failed": ["Not read yet.", True, ["Could not load the figures: no line", True]], "first": ["first", False],
                   "typed": "first", "asked": False, "other": "first",
                   # one address, with its figures asked for; they are taken from every answer that came, an edit or not
                   "figures": [["/x?figures=1"], {"cards": {}}, 4]}
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for key, name in (("rc", "eee_rates.js"), ("ey", "eee_rates.js"), ("cc", "eee_rates.js"), ("cm", "eee_rates.js"), ("mg", "eee_mis.js"),
                      ("cg", "eee_capgemini.js"), ("dl", "eee_dalmia.js"), ("dt", "eee_decathlon.js")):
        load = re.search(rf"^(?:async )?function {key}Load\(\).*?^}}|^function {key}Load\(\) {{.*}}$", (STATIC / name).read_text(encoding="utf-8"), re.M | re.S)
        assert load and f'mstRead("{key}"' in load.group(0), f"{key}Load reads its master itself"
        assert f'id="{key}Edit"' in page and f'id="{key}Meta"' in page
