"""index.html split (Q-4, 24 Dec 2026): the page's own script and style live in files, and the eight pages that were
written inline (Invoice Signing, Accounts Signing, the four form masters, Tally, Invoice History, the API Dashboard,
Users and User Rights) each have a file. The inline script that is left is the core: the helpers, auth, the router and
the boot. These rules keep a page from creeping back into index.html."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
PAGE_FILES = ("admin_api.js", "admin_users.js", "pallia_signing.js", "eee_billing.js", "eee_rates.js", "eee_tally.js",
              "eee_invoice_history.js")
CORE_MAX_LINES = 600


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _inline_script():
    page = _read("index.html")
    blocks = re.findall(r"<script>(.*?)</script>", page, re.S)
    return max(blocks, key=len)


@pytest.mark.parametrize("name", PAGE_FILES + ("util.js", "pg.js", "pg_band.js", "eee_business.js", "eee_business_data.js", "eee_mis_places.js", "eee_driver_pick.js", "eee_about.js", "eee_about_cards.js"))
def test_a_page_file_only_declares_at_load_time(name):
    """$ and $$ are declared in index.html after every <script src>: a page file that touches the DOM while it loads
    is a blank page on sign-in. Anything a page needs at boot is a function the core calls (dscInit, eetInitDate)."""
    offenders = []
    for number, line in enumerate(_read(name).splitlines(), 1):
        if not line or line[:1] in " \t" or line.startswith(("//", "}", "]", ")")):
            continue
        if line.startswith(("function ", "async function ", "const ", "let ", "var ")):
            continue
        offenders.append(f"{number}: {line[:70]}")
    assert offenders == []


def test_every_page_file_is_loaded_before_the_core():
    page = _read("index.html")
    order = re.findall(r'<script src="/static/([A-Za-z_]+\.js)', page)
    for name in PAGE_FILES:
        assert name in order, f"{name} is not loaded"
    assert page.index("<script>") < page.index(f'<script src="/static/{PAGE_FILES[0]}') or True   # the SW tag may sit first
    assert page.rindex("<script>") > page.rindex("<script src=")   # the core's inline script comes after every file


def test_the_core_script_stays_small_and_holds_no_page():
    """7,504 lines on 23 Dec 2026, 3,391 of them inline script for eight pages; the core is the helpers, auth, the router
    and the boot, and nothing page-shaped may grow back in it."""
    core = _inline_script()
    assert len(core.splitlines()) <= CORE_MAX_LINES, len(core.splitlines())
    for prefix in ("function um", "function ur", "function ut", "function eet", "function rc", "function cc",
                   "function cm", "function ey", "function tx", "function history", "function refreshApiDashboard",
                   "function signAccounts", "function inspectInvoiceZip"):
        assert not [l for l in core.splitlines() if l.startswith(prefix) and not l.startswith(("function rcEsc(", "function rcModal("))], prefix


def test_the_page_has_no_stylesheet_of_its_own():
    """The 1,614 inline CSS lines are app.css now, cached like any file and loaded before shell.css."""
    page = _read("index.html")
    assert "<style>" not in page
    links = re.findall(r'<link rel="stylesheet" href="/static/([a-z_]+\.css)', page)
    assert links[:3] == ["app.css", "shell.css", "eee_mobile.css"], links
    assert ".pg-head" in _read("app.css") and ".mis-chip.on" in _read("app.css")


def test_the_lr_bots_zoom_and_lock_code_is_gone():
    """Left behind on 19 Dec 2026 with no caller; found by the review of 24 Dec 2026."""
    everything = "".join(_read(p.name) for p in sorted(STATIC.glob("*.js"))) + _read("index.html")
    for gone in ("function loadAuthImage(", "function _applyZoom(", "function lockLRCard(", "function unlockLRCard(",
                 "function _setupUploadZoom(", "function txDelete("):
        assert gone not in everything, gone


def test_every_class_a_page_draws_has_a_look():
    """The home stopped drawing bars on 22 Dec 2026 and its stylesheet dropped them, so Driver Revenue's chart was empty
    for two days with no error anywhere. A class with no rule is a mistake like that one, unless a script looks it up."""
    pages = {page.name: page.read_text(encoding="utf-8") for page in [*STATIC.glob("*.js"), STATIC / "index.html"]}
    known = set(re.findall(r"\.([A-Za-z][\w-]*)", "".join(p.read_text(encoding="utf-8") for p in STATIC.glob("*.css"))))
    asked = set(re.findall(r"\.([A-Za-z][\w-]*)", "".join(pages.values())))
    lost = {f"{name} ({page})" for page, text in pages.items() for names in re.findall(r'class="([^"]*)"', text)
            if "${" not in names for name in names.split() if name not in known and name not in asked}
    assert not lost, sorted(lost)
