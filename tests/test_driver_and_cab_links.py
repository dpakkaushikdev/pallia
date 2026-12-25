"""A page opens on one driver or one cab alone, from that one's dashboard (Q-14 and the dashboards, 25 Dec 2026).

A driver or a cab is picked on the Overview of its master (test_driver_and_cab_dashboards.py), and a tile, a box or a card of
the dashboard opens the page behind its figure with that one's own records and nobody else's. Here is that half: a page opened
on one driver is everyone's again afterwards, as it was left; Back, a refresh, a new tab and a link sent to somebody keep to
the one and the month the address names; and a name in a list is plain words again, the MIS's first of all (the user, 25 Dec
2026: the place to open a driver or a cab is its master). What the server counts for whom is test_eee_taxi_about.py."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")

# The pages a tile, a box or a card of the two dashboards opens, and the file that opens each.
OPENED = {
    "mis.trips": "eee_mis.js", "mis.revenue": "eee_revenue.js", "ops.debit_credit": "eee_ops.js", "maint.debit": "eee_ops.js", "ops.cash_pending": "eee_ops.js",
    "ops.uniform_kit": "eee_assets.js", "ops.cash_collection": "eee_cash.js", "ops.fleet": "eee_fleet.js", "maint.challan": "eee_challans.js",
    "maint.jobs": "eee_maint.js", "maint.master": "eee_vehicles.js", "masters.vehicles": "eee_vehicles.js", "masters.drivers": "eee_driver_master.js",
    "hr.hiring": "eee_hiring.js", "hr.salary": "eee_hr_attendance.js", "hr.attendance": "eee_hr_attendance.js",
}
# The ones a figure of a month opens: on that month, whatever dates the page had.
MONTHLY = {"mis.trips", "mis.revenue", "maint.challan", "maint.jobs", "ops.cash_collection", "hr.salary", "hr.attendance"}
# The ones whose server is asked for that driver or cab: the band and its file.
NARROWED = {"misAsk": "eee_mis.js", "dcBand": "eee_ops.js", "cxBand": "eee_cash.js", "chBand": "eee_challans.js", "mjBand": "eee_maint.js"}
FILES = ("util.js", "pg.js", "pg_band.js", "eee_hr_filter.js", "shell.js", "eee_faces.js", "eee_hr.js", "eee_vehicles.js", "eee_driver_master.js", "eee_fleet.js",
         "eee_mis.js", "eee_mobile.js", "eee_business_data.js", "eee_business.js", "eee_about_cards.js", "eee_about.js")


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _core(*names):
    """Functions of the page's own script, by name."""
    page = _read("index.html")
    found = [re.search(rf"\nfunction {name}\(.*?(?:\n}}\n|}}\n(?=\n))", page, re.S) for name in names]
    assert all(found), names
    return "\n".join(one.group(0) for one in found)


def _node(body, core=""):
    script = "\n".join(["let $ = () => null, $$ = () => [], currentUser = null, _navAddress = '', _navPopping = false, _maintPage = '';",
                        "const rcEsc = value => esc(value);", *map(_read, FILES), core, body])
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


# ---- whose records a page is opened on ----

# One band that shows the month and a search, over a page with a filter and a tab of its own.
BAND = """
const box = value => ({ value }), at = { "#from": box("2026-12-01"), "#to": box("2026-12-25"), "#search": box("sharma") };
$ = id => at[id];
pgDateSync = pgBandShow = () => {};
istToday = () => "2026-12-25";
const page = { filters: { company: "PWC" }, view: "pipeline" };
const one = { boxes: [at["#from"], at["#to"]], kind: "range", turn: 0, busy: false, asking: false, who: null, read: null, kept: null,
  spec: { shown: () => ["2026-12-01", "2026-12-25"], only: { clear: ["#search"], reset: () => [[page, { filters: {}, view: "all" }]],
    drivers: () => [{ id: "EEED/VK/0245", name: "ONE" }] } } };
_pgBands.set("#band", one);
const steps = [], ONE = { driver: "EEED/VK/0245" }, TWO = { driver: "EEED/VK/0300", name: "TWO" };
// How it is opened: from a tile or the menu, or by Back.
const open = (who, back = false) => {
  _navPopping = back;
  const again = pgOpenFor(who, () => pgBandFor("#band"));
  _navPopping = false;
  pgBandRead("#band");
  steps.push([again, at["#from"].value, at["#to"].value, at["#search"].value, page.filters, page.view, pgWhoQuery(one.who)]);
};
const done = () => process.stdout.write(JSON.stringify(steps));
"""
EVERYONES = ["2026-12-01", "2026-12-25", "sharma", {"company": "PWC"}, "pipeline", ""]


