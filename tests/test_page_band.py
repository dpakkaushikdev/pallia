"""The filter band (Q-12, 25 Dec 2026): the one dark strip that says what period a page shows and asks for another.

The user, on the live pages: "at every place your filters date range, last month, this month and get data button this isnt
shown very prominently ... user can get an idea like this is the last month data that is shown and i can filter from here";
of the five samples drawn he took the dark band. The dates are checked in Node, the pages by their markup."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "app" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")

# Every page that asks the server by date: its band and the file that runs it.
BANDS = {
    "misAsk": "eee_mis.js", "hrBand": "eee_hr.js", "atBand": "eee_hr_attendance.js", "chBand": "eee_challans.js",
    "drBand": "eee_revenue.js", "dyBand": "eee_day.js", "bxBand": "eee_expenses.js", "mjBand": "eee_maint.js", "rnBand": "eee_rental.js", "gtBand": "eee_gate.js",
    "khBand": "eee_khata.js", "dcBand": "eee_ops.js", "cxdBand": "eee_cash_report.js", "cxBand": "eee_cash.js",
    "edBand": "eee_documents.js", "ehBand": "eee_documents.js", "histBand": "eee_invoice_history.js",
    "txBand": "eee_tally.js", "apiBand": "admin_api.js",
}
# A date in a form is what is being entered, not a filter; the one filter outside a band is a cab's trail on Fleet's map.
NOT_A_FILTER = {"pMasterDate", "edDocumentDate", "eetInvDate", "chDate", "dcDate", "dcAdvance", "cxDate", "akDate",
                "akOpeningDate", "akPaidOn", "khDate", "khOpeningDate", "chDebitMonth", "dcDebitMonth"}
FLEET_TRAIL = {"flDay"}


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _node(body):
    script = "const $ = () => null, $$ = () => [];\n" + _read("util.js") + "\n" + _read("pg_band.js") + "\n" + body
    done = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def _band(page, band_id):
    """The markup of one band, to the </div> that closes it."""
    start = page.index(f'id="{band_id}"')
    start = page.rindex("<div", 0, start)
    depth = 0
    for tag in re.finditer(r"<(/?)div\b", page[start:]):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return page[start:start + tag.start()]
    raise AssertionError(band_id)


# ── The periods ──────────────────────────────────────────────────────────────

@needs_node
def test_what_the_quick_choices_stand_for():
    """Yesterday lost a day on the phone until 17 Dec 2026 (local midnight read back through UTC); months are the same trap at
    the turn of a year and on the last day of February."""
    got = _node("""
const all = today => Object.fromEntries(Object.entries(PG_QUICK).map(([key, [, range]]) => [key, range(today)]));
process.stdout.write(JSON.stringify({ plain: all("2026-12-25"), first: all("2027-01-01"), march: all("2028-03-01"), end: all("2026-11-30") }));
""")
    assert got["plain"] == {
        "yesterday": ["2026-12-24", "2026-12-24"], "today": ["2026-12-25", "2026-12-25"], "tomorrow": ["2026-12-26", "2026-12-26"],
        "before": ["2026-12-23", "2026-12-23"], "month": ["2026-12-01", "2026-12-25"], "last": ["2026-11-01", "2026-11-30"],
        "week": ["2026-12-19", "2026-12-25"], "thirty": ["2026-11-26", "2026-12-25"], "all": ["", ""],
    }
    assert got["first"]["yesterday"] == ["2026-12-31", "2026-12-31"] and got["first"]["month"] == ["2027-01-01", "2027-01-01"]
    assert got["first"]["last"] == ["2026-12-01", "2026-12-31"]
    assert got["march"]["last"] == ["2028-02-01", "2028-02-29"], "a leap year"
    assert got["end"]["month"] == ["2026-11-01", "2026-11-30"] and got["end"]["last"] == ["2026-10-01", "2026-10-31"]


@needs_node
def test_a_period_is_said_in_words():
    got = _node("""
