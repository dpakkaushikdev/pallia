"""One message and one question for the whole app (Q-5, 24 Dec 2026): appSay, ask and askText in util.js.

Before this there were 21 page-level message functions writing into 21 strips, four mechanisms in all, 45 native
alert/confirm boxes (an OS dialog with OK/Cancel on a phone, where the app's own dialog has Delete/Keep), and an
error nobody caught left a half-drawn page and said nothing. The page names stay as one-line aliases of appSay, so
no caller changed; a failed load carries Retry; these rules keep a second mechanism from growing back.
"""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
# Every former page strip writer, now a one-line alias of appSay.
SAYERS = {
    "eee_mis.js": ("misMessage", "mgMessage"), "eee_ops.js": ("dcSay",), "eee_cash.js": ("cxSay",),
    "eee_mobile.js": ("mToast",), "eee_assets.js": ("akSay",), "eee_khata.js": ("khSay",), "eee_expenses.js": ("bxSay",),
    "eee_gate.js": ("gtSay",), "eee_challans.js": ("chSay",), "eee_spares.js": ("spSay",), "eee_maint.js": ("mjSay",),
    "eee_hr.js": ("hrSay",), "eee_hr_attendance.js": ("atSay",), "eee_hiring.js": ("dhSay",), "eee_day.js": ("dySay",),
    "eee_revenue.js": ("drSay",), "eee_driver_master.js": ("dmMessage",), "eee_attendance_master.js": ("amMessage",),
    "eee_vehicles.js": ("vmMessage",), "eee_fleet.js": ("flSay",), "eee_health.js": ("hlSay",), "eee_documents.js": ("edStatus",),
    "eee_capgemini.js": ("cgMessage",), "eee_dalmia.js": ("dlMessage",), "eee_decathlon.js": ("dtMessage",),
    "admin_users.js": ("urSay", "usersSay"), "eee_rates.js": ("rcShowMsg", "ccShowMsg", "cmShowMsg", "eyMessage"),
    "eee_tally.js": ("txShowMsg",), "eee_invoice_history.js": ("historyShowMsg",),
}


STRIPS = ['misMsg', 'atMessage', 'chMessage', 'drMessage', 'dyMessage', 'bxMessage', 'mjMessage', 'spMessage', 'khMessage', 'flMessage', 'gtMessage', 'akMessage', 'dcMessage', 'cxMessage', 'histMsg', 'txMsg', 'rcMsg', 'eyMsg', 'mgMsg', 'cgMsg', 'dlMsg', 'dtMsg', 'cmMsg', 'vmMsg', 'dmMsg', 'amMsg', 'ccMsg', 'hlMessage', 'edStatus', 'usersMessage', 'urMessage', 'hrMessage']


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _files():
    return sorted(STATIC.glob("*.js")) + [STATIC / "index.html"]


def test_no_native_dialog_anywhere():
    """window.alert, confirm and prompt are gone: the app asks with its own dialog and tells with its own toast."""
    found = []
    for path in _files():
        if path.name == "sw.js":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("//")[0]
            if re.search(r"(?<![\w.$])(?:window\.)?(alert|confirm|prompt)\s*\(", code):
                found.append(f"{path.name}:{number}: {line.strip()[:90]}")
    assert found == []


def test_every_page_message_is_the_one_toast():
    wrong = []
    for file, names in SAYERS.items():
        lines = _read(file).splitlines()
        for name in names:
            found = [l for l in lines if l.startswith(f"function {name}(")]
            if len(found) != 1:
                wrong.append(f"{file}: {name} defined {len(found)} times")
                continue
            code = re.sub(r"\s*//.*$", "", found[0]).rstrip()
            if "appSay(" not in code or not code.endswith("}"):
                wrong.append(f"{file}: {name} is not a one-line call of appSay: {found[0][:90]}")
    assert wrong == []


def test_no_page_keeps_a_message_strip_of_its_own():
    """A strip div nothing writes to is dead markup; a strip something still writes to is a second mechanism."""
    page = _read("index.html")
    scripts = "".join(_read(p.name) for p in sorted(STATIC.glob("*.js")))
    strips = [sid for sid in STRIPS if f'id="{sid}"' in page]
    assert strips == [], f"message strips still in the page: {strips}"
    writers = [sid for sid in STRIPS + ["mToast"] if re.search(r"[\"'#]" + sid + r"\b", scripts)]
    assert writers == [], f"a script still writes to a strip: {writers}"


def test_a_failed_load_offers_retry():
    """The main loaders report their failure with a Retry: the one thing a user can do about a bad connection."""
    for file, loader, sayer in (("eee_cash.js", "cxLoad", "cxSay"), ("eee_ops.js", "dcLoad", "dcSay"), ("eee_mis.js", "misLoad", "misMessage"),
                                ("eee_challans.js", "chLoad", "chSay"), ("eee_hr.js", "hrLoad", "hrSay"), ("eee_tally.js", "txLoad", "txShowMsg")):
        code = _read(file)
        body = code[code.index(f"function {loader}("):]
        body = body[:body.index("\nfunction ") if "\nfunction " in body else len(body)]
        assert re.search(sayer + r"\([^;]*\(\) => " + loader + r"\(", body), f"{file}: {loader} reports a failure with no Retry"


def test_the_core_tells_an_uncaught_error_once():
    page = _read("index.html")
    assert 'window.addEventListener("error"' in page and 'window.addEventListener("unhandledrejection"' in page
    assert "function reportUncaught(" in page and "_lastUncaught < 5000" in page


def test_util_js_declares_the_three():
    util = _read("util.js")
    for name in ("function appSay(", "function ask(", "function askText("):
        assert name in util
    assert "#appToasts" in _read("app.css") and "body.m-on #appToasts" in _read("eee_mobile.css")
