"""One driver's and one cab's dashboard as it is drawn, on the Overview of the two masters (25 Dec 2026).

eee_about_cards.js makes every tile, box and card from what was read and touches no element, so it runs here in Node, on
replies the server itself made (their figures are test_eee_taxi_about.py's). What matters: a tile says the thing in words, a
figure links only to a page its reader may open, the salary's lines add up to the sheet's own Net pay, a part that could not
be read says so and takes nothing else with it, and nothing is asked of the server until somebody is picked."""
import json
import re
import shutil
import subprocess
from datetime import date, datetime, time
from pathlib import Path

import pytest

from app.database import SessionLocal
from app.models import (EeeTaxiAssetDoc, EeeTaxiAssetItem, EeeTaxiAssetLine, EeeTaxiChallan, EeeTaxiDriverDoc, EeeTaxiGateEntry, EeeTaxiJobCard,
                        EeeTaxiMaintRequest, EeeTaxiVehicleDoc)
from app.services.eee_taxi_driver_entries import now_ist
from tests.test_eee_taxi_about import (API, CAB, ONE, OTHER, TWO, _add, _cab, _driver, _entry, _get, _months, _paid, _trip, _truein_answers, _user,  # noqa: F401
                                       boss, client)
from tests.test_salary_cards import _sheet

STATIC = Path(__file__).parent.parent / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")
FILES = ("util.js", "pg.js", "pg_band.js", "eee_hr_filter.js", "shell.js", "eee_faces.js", "eee_hr.js", "eee_vehicles.js", "eee_driver_master.js",
         "eee_business_data.js", "eee_business.js", "eee_about_cards.js", "eee_about.js")
# What the page's own script gives these files, and what a tile, a box or a card says once its tags are off.
PREFIX = """
let $ = () => null, $$ = () => [], currentUser = null, _navAddress = "#eee-rates/drivers", _navPopping = false, _maintPage = "";
const misIstToday = () => istToday(), matchMedia = () => ({ matches: false }), scrollTo = () => {};
"""
VIEW = """
let allowed = () => true;
for (const one of shellPages()) one.can = () => allowed(one.id);
// The view as abView itself makes it, once the replies are in.
const seen = (kind, who, main, more = {}) => {
  const one = _ab[kind] = { ...abNobody(), who, month: main.month.month, now: main.month.month, shown: main.month };
  one.parts.set("main", { data: main });
  if (more.pay) one.parts.set(`pay:${one.shown.month}`, more.pay);
  return abView(kind, { clientWidth: 1200 }, main);
};
const text = html => html.replace(/<svg[\\s\\S]*?<\\/svg>/g, "").replace(/<[^>]+>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/\\s+/g, " ").trim();
const page = html => (/data-page="([^"]*)"/.exec(html) || [])[1] || (/data-fn="([^"]*)"/.exec(html) || [])[1] || "";
// [label, figure, words under it, tone of the figure, the page or the function it opens]
const tile = html => (!html ? null : [/>([^<]*)<\\/span>/.exec(html)[1], text(/<b[^>]*>([^<]*)<\\/b>/.exec(html)[1]), text(/<small>([^<]*)<\\/small>/.exec(html)[1]),
  (/<b class="([^"]*)"/.exec(html) || [])[1] || "", page(html)]);
const boxes = html => html.split(/(?=<(?:a|div) class="bz-kpi )/).filter(Boolean).map(one => [/<span>([^<]*)<\\/span>/.exec(one)[1], text(/<b>([^<]*)<\\/b>/.exec(one)[1]),
  text(/<div>([\\s\\S]*?)<\\/div>/.exec(one)[1]), /class="bz-kpi ([^"]*)"/.exec(one)[1].trim(), page(one)]);
// [width of twelve, title, line under it, the pages it links to, everything it says]
const cards = html => html.split(/(?=<section )/).filter(Boolean).map(one => [Number(/bz-w(\\d+)/.exec(one)[1]), text(/<h3>([^<]*)<\\/h3>/.exec(one)[1]), text(/<p>([^<]*)<\\/p>/.exec(one)[1]),
  [...one.matchAll(/data-page="([^"]*)"/g)].map(found => found[1]).join(" "), text(one.slice(one.indexOf("</div>", one.indexOf("bz-head")) + 6))]);
const odd = html => html.match(/undefined|NaN|Infinity|\\[object|>null</g) || [];
"""


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _node(body):
    script = "\n".join([PREFIX, *map(_read, FILES), VIEW, body])
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout)


# ---- words ----

@needs_node
def test_the_words_for_money_days_and_the_width_of_the_cards():
    got = _node("""
process.stdout.write(JSON.stringify({
  short: [0, 650, 1499, 61234, 99499, 99500, 123456, -5].map(abShort), axis: [0, 500, 2500, 10000, 100000, 120000].map(abAxis),
  span: [abSpan("2026-12-01", "2026-12-25"), abSpan("2026-12-07", "2027-01-06"), abSpan("2026-12-25", "2026-12-25"), abSpan("", "2026-12-25")],
  day: [abDay("2026-12-24"), abDay("2025-12-24", "2026-12-25"), abDay("2026-12-24", "2026-12-25"), abDayYear("2026-12-24"), abDay("soon")],
  ordinal: [1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 101, 111].map(abOrdinal), off: [abDaysOff(1), abDaysOff(2.5)], widths: [1, 2, 3, 4, 5, 6, 7].map(abWidths),
}));
""")
    assert got["short"] == ["–", "₹650", "₹1k", "₹61k", "₹99k", "₹1.0L", "₹1.2L", "-₹5"]
    assert got["axis"] == ["₹0", "₹500", "₹2.5k", "₹10k", "₹1L", "₹1.2L"]
    assert got["span"] == ["1 to 25 December", "7 December to 6 January", "25 December", ""]
    assert got["day"] == ["24 December", "24 December 2025", "24 December", "24 December 2026", ""]
    assert got["ordinal"] == ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "23rd", "101st", "111th"]
    assert got["off"] == ["1 day off the road", "2.5 days off the road"]
    assert got["widths"] == [[12], [6, 6], [4, 4, 4], [6, 6, 6, 6], [4, 4, 4, 6, 6], [4, 4, 4, 4, 4, 4], [4, 4, 4, 6, 6, 6, 6]], "three a row, and none left narrow"