const today = "2026-12-25", say = (period, more = {}) => { const { name, note } = pgPeriodName(period, { today, ...more }); return note ? `${name} | ${note}` : name; };
process.stdout.write(JSON.stringify([
  say(["2026-12-25", "2026-12-25"]), say(["2026-12-24", "2026-12-24"]), say(["2026-12-26", "2026-12-26"]), say(["2026-12-01", "2026-12-01"]),
  say(["2026-12-01", "2026-12-25"]), say(["2026-12-01", "2026-12-31"]), say(["2026-12-01", "2026-12-31"], { whole: true }),
  say(["2026-11-01", "2026-11-30"]), say(["2026-11-01", "2026-11-20"]), say(["2026-11-20", "2026-12-05"]), say(["2026-12-20", "2027-01-05"]),
  say(["", ""]), say(["", ""], { all: "All months" }), say(["2026-12-05", ""]), say(["", "2026-12-05"]),
  pgPeriodOf("2026-02"), pgPeriodOf("2026-12-24"), pgPeriodOf(""), pgPeriodOf([null, "2026-12-24"]),
]));
""")
    assert got == [
        "Fri 25 Dec 2026 | today", "Thu 24 Dec 2026 | yesterday", "Sat 26 Dec 2026 | tomorrow", "Tue 1 Dec 2026",
        "December 2026 | so far", "December 2026", "December 2026 | so far",
        "November 2026", "1 to 20 Nov 2026", "20 Nov to 5 Dec 2026", "20 Dec 2026 to 5 Jan 2027",
        "All dates", "All months", "From 5 Dec 2026", "Up to 5 Dec 2026",
        ["2026-02-01", "2026-02-28"], ["2026-12-24", "2026-12-24"], ["", ""], ["", "2026-12-24"],
    ]


@needs_node
def test_the_arrows_go_to_the_period_beside_it():
    """A day beside a day, a month beside a month (whole, whatever part of this one was on show), else as many days again."""
    got = _node("""
const today = "2026-12-25", step = (from, to, way) => pgPeriodStep([from, to], way, today);
process.stdout.write(JSON.stringify([
  step("2026-12-01", "2026-12-01", -1), step("2026-12-01", "2026-12-25", -1), step("2026-11-01", "2026-11-30", 1),
  step("2026-01-01", "2026-01-31", -1), step("2026-12-10", "2026-12-14", -1), step("2026-12-10", "2026-12-14", 1), step("", "", -1),
]));
""")
    assert got == [
        ["2026-11-30", "2026-11-30"], ["2026-11-01", "2026-11-30"], ["2026-12-01", "2026-12-25"],
        ["2025-12-01", "2025-12-31"], ["2026-12-05", "2026-12-09"], ["2026-12-15", "2026-12-19"], None,
    ]


@needs_node
def test_nothing_after_today_is_offered_unless_the_page_plans_ahead():
    """Trips are booked for days to come, so the MIS steps on; no other page has anything after today to show."""
    got = _node("""