@needs_node
def test_a_page_opened_on_one_driver_is_everyones_again_as_it_was_left():
    """With a search or a filter left on, one driver's list would be short of what the tile counted; and whoever had the page
    narrowed to PWC has it so again afterwards."""
    got = _node(BAND + """
at["#from"].value = "2026-12-20";   // typed and never read: not what everyone's page showed
open(ONE); open(TWO); open(null); open(null); done();
""")
    assert got[0] == [True, "", "", "", {}, "all", "?driver=EEED/VK/0245"]
    assert got[1] == [True, "", "", "", {}, "all", "?driver=EEED/VK/0300"]
    assert got[2] == [True, *EVERYONES]
    assert got[3] == [False, *EVERYONES], "opened from the menu twice: nothing is read again"


@needs_node
def test_a_tile_pressed_again_opens_afresh_and_back_finds_the_page_as_it_was():
    """The tile said 27 entries; pressed again after the dates were narrowed, the page has to show the 27."""
    got = _node(BAND + """
open(ONE);
at["#from"].value = "2026-12-10"; page.filters = { type: "Debit" };
open(ONE, true);    // Back to it
open(ONE);          // the tile pressed again
open(null, true);   // and Back to everyone's
done();
""")
    assert got[1] == [False, "2026-12-10", "", "", {"type": "Debit"}, "all", "?driver=EEED/VK/0245"]
    assert got[2] == [True, "", "", "", {}, "all", "?driver=EEED/VK/0245"]
    assert got[3] == [True, *EVERYONES]


@needs_node
def test_a_figure_of_a_month_opens_its_page_on_that_month():
    """The box said 14 trips in October: the page lists October's, whatever dates it had. A month still running goes to today,
    and the same driver in another month is a page to read again."""
    got = _node(BAND + """
open({ ...ONE, month: "2026-10" }); open({ ...ONE, month: "2026-12" }); open(ONE);
open({ ...ONE, month: "2026-10" }); open({ ...ONE, month: "2026-10" }, true); open(null); done();
""")
    assert got[0] == [True, "2026-10-01", "2026-10-31", "", {}, "all", "?driver=EEED/VK/0245&month=2026-10"]
    assert got[1] == [True, "2026-12-01", "2026-12-25", "", {}, "all", "?driver=EEED/VK/0245&month=2026-12"]
    assert got[2] == [True, "", "", "", {}, "all", "?driver=EEED/VK/0245"], "no month: every date, one driver's records being few"
    assert got[4] == [False, "2026-10-01", "2026-10-31", "", {}, "all", "?driver=EEED/VK/0245&month=2026-10"], "Back: as it was left"
    assert got[5] == [True, *EVERYONES]


@needs_node
def test_a_page_that_reads_a_period_for_everyone_takes_the_month_and_says_whether_to_read():
    """The salary, the attendance and Driver Revenue read a month for everybody and find the driver in it. The month asked
    for goes in the band; it is read only when it is not the one on the page, and Back finds the page as it was left."""
    got = _node("""
istToday = () => "2026-12-25";
pgDateSync = pgBandShow = () => {};
const month = { value: "2026-12", options: ["2026-12", "2026-11", "2026-10"].map(value => ({ value })) }, who = { driver: "EEED/VK/0245", month: "2026-10" };
let shown = "2026-12";
_pgBands.set("#hr", { boxes: [month], kind: "month", spec: { shown: () => shown } });
const steps = [], open = (whose, back = false) => { _navPopping = back; steps.push([pgBandMonth("#hr", whose), month.value]); _navPopping = false; };
open(who);                                   // October is not on the page: read it
shown = "2026-10"; open(who);                // pressed again: it is the month on the page
month.value = shown = "2026-11";             // November is asked for on the page itself
open(who, true);                             // Back to it: as it was left
open(who);                                   // pressed afresh: October again
open({ ...who, month: "2025-01" });          // a month the box does not list
open({ driver: who.driver }); open(null);    // no month: the page's own
process.stdout.write(JSON.stringify(steps));
""")
    assert got == [[True, "2026-10"], [False, "2026-10"], [False, "2026-11"], [True, "2026-10"], [False, "2026-10"], [False, "2026-10"], [False, "2026-10"]]


