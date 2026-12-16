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


@pytest.mark.parametrize("script", ["eee_cash.js", "eee_ops.js", "eee_mobile.js", "shell.js", "eee_dalmia.js", "eee_decathlon.js", "eee_fleet.js"])
def test_every_element_a_script_looks_up_is_in_the_page(script):
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    in_page = set(re.findall(r'\bid="([^"]+)"', page))
    code = (STATIC / script).read_text(encoding="utf-8")
    # Elements the script writes into the page itself: id="..." in its markup, or element.id = "...".
    own = set(re.findall(r'\bid\s*=\s*"([A-Za-z][\w-]*)"', code))
    assert sorted(set(LOOKUP.findall(code)) - in_page - own - MADE_BY_SCRIPT) == []


def test_no_id_is_used_twice_in_the_operations_panes():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'\bid="((?:cx|dc|ak|io)[A-Z][^"]*)"', page)
    assert sorted({one for one in ids if ids.count(one) > 1}) == []