# ---- what stands now: a tile a question ----

HAND = """
const view = (kind, now, more = {}) => ({ kind, whose: kind === "cab" ? { cab: "HR55AX1234" } : { driver: "EEED/VK/0245", name: "ONE" }, row: kind === "cab" ? { vehicle_no: "HR55AX1234" } : null,
  live: null, seen: "", licence: null, papers: null, copies: null, main: { now }, can: () => true, today: "2026-12-25", clock: "12:00", ...more });
const none = { punch: {}, duties: { n: 0, open: 0, pickups: [] }, rental: false, with: null };
"""


@needs_node
def test_what_a_drivers_tiles_say():
    got = _node(HAND + """
const duty = (punch, duties, more) => tile(abDutyTile(view("driver", { ...none, punch, duties: duties || none.duties }, more)));
const cab = (found, more, rental = false) => tile(abCabNowTile(view("driver", { ...none, with: found, rental }, more)));
const zero = { mmt: 0, uber: 0, rapido: 0, other: 0 }, cash = (found, rental = false) => tile(abCashTile(view("driver", { ...none, cash: found, rental })));
const entries = { n: 3, debit: 0, credit: 0, recoverable: 0, debited: 0, rows: [] };
const challans = { n: 2, amount: 2500, unpaid: 1, unpaid_amount: 500, left: 2, left_amount: 2500, to_debit: 1, to_debit_amount: 2000, rows: [] };
const owed = (a, b, more, rental = false) => tile(abOwedTile(view("driver", { ...none, entries: a, challans: b, rental }, more)));
const ok = { state: "ok", iso: "2029-06-30", label: "Valid" }, due = { state: "due", iso: "2027-01-06", label: "12 days left" }, gone = { state: "expired", iso: "2026-11-30", label: "Expired" };
const papers = (found, licence, more) => tile(abPapersTile(view("driver", { ...none, papers: found }, { licence, ...more })));
const jobs = found => tile(abJobsTile(view("driver", { ...none, jobs: { n: 0, open: 0, first_open: null, last_closed: "", waiting: 0, ...found } })));
process.stdout.write(JSON.stringify({
  duty: [duty({ in: "08:02" }, { n: 3, open: 2, pickups: ["09:30", "14:15", "18:00"] }), duty({ in: "08:02", out: "19:40" }, { n: 3, open: 0, pickups: [] }), duty({}, { n: 1, open: 1, pickups: ["16:00"] }),
    duty(null), duty({ in: "08:02" }, null, { row: { status: "Deactive", last_working_day: "30/11/2026" } }), duty({ in: "08:02" }, null, { can: () => false })],
  cab: [cab({ cab: "HR55AX1234", why: "trip" }), cab({ cab: "HR55AX1234", why: "rent" }), cab(null), cab(null, {}, true), cab(null, { can: () => false }), cab({ cab: "HR55AX1234", why: "trip" }, { can: page => page === "mis.trips" })],
  cash: [cash({ ...zero, mmt: 1200, uber: -200 }), cash({ ...zero, uber: -80 }), cash({ ...zero, mmt: 50, rapido: -50 }), cash(zero), cash(zero, true), cash({ failed: true }), cash(undefined)],
  owed: [owed({ ...entries, debit: 500, credit: 200 }, challans), owed(undefined, challans), owed(entries, { ...challans, to_debit: 0, to_debit_amount: 0 }),
    owed({ ...entries, debit: 100, recoverable: 900 }, challans, {}, true), owed({ ...entries, debit: 100 }, challans, { row: { status: "Deactive" } }), owed({ failed: true }, { failed: true }), owed(undefined, undefined),
    owed({ ...entries, debit: 700, rows: [{ status: "open", type: "Debit", page: "maint.debit" }] }, undefined)],
  papers: [papers({ n: 7, missing: [] }, ok), papers({ n: 7, missing: [] }, due), papers({ n: 7, missing: [] }, gone), papers({ n: 4, missing: ["Aadhaar card, front", "PAN card", "Bank proof"] }, ok),
    papers(undefined, ok), papers(undefined, gone), papers(undefined, null), papers({ n: 7, missing: [] }, ok, { can: () => false })],
  jobs: [jobs({ n: 3, open: 1, first_open: { number: "JC-2026-0007", complaint: "Brake noise" } }), jobs({ n: 2, waiting: 1 }), jobs({ n: 2, last_closed: "2026-12-03" }), jobs({}), jobs({ failed: true })],
}));
""")
    assert got["duty"] == [
        ["Duty today", "In since 08:02", "3 trips, the next at 14:15", "ok", "hr.attendance"], ["Duty today", "Out 19:40", "3 trips, all closed", "", "hr.attendance"],
        ["Duty today", "Not in today", "1 trip, the next at 16:00", "", "hr.attendance"], ["Duty today", "Truein not read", "no trip today", "", "hr.attendance"],
        ["Duty today", "Deactive", "the last day was 30/11/2026", "", "hr.attendance"], ["Duty today", "In since 08:02", "no trip today", "ok", ""]]
    assert got["cab"] == [
        ["Cab now", "HR55AX1234", "on today's trips", "", "masters.vehicles"], ["Cab now", "HR55AX1234", "on daily rent", "", "masters.vehicles"],
        ["Cab now", "None", "no trip today, not out of the hub", "", ""], ["Cab now", "None", "no cab on rent", "", ""],
        None,   # "none" is said only to whoever sees a page that would tell
        ["Cab now", "HR55AX1234", "on today's trips", "", ""]]   # and the cab's own dashboard is for whoever may open its master
    assert got["cash"] == [
        ["Cash not handed in", "₹1,000", "MMT ₹1,200 · Uber -₹200", "bad", "ops.cash_pending"],
        ["Cash not handed in", "Nothing", "₹80 handed in beyond the cash of the rides", "", "ops.cash_pending"],
        ["Cash not handed in", "Nothing in all", "MMT ₹50 · Rapido -₹50", "", "ops.cash_pending"], ["Cash not handed in", "Nothing", "all handed in", "", "ops.cash_pending"],
        ["Cash not handed in", "Pays rent", "a Daily Rental driver hands in no cash of rides", "", "ops.cash_pending"],
        ["Cash not handed in", "Not read", "the page itself still opens", "", "ops.cash_pending"], None]
    # A driver with no pay from us (Daily Rental, or one who has left) has nothing it can come off: it is to recover.
    assert got["owed"] == [
        ["To come off the salary", "₹2,500", "debit ₹500 · challan ₹2,000 · a credit of ₹200 to come", "bad", "ops.debit_credit"],
        ["To come off the salary", "₹2,000", "challan ₹2,000", "bad", "maint.challan"], ["To come off the salary", "Nothing", "no debit or challan waiting", "", "ops.debit_credit"],
        ["To recover", "₹3,500", "debit ₹1,000 · challan ₹2,500", "bad", "ops.debit_credit"], ["To recover", "₹2,600", "debit ₹100 · challan ₹2,500", "bad", "ops.debit_credit"],
        ["To come off the salary", "Not read", "the debits and the challans could not be read", "", "ops.debit_credit"], None,
        ["To come off the salary", "₹700", "debit ₹700", "bad", "maint.debit"]]   # the page of the first debit still waiting
    assert got["papers"] == [
        ["Documents", "Complete", "licence to 2029", "ok", "hr.hiring"], ["Documents", "Licence: 12 days left", "the hiring documents are complete", "warn", "hr.hiring"],
        ["Documents", "Licence expired", "the hiring documents are complete", "bad", "hr.hiring"],
        ["Documents", "3 missing", "Aadhaar card, front; PAN card and 1 more · licence to 2029", "warn", "hr.hiring"],
        ["Driving licence", "Valid", "valid to 30 June 2029", "ok", ""], ["Driving licence", "Expired", "ran out on 30 November 2026", "bad", ""], None,
        ["Documents", "Complete", "licence to 2029", "ok", ""]]
    assert got["jobs"] == [
        ["Job cards", "1 open", "JC-2026-0007, Brake noise", "warn", "maint.jobs"], ["Job cards", "1 issue to decide", "2 job cards, all closed", "warn", "maint.jobs"],
        ["Job cards", "None open", "the last closed 3 December", "ok", "maint.jobs"], ["Job cards", "None open", "no job card so far", "", "maint.jobs"],
        ["Job cards", "Not read", "the page itself still opens", "", "maint.jobs"]]