@needs_node
def test_a_page_that_knows_no_cabs_opens_for_everyone_when_a_cab_is_asked_for():
    got = _node(BAND + """
open(ONE); open({ cab: "HR55AX1234" });
one.spec.only.cab = true; one.spec.only.period = () => ["2026-11-01", "2026-11-30"];
open({ cab: "HR55AX1234" }); done();
""")
    assert got[1] == [True, *EVERYONES]
    assert got[2] == [True, "2026-11-01", "2026-11-30", "", {}, "all", "?cab=HR55AX1234"]


@needs_node
def test_the_name_of_the_one_is_known_when_only_the_address_was_there():
    got = _node(BAND + """
steps.push(pgWhoName(one, { driver: "eeed vk-0245" }), pgWhoName(one, TWO), pgWhoName(one, { driver: "EEED/VK/9999" }), pgWhoName(one, { cab: "HR55AX1234" }));
one.spec.only.drivers = () => null;   // the page's list is not read yet
steps.push(pgWhoName(one, ONE)); done();
""")
    assert got == ["ONE", "TWO", "EEED/VK/9999", "HR55AX1234", "EEED/VK/0245"]


@needs_node
def test_on_a_page_without_a_band_the_id_goes_into_the_search_box_and_out_again():
    """What a person typed there is theirs, and is never taken out."""
    got = _node("""
const input = { value: "sharma" }, steps = [];
$ = () => input;
const open = (who, back = false) => { _navPopping = back; steps.push([pgFindFor("#search", who), input.value, pgFindHeld("#search")]); _navPopping = false; };
open(null); open({ driver: "EEED/VK/0245" }); open({ driver: "EEED/VK/0245" }, true); open({ driver: "EEED/VK/0245" });
open(null); open(null); open({ cab: "HR55AX1234" });
input.value = "typed since"; open(null);
process.stdout.write(JSON.stringify(steps));
""")
    assert got == [[False, "sharma", False], [True, "EEED/VK/0245", True], [False, "EEED/VK/0245", True], [True, "EEED/VK/0245", True],
                   [True, "", False], [False, "", False], [True, "HR55AX1234", True], [False, "typed since", False]]


# ---- the address ----

NAV = """
const _core = { hash: "" }, steps = [], opened = [];
const location = { get hash() { return _core.hash; } };
const history = { pushState: (state, title, url) => { steps.push("push"); _core.hash = url; }, replaceState: (state, title, url) => { steps.push("replace"); _core.hash = url; } };
const NAV_ONE_STEP_MS = 400;
let _navPushedAt = 0, clock = 1000000;
Date.now = () => (clock += 1000);
const eeeCan = () => true;
homeOpen = () => opened.push(["home"]);
for (const one of shellPages()) {
  one.can = () => true;
  one.open = () => { opened.push([one.id, _pgWanted]); pageAddress(one.address); };
}
const done = () => process.stdout.write(JSON.stringify({ hash: _core.hash, steps, opened, wanted: _pgWanted }));
"""
NAV_CODE = ("openPageFromAddress", "pageAddress", "navOpenCurrent")
ONE = "EEED/VK/0245"


