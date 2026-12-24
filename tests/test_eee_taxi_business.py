"""Reports -> Business dashboard (the user, 24 Dec 2026): what the server sends, who may read it, and the sums the page
makes of it, run in Node against figures added up by hand."""
import io
import json
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.database import SessionLocal
from app.main import app
from app.models import EeeTaxiDriverMaster, EeeTaxiMisTrip, EeeTaxiVehicleMaster, User
from app.services import eee_taxi_business as business
from app.services import eee_rights
from tests.conftest import make_user

ROOT = "/api/eee-taxi/reports/business"
STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
TODAY = date(2023, 3, 20)       # a year no other test has trips in
DRIVERS = [
    {"driver_id": "d1", "name": "ASHA RANI", "truein_id": "EEED/VK/9101", "mobile": "9000000101", "department": "ETS", "status": "Active"},
    {"driver_id": "d2", "name": "BALA KUMAR", "truein_id": "EEED/VK/9102", "mobile": "9000000102", "department": "ADHOC", "status": "Active"},
]


def _row(company, day, driver=None, **more):
    who = {"driver_id": driver["truein_id"], "driver_name": driver["name"], "driver_contact": driver["mobile"]} if driver else {}
    data = {"date": day.isoformat(), "company_name": company, "cab_no": "HR55ZZ9101", "pickup_zone": "Gurgaon", "drop_zone": "Delhi",
            "pickup_time": "09:00", "drop_time": "11:00", "trip_end_date": day.isoformat(), **who, **more}
    return {"trip_date": day, "company_name": company, "data": data, "created_by": "test"}


ROWS = [
    _row("Capgemini", date(2023, 2, 10), DRIVERS[0], total_kms="20", trip_fare="800"),
    _row("Capgemini", date(2023, 2, 25), DRIVERS[0], total_kms="20", trip_fare="900"),            # after the 20th: late
    _row("Capgemini", date(2023, 3, 6), DRIVERS[0], total_kms="30", trip_fare="1000", pickup_zone="Gurgoan"),
    _row("Capgemini", date(2023, 3, 6), DRIVERS[1], total_kms="10.5", trip_fare="850.50", cab_no="hr55 zz 9102", drop_zone="Airrport"),
    _row("PWC", date(2023, 3, 7), DRIVERS[1], trip_fare="", drop_time="", trip_end_date="", total_kms=""),                     # open
    _row("PWC", date(2023, 3, 8), hired="Yes", driver_name="A Hired Man", driver_contact="9111111111", cab_no="DL01AB1234",
         total_kms="40", trip_fare="1500"),
    _row("Uber", date(2023, 3, 6), DRIVERS[0], cab_no="", pickup_zone="", drop_zone="", pickup_time="", drop_time="",
         trip_end_date="", trip_fare="2000", driver_hours="8", no_of_trips="11"),
    _row("PWC", date(2023, 3, 28), DRIVERS[1], trip_fare="700", total_kms="9"),                    # after today: a booking
]


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(business, "ist_today", lambda: TODAY)

    def clear(db):
        db.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.trip_date < date(2024, 1, 1), EeeTaxiMisTrip.trip_date >= date(2023, 1, 1)).delete()
        db.query(EeeTaxiDriverMaster).delete()
        db.query(EeeTaxiVehicleMaster).delete()

    with TestClient(app) as c:
        with SessionLocal() as db:
            clear(db)
            db.add(EeeTaxiDriverMaster(id=1, rows=DRIVERS))
            db.add(EeeTaxiVehicleMaster(id=1, rows=[{"vehicle_no": "HR55ZZ9101", "make": "TIGOR-EV"}, {"vehicle_no": "HR55ZZ9102", "make": "CITREON -EC3"},
                                                    {"vehicle_no": "HR55ZZ9103", "make": "TIGOR-EV"}]))
            for row in ROWS:
                db.add(EeeTaxiMisTrip(**row))
            db.commit()
        yield c
        with SessionLocal() as db:
            clear(db)
            db.commit()


def _login(client, email, **kind):
    make_user(email, **kind)
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def office(client):
    return _login(client, "biz-guard@test.com", role="user", permissions=["eee_taxi", "r:ops.in_out=sa"])