@needs_node
def test_what_a_cabs_tiles_say():
    """ "In order" is said of its documents only when every date is typed and good: one nobody typed may have run out long ago."""
    got = _node(HAND + """
const where = (live, more) => tile(abWhereTile(view("cab", none, { live, ...more })));
const driver = (found, more) => tile(abDriverNowTile(view("cab", { with: found }, more)));
const charge = live => tile(abChargeTile(view("cab", none, { live })));
const ok = (name, iso) => ({ name, state: "ok", iso, label: "Valid" }), gone = (name, iso) => ({ name, state: "expired", iso, label: "Expired" }),
  due = (name, iso, label) => ({ name, state: "due", iso, label }), undated = name => ({ name, state: "none", iso: "", label: "No date" });
const papers = list => tile(abCabPapersTile(view("cab", none, { papers: list })));
const challans = found => tile(abCabChallansTile(view("cab", { with: null, challans: found })));
process.stdout.write(JSON.stringify({
  where: [where({ status: "moving", speed: 42.4, place: "Cyber City, Gurugram" }), where({ status: "parked" }, { seen: "1 h ago" }), where({ status: "no_signal", place: "Mahipalpur" }, { seen: "2 days ago" }),
    where({ status: "no_signal" }), where(null), where(null, { row: null })],
  driver: [driver({ driver_id: "EEED/VK/0245", driver_name: "ONE", why: "trip" }), driver({ driver_id: "", driver_name: "HIRED MAN", why: "trip" }), driver(null),
    driver({ driver_id: "EEED/VK/0245", driver_name: "ONE", why: "trip" }, { can: page => page !== "masters.drivers" })],
  charge: [charge({ soc: 72, dte: 160, km_today: 84 }), charge({ soc: 15, dte: 30 }), charge({ soc: 15, charging: true }), charge({})],
  papers: [papers([ok("Insurance", "2027-06-03"), ok("Fitness", "2027-03-04"), ok("Road tax", "2028-06-05"), ok("Pollution", "2027-06-06")]),
    papers([ok("Insurance", "2027-06-03"), ok("Fitness", "2027-03-04"), ok("Road tax", "2028-06-05"), undated("Pollution")]),
    papers([gone("Insurance", "2026-01-03"), ok("Fitness", "2027-03-04"), due("Road tax", "2026-12-30", "5 days left"), undated("Pollution")]),
    papers([ok("Insurance", "2027-06-03"), due("Fitness", "2026-12-30", "5 days left"), ok("Road tax", "2028-06-05"), undated("Pollution")]),
    papers([undated("Insurance"), undated("Fitness"), undated("Road tax"), undated("Pollution")]), papers(null)],
  challans: [challans({ n: 3, unpaid: 2, unpaid_amount: 1500 }), challans({ n: 3, unpaid: 0, unpaid_amount: 0 }), challans({ n: 0, unpaid: 0 }), challans(undefined)],
}));
""")
    assert got["where"] == [
        ["Where it is", "On the road", "42 km/h, near Cyber City, Gurugram", "ok", "ops.fleet"], ["Where it is", "Parked", "seen 1 h ago", "", "ops.fleet"],
        ["Where it is", "No signal", "near Mahipalpur, seen 2 days ago", "bad", "ops.fleet"], ["Where it is", "No signal", "the tracker has not reported yet", "bad", "ops.fleet"],
        ["Where it is", "No tracker", "nothing has come from the tracker yet", "", "ops.fleet"], None]
    assert got["driver"] == [
        ["Driver now", "ONE", "on today's trips", "", "masters.drivers"], ["Driver now", "HIRED MAN", "on today's trips", "", ""],   # a hired man is in no master
        ["Driver now", "Nobody", "no trip today, not out of the hub", "", ""], ["Driver now", "ONE", "on today's trips", "", ""]]
    assert got["charge"] == [["Charge", "72%", "160 km left · 84 km run today", "", "ops.fleet"], ["Charge", "15%", "30 km left", "bad", "ops.fleet"],
                             ["Charge", "15%, charging", "", "", "ops.fleet"], ["Charge", "–", "no reading from the tracker", "", "ops.fleet"]]
    assert got["papers"] == [
        ["Documents", "In order", "the next is Fitness, 4 March 2027", "ok", "vmPapers"], ["Documents", "None expired", "no date for Pollution", "", "vmPapers"],
        ["Documents", "Insurance expired", "on 3 January 2026", "bad", "vmPapers"], ["Documents", "Fitness: 5 days left", "on 30 December 2026", "warn", "vmPapers"],
        ["Documents", "No dates typed", "nobody has typed their validity in", "", "vmPapers"], None]
    assert got["challans"] == [["Challans not paid", "₹1,500", "2 challans", "bad", "maint.challan"], ["Challans not paid", "None", "all 3 paid", "ok", "maint.challan"],
                               ["Challans not paid", "None", "no challan on it", "", "maint.challan"], None]


