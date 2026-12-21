"""The page scripts look elements up by id: every id they name must be in the page.

On 8 Dec 2026 a clean-up of index.html left the Cash Collection pane with another pane's loader id, and the
list could not load: the script stopped at an element that was not there.
"""
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
LOOKUP = re.compile(r'\$\("#([A-Za-z][\w-]*)"\)')
# The two card lists eee_mobile.js adds to the panes, their ids given from a variable.
MADE_BY_SCRIPT = {"cxMobile", "dcMobile"}


@pytest.mark.parametrize("script", ["eee_cash.js", "eee_ops.js", "eee_mobile.js", "shell.js", "eee_dalmia.js", "eee_decathlon.js", "eee_fleet.js", "eee_gate.js", "eee_expenses.js", "eee_vehicles.js", "eee_driver_master.js", "eee_masters.js", "eee_revenue.js", "eee_driver.js", "eee_attendance_master.js", "eee_maint.js", "eee_spares.js"])
def test_every_element_a_script_looks_up_is_in_the_page(script):
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    in_page = set(re.findall(r'\bid="([^"]+)"', page))
    code = (STATIC / script).read_text(encoding="utf-8")
    # Elements the script writes into the page itself: id="..." in its markup, or element.id = "...".
    own = set(re.findall(r'\bid\s*=\s*"([A-Za-z][\w-]*)"', code))
    # The shell draws the home for everyone (the driver's card, #dvDash), so what it draws is in the page too.
    own |= set(re.findall(r'\bid\s*=\s*"([A-Za-z][\w-]*)"', (STATIC / "shell.js").read_text(encoding="utf-8")))
    assert sorted(set(LOOKUP.findall(code)) - in_page - own - MADE_BY_SCRIPT) == []


def test_every_dsc_pin_box_the_signing_script_names_is_in_the_page():
    """19 Dec 2026: deleting the Pallia billing pipeline took the single-PDF form's `pinInput` box with it,
    but `dscFields` still named it, so `getElementById(inputId).after(row)` threw on every sign-in."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    in_page = set(re.findall(r'\bid="([^"]+)"', page))
    block = re.search(r"const dscFields = \{(.*?)\};", page, re.S).group(1)
    block = re.sub(r"//[^\n]*", "", block)          # a comment in the map names no box
    named = re.findall(r"([A-Za-z]\w*)\s*:", block)
    assert named and sorted(set(named) - in_page) == []


def test_no_id_is_used_twice_in_the_operations_panes():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'\bid="((?:cx|dc|ak|io)[A-Z][^"]*)"', page)
    assert sorted({one for one in ids if ids.count(one) > 1}) == []


def test_the_phones_yesterday_chip_does_not_lose_a_day():
    """The user, 17 Dec 2026: Yesterday showed 15 Dec when yesterday was the 16th. Local midnight read back
    through toISOString is 18:30 the day before in India, so a day is shifted in UTC on both sides."""
    code = (STATIC / "eee_mobile.js").read_text(encoding="utf-8")
    assert "function mShiftDay(" in code and 'new Date(`${iso}T00:00:00Z`)' in code
    assert "mShiftDay(today, -1)" in code
    # No local-midnight date is turned back into text through UTC.
    assert 'new Date(`${today}T00:00:00`); day.setDate(day.getDate() - 1); const text = day.toISOString()' not in code
