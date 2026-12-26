"""Q-15 (25 Dec 2026): a master is read when it is shown, and that is one request.

Until then opening the Masters page read all eleven masters and then their figures, thirteen requests, whichever one was
wanted. Now the page opens with none, the master shown reads itself, and what used to be a second request rides on the
first: a rate card's, the client entities' and the cost centres' strip of figures (``?figures=1``) and the vehicle
master's Overview (``?overview=1``). The lists behind the trip form are kept for ten minutes and let go when a master is
saved. The figures are only for whoever may see them, and a master never waits on them."""
import json
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from app.database import SessionLocal
from app.models import EeeTaxiMisTrip
from app.services import eee_taxi_masters_summary as masters
from app.services import eee_taxi_vehicle_overview as overview_of
from app.services.eee_taxi_mis_query import ist_today
from tests.test_eee_taxi_vehicle_master import API as VEHICLES
from tests.test_eee_taxi_vehicle_master import _user, client  # noqa: F401

STATIC = Path(__file__).parent.parent / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")
EEE = "/api/eee-taxi"


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _function(code, name):
    """A top-level function's own text, to its closing brace in the first column."""
    start = re.search(rf"^(?:async )?function {name}\(", code, re.M).start()
    return code[start:code.index("\n}", start) + 2]


def _trips():
    today = ist_today()
    with SessionLocal() as db:
        for company, fare, kind in (("PWC", "1800", "Rental"), ("PWC", "900", "P2P"), ("Decathlon", "600", "Km to Km")):
            db.add(EeeTaxiMisTrip(company_name=company, trip_date=today, data={"company_name": company, "trip_fare": fare, "trip_type": kind, "total_kms": "40"}, created_by="test"))
        db.add(EeeTaxiMisTrip(company_name="PWC", trip_date=today.replace(day=1) - timedelta(days=1), data={"company_name": "PWC", "trip_fare": "5000"}, created_by="test"))
        db.commit()
    return today


# ---- the server: what was a second request rides on the first ----

def test_a_masters_figures_come_with_its_own_read_and_are_the_summarys_own(client):
    today = _trips()
    office = _user(client, "office@vm.test.com", {"masters.rates": "s"})
    whole = client.get(f"{EEE}/masters/summary", headers=office).json()
    for key in ("pwc", "ey", "mongo", "capgemini", "dalmia", "decathlon"):
        plain = client.get(f"{EEE}/rate-cards/{key}", headers=office).json()
        got = client.get(f"{EEE}/rate-cards/{key}?figures=1", headers=office).json()
        assert "figures" not in plain and {name: value for name, value in got.items() if name != "figures"} == plain, key
        assert got["figures"] == {"month": today.isoformat()[:7], "from": today.replace(day=1).isoformat(), "to": today.isoformat(), "cards": {key: whole["cards"][key]}}, key
    pwc = client.get(f"{EEE}/rate-cards/pwc?figures=1", headers=office).json()["figures"]["cards"]["pwc"]
    assert (pwc["client"], pwc["trips"], pwc["fare"], pwc["avg"], pwc["types"]) == ("PWC", 2, 2700, 1350, {"Rental": 1, "P2P": 1}), "last month's trip is not this month's"
    for profile in ("pwc", "ey"):
        got = client.get(f"{EEE}/clients?client_profile={profile}&figures=1", headers=office).json()
        assert got["figures"] == {"entities": whole["entities"]} and set(got["figures"]["entities"]) == {"pwc", "ey"}, "both clients' counts, so the other shows at once"
        assert "figures" not in client.get(f"{EEE}/clients?client_profile={profile}", headers=office).json()
    centres = client.get(f"{EEE}/cost-centres?figures=1", headers=office).json()
    assert centres["figures"] == {"cost_centres": whole["cost_centres"]} and centres["figures"]["cost_centres"]["cabs"] == 2
    assert "figures" not in client.get(f"{EEE}/cost-centres", headers=office).json()
    # A page left open in someone's browser still asks the old way, and is answered as it was.
    assert client.get(f"{EEE}/rates", headers=office).json() == client.get(f"{EEE}/rate-cards/pwc", headers=office).json()