# ---- a whole dashboard, from what the server sends ----

def _a_drivers_month(monkeypatch):
    """A month with something on every page: trips for two clients, Uber and Rapido, a run to the workshop, a debit, a credit,
    two challans, cash handed in, kit, a job card open and one closed, hiring documents and the gate's word."""
    _truein_answers(monkeypatch)
    today, first, before, _ = _months()
    this = today.isoformat()[:7]
    _add(_trip(today, total_kms="20", pickup_time="09:00", drop_time="10:30"), _trip(first, "EY", fare="1200", total_kms="35"), _trip(today, company="Maintenance", fare="300"),
         _trip(today, "Uber", fare="500", cab="", no_of_trips="6", driver_hours="5"), _trip(today, "Rapido", fare="250", no_of_trips="3", driver_hours="2"),
         _trip(today, driver=TWO, fare="9998", cab=OTHER), _trip(before, fare="5000"), _trip(before, "Uber", fare="900", cab="", no_of_trips="4", driver_hours="3"),
         _entry(ONE, 200), _entry(ONE, 150, kind="Credit", reason="Refund"), _entry(ONE, 900, section="maintenance", reason="Accident/Incident", debit_month=this),
         EeeTaxiChallan(challan_no="A1", vehicle_no=CAB, driver_id=ONE, amount=500, created_by="t", paid=False, offence_at=datetime.combine(today, time(9)), debit_month=this, offence="Red light"),
         EeeTaxiChallan(challan_no="A6", vehicle_no=CAB, driver_id=ONE, amount=250, created_by="t", paid=False, offence="No parking"),
         _paid(today, ONE, mmt_cash=500, mmt_online=100, parking_toll=40),
         EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="photo", proof_type="image/jpeg", created_by="t"), EeeTaxiDriverDoc(driver_key="EEEDVK8001", kind="pan", proof_type="application/pdf", created_by="t"),
         EeeTaxiVehicleDoc(vehicle_no=CAB, kind="rc"),
         EeeTaxiJobCard(number="JC-2026-0001", vehicle_no=CAB, driver_id=ONE, status="closed", opened_at=datetime(2026, 3, 1), closed_at=datetime(2026, 3, 3), cost_total=2400, complaint="Brake pads"),
         EeeTaxiJobCard(number="JC-2026-0002", vehicle_no=CAB, driver_id=ONE, status="workshop", complaint="AC not cooling"),
         EeeTaxiMaintRequest(vehicle_no=CAB, complaint="Brakes", status="pending", driver_id=ONE),
         EeeTaxiGateEntry(vehicle_no=CAB, driver_key="a1", driver_id=ONE, driver_name="ABOUT ONE", status="out", out_at=now_ist()))
    with SessionLocal() as db:
        shirt = EeeTaxiAssetItem(name="Shirt", category="Uniform")
        issue = EeeTaxiAssetDoc(kind="issue", doc_date=date(2026, 6, 2), driver_id=ONE, driver_name="x", created_by="t")
        db.add_all([shirt, issue])
        db.flush()
        db.add(EeeTaxiAssetLine(doc_id=issue.id, item_id=shirt.id, quantity=2, amount=1660))
        db.commit()
    return today, this


def _masters(client, headers):
    return {"drivers": client.get(f"{API}/drivers", headers=headers).json(), "cabs": client.get(f"{API}/vehicles?full=1", headers=headers).json()}


DRAW = """
Object.assign(_dm, { rows: data.drivers.rows, photos: data.drivers.photos || {} });
Object.assign(_vm, { rows: data.cabs.rows, live: data.cabs.live || {}, docs: data.cabs.docs || {}, kinds: data.cabs.kinds || [] });
const v = seen("driver", { driver: ONE, name: "ABOUT ONE" }, data.driver, data.pay ? { pay: { data: data.pay } } : {});
const drawn = { tiles: [abDutyTile, abCabNowTile, abCashTile, abOwedTile, abPapersTile, abJobsTile].map(fn => tile(fn(v))), hero: text(abHero(v)), heroPage: page(abHero(v)),
  head: text(abMonthHead(v.month)), boxes: boxes(abDriverBoxes(v)), cards: cards(abDriverCards(v)), who: text(abWhoHtml("driver", v)) };
let all = abNowHtml(v) + abMonthHtml(v) + abStrip(v) + abWhoHtml("driver", v) + abAllHtml("driver") + abAllHtml("cab");
"""