def _month(body, month="2023-03"):
    """The month's rows back in words, which is what its short columns stand for."""
    cols, name = body["months"][month], lambda items, at, key=None: None if at < 0 else items[at][key] if key else items[at]
    return [{"day": cols["d"][i], "client": name(body["clients"], cols["c"][i]), "driver": name(body["drivers"], cols["v"][i], "id"),
             "cab": name(body["cabs"], cols["b"][i], "n"), "from": name(body["zones"], cols["p"][i]), "to": name(body["zones"], cols["q"][i]),
             "hour": cols["h"][i], "km": cols["k"][i], "fare": cols["f"][i], "hours": cols["t"][i], "trips": cols["n"][i],
             "closed": bool(cols["x"][i] & business.CLOSED), "hired": bool(cols["x"][i] & business.HIRED)} for i in range(len(cols["d"]))]


def test_a_month_goes_out_as_columns_that_read_back_as_the_mis(client, office):
    body = client.get(f"{ROOT}?months=2023-03&year=2023", headers=office).json()
    rows = sorted(_month(body), key=lambda one: (one["day"], one["client"], -one["fare"]))
    assert [(one["day"], one["client"], one["fare"], one["trips"]) for one in rows] == [
        (6, "Capgemini", 1000, 1), (6, "Capgemini", 850.5, 1), (6, "Uber", 2000, 11), (7, "PWC", 0, 1), (8, "PWC", 1500, 1)]
    first, second, uber, still_open, hired = rows
    assert (first["driver"], first["cab"], first["from"], first["to"], first["hour"], first["hours"]) == ("EEED/VK/9101", "HR55ZZ9101", "Gurgaon", "Delhi", 9, 2)
    assert (second["cab"], second["to"], second["km"]) == ("HR55ZZ9102", "Airport", 10.5)      # both typed badly in the sheet
    assert (uber["cab"], uber["from"], uber["hour"], uber["hours"], uber["km"]) == (None, None, -1, 8, 0)
    assert not still_open["closed"] and first["closed"]
    assert hired["hired"] and hired["driver"] is None and hired["cab"] == "DL01AB1234"         # nobody of ours drove it
    assert {one["n"]: one["ours"] for one in body["cabs"]} == {"HR55ZZ9101": 1, "HR55ZZ9102": 1, "DL01AB1234": 0}
    assert body["fleet"] == ["HR55ZZ9101", "HR55ZZ9102", "HR55ZZ9103"] and body["today"] == "2023-03-20"


def test_the_years_table_is_the_same_money_as_its_months(client, office):
    body = client.get(f"{ROOT}?months=2023-02,2023-03&year=2023", headers=office).json()
    by_month = {}
    for month, company, trips, still_open, fare, kms in body["year"]["clients"]:
        by_month[(month, company)] = (trips, still_open, fare, kms)
    assert by_month == {(2, "Capgemini"): (2, 0, 1700, 40), (3, "Capgemini"): (2, 0, 1850.5, 40.5), (3, "PWC"): (2, 1, 1500, 40),
                        (3, "Uber"): (11, 0, 2000, 0)}
    assert sum(one["fare"] for month in ("2023-02", "2023-03") for one in _month(body, month)) == sum(row[4] for row in body["year"]["clients"])
    assert body["span"]["ahead"] >= 1                       # the booking of the 28th is counted as ahead, and in no figure
    assert [one["name"] for one in body["contracts"]] == ["Tata Play (fix)"]


def test_what_a_wrong_question_answers(client, office):
    for asked, said in (("months=2023-13", "not a month"), ("months=soon", "not a month"),
                        ("months=" + ",".join(f"2023-{at:02d}" for at in range(1, 8)), "6 months at most")):
        reply = client.get(f"{ROOT}?{asked}", headers=office)
        assert reply.status_code == 400 and said in reply.json()["detail"], asked
    assert client.get(f"{ROOT}?months=2023-01", headers=office).json()["months"]["2023-01"]["d"] == []


def test_every_office_account_reads_the_reports_and_nobody_else(client, office):
    """The user, 24 Dec 2026: "Dashboard and Reports should be for all". A driver's login and a Pallia account are not staff
    of EEE-Taxi's office, and the MIS itself stays with whoever has See on it."""
    pages = (f"{ROOT}?months=2023-03&year=2023", "/api/eee-taxi/revenue/report?month=2023-03", "/api/eee-taxi/mis/day?day=2023-03-06")
    assert [client.get(page, headers=office).status_code for page in pages] == [200, 200, 200]
    assert client.get("/api/eee-taxi/mis?date_from=2023-03-01&date_to=2023-03-31", headers=office).status_code == 403
    driver = _login(client, "biz-driver@test.com", role="user", permissions=["eee_taxi"])
    with SessionLocal() as db:
        db.query(User).filter(User.email == "biz-driver@test.com").one().driver_id = "EEED/VK/9101"
        db.commit()
    pallia = _login(client, "biz-pallia@test.com", role="user", permissions=["accounts"])
    for who in (driver, pallia, {}):
        assert {client.get(page, headers=who).status_code for page in pages} <= {401, 403}
        assert client.post(f"{ROOT}/export", headers=who, json={}).status_code in (401, 403)