def test_the_figures_are_only_for_whoever_sees_a_master_and_the_master_is_for_everyone(client):
    """A rate card is a list the trip form needs, open to every account; its client's trips and revenue are not."""
    _trips()
    guard = _user(client, "guard@vm.test.com", {"ops.in_out": "sa"})
    assert client.get(f"{EEE}/masters/summary", headers=guard).status_code == 403
    for address in ("rate-cards/pwc", "clients?client_profile=pwc", "cost-centres"):
        got = client.get(f"{EEE}/{address}{'&' if '?' in address else '?'}figures=1", headers=guard)
        assert got.status_code == 200 and "figures" not in got.json(), address
        assert got.json() == client.get(f"{EEE}/{address}", headers=guard).json(), address
    upkeep = _user(client, "upkeep@vm.test.com", {"maint.master": "s"})   # the vehicle master under Maintenance is a master too
    assert "figures" in client.get(f"{EEE}/cost-centres?figures=1", headers=upkeep).json()


def test_a_master_never_waits_on_its_figures(client, monkeypatch):
    office = _user(client, "office@vm.test.com", {"masters.rates": "s", "masters.vehicles": "s"})

    def broken(*args, **kwargs):
        raise RuntimeError("the trips could not be added up")
    monkeypatch.setattr(masters, "figures", broken)
    got = client.get(f"{EEE}/rate-cards/pwc?figures=1", headers=office)
    assert got.status_code == 200 and "rates" in got.json() and "figures" not in got.json()
    monkeypatch.setattr(overview_of, "overview", broken)
    got = client.get(f"{VEHICLES}?full=1&overview=1", headers=office)
    assert got.status_code == 200 and len(got.json()["rows"]) == 2 and got.json()["overview"] is None


def test_the_vehicle_masters_overview_comes_with_the_master(client):
    office = _user(client, "office@vm.test.com", {"masters.vehicles": "s"})
    apart = client.get(f"{VEHICLES}/overview", headers=office).json()
    got = client.get(f"{VEHICLES}?full=1&overview=1", headers=office).json()
    assert got["overview"] == apart and {"month", "km", "hub"} <= set(apart)
    plain = client.get(f"{VEHICLES}?full=1", headers=office).json()
    assert "overview" not in plain and {name: value for name, value in got.items() if name != "overview"} == plain
    # The list of cabs is every form's; the Overview's figures are the page's, by the right its own address asks.
    guard = _user(client, "guard@vm.test.com", {"ops.in_out": "sa"})
    assert client.get(f"{VEHICLES}/overview", headers=guard).status_code == 403
    theirs = client.get(f"{VEHICLES}?full=1&overview=1", headers=guard)
    assert theirs.status_code == 200 and theirs.json()["overview"] is None and len(theirs.json()["rows"]) == 2
    upkeep = _user(client, "upkeep@vm.test.com", {"maint.master": "s"})
    assert client.get(f"{VEHICLES}?full=1&overview=1", headers=upkeep).json()["overview"] is not None


# ---- the page: nothing is read on opening but the master shown ----

def test_opening_the_masters_page_reads_the_master_shown_and_no_other():
    page, rates = _read("index.html"), _read("eee_rates.js")
    opened = re.search(r'^\s*if \(tabId === "eee-rates"\)(.*)$', page, re.M).group(1)
    assert opened.strip().startswith("mstRights();") and not re.search(r"\w+(Load|Init)\(", opened), "the page itself reads nothing"
    assert "mstShow(" not in _function(rates, "mstRights"), "and shows no master of its own choosing: whoever opens it names one"
    loads = dict(re.findall(r"(\w+): \(\) => (\w+)\(\)", re.search(r"const MST_LOADS = \{(.*?)\};", rates, re.S).group(1)))
    assert set(loads) == set(re.findall(r'data-mst="(\w+)"', page)) and len(loads) == 11, "every master of the page reads itself, and only by its own loader"
    assert len(set(loads.values())) == 11
    everything = "".join(path.read_text(encoding="utf-8") for path in sorted(STATIC.glob("*.js")))
    for loader in loads.values():
        assert re.search(rf"^(async )?function {loader}\(", everything, re.M), loader
    assert _function(rates, "mstShow").rstrip().endswith("MST_LOADS[which]();\n}")
    # Whoever opens the pane names the master: the shell for a master of its own, switchTab for Maintenance's.
    assert 'open: () => { switchTab("eee-rates"); mstShow(seg); }' in _read("shell.js") and 'if (maintPage === "master") mstShow("vehicles");' in page
    assert everything.count('switchTab("eee-rates"') == 1 and 'switchTab("eee-rates"' not in page