@needs_node
def test_the_address_says_whose_the_page_is():
    got = _node(NAV + """
pgOpenFor({ driver: "EEED/VK/0245", name: "ONE" }, () => shellOpen("maint.challan"));
const first = _core.hash;
shellOpen("maint.challan");                  // from the menu: everyone's, and a step of its own
const second = _core.hash;
_core.hash = first; navOpenCurrent();        // Back
steps.push(first, second); done();
""", _core(*NAV_CODE))
    assert got["steps"] == ["push", "push", "#eee-maintenance/challan?driver=EEED/VK/0245", "#eee-maintenance/challan"], "Back adds no step"
    assert got["opened"] == [["maint.challan", {"driver": ONE, "name": "ONE"}], ["maint.challan", None], ["maint.challan", {"driver": ONE}]]
    assert got["wanted"] is None, "whom a page was opened for is not carried to the next"


@needs_node
def test_a_refresh_a_new_tab_and_a_link_sent_to_somebody_open_on_that_one():
    """A chat turns the slashes of a Driver ID into %2F. A month is one written 2026-10, and anything else is no month."""
    for typed, who in (("?driver=EEED/VK/0245", {"driver": ONE}), ("?driver=EEED%2FVK%2F0245", {"driver": ONE}), ("?cab=HR55AX1234", {"cab": "HR55AX1234"}),
                       ("?driver=EEED/VK/0245&month=2026-10", {"driver": ONE, "month": "2026-10"}), ("?cab=HR55AX1234&month=2026-13", {"cab": "HR55AX1234"}),
                       ("?driver=EEED/VK/0245&month=october", {"driver": ONE}), ("?month=2026-10", None), ("?", None), ("", None), ("?page=2", None)):
        got = _node(NAV + f'_core.hash = "#eee-maintenance/challan{typed}"; openPageFromAddress(); done();', _core(*NAV_CODE))
        assert got["opened"] == [["maint.challan", who]], typed


@needs_node
def test_the_x_beside_the_name_brings_everyone_back_with_no_new_step():
    """Else Back would go from everyone's page to the same page of the one just taken off."""
    got = _node(NAV + """
const calls = [];
pgBandFor = (sel, who) => { calls.push(who); return true; };
_pgBands.set("#band", { spec: { load: () => calls.push("read") } });
pgOpenFor({ driver: "EEED/VK/0245" }, () => shellOpen("maint.challan"));
pgBandEveryone("#band");
opened.push(calls); done();
""", _core(*NAV_CODE))
    assert got["steps"] == ["push", "replace"] and got["hash"] == "#eee-maintenance/challan"
    assert got["opened"][-1] == [None, "read"]


# ---- what a tile, a box or a card opens ----

def test_every_page_a_tile_or_a_card_opens_takes_whose_it_is():
    """A page a new tile opens goes in OPENED with the file that opens it, and that file has to take the driver or the cab;
    a page a month's figure opens has to take the month as well."""
    code = _read("eee_about_cards.js")
    tells = code[code.index("const AB_TELLS = "):]
    named = set(re.findall(r'"([a-z]+\.[a-z_]+)"', code.replace(tells[:tells.index("];")], "")))   # AB_TELLS only says who knows; it opens nothing
    assert named == set(OPENED)
    for page, name in OPENED.items():
        assert re.search(r"pgBandFor\(|pgFindFor\(|pgWanted\(", _read(name)), page
    monthly = set(re.findall(r'abTo\("([\w.]+)", v\.whose, ', code)) | set(re.findall(r'abMore\(v, "([\w.]+)", "[^"]+", ', code)) | {"mis.revenue", "mis.trips"}
    assert monthly == MONTHLY
    assert 'v.kind === "driver" ? "mis.revenue" : "mis.trips", to = v.can(page) ? abTo(page, v.whose, m.month)' in code, "the headline opens the month it is of"
    for page in MONTHLY:
        assert re.search(r"pgBandFor\(|pgBandMonth\(", _read(OPENED[page])), page