def test_a_right_saved_for_driver_revenue_is_dropped_and_not_refused():
    """The page has no tick any more. Rights saved before 24 Dec 2026 name it, and so does a Users page left open."""
    assert "mis.revenue" in eee_rights.RETIRED and "mis.revenue" not in eee_rights.PAGE_KEYS
    assert "mis.revenue" not in eee_rights.clean_rights({"mis.revenue": "s", "mis.trips": "s"})
    with pytest.raises(ValueError):
        eee_rights.clean_rights({"mis.nothing": "s"})


@pytest.mark.parametrize("typed, zone", [
    ("Gurgaon", "Gurgaon"), ("Grugaon", "Gurgaon"), ("Airrport", "Airport"), ("Faidabad", "Faridabad"), ("Dellhi", "Delhi"),
    ("Grater Noida", "Greater Noida"), ("Gr Gurgfaon", "Gr Gurgaon"), ("Noida", "Noida"),
    ("South Delhi", "Delhi"), ("GHZ", "Ghaziabad"), ("g noida", "Greater Noida"), ("Terminal 3", "Airport"),
    ("Haryana", business.OTHER_ZONE), ("Jaipur", business.OTHER_ZONE), ("", business.NO_ZONE), ("  - ", business.NO_ZONE)])
def test_a_place_typed_any_way_is_one_place(typed, zone):
    assert business.report_zone(typed) == zone


def test_the_excel_is_the_tables_sent_and_text_stays_text(client, office):
    body = {"title": "Business dashboard", "period": "Dec 2026", "about": [["Filters", "=Capgemini"]], "sheets": [
        {"name": "Clients", "columns": [["Client", "text"], ["Revenue", "money"]], "rows": [["=1+1", 1850.5], ["PWC", None]]},
        {"name": "Clients", "columns": [["Client", "text"]], "rows": []},
        {"name": "a/b", "columns": [["Client", "text"]], "rows": [["x"]]}]}
    reply = client.post(f"{ROOT}/export", headers=office, json=body)
    assert reply.status_code == 200 and "Business_Dashboard_Dec_2026.xlsx" in reply.headers["content-disposition"]
    book = load_workbook(io.BytesIO(reply.content))
    assert book.sheetnames == ["About", "Clients", "Clients 2", "a b"]
    cell = book["Clients"]["A2"]
    assert (cell.value, cell.data_type) == ("=1+1", "s") and book["About"]["B2"].data_type == "s"
    assert book["Clients"]["B2"].value == 1850.5
    body["sheets"][0]["rows"] = [["one cell too few"]]
    assert client.post(f"{ROOT}/export", headers=office, json=body).status_code == 400


# ---- the sums of the page, in Node ----