@needs_node
def test_a_drivers_dashboard_drawn_from_what_the_server_sends(client, boss, monkeypatch):
    today, this = _a_drivers_month(monkeypatch)
    data = {"driver": _driver(client, boss), "pay": _get(client, boss, "driver/attendance", id=ONE, month=this).json(), **_masters(client, boss)}
    got = _node(f"const data = {json.dumps(data)}, ONE = {json.dumps(ONE)};" + DRAW + """
const strip = abStrip(v), collection = /data-page="ops.cash_collection" data-who="([^"]*)"/.exec(all)[1].replace(/&quot;/g, '"');
process.stdout.write(JSON.stringify({ ...drawn, odd: odd(all), pages: [...new Set([...all.matchAll(/data-page="([^"]*)"/g)].map(found => found[1]))].filter(id => !shellPage(id)),
  months: (strip.match(/class="bz-month[ "]/g) || []).length, lit: (strip.match(/aria-pressed="true"/g) || []).length, running: (strip.match(/class="bz-month[^"]* run"/g) || []).length,
  net: fmtMoney(data.pay.salary.row.net_pay), collection: JSON.parse(collection), bare: (all.match(/<a (?![^>]*data-page=)/g) || []).length }));
""")
    assert got["odd"] == [] and got["pages"] == [] and got["bare"] == 0, "every link is to a page of the app, and nothing reads undefined"
    tiles = got["tiles"]
    assert [(one[0], one[4]) for one in tiles] == [("Duty today", "hr.attendance"), ("Cab now", "masters.vehicles"), ("Cash not handed in", "ops.cash_pending"),
                                                   ("To come off the salary", "ops.debit_credit"), ("Documents", "hr.hiring"), ("Job cards", "maint.jobs")]
    assert tiles[1][1] == CAB and tiles[1][2].startswith("out of the hub since ")
    assert tiles[2][1:4] == ["Nothing", "₹640 handed in beyond the cash of the rides", ""]
    assert tiles[3][1:4] == ["₹1,600", "debit ₹1,100 · challan ₹500 · a credit of ₹150 to come", "bad"]
    assert tiles[4][1:4] == ["5 missing", "Aadhaar card, front; Driving licence, front and 3 more · no licence date", "warn"]
    assert tiles[5][1:4] == ["1 open", "JC-2026-0002, AC not cooling", "warn"]
    assert got["who"] == "AO You are seeing ABOUT ONE EEED/VK/8001 · Active · ETS · 12 hours · with us since January 2024 Details"
    # The month: the headline against the same days of the month before, then the eight boxes.
    assert got["hero"].startswith("Revenue ₹3,050 ▼ 48% −₹2,850 on ₹5,900") and got["heroPage"] == "mis.revenue" and " so far " in got["head"]
    assert [(box[0], box[4]) for box in got["boxes"]] == [("Place in the team", ""), ("Trips", "mis.trips"), ("Km", ""), ("Days worked", "mis.revenue"), ("Earned an hour", "mis.revenue"),
                                                          ("Hours on trips", "mis.revenue"), ("Challans", "maint.challan"), ("Debits and credits", "")]
    assert got["boxes"][0][1:3] == ["2nd", "of 2 drivers · an average driver earned ₹6,524"]
    assert got["boxes"][1][1] == "12" and got["boxes"][1][2].endswith("3 not closed yet · 9 of them Uber and Rapido rides")
    assert got["boxes"][6][1:4] == ["1", "₹500, not debited yet", "poor"] and got["boxes"][7][1:3] == ["₹1,100", "and a credit of ₹150"]
    assert [(card[0], card[1], card[3]) for card in got["cards"]] == [
        (7, "Revenue, day by day", "mis.trips"), (5, "Who they drove for", "mis.trips"), (4, "Attendance", "hr.attendance"), (4, "Salary so far", "hr.salary"),
        (4, "Cash", "ops.cash_pending ops.cash_collection"), (4, "Debits and credits", "ops.debit_credit"), (4, "Challans", "maint.challan"), (4, "Cabs and kit", "ops.uniform_kit")]
    said = {card[1]: card[4] for card in got["cards"]}
    assert got["cards"][1][2] == "By client, Uber and Rapido among them"
    assert "EY 1 trip ₹1,200 39% PWC 1 trip ₹800 26% Uber 6 rides ₹500 16% Runs to the workshop 1 trip ₹300 10% Rapido 3 rides ₹250 8%" in said["Who they drove for"]
    pay = data["pay"]["attendance"]
    assert got["cards"][2][2].startswith(f"Present {pay['present']} of the {pay['days_to_work']} days to work")
    assert "Debit − ₹200 Challan debit − ₹500 Maintenance debit − ₹900 Cash pending, MMT + ₹640 Credit + ₹150 Net pay" in said["Salary so far"] and f" {got['net']}" in said["Salary so far"]
    assert "MMT ₹0 ₹640 -₹640" in said["Cash"] and said["Cash"].endswith("· Cash Collection ›")
    assert got["collection"] == {"driver": ONE, "name": "ABOUT ONE", "month": this}, "the last visit to the counter opens in its own month"
    assert "Penalty debit ₹200 Not debited" in said["Debits and credits"] and "Refund credit ₹150 Not credited" in said["Debits and credits"]
    assert said["Challans"].endswith("1 challan with no debit month yet, so no salary takes it")
    assert said["Cabs and kit"].endswith(f"{CAB} {'2 days' if today.day > 1 else '1 day'} Shirt 2 pieces Kit last given 2 Jun 2026")
    assert (got["months"], got["lit"], got["running"]) == (12, 1, 1)