def test_a_page_asked_for_one_driver_asks_the_server_for_that_one():
    """A page whose band has ``only`` and whose loader forgot pgBandAsk would list everybody under one driver's name."""
    having = set()
    for path in sorted(STATIC.glob("*.js")):
        code = path.read_text(encoding="utf-8")
        for start in re.finditer(r'pgBand\("#(\w+)", \{', code):
            if "only: {" in code[start.start():code.index("});", start.start())]:
                having.add((start.group(1), path.name))
    assert having == set(NARROWED.items()), "a new page of one driver goes in NARROWED"
    for band, name in NARROWED.items():
        code = _read(name)
        assert f'pgBandFor("#{band}")' in code and f'pgBandAsk("#{band}", ' in code, band
        assert f'pgBandLast("#{band}"' in code or f'pgBandRead("#{band}")' in code, f"{band}: whose the answer is"
    assert 'pgBandAsk("#cxBand", params, pgBandWho("#cxBand"))' in _read("eee_cash.js"), "the Excel is of what the page shows"


@needs_node
def test_a_tile_is_a_link_to_the_address_its_page_then_has():
    """A plain click opens the page in place; Ctrl, Shift or the middle button is the browser's, which opens the address in a
    new tab, so the address alone has to say whose and of which month. A name cannot leave its quotes."""
    got = _node(NAV + """
const went = [], who = { driver: "EEED/VK/0245", name: `O'Neil "x" <b>` }, html = abTo("maint.challan", who, "2026-10");
const attr = name => new RegExp(`(?:^| )${name}="([^"]*)"`).exec(html)[1].replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&");
const link = { dataset: { page: attr("data-page"), who: attr("data-who") } };
abGo = (page, whose) => went.push([page, whose]);
const click = more => { let held = false; abClicked({ target: { closest: () => link }, button: 0, preventDefault: () => { held = true; }, ...more }); return held; };
const held = [click({}), click({ ctrlKey: true }), click({ metaKey: true }), click({ shiftKey: true }), click({ altKey: true }), click({ button: 1 })];
abClicked({ target: { closest: () => null }, preventDefault: () => { throw new Error("no link was pressed"); } });
_core.hash = attr("href"); openPageFromAddress();
steps.push(html, held, went, attr("href")); done();
""", _core(*NAV_CODE))
    html, held, went, href = got["steps"]
    assert "<b>" not in html and html.count('"') == 6, "three attributes and nothing else"
    assert held == [True, False, False, False, False, False]
    assert went == [["maint.challan", {"driver": ONE, "name": "O'Neil \"x\" <b>", "month": "2026-10"}]]
    assert href == "#eee-maintenance/challan?driver=EEED/VK/0245&month=2026-10"
    assert got["opened"] == [["maint.challan", {"driver": ONE, "month": "2026-10"}]], "the new tab opens on the same one and month"


@needs_node
def test_a_tile_pressed_opens_its_page_on_that_one_and_the_other_master_in_place():
    """A cab's dashboard from a driver's and back: while the masters are on screen and read, the other one opens in place,
    which reads no master again. Under Maintenance the vehicle master is a page of its own."""
    got = _node("""
const calls = [], pane = { active: false };
$ = () => ({ classList: { contains: () => pane.active } });
shellOpen = page => calls.push(["page", page, _pgWanted]);
const mstShow = which => calls.push(["master", which, _pgWanted]);
abShow = (kind, who) => calls.push(["dashboard", kind, who]);
const one = { driver: "EEED/VK/0245", name: "ONE", month: "2026-10" }, cab = { cab: "HR55AX1234" };
abGo("maint.challan", one);
abGo("masters.vehicles", cab);           // the masters are not on screen
pane.active = true;
abGo("masters.vehicles", cab);           // on screen, the vehicle master not read yet
_vm.rows = [{ vehicle_no: "HR55AX1234" }];
abGo("masters.vehicles", cab);           // read: in place
abGo("masters.drivers", one);            // the driver master is not read: its page
_maintPage = "master";
abGo("masters.vehicles", cab);           // Maintenance, Master
process.stdout.write(JSON.stringify([calls, _pgWanted]));
""")
    calls, wanted = got
    one, cab = {"driver": ONE, "name": "ONE", "month": "2026-10"}, {"cab": "HR55AX1234"}
    assert calls == [["page", "maint.challan", one], ["page", "masters.vehicles", cab], ["page", "masters.vehicles", cab],
                     ["master", "vehicles", cab], ["dashboard", "cab", cab], ["page", "masters.drivers", one], ["page", "masters.vehicles", cab]]
    assert wanted is None


