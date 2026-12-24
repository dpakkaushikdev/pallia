"""The six cards over the MIS list (the user, 24 Dec 2026: "Show Cards a Trips, KMs, Run Duration Fare, Daily Rental,
Total (Fare Daily Rental)"): what the server adds up for them, and what each card says."""
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from app.database import SessionLocal
from app.main import app  # noqa: F401  (makes the tables' models known)
from app.migrations import upgrade
from app.database import engine
from app.models import EeeTaxiMisTrip
from app.services.eee_taxi_mis_query import TripFilter, _scope, _totals

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
DAY = date(2031, 3, 4)   # a day of its own, whatever other tests leave behind
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")


@pytest.fixture()
def trips():
    upgrade(engine)

    def add(*rows):
        with SessionLocal() as db:
            for number, data in enumerate(rows):
                db.add(EeeTaxiMisTrip(id=f"cards-{number}", trip_date=DAY, company_name=data.pop("company_name", "PWC"), data=data, created_by="test"))
            db.commit()
            chosen = TripFilter(date_from=DAY, date_to=DAY)
            return _totals(db, _scope(chosen.date_from, chosen.date_to, chosen.company, chosen.q))
    yield add
    with SessionLocal() as db:
        db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.trip_date == DAY).delete()
        db.commit()


def test_run_duration_is_added_up_and_what_is_no_duration_is_skipped(trips):
    """The live table holds "#VALUE!", dates and times with AM from old sheets, and one bad cell must not fail the page."""
    got = trips({"trip_duration": "01:24", "total_kms": "23", "trip_fare": "800"}, {"trip_duration": "9:05", "total_kms": "40.5", "trip_fare": "1100"},
                {"trip_duration": "26:00"}, {"trip_duration": ""}, {}, {"trip_duration": "#VALUE!"}, {"trip_duration": "03/12/2026 10:15"},
                {"trip_duration": "5:10 PM"}, {"trip_duration": "10:15:00"}, {"trip_duration": "744:00"},
                {"company_name": "Uber", "trip_fare": "2500", "no_of_trips": "9"})
    assert (got["run_minutes"], got["run_trips"]) == (84 + 545 + 1560, 3)
    assert (got["trips"], got["total_kms"], got["km_trips"], got["trip_fare"]) == (11, 63.5, 2, 4400)


def test_no_trips_is_nothing_and_not_an_error(trips):
    got = trips()
    assert (got["trips"], got["run_minutes"], got["run_trips"], got["km_trips"]) == (0, 0, 0, 0)


def _cards(summary):
    page = (STATIC / "eee_mis.js").read_text(encoding="utf-8")

    def function(name):
        start = page.index(f"function {name}(")
        one_line = page[start:page.index("\n", start)]
        return one_line if one_line.endswith("}") else page[start:page.index("\n}\n", start) + 3]
    code = "\n".join([(STATIC / "util.js").read_text(encoding="utf-8"), *map(function, ("misNum", "misCount", "misMoney", "misSumCards"))])
    script = f"{code}\nconsole.log(JSON.stringify(misSumCards({json.dumps(summary)})));"
    return json.loads(subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True).stdout)


@needs_node
def test_fare_and_daily_rental_add_up_to_the_total_on_the_cards():
    """The day of the user's screenshot, 23 Dec 2026, with paise that would round the three figures apart."""
    cards = {c["label"]: c for c in _cards({"trips": 175, "open": 0, "closed": 175, "total_kms": 4220, "km_trips": 170, "run_minutes": 11165, "run_trips": 170,
                                            "trip_fare": 163738.4, "total_trip_fare": 167418, "rental_fare": 7660.5, "rental_trips": 9, "part_time_fare": 3702})}
    assert list(cards) == ["Trips", "Kms", "Run duration", "Fare", "Daily Rental", "Total"]
    assert [cards[k]["value"] for k in ("Fare", "Daily Rental", "Total")] == ["₹1,56,077", "₹7,661", "₹1,63,738"]
    assert cards["Trips"]["value"] == "175" and cards["Trips"]["note"] == "all closed" and cards["Kms"]["note"] == "24.8 km a trip"
    assert cards["Run duration"]["value"] == "186<i>h</i> 05<i>m</i>" and cards["Run duration"]["note"] == "1 h 06 m a trip"
    assert cards["Fare"]["note"] == "Part time ₹3,702 in it" and cards["Daily Rental"]["note"] == "9 trips"
    assert cards["Total"]["note"] == "Fare + Daily Rental" and "Revenue" not in cards


@needs_node
def test_a_run_to_the_workshop_is_in_no_figure_of_money_and_the_total_says_so():
    cards = {c["label"]: c for c in _cards({"trips": 4, "open": 1, "trip_fare": 2350, "rental_fare": 600, "rental_trips": 1, "maintenance_fare": 450})}
    assert [cards[k]["value"] for k in ("Fare", "Daily Rental", "Total")] == ["₹1,300", "₹600", "₹1,900"]
    assert cards["Total"]["note"] == "Maintenance ₹450 left out" and cards["Trips"]["note"] == "1 still open"
    empty = _cards({})   # the first drawing, before any trip has come
    assert [c["value"] for c in empty] == ["0", "0", "0<i>h</i> 00<i>m</i>", "₹0", "₹0", "₹0"]
