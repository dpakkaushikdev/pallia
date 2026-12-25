"""Q-16 (25 Dec 2026): on a phone the cash report, what each driver owes, the challans, the Day report's clients and
drivers, Driver Revenue's rows and the Attendance master are cards, where their tables ran off the right edge."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")
RUPEE = "\u20b9"

# The .pg-body of a list -> its .pg-list, the script that draws it, and how that script's view names the list.
CARDS = {
    "cxdBody": ("cxdList", "eee_cash_report.js", 'list: "#cxdList"'),
    "dcOwedBody": ("dcOwedList", "eee_cash_report.js", 'list: "#dcOwedList"'),
    "chBody": ("chList", "eee_challans.js", 'list: "#chList"'),
    "dyClientBody": ("dyClientList", "eee_day.js", 'list: "#dyClientList"'),
    "dyBody": ("dyList", "eee_day.js", 'list: "#dyList"'),
    "drBody": ("drList", "eee_revenue.js", 'list: "#drList"'),
    "amBranchBody": ("amBranchList", "eee_attendance_master.js", "list: `#am${kind}List`"),
    "amShiftBody": ("amShiftList", "eee_attendance_master.js", "list: `#am${kind}List`"),
}


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_each_of_these_lists_has_cards_behind_its_table():
    page = _read("index.html")
    for body, (cards, script, named) in CARDS.items():
        found = re.search(rf'<div class="pg-body([^"]*)" id="{body}">(.*?)(?=<div class="pg-body|</section>|\Z)', page, re.S)
        assert found, f"#{body} is not in the page"
        assert "pg-sheet" not in found.group(1), f"#{body} is a sheet again: on a phone its table runs off the screen"
        assert f'<div class="pg-list" id="{cards}">' in found.group(2), f"#{body} has no list for the phone's cards"
        assert named in _read(script), f"{script} does not draw #{cards}"
    phone = _read("eee_mobile.css")
    assert "body.m-on .pg-body:not(.pg-sheet) table { display: none; }" in phone
    assert "body.m-on .pg-body:not(.pg-sheet) .pg-list { display: block; }" in phone


def _cards():
    """What each list puts on a phone's card, drawn by the page's own code."""
    files = ("util.js", "pg.js", "eee_hr.js", "eee_cash_report.js", "eee_challans.js", "eee_day.js", "eee_revenue.js", "eee_attendance_master.js")
    script = "const $ = () => ({ classList: { toggle() {}, add() {} }, value: '' });\n" + "\n".join(_read(name) for name in files) + r"""
      const views = [];
      function pgRender(view) { views.push(view); return view.rows ? view.rows() : []; }   // the lists drawn inside a function give their view here
      const card = (view, row) => pgCard({ columns: [], all: [], key: r => r.key || r.id || r.name, ...view }, row, "");
      const money = (to_collect, collected) => ({ to_collect, collected, pending: to_collect - collected });
      _cxd.asked = { client: "" };
      const two = { key: "d1", driver_name: "A'Hara", driver_id: "EEED/VK/1", mobile: "98", days: new Set(["2026-12-08", "2026-12-09"]),
                    by: { MMT: money(500, 200), Uber: money(100, 100) }, ...money(600, 300) };
      const one = { ...two, key: "d2", days: new Set(["2026-12-08"]), by: { Rapido: money(90, 150) }, ...money(90, 150) };
      const line = { date: "2026-12-08", driver_name: "Ravi", driver_id: "", mobile: "", client: "Uber", ...money(400, 100) };
      const challan = { id: "c1", challan_no: "CH<9>", vehicle_no: "HR55AB1234", offence_at: "2026-12-05T14:30", offence: "Red light", location: "Aerocity",
                        driver_name: "", driver_id: "", amount: 500, paid: false, proof: null, debit_month: "", driver_debit: false, issues: ["No driver named"] };
      const paid = { ...challan, id: "c2", driver_name: "Ravi", paid: true, proof: { name: "p.pdf" }, debit_month: "2026-12", driver_debit: true, issues: [] };
      const noProof = { ...paid, id: "c3", proof: null };
      const driver = { key: "k", name: "Ravi", id: "EEED/VK/2", team: "ETS", shift: "Day", corp: 3, corp_rev: 2400, uber: 600, rapido: 0, revenue: 3000,
                       hours: 5, truein_hours: 10, eph: 300, present_text: "Yes", note: "", no_punch: false };
      const idle = { ...driver, key: "k2", corp: 0, corp_rev: 0, uber: 0, revenue: 0, hours: 0, eph: 0, note: "Present, no trip" };
      const day = { driver_key: "k", driver_name: "Ravi", driver_code: "EEED/VK/2", date: "2026-12-08", corporate_revenue: 2400, corporate_trips: 3,
                    uber_earning: 600.4, rapido_earning: 0, total_hours: 9.5, total_revenue: 3000.4, eph: 315.8 };
      const total = { ...day, date: "", days: 23, driver_code: "" };
      _dy.report = { contracts: [] };
      dyClientTable([{ company: "PWC", rides: 2, fare: 1000, hours: 3, kms: 40 }, { company: "Uber", rides: 30, fare: 3000, hours: 0, kms: 0, platform: true }]);
      const clients = views[views.length - 1];
      const branch = { name: "Vasant Kunj", active: true, spots: [{ label: "Hub", lat: 28.51031, lng: 77.17161, radius_m: 600 }, { label: "Tata Play", lat: 28.49746, lng: 77.17623, radius_m: 600 }] };
      const shift = { name: "ETS MORNING", start: "08:00", end: "20:00", hours: 12, weekly_offs: 4, active: true };
      console.log(JSON.stringify({
        two: card(cxdCard(false), two), one: card(cxdCard(false), one), line: card(cxdCard(true), line),
        challan: card(CH_CARD, challan), paid: card(CH_CARD, paid), noProof: chCardActs(noProof),
        driver: card(DY_DRIVER_CARD, driver), idle: card(DY_DRIVER_CARD, idle),
        day: card(DR_CARD, day), total: card(DR_CARD, total),
        client: card(clients, clients.rows()[0]), clientPress: typeof clients.click,
        branch: card({ columns: AM_BRANCH_COLUMNS, all: AM_BRANCH_COLUMNS, acts: () => pgAct("Edit", "") }, branch),
        empty: card({ columns: AM_BRANCH_COLUMNS, all: AM_BRANCH_COLUMNS }, { name: "Carterpuri", active: false, spots: [] }),
        shift: card({ columns: AM_SHIFT_COLUMNS, all: AM_SHIFT_COLUMNS }, shift),
        untimed: card({ columns: AM_SHIFT_COLUMNS, all: AM_SHIFT_COLUMNS }, { ...shift, start: "", end: "" }),
      }));"""
    return json.loads(subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True).stdout)


def _text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("\u00a0", " ").strip()


@needs_node
def test_what_a_card_says_on_each_list():
    cards = _cards()
    # The cash report: who, the days, each client's cash, and what is pending on the right in its colour.
    two = _text(cards["two"])
    assert "A&#39;Hara" in cards["two"] and "EEED/VK/1 · 98 · 2 days" in two
    assert f"MMT · to collect {RUPEE}500 · collected {RUPEE}200 · pending {RUPEE}300" in two
    assert f"Uber · to collect {RUPEE}100 · collected {RUPEE}100 · pending {RUPEE}0" in two
    assert re.search(rf'<span class="ch-no">{RUPEE}300</span>', cards["two"]) and "pending" in two.rsplit(RUPEE, 1)[1]
    one = _text(cards["one"])   # one client alone: its pending is the card's own figure and is said once
    assert f"Rapido · to collect {RUPEE}90 · collected {RUPEE}150" in one and one.count("pending") == 1 and "1 day" in one and "1 days" not in one
    assert 'class="dc-recover"' in cards["one"]   # handed in more than was collected: we owe the driver
    line = _text(cards["line"])
    assert "8 Dec 2026 · Uber · No Driver ID in the MIS" in line and f"To collect {RUPEE}400 · Collected {RUPEE}100" in line

    # A challan: the day, the offence, the driver, the debit month, what there is to fix, and the row's own buttons.
    challan = _text(cards["challan"])
    assert "CH&lt;9&gt;" in cards["challan"] and "HR55AB1234 · 5 Dec 2026, 14:30" in challan and "Red light · Aerocity" in challan
    assert "Driver not named" in challan and "Debit month not set" in challan and "No driver named" in challan and "Not paid" in challan
    assert [*re.findall(r'data-fn="(\w+)"', cards["challan"])] == ["chPayOpen", "chOpen"]
    paid = _text(cards["paid"])
    assert "Driver: Ravi" in paid and "Debit month Dec 2026 · debited" in paid and "Paid" in paid and "Not paid" not in paid.replace("Mark not paid", "")
    assert [*re.findall(r'data-fn="(\w+)"', cards["paid"])] == ["chProof", "chUnpay", "chOpen"]
    assert 'data-id="c2"' in cards["paid"] and cards["paid"].count("data-el") == 2   # the two that take their own button
    assert "chProof" not in cards["noProof"] and "chUnpay" in cards["noProof"]

    # The Day report: a driver, and a client that can be pressed.
    driver = _text(cards["driver"])
    assert "Ravi" in driver and "EEED/VK/2 · ETS · Day" in driver and f"3 corp trips {RUPEE}2,400 · Uber {RUPEE}600" in driver
    assert "Present: Yes · 10.0 Truein hours · 5.0 trip hours" in driver and 'class="dy-eph good"' in cards["driver"] and "an hour" in driver
    idle = _text(cards["idle"])
    assert "Present, no trip" in idle and "corp trip" not in idle and "an hour" not in idle
    client = _text(cards["client"])
    assert client.startswith("Uber") and "30 trips" in client and "75.0% of the day" in client and cards["clientPress"] == "function"

    # Driver Revenue: a day of a driver, and a driver's total of the period.
    day = _text(cards["day"])
    assert "Ravi" in day and "8 Dec 2026 · EEED/VK/2" in day and f"Corporate {RUPEE}2,400 · 3 trips · Uber {RUPEE}600" in day
    assert "9.5 hours" in day and f"{RUPEE}3,000" in day and f"{RUPEE}316 an hour" in day and "Rapido" not in day
    assert "23 days · No Driver Code" in _text(cards["total"])

    # The Attendance master, by its columns' own roles.
    branch = _text(cards["branch"])
    assert "Vasant Kunj" in branch and "Hub · 28.51031, 77.17161 · within 600 m" in branch and "Tata Play · 28.49746, 77.17623 · within 600 m" in branch
    assert "Edit" in branch
    assert "switched off" in _text(cards["empty"]) and "No location yet" in _text(cards["empty"])
    assert "08:00 to 20:00" in _text(cards["shift"]) and "12 hours a day · 4 offs a month" in _text(cards["shift"])
    assert "No times typed yet" in _text(cards["untimed"])
