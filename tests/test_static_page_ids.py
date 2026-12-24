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


@pytest.mark.parametrize("script", ["eee_cash.js", "eee_cash_report.js", "eee_ops.js", "eee_challans.js", "eee_khata.js", "eee_day.js", "eee_hr.js", "eee_hr_attendance.js", "eee_hiring.js", "eee_mis.js", "eee_assets.js", "admin_users.js", "eee_mobile.js", "shell.js", "eee_dalmia.js", "eee_decathlon.js", "eee_fleet.js", "eee_gate.js", "eee_expenses.js", "eee_vehicles.js", "eee_driver_master.js", "eee_masters.js", "eee_revenue.js", "eee_business.js", "eee_driver.js", "eee_attendance_master.js", "eee_maint.js", "eee_spares.js"])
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
    script = (STATIC / "pallia_signing.js").read_text(encoding="utf-8")   # the signing script left index.html on 24 Dec 2026 (Q-4)
    block = re.search(r"const dscFields = \{(.*?)\};", script, re.S).group(1)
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


def test_every_helper_the_page_calls_is_defined():
    """A helper the app calls but nobody defines is a page that dies at the first click, and no test sees it.
    On 19 Dec 2026 the LR bot's block took ``_arrayBufferToBase64`` with it and left four callers behind in
    the signing code, so from that day **every EEE-Taxi invoice signed with the DSC failed** with
    "_arrayBufferToBase64 is not defined" and the failed batch's numbers were spent. The app's own private
    helpers are the ones named with a leading underscore, so they can be checked by name."""
    files = sorted(STATIC.glob("*.js")) + [STATIC / "index.html"]
    code = {one.name: one.read_text(encoding="utf-8") for one in files}
    whole = "\n".join(code.values())
    defined = set(re.findall(r"\bfunction\s+(_\w+)\s*\(", whole))
    defined |= set(re.findall(r"\b(?:const|let|var)\s+(_\w+)\s*=", whole))
    missing: dict[str, set] = {}
    for name, text in code.items():
        for found in re.finditer(r"(?<![\w.$])(_[A-Za-z]\w*)\s*\(", text):
            if found.group(1) not in defined:
                missing.setdefault(found.group(1), set()).add(name)
    assert missing == {}, {key: sorted(value) for key, value in missing.items()}


def test_the_signing_pages_can_turn_a_pdf_into_base64():
    """The one helper and its four callers, named here so a deletion has to notice them."""
    assert "function _arrayBufferToBase64(buffer)" in (STATIC / "pallia_signing.js").read_text(encoding="utf-8")
    everything = "".join(path.read_text(encoding="utf-8") for path in sorted(STATIC.glob("*.js")) + [STATIC / "index.html"])
    assert everything.count("_arrayBufferToBase64(") == 5