@needs_node
def test_a_cabs_dashboard_drawn_from_what_the_server_sends(client, boss, monkeypatch):
    _a_drivers_month(monkeypatch)
    data = {"cab": _cab(client, boss), **_masters(client, boss)}
    got = _node(f"const data = {json.dumps(data)}, CAB = {json.dumps(CAB)};" + """
Object.assign(_dm, { rows: data.drivers.rows, photos: data.drivers.photos || {} });
Object.assign(_vm, { rows: data.cabs.rows, live: data.cabs.live || {}, docs: data.cabs.docs || {}, kinds: data.cabs.kinds || [] });
const c = seen("cab", { cab: CAB }, data.cab), all = abNowHtml(c) + abMonthHtml(c) + abStrip(c) + abWhoHtml("cab", c);
process.stdout.write(JSON.stringify({ tiles: [abWhereTile, abDriverNowTile, abChargeTile, abCabPapersTile, abCabChallansTile, abJobsTile].map(fn => tile(fn(c))), hero: text(abHero(c)), heroPage: page(abHero(c)),
  boxes: boxes(abCabBoxes(c)), cards: cards(abCabCards(c)), who: text(abWhoHtml("cab", c)), odd: odd(all), bare: (all.match(/<a (?![^>]*data-page=)/g) || []).length }));
""")
    assert got["odd"] == [] and got["bare"] == 0
    assert [(one[0], one[4]) for one in got["tiles"]] == [("Where it is", "ops.fleet"), ("Driver now", "masters.drivers"), ("Charge", "ops.fleet"), ("Documents", "vmPapers"),
                                                          ("Challans not paid", "maint.challan"), ("Job cards", "maint.jobs")]
    assert got["tiles"][0][1:3] == ["No signal", "the tracker has not reported yet"] and got["tiles"][1][1] == "ABOUT ONE"
    assert got["tiles"][3][1:4] == ["Insurance expired", "on 3 January 2026", "bad"] and got["tiles"][4][1:3] == ["₹750", "2 challans"]
    assert got["who"] == f"You are seeing {CAB} TIGOR-EV · AD-HOC Details"
    # The company's income: no run to the workshop, and a day on Uber names no cab.
    assert got["hero"].startswith("Revenue ₹2,250 ▼ 55% −₹2,750 on ₹5,000") and got["heroPage"] == "mis.trips"
    assert [(box[0], box[4]) for box in got["boxes"]] == [("Place in the fleet", ""), ("Trips", "mis.trips"), ("Km", ""), ("Days it ran", ""), ("Earned a km", ""), ("Drivers", ""),
                                                          ("Repairs", "maint.jobs"), ("Challans", "maint.challan")]
    assert got["boxes"][1][2].endswith("2 not closed yet · 3 of them Rapido rides"), "the rides are named by the platform they were on"
    assert got["boxes"][4][1:4] == ["₹36.4", "the fleet earns ₹36.4", "good"] and got["boxes"][5][1:3] == ["1", "mostly ABOUT ONE"]
    assert [(card[0], card[1], card[3]) for card in got["cards"]] == [
        (7, "Revenue, day by day", "mis.trips"), (5, "Who it drove for", "mis.trips"), (4, "Who drove it", "mis.trips masters.drivers"), (4, "Documents", ""),
        (4, "Challans", "maint.challan"), (12, "Repairs and spares", "maint.jobs")]
    said = {card[1]: card[4] for card in got["cards"]}
    assert said["Who it drove for"].endswith("A day on Uber names no cab, so it is in no cab's figures.") and "Runs to the workshop" not in said["Who it drove for"]
    assert got["cards"][3][2] == "1 of the 4 copies are on file" and said["Documents"].endswith("No copy of Insurance, Fitness certificate, Road tax receipt")
    assert "Red light EEED/VK/8001 ₹500 Not paid" in said["Challans"], "a challan says who was driving, by the ID when no name was kept"
    assert "AC not cooling JC-2026-0002" in said["Repairs and spares"] and "Brake pads JC-2026-0001 · 2 days off the road ₹2,400 Closed" in said["Repairs and spares"]


@needs_node
def test_whoever_may_not_open_a_page_gets_no_tile_and_no_link_to_it(client, boss, monkeypatch):
    """With the driver master alone: who the driver is and what they earned, which every office account may open in Reports."""
    _a_drivers_month(monkeypatch)
    master = _user(client, {"masters.drivers": "s"}, "master@about.test.com")
    data = {"driver": _driver(client, master), "pay": None, **_masters(client, boss)}
    got = _node(f"const data = {json.dumps(data)}, ONE = {json.dumps(ONE)};" + 'allowed = id => ["masters.drivers", "mis.revenue", "mis.day"].includes(id);' + DRAW + """
process.stdout.write(JSON.stringify({ ...drawn, odd: odd(all), pages: [...new Set([...all.matchAll(/data-page="([^"]*)"/g)].map(found => found[1]))] }));
""")
    assert got["odd"] == [] and got["pages"] == ["mis.revenue"]
    assert [one and one[0] for one in got["tiles"]] == ["Duty today", None, None, None, "Driving licence", None]
    assert [box[0] for box in got["boxes"]] == ["Place in the team", "Trips", "Km", "Days worked", "Earned an hour", "Hours on trips", "Earned a trip", "Earned a day"]
    assert [(card[0], card[1], card[3]) for card in got["cards"]] == [(7, "Revenue, day by day", ""), (5, "Who they drove for", ""), (12, "Cabs", "")]


# ---- the salary, and what could not be read ----