istToday = () => "2026-12-25";
const day = (value, spec = {}) => ({ kind: "range", spec, boxes: value.map(one => ({ value: one })) });
process.stdout.write(JSON.stringify([
  pgBandBeside(day(["2026-12-25", "2026-12-25"]), 1), pgBandBeside(day(["2026-12-25", "2026-12-25"], { future: true }), 1),
  pgBandBeside(day(["2026-12-20", "2026-12-22"]), 1), pgBandBeside(day(["2026-12-01", "2026-12-25"]), 1),
  pgBandBeside(day(["2026-12-05", "2026-12-09"], { oneMonth: true }), -1),
]));
""")
    assert got == [None, ["2026-12-26", "2026-12-26"], ["2026-12-23", "2026-12-25"], None, ["2026-11-01", "2026-11-30"]]


# ── The pages ────────────────────────────────────────────────────────────────

def test_every_page_that_reads_by_date_has_the_one_band():
    page = _read("index.html")
    assert set(re.findall(r'class="pg-band[^"]*" id="([^"]+)"', page)) == set(BANDS)
    for band_id, name in BANDS.items():
        code, markup = _read(name), _band(page, band_id)
        assert f'pgBand("#{band_id}"' in code or 'pgBand("#" + prefix + "Band"' in code, band_id
        assert markup.count('get-data"') == 1, f"{band_id}: one Get data"
        assert not re.search(r'type="date"[^>]*onchange=|get-data"[^>]*onclick=', markup), f"{band_id}: the band hears its own boxes"


def test_no_date_filter_stands_outside_a_band():
    """Seven patterns of dates stood in seven places. A new page's dates go in a band; a form's date is not a filter."""
    page = _read("index.html")
    inside = "".join(_band(page, band_id) for band_id in BANDS)
    boxes = set(re.findall(r'type="(?:date|month)" id="([^"]+)"|id="([^"]+)" type="(?:date|month)"', page))
    outside = {one or other for one, other in boxes if f'id="{one or other}"' not in inside}
    assert outside - NOT_A_FILTER == FLEET_TRAIL, outside - NOT_A_FILTER
    assert page.count('get-data"') == len(BANDS) and "get-data" not in "".join(
        _read(path.name) for path in STATIC.glob("*.js") if path.name != "pg_band.js").replace('querySelector(".get-data")', "")


def test_the_band_stands_over_the_figures_it_asked_for():
    """The user: the dates belong above the figures. On Challans, Salary and the Debit Credit pages they stood under them."""
    page = _read("index.html")
    for band_id in set(BANDS) - {"cxdBand"}:      # the cash report is a report inside Cash Pending, under that page's own
        before = page[:page.index(f'id="{band_id}"')]
        pane = [found.start() for found in re.finditer(r'id="(?:pane-[\w-]+|\w+Pane|hrAttendance)"', before)][-1]
        assert 'class="pg-stats' not in before[pane:], f"{band_id}: figures stand over the dates"


def test_a_quick_choice_is_the_press_and_a_typed_date_waits():
    """17 and 23 Dec 2026: "unless get data is pressed app should [not] start filtering". A box changed only draws the band."""
    code = _read("pg_band.js")
    typed = code[code.index("function pgBandTyped("):code.index("// A read begins and ends")]
    assert "load()" not in typed and "pgBandShow(sel);" in typed
    for name in ("pgBandPress", "pgBandGet"):
        body = code[code.index(f"function {name}("):]
        assert "spec.load();" in body[:body.index("\n}\n")], name
    assert "Press Get data." in code and 'classList.toggle("waits", waits)' in code
    assert ".pg-band.waits" in _read("app.css")


def test_every_page_tells_the_band_what_it_has_loaded():
    """What is named is what is on the page, never what is typed: shown() reads the page's own state and not the boxes."""
    for band_id, name in BANDS.items():
        code = _read(name)
        start = code.index('pgBand("#" + prefix' if name == "eee_documents.js" else f'pgBand("#{band_id}"')
        spec = code[start:code.index("});", start)]
        assert "shown:" in spec and "load:" in spec, band_id
        shown = spec[spec.index("shown:"):].split(", waiting")[0].split(", also")[0]
        assert ".value" not in shown, f"{band_id}: {shown}"


def test_a_download_is_of_what_the_page_shows():
    """The dates typed and not read yet are not what the person is looking at."""
    for name in ("eee_cash.js", "eee_revenue.js", "eee_day.js"):
        code = _read(name)
        at = re.search(r"/export\?", code).start()
        body = code[code.rindex("\nasync function ", 0, at):at]
        assert not re.search(r'\$\("#(cx|dr|dy)(From|To|Date)"\)', body), name


def test_salary_opens_with_its_month():
    """It was the one page that opened empty."""
    assert 'if (_hr.tab === "salary" && (month || !_hr.sheet)) hrLoad();' in _read("eee_hr_attendance.js")


def test_the_seven_old_date_rows_are_gone():
    page, everything = _read("index.html"), "".join(path.read_text(encoding="utf-8") for path in sorted(STATIC.glob("*.js")))
    css = _read("app.css") + _read("eee_mobile.css")
    for gone in ("misPreset", "misShowDates", "dyPickDay", "drPeriod(", "bxMonthChanged", "dcPeriodChanged", "mPeriodPick",
                 "mShiftDay", "pgMarkChips", "cxExportDates", "dcExportDates"):
        assert gone not in page and gone not in everything, gone
    for gone in (".m-periods", ".dy-days", ".mis-dates", ".tx-filters"):
        assert gone not in css, gone
