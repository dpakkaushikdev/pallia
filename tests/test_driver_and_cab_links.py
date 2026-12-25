"""A driver's name and a cab's number are links, and a page opens on one of them alone (Q-14, 25 Dec 2026).

What the card counts, and for whom, is the server's and is checked in test_eee_taxi_about.py. Here is the browser's half: a
page opened on one driver is everyone's again afterwards, as it was left; Back, a refresh and a link sent to somebody keep to
the one the address names; and the card says in words what its figures mean."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")

# The pages a line of the card opens, and the file that opens each.
OPENED = {
    "mis.trips": "eee_mis.js", "ops.debit_credit": "eee_ops.js", "maint.debit": "eee_ops.js", "ops.cash_pending": "eee_ops.js",
    "ops.uniform_kit": "eee_assets.js", "ops.cash_collection": "eee_cash.js", "ops.in_out": "eee_gate.js", "ops.fleet": "eee_fleet.js",
    "maint.challan": "eee_challans.js", "maint.jobs": "eee_maint.js", "maint.master": "eee_vehicles.js", "masters.vehicles": "eee_vehicles.js",
    "masters.drivers": "eee_driver_master.js", "hr.hiring": "eee_hiring.js", "hr.salary": "eee_hr_attendance.js",
    "hr.attendance": "eee_hr_attendance.js", "mis.revenue": "eee_revenue.js",
}
# The ones whose server is asked for that driver or cab: the band and its file.
NARROWED = {"misAsk": "eee_mis.js", "dcBand": "eee_ops.js", "cxBand": "eee_cash.js", "chBand": "eee_challans.js", "mjBand": "eee_maint.js"}
FILES = ("util.js", "pg.js", "pg_band.js", "eee_hr_filter.js", "shell.js", "eee_faces.js", "eee_hr.js", "eee_vehicles.js", "eee_fleet.js",
         "eee_mis.js", "eee_mobile.js", "eee_about.js")


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _core(*names):
    """Functions of the page's own script, by name."""
    page = _read("index.html")
    found = [re.search(rf"\nfunction {name}\(.*?(?:\n}}\n|}}\n(?=\n))", page, re.S) for name in names]
    assert all(found), names
    return "\n".join(one.group(0) for one in found)