# ---- a name in a list is plain words ----

def test_a_name_in_a_list_is_plain_words_and_a_dashboard_opens_from_its_master_alone():
    """For one day (Q-14) every list drew a driver's name and a cab's number as a link to a small card. The user, 25 Dec 2026:
    the place for that is the master. No list draws such a link, the home has no box that picks one, and nothing but the two
    masters' own files opens a dashboard."""
    masters = {"eee_about.js", "eee_driver_master.js", "eee_vehicles.js"}
    for path in [*sorted(STATIC.glob("*.js")), *sorted(STATIC.glob("*.css")), STATIC / "index.html"]:
        code = path.read_text(encoding="utf-8")
        assert not re.search(r"\bab(Driver|Cab)\(|\bab-link\b|\babClose\b|\bAB_LINES\b|\bAB_SAYS\b|\bAB_ALSO\b", code), path.name
        if path.name not in masters:
            assert not re.search(r"\bab(DriverOpen|CabOpen|Pick|Show|Everyone|From)\b", code), path.name
    assert "ab-find" not in _read("shell.js") and "ab-find" not in _read("shell.css"), "no box on the home"
    # The one name that still leads somewhere: Driver Hiring's, to the driver in the Driver master (the user, 9 Dec 2026).
    assert 'pgOpenFor({ driver: trueinId }, () => shellOpen("masters.drivers"))' in _read("eee_hiring.js")


@needs_node
def test_on_the_trip_mis_a_name_is_words_and_a_deactive_driver_keeps_the_red():
    """A click anywhere on a trip's row only ticks it, so its cells hold nothing that could be pressed (the user, 17 Dec 2026,
    on the red: "just show the name in red and bold")."""
    got = _node("""
const own = { id: 7, driver_id: "EEED/VK/0245", driver_name: "ONE", cab_no: "HR55AX1234", date: "2026-12-24" }, left = { ...own, driver_deactive: true, driver_name: "O'Neil <b>" };
const of = (cols, trip) => Object.fromEntries(cols.filter(col => ["driver_name", "cab_no"].includes(col.key)).map(col => [col.key, col.cell(trip)]));
process.stdout.write(JSON.stringify([of(MIS_DESK_COLS, own), of(MIS_SHEET_COLS, own), of(MIS_DESK_COLS, left), of(MIS_DESK_COLS, { ...own, hired: true, driver_id: "" })]));
""")
    desk, sheet, left, hired = got
    assert desk == {"driver_name": 'ONE<div class="meta">EEED/VK/0245</div>', "cab_no": "HR55AX1234"}
    assert sheet == {"driver_name": "ONE", "cab_no": "HR55AX1234"}
    assert left["driver_name"].startswith('<span class="mis-deactive" title="This driver is Deactive') and "O&#39;Neil &lt;b&gt;</span>" in left["driver_name"]
    assert hired == {"driver_name": 'ONE<div class="meta">Hired</div>', "cab_no": "HR55AX1234"}
    for cells in got:
        assert not re.search(r"<a |<button|data-fn=|onclick=", "".join(cells.values())), cells


# ---- Back ----

@needs_node
def test_back_hides_a_popup_of_the_page_and_takes_away_one_drawn_for_the_occasion():
    """A pop-up without an id (a driver's details) was only hidden, and its page stood under it hidden for good."""
    got = _node("""
const calls = [], modal = id => ({ id, classList: { add: name => calls.push(`${id} ${name}`), contains: () => true }, remove: () => calls.push("removed") });
const navStay = () => calls.push("stay"), navOpenCurrent = () => calls.push("page");
$ = id => modal(id);
$$ = () => [modal("utModal"), modal("")];
mBackPressed();
calls.push("--"); $$ = () => [];
mBackPressed();
process.stdout.write(JSON.stringify(calls));
""")
    assert got == ["utModal hidden", "removed", "stay", "--", "page"]