@needs_node
def test_the_salary_cards_lines_add_up_to_the_sheets_own_net_pay():
    """On a whole month and on part of one, where the incentives are one line and no amount: a line left out of the card, or
    one with the wrong sign, and the lines no longer make the Net pay under them."""
    whole, part = _sheet(), _sheet(end=date(2026, 11, 20), today=date(2026, 11, 20))
    got = _node(f"const sheets = {json.dumps([whole, part], default=str)};" + """
process.stdout.write(JSON.stringify(sheets.map(sheet => sheet.rows.filter(row => row.total != null).map(row => {
  const steps = abSalarySteps(row, !!sheet.full_month);
  return { id: row.truein_id, labels: steps.map(step => step.label), sum: abSum(steps.map(step => step.adds)), net: row.net_pay, lines: text(abSalaryLines(row, !!sheet.full_month)) };
}))));
""")
    assert [len(rows) for rows in got] == [3, 3] and whole["full_month"] and not part["full_month"]
    for rows in got:
        for row in rows:
            assert abs(row["sum"] - row["net"]) < 0.005, row
    first = got[0][0]
    assert first["labels"][0].startswith("Pay for ") and first["labels"][1:] == [
        "Overtime", "Attendance incentive", "Quality incentive", "Senior incentive", "Top revenue incentive", "Debit", "Maintenance debit", "Uniform and kit", "Salary advance",
        "Driver room charge", "Cash pending, MMT and Uber and Rapido", "Recoverable"]
    assert "Debit − ₹700" in first["lines"] and "Salary advance − ₹2,000" in first["lines"] and "Incentives at month end" not in first["lines"]
    assert got[0][2]["labels"] == ["Share of Trip Fare, 35%"], "a Part Time driver is paid a share and nothing else"
    running = got[1][0]
    assert "Incentives at month end" in running["lines"] and not any("incentive" in label.lower() for label in running["labels"])


@needs_node
def test_a_part_that_could_not_be_read_says_so_and_the_rest_is_drawn():
    got = _node("""
const failed = { failed: true }, trips = { now: { n: 2, rides: 0, open: 0, km: 0, km_trips: 0, km_fare: 0, hours: 0, fare: 900, days: 1, daily: [900] }, was: { n: 0, rides: 0, open: 0, km: 0, km_trips: 0, km_fare: 0, hours: 0, fare: 0, days: 0, daily: [0] },
  clients: [{ name: "PWC", fare: 900, n: 2, days: 1, platform: false }], cabs: [], drivers: [] };
const month = { month: "2026-12", from: "2026-12-01", to: "2026-12-01", was_from: "2026-11-01", was_to: "2026-11-01", running: true, trips, team: failed, challans: failed, entries: failed, cash: failed, handed_in: failed,
  tracker: failed, repairs: failed };
const main = { id: "EEED/VK/0245", known: true, year: [], month, now: { rental: false, with: null, punch: failed, duties: failed, cash: failed, entries: failed, challans: failed, papers: failed, jobs: failed, kit: failed } };
const v = seen("driver", { driver: "EEED/VK/0245", name: "ONE" }, main, { pay: { error: "Truein is not answering" } }), c = seen("cab", { cab: "HR55AX1234" }, main);
const waiting = seen("driver", { driver: "EEED/VK/0245", name: "ONE" }, main, { pay: {} });
const lost = seen("driver", { driver: "EEED/VK/0245", name: "ONE" }, { ...main, month: { ...month, trips: failed } });
const all = abNowHtml(v) + abMonthHtml(v) + abNowHtml(c) + abMonthHtml(c);
process.stdout.write(JSON.stringify({ odd: odd(all), tiles: [abDutyTile, abCashTile, abOwedTile, abPapersTile, abJobsTile].map(fn => tile(fn(v)).slice(1, 3)), boxes: boxes(abDriverBoxes(v)).map(box => box[0]),
  cabBoxes: boxes(abCabBoxes(c)).map(box => box[0]), cards: cards(abDriverCards(v)).map(card => [card[1], card[2]]), again: (abDriverCards(v).match(/data-fn="abAgain" data-args="\\[&quot;driver&quot;,true\\]"/g) || []).length,
  asking: cards(abDriverCards(waiting)).slice(2, 4).map(card => [card[1], card[2]]), lost: text(abMonthHtml(lost)) }));
""")
    assert got["odd"] == []
    assert got["tiles"] == [["Truein not read", "the trips could not be read"], ["Not read", "the page itself still opens"], ["Not read", "the debits and the challans could not be read"],
                            ["Not read", "the page itself still opens"], ["Not read", "the page itself still opens"]]
    assert got["boxes"] == ["Place in the team", "Trips", "Km", "Days worked", "Earned an hour", "Hours on trips", "Earned a trip", "Earned a day"]
    assert got["cabBoxes"] == ["Place in the fleet", "Trips", "Km", "Days it ran", "Earned a km", "Drivers", "Earned a trip", "Earned a day"]
    assert got["cards"] == [["Revenue, day by day", "A light bar is today, still running"], ["Who they drove for", "By client"], ["Attendance", "Could not be read"], ["Salary so far", "Could not be read"],
                            ["Cash", "Could not be read"], ["Debits and credits", "Could not be read"], ["Challans", "Could not be read"], ["Cabs", "The cabs they drove in these days"]]
    assert got["again"] == 2, "each of the two cards that ask Truein offers one more try, of the attendance alone"
    assert got["asking"] == [["Attendance", "Asking Truein…"], ["Salary so far", "Asking Truein…"]]
    assert got["lost"].endswith("The trips of December 2026 could not be read. Try again")


# ---- picking and reading ----

READ = """
const asked = [], said = [], steps = [];
let answers = {}, rights = ["hr.attendance", "hr.salary"], retry = null;
let api = path => { asked.push(path.replace("/api/eee-taxi/about", "")); const hit = Object.entries(answers).find(([key]) => path.includes(key));
  return hit && hit[1] instanceof Error ? Promise.reject(hit[1]) : Promise.resolve(hit ? hit[1] : {}); };
const eeeCan = id => rights.includes(id), pageAddress = (address, instead = false) => { steps.push([address, instead, _pgWanted]); _navAddress = address + pgWhoQuery(_pgWanted); };
$ = () => ({ querySelector: () => null });
pgTab = abDraw = () => {};
appSay = (words, more) => { said.push([words, more.action.label]); retry = more.action.fn; };
istToday = () => "2026-12-25";
const flush = () => new Promise(done => setTimeout(done, 0)), main = (month = "2026-12", known = true) => ({ id: "EEED/VK/0245", known, now: {}, year: [], month: { month } });
const ONE = "?id=EEED%2FVK%2F0245";
"""