def test_a_master_is_one_request():
    """Its figures and the vehicle master's Overview ride on the master's own read; nothing asks for them apart."""
    rates, vehicles = _read("eee_rates.js"), _read("eee_vehicles.js")
    read = _function(rates, "mstRead")
    assert read.count("await api(") == 1 and 'figures=1`' in read and "mstDashTake(data.figures)" in read
    for name, code in (("vmLoad", vehicles), ("dmLoad", _read("eee_driver_master.js")), ("amLoad", _read("eee_attendance_master.js"))):
        body = _function(code, name)
        assert body.count("api(") == 1, name
        assert not re.search(r'Message\(""\)|appSay\(""\)|\? "[^"]*" \+ [\w.]+ : ""\)', body), f"{name}: a read that worked clears nobody's message"
    assert "?full=1&overview=1" in _function(vehicles, "vmLoad") and "ov: data.overview || null" in vehicles
    everything = "".join(path.read_text(encoding="utf-8") for path in sorted(STATIC.glob("*.js"))) + _read("index.html")
    assert "masters/summary" not in everything and "/overview`" not in everything and "mstDashLoad" not in everything


TAKE = """
let boxes = {}, drawn = {}, wired = 0, profile = { value: "pwc", addEventListener: () => { wired += 1; } };
const $ = sel => (sel === "#cmProfile" ? profile : null), document = { getElementById: id => boxes[id] || null };
const eeeCan = () => true, hrMoney = n => "Rs " + n, dcDayText = day => day, pgCards = (sel, cards) => { drawn[sel] = cards.map(card => [card.label, card.value]); };
let dropped = 0; const misLookupsDrop = () => { dropped += 1; };
"""


@needs_node
def test_the_figures_of_one_master_are_laid_over_what_is_kept_of_the_others():
    script = TAKE + _read("eee_masters.js") + """
const card = (client, trips) => ({ client, trips, closed: trips, fare: trips * 100, avg: 100, avg_kms: 12, types: {}, updated_at: null, updated_by: null });
const month = { month: "2026-12", from: "2026-12-01", to: "2026-12-25" };
boxes = { rcDash: {}, eyDash: {}, cmDash: {}, ccDash: {} };
mstDashTake(undefined);                                      // an account that may not see them: nothing is drawn, nothing breaks
const none = [_mstDash.body, Object.keys(drawn)];
mstDashTake({ cost_centres: { count: 3, cabs: 5, with: 3, without: ["A", "B"], not_in_master: 0, updated_at: null, updated_by: null } });   // the first master opened need not be a rate card
const first = Object.keys(drawn);
mstDashTake({ ...month, cards: { pwc: card("PWC", 7) } });
mstDashTake({ ...month, cards: { ey: card("EY", 2) } });
mstDashTake({ entities: { pwc: { entities: 4, local: 1, other: 3 }, ey: { entities: 9, local: 2, other: 7 } } });
const all = JSON.parse(JSON.stringify(drawn));
profile.value = "ey"; mstDashRender();                       // the other client's counts are here already
const other = drawn["#cmDash"][0];
mstDashTake({ ...month, cards: { pwc: card("PWC", 8) } });    // read again: the newer figure, the others kept
mstDashSaved("pwc", { updated_at: "2026-12-25T10:00:00Z", updated_by: "a@b.c" });
process.stdout.write(JSON.stringify({ none, first, all, other, pwc: drawn["#rcDash"], ey: drawn["#eyDash"][0], kept: Object.keys(_mstDash.body.cards).sort(), wired, dropped }));
"""
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    got = json.loads(done.stdout)
    assert got["none"] == [None, []] and got["first"] == ["#ccDash"]
    assert got["all"]["#rcDash"][0] == ["PWC trips in December 2026", 7] and got["all"]["#eyDash"][0] == ["EY trips in December 2026", 2]
    assert got["all"]["#cmDash"][0] == ["PWC entities", 4] and got["all"]["#ccDash"][0] == ["Cost centres", 3]
    assert got["other"] == ["EY entities", 9]
    assert got["pwc"][0] == ["PWC trips in December 2026", 8] and got["pwc"][3] == ["Rates last changed", "2026-12-25"] and got["ey"] == ["EY trips in December 2026", 2]
    assert got["kept"] == ["ey", "pwc"] and got["wired"] == 1 and got["dropped"] == 1, "a card saved lets the trip form's lists go"