def _node(body, core=""):
    script = "\n".join(["let $ = () => null, $$ = () => [], currentUser = null, _navAddress = '', _navPopping = false;",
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
const page = { filters: { company: "PWC" }, view: "pipeline" };
const one = { boxes: [at["#from"], at["#to"]], kind: "range", turn: 0, busy: false, asking: false, who: null, read: null, kept: null,
  spec: { shown: () => ["2026-12-01", "2026-12-25"], only: { clear: ["#search"], reset: () => [[page, { filters: {}, view: "all" }]],
    drivers: () => [{ id: "EEED/VK/0245", name: "ONE" }] } } };
_pgBands.set("#band", one);
const steps = [], ONE = { driver: "EEED/VK/0245" }, TWO = { driver: "EEED/VK/0300", name: "TWO" };
// How it is opened: from a link or the menu, or by Back.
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
    """With a search or a filter left on, one driver's list would be short of what the line counted; and whoever had the page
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
def test_a_name_pressed_again_opens_afresh_and_back_finds_the_page_as_it_was():
    """The line said 27 entries; pressed again after the dates were narrowed, the page has to show the 27."""
    got = _node(BAND + """
open(ONE);
at["#from"].value = "2026-12-10"; page.filters = { type: "Debit" };
open(ONE, true);    // Back to it
open(ONE);          // the name pressed again
open(null, true);   // and Back to everyone's
done();
""")
    assert got[1] == [False, "2026-12-10", "", "", {"type": "Debit"}, "all", "?driver=EEED/VK/0245"]
    assert got[2] == [True, "", "", "", {}, "all", "?driver=EEED/VK/0245"]
    assert got[3] == [True, *EVERYONES]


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
    """A chat turns the slashes of a Driver ID into %2F."""
    for typed, who in (("?driver=EEED/VK/0245", {"driver": ONE}), ("?driver=EEED%2FVK%2F0245", {"driver": ONE}), ("?cab=HR55AX1234", {"cab": "HR55AX1234"}),
                       ("?", None), ("", None), ("?page=2", None)):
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


# ---- every page a line opens knows whose it is ----

def test_every_page_of_the_card_opens_on_the_one_it_was_pressed_for():
    code = _read("eee_about.js")
    lines, also = (code[code.index(f"const {name} = "):] for name in ("AB_LINES", "AB_ALSO"))
    pages = set(re.findall(r'"([\w.]+)"', lines[:lines.index("};")] + also[:also.index("};")]))
    assert pages == set(OPENED)
    for page, name in OPENED.items():
        assert re.search(r"pgBandFor\(|pgFindFor\(|pgWanted\(", _read(name)), page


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


def test_a_drivers_name_and_a_cabs_number_are_links_in_every_list():
    """A list's cell is abDriver(id, name) or abCab(plate). The two masters' own lists open the row's details instead, and a
    driver's own pages (eee_driver.js) open nobody's card."""
    own = {"eee_driver.js", "eee_vehicles.js"}
    for path in sorted(STATIC.glob("eee_*.js")):
        plain = re.findall(r"cell: \(?\w+\)? =>[^\n]*?\$\{\w*[eE]sc\(\w+\.(?:driver_name|vehicle_no|cab_no)\b", path.read_text(encoding="utf-8"))
        assert path.name in own or not plain, (path.name, plain)


# ---- the links themselves ----

@needs_node
def test_a_link_is_drawn_only_where_there_is_somebody_to_open():
    got = _node("""
process.stdout.write(JSON.stringify([abDriver("EEED/VK/0245", "ONE"), abDriver("", "HIRED MAN"), abDriver("N/A", "HIRED MAN"), abDriver("EEED/VK/0245", ""), abDriver("", ""),
  abCab("HR55AX1234"), abCab(""), abDriver("EEED/VK/0245", `O'Neil "x" <b>`)]));
""")
    one, *rest = got
    assert 'data-fn="abDriverOpen"' in one and '[&quot;EEED/VK/0245&quot;,&quot;ONE&quot;]' in one and one.endswith(">ONE</button>")
    assert rest[0] == rest[1] == "HIRED MAN" and rest[2].endswith(">EEED/VK/0245</button>") and rest[3] == ""
    assert 'data-fn="abCabOpen"' in rest[4] and rest[5] == ""
    assert "<b>" not in rest[6] and "O'Neil" not in rest[6].split(">")[0], "a name cannot leave its quotes"


@needs_node
def test_a_trip_of_a_hired_cab_opens_no_card():
    """Its driver and cab are nobody's here. A Deactive driver keeps the red (the user, 17 Dec 2026) and is a link as well."""
    got = _node("""
const own = { driver_id: "EEED/VK/0245", driver_name: "ONE", cab_no: "HR55AX1234" }, hired = { ...own, hired: true };
process.stdout.write(JSON.stringify([misDriverNameCell(own, "ONE"), misCabCell(own, "–"), misDriverNameCell(hired, "ONE"), misCabCell(hired, "–"),
  misDriverNameCell({ ...own, driver_deactive: true }, "ONE"), misDriverNameCell({ driver_id: "EEED/VK/0245", driver_name: "" }, "–"), misCabCell({ cab_no: "" }, "–")]));
""")
    assert "abDriverOpen" in got[0] and "abCabOpen" in got[1]
    assert got[2:4] == ["ONE", "HR55AX1234"]
    assert got[4].startswith('<span class="mis-deactive"') and "abDriverOpen" in got[4]
    assert got[5:] == ["–", "–"]


@needs_node
def test_a_line_pressed_takes_the_card_and_what_lay_under_it_away():
    """The page opens under nothing: a driver's details left open would hide the very list the line opened."""
    got = _node("""
const gone = [], popup = name => ({ remove: () => gone.push(name) });
$$ = pick => (pick === ".modal-backdrop:not([id])" ? [popup("details")] : []);
_ab.wrap = popup("card"); _ab.who = { driver: "EEED/VK/0245", name: "ONE" };
shellOpen = page => gone.push([page, _pgWanted]);
abGo("maint.challan");
process.stdout.write(JSON.stringify([gone, _ab.wrap, _pgWanted]));
""")
    assert got == [["card", "details", ["maint.challan", {"driver": ONE, "name": "ONE"}]], None, None]


@needs_node
def test_back_closes_the_card_first_and_a_popup_drawn_for_the_occasion_is_taken_away():
    """A pop-up without an id was only hidden, and its page stood under it hidden for good."""
    got = _node("""
const calls = [], modal = id => ({ id, classList: { add: name => calls.push(`${id} ${name}`), contains: () => true }, remove: () => calls.push("removed") });
const navStay = () => calls.push("stay"), navOpenCurrent = () => calls.push("page");
$ = id => modal(id);
abClose = back => { calls.push(`card ${back}`); return true; };
mBackPressed();
calls.push("--"); abClose = () => false;
$$ = () => [modal("utModal"), modal("")];
mBackPressed();
calls.push("--"); $$ = () => [];
mBackPressed();
process.stdout.write(JSON.stringify(calls));
""")
    assert got == ["card true", "stay", "--", "utModal hidden", "removed", "stay", "--", "page"]


# ---- what the card says ----

def _says(*asked):
    return _node(f"""
istToday = () => "2026-12-25";
process.stdout.write(JSON.stringify({json.dumps(asked)}.map(([page, figures, kind]) => AB_SAYS[page](figures, kind || "driver"))));
""")


@needs_node
def test_what_the_card_says_of_the_money():
    owed = {"n": 2, "debit": 0, "credit": 0, "recoverable": 0}
    got = _says(
        ["mis.trips", {"n": 3, "open": 1, "fare": 2400, "runs": 1, "run_fare": 300}], ["mis.trips", {"n": 1, "open": 0, "fare": 0, "runs": 0, "run_fare": 0}], ["mis.trips", {"n": 0}],
        ["ops.debit_credit", {**owed, "debit": 500, "credit": 200}], ["ops.debit_credit", {**owed, "n": 1, "credit": 200}], ["maint.debit", {**owed, "recoverable": 900}],
        ["maint.debit", {**owed, "recoverable": -300}], ["ops.debit_credit", owed], ["ops.debit_credit", {**owed, "n": 0}],
        ["ops.uniform_kit", {**owed, "debit": 1660, "pieces": 4}], ["ops.uniform_kit", {**owed, "n": 0, "pieces": 1}], ["ops.uniform_kit", {**owed, "n": 0, "pieces": 0}],
        ["ops.cash_collection", {"n": 2, "amount": 705}], ["ops.cash_collection", {"n": 0, "amount": 0}],
    )
    assert got == [
        ["3 trips · ₹2,400", "this month · 1 still open · 1 to the workshop (₹300 more)"], ["1 trip · ₹0", "this month"], None,
        ["₹500 not debited yet", "₹200 not credited yet · 2 entries", "bad"], ["₹200 not credited yet", "1 entry", ""], ["₹900 recoverable", "2 entries", "bad"],
        ["₹300 payable", "2 entries", ""], ["Nothing waiting", "2 entries", ""], None,
        ["₹1,660 not debited yet", "2 entries · 4 pieces of kit given", "bad"], ["1 piece of kit given", "no debit for it"], None,
        ["₹705 handed in", "this month · 2 collections"], None,
    ]


@needs_node
def test_what_the_card_says_of_the_cash_pending():
    """Cash handed in beyond what was collected is the driver's: one platform's can stand against another's."""
    none = {"mmt": 0, "uber": 0, "rapido": 0, "other": 0}
    got = _says(*[["ops.cash_pending", {"platforms": {**none, **platforms}}] for platforms in ({"mmt": 1200, "uber": -200}, {"uber": -80}, {"mmt": 50, "rapido": -50}, {})])
    assert got == [["₹1,000 not handed in", "MMT ₹1,200 · Uber -₹200", "bad"], ["₹80 handed in beyond the cash to collect", "Uber -₹80"],
                   ["Nothing pending in all", "MMT ₹50 · Rapido -₹50"], None]


@needs_node
def test_what_the_card_says_of_challans_and_job_cards():
    """A driver's challans are a debit to come; a cab's are a penalty to pay."""
    challans = {"n": 3, "unpaid": 1, "unpaid_amount": 500, "not_debited": 2, "not_debited_amount": 2500}
    cards = {"n": 0, "open": 0, "number": "", "issues": 0, "waiting": 0}
    got = _says(["maint.challan", challans], ["maint.challan", challans, "cab"], ["maint.challan", {**challans, "not_debited": 0}], ["maint.challan", {**challans, "n": 1, "unpaid": 0}, "cab"],
                ["maint.jobs", {**cards, "n": 2, "open": 1, "number": "JC-2026-0002", "waiting": 1}], ["maint.jobs", {**cards, "n": 3, "open": 2}],
                ["maint.jobs", {**cards, "n": 1}], ["maint.jobs", {**cards, "waiting": 2}], ["maint.jobs", {**cards, "issues": 1}], ["maint.jobs", cards])
    assert got == [
        ["₹2,500 not debited yet", "2 of 3 challans", "bad"], ["₹500 not paid", "1 of 3 challans", "bad"], ["3 challans", "all debited"], ["1 challan", "all paid"],
        ["JC-2026-0002 not closed", "2 job cards · 1 issue to decide", "warn"], ["2 not closed", "3 job cards", "warn"],
        ["1 job card", "all closed"], ["2 issues to decide", "", "warn"], ["1 issue", "none to decide"], None,
    ]


@needs_node
def test_what_the_card_says_of_the_documents():
    """"Documents in order" is said only when every date is there and good and every copy is on file."""
    good = {"insurance_expiry": "03/06/2027", "fitness_expiry": "04/06/2027", "tax_expiry": "05/06/2027", "pollution_expiry": "06/06/2027"}
    none = dict.fromkeys(good, "")
    got = _says(*[["masters.vehicles", line] for line in (
        {"dates": good, "missing": []}, {"dates": good, "missing": ["Insurance"]}, {"dates": {**good, "pollution_expiry": ""}, "missing": []},
        {"dates": {**good, "insurance_expiry": "03/01/2026", "tax_expiry": "24/12/2026", "fitness_expiry": "30/12/2026"}, "missing": []},
        {"dates": {**good, "fitness_expiry": "30/12/2026"}, "missing": []}, {"dates": none, "missing": []}, {})],
        ["hr.hiring", {"n": 7, "missing": []}], ["hr.hiring", {"n": 5, "missing": ["Aadhaar card, front", "PAN card"]}])
    assert got == [
        ["Documents in order"], ["None expired", "no copy of Insurance"], ["None expired", "no date for Pollution"],
        ["Insurance, Road tax expired", "Fitness: 5 days left", "bad"], ["Fitness: 5 days left", "", "warn"], ["No dates typed", ""], None,
        ["Documents complete"], ["2 documents missing", "Aadhaar card, front · PAN card", "bad"],
    ]
