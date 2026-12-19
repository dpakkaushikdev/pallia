"""The shared page code (app/static/pg.js, 19 Dec 2026) and the rules a page on the standard must keep.

The user, 19 Dec 2026: "make pages as same as possible". pg.js is what makes that cheap — one stat card,
one row, one table, one Filters dialog for every page. These guard the three ways it can quietly break.
"""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_pg_js_only_declares_at_load_time():
    """$ and $$ are declared in index.html after every <script src>, so pg.js must not touch the DOM while
    it loads. Anything else is a blank page on sign-in, with no error anyone would recognise."""
    offenders = []
    for number, line in enumerate(_read("pg.js").splitlines(), 1):
        if not line or line[:1] in " \t" or line.startswith(("//", "}")):
            continue
        if line.startswith(("function ", "const ", "let ", "var ")):
            continue
        offenders.append(f"{number}: {line[:60]}")
    assert offenders == []


def test_pg_js_is_loaded_before_the_pages_that_use_it():
    page = _read("index.html")
    order = re.findall(r'<script src="/static/([A-Za-z_]+\.js)', page)
    assert "pg.js" in order, "pg.js is not loaded"
    assert order.index("pg.js") < order.index("eee_hr_filter.js")


def test_a_table_that_hides_on_a_phone_has_cards_behind_it():
    """body.m-on .pg-body:not(.pg-sheet) table {display:none} — so a .pg-body holding a table and no
    .pg-list is a blank page on a phone. This is the bug eee_day.js shipped with."""
    page = _read("index.html")
    blocks = re.findall(r'<div class="pg-body([^"]*)"[^>]*>(.*?)(?=<div class="pg-body|\Z)', page, re.S)
    missing = [extra for extra, body in blocks
               if "pg-sheet" not in extra and "<table" in body and "pg-list" not in body]
    assert missing == []


def test_hiding_a_column_keeps_its_filter():
    """hrPassesColumns must read table.all, not table.columns: a column hidden from the chooser still
    filters, or rows the user had filtered away come back without a word."""
    code = _read("eee_hr_filter.js")
    assert "(table.all || table.columns).every" in code
    assert "table.all = table.columns" in code


def test_what_a_user_keeps_of_a_table_is_the_layout_and_not_the_filters():
    """The user, 17 Dec 2026, on fetching: a page must open in a state you can trust. A filter remembered
    from Friday is read on Monday as a wrong total, so only the columns and the sort are kept."""
    code = _read("eee_hr_filter.js")
    saved = re.search(r"function hrViewSave\(table\) \{(.*?)\n\}", code, re.S).group(1)
    assert '"cols"' in saved or "cols:" in saved
    assert "sort" in saved
    assert "filters" not in saved
    assert "state.q" not in saved


def test_the_filters_dialog_fetches_only_when_search_is_pressed():
    """The user, 17 Dec 2026: "unless get data is pressed app should [not] start filtering ... it will help
    us control unwanted egress". A box changing marks the dialog dirty and nothing else."""
    code = _read("pg.js")
    search = re.search(r"function pgFiltersSearch\(id\) \{(.*?)\n\}", code, re.S).group(1)
    assert "onSearch" in search
    # Every mention of it is inside that one function: nothing else in the file can start a fetch.
    assert code.count("spec.onSearch") == search.count("spec.onSearch")
    dirty = re.findall(r'box\.addEventListener\("(?:input|change)", \(\) => ([^)]+)\)', code)
    assert dirty and all("pgFiltersDirty" in one for one in dirty)