# ---- the lists behind the trip form are kept, and let go when a master is saved ----

@needs_node
def test_the_trip_forms_lists_are_kept_ten_minutes_and_let_go_when_a_master_is_saved():
    mis = _read("eee_mis.js")
    kept = re.search(r"^const MIS_LOOKUPS_KEEP_MS = .*$", mis, re.M).group(0)
    script = "let _mis = { lookups: null };\n" + kept + "\n" + _function(mis, "misLookupsFresh") + "\n" + _function(mis, "misLookupsDrop") + """
const real = Date.now; let now = 1_000_000_000; Date.now = () => now;
const out = [misLookupsFresh()];                       // never read
_mis.lookups = { drivers: [] }; _mis.lookupsAt = now;
out.push(misLookupsFresh());                           // just read
now += 9 * 60 * 1000 + 59 * 1000; out.push(misLookupsFresh());
now += 2 * 1000; out.push(misLookupsFresh());          // ten minutes and a second
_mis.lookupsAt = now; misLookupsDrop(); out.push(misLookupsFresh(), !!_mis.lookups);   // a master saved: read again, and what is here still serves meanwhile
process.stdout.write(JSON.stringify([out, MIS_LOOKUPS_KEEP_MS]));
"""
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.loads(done.stdout) == [[False, True, True, False, False, True], 600000]
    assert "if (!misLookupsFresh()) await misLoadLookups();" in _function(mis, "misInit")
    assert "_mis.lookupsAt = Date.now();" in _function(mis, "misLoadLookups")
    # Every save of a master the trip form reads lets them go: the six rate cards, the cabs, the drivers.
    assert "misLookupsDrop();" in _function(_read("eee_masters.js"), "mstDashSaved")
    saves = {"eee_rates.js": 2, "eee_mis.js": 1, "eee_capgemini.js": 1, "eee_dalmia.js": 1, "eee_decathlon.js": 1}
    for name, count in saves.items():
        assert _read(name).count("mstDashSaved(") == count, name
    assert "misLookupsDrop();" in _function(_read("eee_vehicles.js"), "vmSaved")
    drivers = _read("eee_driver_master.js")
    assert "misLookupsDrop();" in _function(drivers, "dmSaveRow") and "misLookupsDrop();" in _function(drivers, "dmSync")


def test_no_query_groups_by_an_expression_it_builds_a_second_time():
    """26 Dec 2026: ``group_by(Trip.company_name, field("trip_type"))`` beside ``query(..., field("trip_type"), ...)`` is two
    expressions with parameters of their own. SQLite groups by them; Postgres answers that the column "must appear in the
    GROUP BY clause", and the rate cards' figures had never shown on live. A query names what it groups by once (a
    variable, or a label by its name) and uses that name: nothing is built inside ``group_by(...)``."""
    built = [f"{path.name}:{at}: {line.strip()[:120]}"
             for folder in ("app/services", "app/api") for path in sorted(Path(folder).glob("*.py"))
             for at, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
             if re.search(r"\bgroup_by\([^)]*\(", line)]
    assert built == []