@needs_node
def test_nothing_is_asked_until_one_is_picked_and_each_part_is_asked_once():
    got = _node(READ + """
(async () => {
  answers = { "/driver?": main(), "/driver/month?": { month: "2026-10" }, "/attendance?": { month: "x" }, "/cab?": main() };
  abShow("driver", null); await flush();
  const nobody = asked.splice(0);
  abPick("driver", { driver: "EEED/VK/0245", name: "ONE" }); await flush();
  const first = asked.splice(0);        // the driver master is not read yet: the pay waits for the server's word that this is one of its drivers
  abMonth("driver", "2026-10"); await flush();
  const october = asked.splice(0);
  abMonth("driver", "2026-10"); abMonth("driver", "2026-12"); abMonth("driver", "2026-10"); abMonth("driver", "2027-01"); await flush();
  const again = asked.splice(0);
  _navPopping = true; abShow("driver", { driver: "EEED/VK/0245" }); _navPopping = false; await flush();
  const back = asked.splice(0), month = _ab.driver.month;
  abAgain("driver", true); await flush();
  const pay = asked.splice(0);
  abAgain("driver"); await flush();
  const all = asked.splice(0);
  rights = [];
  abPick("driver", { driver: "EEED/VK/0300" }); await flush();
  const plain = asked.splice(0);
  abPick("cab", { cab: "HR55AX1234" }); await flush();
  const cab = asked.splice(0);
  abEveryone("driver"); await flush();
  process.stdout.write(JSON.stringify({ nobody, first, october, again, back, month, pay, all, plain, cab, after: asked, steps, who: _ab.driver.who }));
})();
""")
    one, base = "?id=EEED%2FVK%2F0245", "#eee-rates/drivers"
    assert got["nobody"] == [] and got["after"] == [] and got["who"] is None
    assert got["first"] == [f"/driver{one}", f"/driver/attendance{one}&month=2026-12"]
    assert got["october"] == [f"/driver/month{one}&month=2026-10", f"/driver/attendance{one}&month=2026-10"]
    assert got["again"] == [], "a month read once is not read again, and a month that has not begun is not asked for"
    assert got["back"] == [] and got["month"] == "2026-12", "Back to the same one: what was read is still here"
    assert got["pay"] == [f"/driver/attendance{one}&month=2026-12"], "Try again on the two cards asks Truein alone"
    assert got["all"] == [f"/driver{one}", f"/driver/attendance{one}&month=2026-12"], "Refresh reads everything of the one picked"
    assert got["plain"] == ["/driver?id=EEED%2FVK%2F0300"], "whoever sees neither Attendance nor Salary does not ask Truein"
    assert got["cab"] == ["/cab?no=HR55AX1234"]
    who = {"driver": "EEED/VK/0245", "name": "ONE"}
    # Picking is a step of the history; a month pressed changes the address in place.
    assert got["steps"] == [[base, False, who], [base, True, {**who, "month": "2026-10"}], [base, True, who], [base, True, {**who, "month": "2026-10"}],
                            [base, False, {"driver": "EEED/VK/0300"}], [base, False, {"cab": "HR55AX1234"}], [base, False, None]]


@needs_node
def test_a_read_that_fails_is_told_with_retry_and_a_late_answer_is_dropped():
    got = _node(READ + """
(async () => {
  answers = { "/driver?": new Error("the server is busy") };
  abPick("driver", { driver: "EEED/VK/0245" }); await flush();
  const failed = [_ab.driver.failed, said.splice(0), _ab.driver.parts.size];
  answers = { "/driver?": main(), "/driver/month?": new Error("timeout"), "/attendance?": new Error("Truein is not answering") };
  retry(); await flush();
  const retried = [asked.splice(0), _ab.driver.failed, _ab.driver.parts.get("pay:2026-12").error];
  abMonth("driver", "2026-10"); await flush();
  const month = [_ab.driver.month, said.splice(0), _ab.driver.parts.has("month:2026-10")];
  // Somebody else is picked while the first one's answer is still on its way.
  let late; const slow = new Promise(done => { late = done; });
  api = path => (path.includes("0245") ? slow : Promise.resolve(main()));
  abPick("driver", { driver: "EEED/VK/0245" }); abPick("driver", { driver: "EEED/VK/0300" }); await flush();
  late(main("2026-11", false)); await flush();
  process.stdout.write(JSON.stringify({ failed, retried, month, who: _ab.driver.who, now: _ab.driver.now, known: _ab.driver.parts.get("main").data.known }));
})();
""")
    assert got["failed"] == [True, [["Could not load the driver's dashboard: the server is busy", "Retry"]], 0]
    assert got["retried"][1:] == [False, "Truein is not answering"] and len(got["retried"][0]) == 3
    assert got["month"] == ["2026-12", [["Could not load October 2026: timeout", "Retry"]], False], "the month on the page is the one lit again"
    assert got["who"] == {"driver": "EEED/VK/0300"} and got["now"] == "2026-12" and got["known"] is True


# ---- where it is on the page ----

def test_the_two_boxes_are_on_the_overview_of_their_masters_and_nowhere_else():
    page, driver, cab = _read("index.html"), _read("eee_driver_master.js"), _read("eee_vehicles.js")
    assert page.count('id="dmOne"') == page.count('id="vmOne"') == 1 and "/static/eee_about.css" in page
    assert page.index('id="dmOne"') < page.index('id="dmOverview"') and page.index('id="vmOne"') < page.index('id="vmOverview"'), "the strip stands over the team's own cards"
    assert page.index("/static/eee_about_cards.js") < page.index("/static/eee_about.js")
    assert 'abShow("driver", pgWanted("driver"))' in driver and 'abShow("cab", pgWanted("cab"))' in cab, "a master opened on one of them shows that one"
    assert 'abDraw("driver")' in driver and 'abDraw("cab")' in cab, "and draws them again when the master itself is read"
    assert "abAgain('driver')" in page and 'abAgain("cab")' in cab, "Refresh reads the one picked again"
    assert not re.search(r"\bab[A-Z]\w+\(", _read("shell.js")), "the home has no box that picks one"