def _node(reply, script):
    code = (STATIC / "eee_business_data.js").read_text(encoding="utf-8")
    whole = f"{code}\nconst reply = {json.dumps(reply)};\nconst names = bzNames(), have = new Map(); bzTake(names, have, reply);\n{script}"
    return json.loads(subprocess.run(["node", "-"], input=whole, capture_output=True, text=True, encoding="utf-8", check=True).stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")


@needs_node
def test_the_page_adds_up_and_its_filters_meet(client, office):
    reply = client.get(f"{ROOT}?months=2023-02,2023-03&year=2023", headers=office).json()
    got = _node(reply, """
      const range = bzPeriod(["2023-03"], reply.today), rows = bzRows(names, have, range.months, [], range.to);
      const was = bzRows(names, have, range.was, [], "2023-02-28", range.wasTo);
      const pick = (dim, ...keys) => [dim, new Set(keys)], cap = names.at.client.get("Capgemini"), asha = names.driver.findIndex(d => d.id === "EEED/VK/9101");
      const all = bzOne(bzSum(rows, bzFail(rows, new Map()))), both = new Map([pick("client", cap), pick("driver", asha)]), fail = bzFail(rows, both);
      const table = bzSum(rows, fail, BZ_BIT.client, rows.keys.client, names.client.length);
      const old = bzFail(was, new Map());
      console.log(JSON.stringify({ range, all, one: bzOne(bzSum(rows, fail)), names: names.client, table: [...table.f],
        same: bzOne(bzSum(was, old)).f, whole: bzOne(bzSum(was, old, BZ_LATE)).f,
        days: [...bzCount(rows, bzFail(rows, new Map()), 0, "driver")].length, bands: [...new Set(rows.keys.band)].sort() }));""")
    assert (got["range"]["from"], got["range"]["to"], got["range"]["wasFrom"], got["range"]["wasTo"]) == ("2023-03-01", "2023-03-20", "2023-02-01", "2023-02-20")
    every = got["all"]
    assert (every["f"], every["n"], every["k"], every["o"], every["j"]) == (5350.5, 15, 80.5, 1, 3)
    assert every["jf"] == 3350.5                            # the closed corporate trips: the average fare's figure
    assert (every["ef"], every["et"]) == (3850.5, 12)       # our own drivers' hours and what they earned in them: the hired trip is out
    assert got["one"]["f"] == 1000                          # Capgemini and Asha together
    # The client table leaves its own filter out and keeps the driver's, so Uber is still there to compare with.
    assert dict(zip(got["names"], got["table"])) == {"Capgemini": 1000, "PWC": 0, "Uber": 2000}
    assert (got["same"], got["whole"]) == (800, 1700)       # 1 to 20 February, and all of it
    assert got["days"] == 2


@needs_node
def test_a_run_to_the_workshop_counts_for_its_driver_and_for_nothing_else(client, office):
    """The user, 24 Dec 2026, on the client "Maintenance": no income, and still the driver's, or he would lose an incentive."""
    ask = f"{ROOT}?months=2023-03&year=2023"
    script = """
      const rows = bzRows(names, have, ["2023-03"], [], reply.today), none = bzFail(rows, new Map()), asha = names.driver.findIndex(d => d.id === "EEED/VK/9101");
      const by = bzSum(rows, none, 0, rows.keys.driver, names.driver.length), all = bzOne(bzSum(rows, none));
      const capgemini = bzFail(rows, new Map([["client", new Set([names.at.client.get("Capgemini")])]]));
      console.log(JSON.stringify({ all, driver: [by.ef[asha], by.en[asha], by.ek[asha], by.et[asha]], names: names.client, cabs: bzCount(rows, none, 0, "cab").size,
        days: bzCount(rows, none, 0, "driver").get(asha), one: bzOne(bzSum(rows, capgemini, 0, rows.keys.driver, names.driver.length), asha) }));"""
    before = client.get(ask, headers=office).json()
    with SessionLocal() as db:
        db.add(EeeTaxiMisTrip(**_row("Maintenance", date(2023, 3, 9), DRIVERS[0], total_kms="12", trip_fare="450")))
        db.commit()
    after = client.get(ask, headers=office).json()
    assert after["year"]["clients"] == before["year"]["clients"] and "Maintenance" not in after["clients"]
    assert [(one["runs"], one["credited"]) for one in after["year"]["around"] if one["month"] == 3] == [(1, 450)]
    was, now = _node(before, script), _node(after, script)
    assert {key: now["all"][key] for key in "f n k t j jf jk o".split()} == {key: was["all"][key] for key in "f n k t j jf jk o".split()}
    assert now["cabs"] == was["cabs"] and now["names"] == was["names"]
    assert [a - b for a, b in zip(now["driver"], was["driver"])] == [450, 1, 12, 2] and now["days"] == was["days"] + 1
    assert (now["all"]["w"], now["all"]["ef"] - was["all"]["ef"]) == (450, 450)
    assert now["one"]["ef"] == was["one"]["ef"] == 1000                # a client picked: that client's money alone


@needs_node
def test_a_day_online_with_no_ride_is_not_a_day_worked():
    """On live (24 Dec 2026) the card said 86 drivers worked and the list below it 83: three had sat online on Uber for a
    day and got no ride. A Rapido day that names a fare and no number of rides is work."""
    who = [{"k": key, "n": key, "id": key, "team": "ETS", "photo": ""} for key in ("ran", "idle", "rapido")]
    cols = {"d": [1, 2, 3], "c": [0, 0, 1], "v": [0, 1, 2], "b": [-1] * 3, "p": [-1] * 3, "q": [-1] * 3, "h": [-1] * 3, "k": [0] * 3,
            "f": [500, 0, 900], "t": [6, 4, 7], "n": [4, 0, 0], "x": [1] * 3}
    got = _node({"clients": ["Uber", "Rapido"], "zones": [], "drivers": who, "cabs": [], "months": {"2026-12": cols}, "today": "2026-12-24"}, """
      const rows = bzRows(names, have, ["2026-12"], [], "2026-12-24");
      console.log(JSON.stringify([...bzCount(rows, bzFail(rows, new Map()), 0, "driver").keys()].map(at => names.driver[at].n)));""")
    assert got == ["ran", "rapido"]


@needs_node
def test_a_fixed_contract_is_no_fall_because_a_month_is_longer():
    """24 of 31 December days against 24 of 30 November ones read as a fall of 25,806 on a contract that never moved."""
    empty = {"clients": [], "zones": [], "drivers": [], "cabs": [], "months": {}, "today": "2026-12-24"}
    got = _node(empty, """
      const deal = [{ name: "Tata Play (fix)", from: "2026-01", monthly: 1000000 }], out = {};
      const sums = (months, today) => { const range = bzPeriod(months, today), last = range.was[range.was.length - 1];
        const share = range.running ? Number(range.to.slice(8, 10)) / bzMonthDays(range.to) : 0;
        const now = bzRows(names, have, range.months, deal, range.to), was = bzRows(names, have, range.was, deal, `${last}-${bzMonthDays(last)}`, range.wasTo, share), old = bzFail(was, new Map());
        return [bzOne(bzSum(now, bzFail(now, new Map()))).f, bzOne(bzSum(was, old)).f, bzOne(bzSum(was, old, BZ_LATE)).f].map(Math.round); };
      console.log(JSON.stringify([sums(["2026-12"], "2026-12-24"), sums(["2026-11", "2026-12"], "2026-12-24"), sums(["2026-11"], "2026-12-24"),
        sums(["2026-03"], "2026-03-30"), sums(["2026-01"], "2026-01-10")]));""")
    assert got[0] == [774194, 774194, 1000000]
    assert got[1] == [1774194, 1774194, 2000000]
    assert got[2] == [1000000, 1000000, 1000000]
    assert got[3] == [967742, 967742, 1000000]              # 30 March against all 28 days of February
    assert got[4] == [322581, 0, 0]                         # nothing before the contract's first month


@needs_node
def test_the_calendar_of_the_page():
    empty = {"clients": [], "zones": [], "drivers": [], "cabs": [], "months": {}, "today": "2026-12-24"}
    got = _node(empty, """
      const weeks = bzBuckets(bzEpoch("2026-12-01"), bzEpoch("2026-12-24"), "week").map(one => [bzIso(one.from), bzIso(one.to)]);
      console.log(JSON.stringify({ weeks, dow: bzDow(bzEpoch("2026-12-24")), year: bzPeriod(["2026-12"], "2026-12-24", "year"), back: bzMonthShift("2026-01", -1),
        march: bzPeriod(["2026-03"], "2026-03-31").wasTo, ticks: bzTicks(231000), none: bzTicks(0) }));""")
    assert got["weeks"] == [["2026-12-01", "2026-12-06"], ["2026-12-07", "2026-12-13"], ["2026-12-14", "2026-12-20"], ["2026-12-21", "2026-12-24"]]
    assert got["dow"] == 3 and got["back"] == "2025-12" and got["march"] == "2026-02-28"
    assert (got["year"]["wasFrom"], got["year"]["wasTo"]) == ("2025-12-01", "2025-12-24")
    assert got["ticks"][0] == 0 and got["ticks"][-1] >= 231000 and got["none"] == [0, 1]


# ---- where the pages are ----

def test_reports_are_a_module_and_the_mis_is_first_in_operations():
    """The user, 24 Dec 2026: "MIS should be the part of operations. and reports should be a separate module"."""
    shell = (STATIC / "shell.js").read_text(encoding="utf-8")
    ops = shell[shell.index('{ id: "ops",'):shell.index('{ id: "reports",')]
    assert re.findall(r'\{ id: "(ops|mis)\.(\w+)"', ops)[0] == ("mis", "trips")
    reports = shell[shell.index('{ id: "reports",'):shell.index('{ id: "ebilling",')]
    assert re.findall(r'\{ id: "([\w]+\.\w+)", label: "([^"]+)"', reports) == [
        ("reports.business", "Business dashboard"), ("mis.revenue", "Driver Revenue"), ("mis.day", "Day report")]
    assert reports.count("...shellReport(") == 3 and "shellEee(" not in reports
    # A page everyone has is nobody's reason to land on it: a guard still opens on the gate.
    landing = shell[shell.index("function shellLanding("):]
    assert "everyone" in landing[:landing.index("\n}\n")]


def test_the_page_asks_for_a_month_once_and_a_click_asks_for_nothing():
    code = (STATIC / "eee_business.js").read_text(encoding="utf-8")
    assert code.count("api(`${BZ_API}?") == 1
    assert "!_bz.have.has(month)" in code
    pick = code[code.index("function bzPick("):]
    assert "api(" not in pick[:pick.index("\n}\n")]
    data = (STATIC / "eee_business_data.js").read_text(encoding="utf-8")
    assert "document" not in data and "api(" not in data and "$(" not in data
