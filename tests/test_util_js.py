"""app/static/util.js (Q-2, 24 Dec 2026): the one copy of escaping, money, numbers and the words for a date.

Before it there were 15 escape functions, 12 money formatters, 20 date formatters and 5 "today in India" helpers,
each a little different. The page-prefixed names stay as one-line aliases; these rules keep a second copy from
growing back and check the words the helpers give, in Node, so a browser's locale tables are never what decides them.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
UTIL = ("esc", "fmtNum", "fmtMoney", "istDate", "istToday", "shiftDay", "dayText", "dayShort", "dayWeek", "dmyText",
        "monthText", "whenText")
# Every helper that used to be a copy, and the util function its one-line alias must call.
ALIASES = {
    "index.html": {"today": "istToday", "rcEsc": "esc"},
    "pallia_signing.js": {"escapeZipFilename": "esc"},
    "eee_tally.js": {"txMoney": "fmtMoney"},
    "eee_invoice_history.js": {"historyMoney": "fmtMoney"},
    "admin_users.js": {"umDayText": "dmyText"},
    "pg.js": {"pgEsc": "esc", "pgNum": "fmtNum"},
    "shell.js": {"shellEsc": "esc", "shellNum": "fmtNum", "shellMonthName": "monthText", "shellToday": "dayWeek",
                 "shellDay": "dayShort"},
    "eee_hr.js": {"hrEsc": "esc", "hrToday": "istToday", "hrMoney": "fmtMoney", "hrDayText": "dayText", "hrMonthText": "monthText"},
    "eee_mis.js": {"misIso": "istDate", "misIstToday": "istToday", "misShift": "shiftDay", "misDmy": "dmyText",
                   "misDay": "dayWeek", "misCount": "fmtNum", "misMoney": "fmtMoney"},
    "eee_ops.js": {"dcMonthText": "monthText", "dcDayText": "dayText", "dcToday": "istToday"},
    "eee_cash_report.js": {"cxdToday": "istToday"},
    "eee_assets.js": {"akNum": "fmtNum", "akRupees": "fmtMoney"},
    "eee_day.js": {"dyNum": "fmtNum", "dyShift": "shiftDay"},
    "eee_revenue.js": {"ueNum": "fmtNum", "ueMonthText": "monthText", "drShiftDay": "shiftDay"},
    "eee_vehicles.js": {"vmEsc": "esc", "vmNum": "fmtNum", "vmWhen": "whenText", "vmDay": "dayText", "vmDmy": "dmyText"},
    "eee_gate.js": {"gtEsc": "esc", "gtNum": "fmtNum"},
    "eee_fleet.js": {"flWhen": "whenText"},
    "eee_health.js": {"hlWhen": "whenText"},
    "eee_maint.js": {"mjEsc": "esc", "mjWhen": "whenText"},
    "eee_driver.js": {"dvDay": "dayText", "dvWhen": "whenText"},
    "eee_driver_master.js": {"dmEsc": "esc", "dmDate": "dayText"},
    "eee_hiring.js": {"dhDayText": "dmyText"},
    "eee_challans.js": {"chMonthText": "monthText"},
    "eee_hr_attendance.js": {"atMonthText": "monthText", "atDayText": "dayWeek"},
    "eee_khata.js": {"khMonthText": "monthText"},
    "eee_expenses.js": {"bxEsc": "esc", "bxMonthText": "monthText"},
    "eee_spares.js": {"spEsc": "esc"},
    "eee_attendance_master.js": {"amEsc": "esc"},
    "eee_faces.js": {"faceEsc": "esc"},
    "eee_driver_pick.js": {"driverPickEsc": "esc"},
    "pallia_verification.js": {"pEscape": "esc"},
    "eee_documents.js": {"edEscape": "esc", "edToday": "istToday"},
}


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def test_util_js_only_declares_at_load_time():
    offenders = []
    for number, line in enumerate(_read("util.js").splitlines(), 1):
        if not line or line[:1] in " \t" or line.startswith(("//", "}")):
            continue
        if line.startswith(("function ", "const ", "let ", "var ")):
            continue
        offenders.append(f"{number}: {line[:60]}")
    assert offenders == []


def test_util_js_is_the_first_script_loaded():
    order = re.findall(r'<script src="/static/([A-Za-z_]+\.js)', _read("index.html"))
    assert order[0] == "util.js", order[:3]


def test_every_former_copy_is_a_one_line_alias_of_util():
    """A helper that grows a body of its own again is a second copy, which is what this step removed."""
    wrong = []
    for file, names in ALIASES.items():
        lines = _read(file).splitlines()
        for name, target in names.items():
            found = [l for l in lines if l.startswith((f"function {name}(", f"const {name} ="))]
            if len(found) != 1:
                wrong.append(f"{file}: {name} defined {len(found)} times")
            else:
                code = re.sub(r"\s*//.*$", "", found[0]).rstrip()
                if f"{target}(" not in code or not code.endswith(("}", ";")):
                    wrong.append(f"{file}: {name} is not a one-line call of {target}: {found[0][:80]}")
    assert wrong == []


def test_no_file_but_util_js_escapes_or_names_a_month_itself():
    """The escape regex and the month names exist once. A page wanting either calls util.js."""
    copies = []
    for path in sorted(STATIC.glob("*.js")) + [STATIC / "index.html"]:
        if path.name == "util.js":
            continue
        text = path.read_text(encoding="utf-8")
        if "/[&<>\"']/g" in text:
            copies.append(f"{path.name}: its own escape")
        if '"Jan", "Feb"' in text or '"January", "February"' in text:
            copies.append(f"{path.name}: its own month names")
    assert copies == []


def test_no_inline_handler_carries_a_value():
    """onclick="fn('${name}')" is the one injection class the app had (Q-3): HTML-escaping does nothing inside it,
    because the browser decodes the entities before the JS parser reads the string. A handler that carries a value
    is `${onAttr("fn", value)}` -- the value rides as JSON in a data attribute and onFire calls the function."""
    found = []
    for path in sorted(STATIC.glob("*.js")) + [STATIC / "index.html"]:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for hit in re.finditer(r'(?<![\w-])on[a-z]+="[^"]*\$\{', line):
                found.append(f"{path.name}:{number}: {line[hit.start():hit.start() + 70]}")
    assert found == []


def test_no_popup_stops_a_click_from_reaching_the_document():
    """onAttr's buttons are answered by one listener on the document, so a box that stops its clicks kills every such
    button inside it, silently (24 Dec 2026: the client and branch of a cash collection, a driver's documents, the
    phone's filter sheet). A backdrop closes on a click of its own instead: `if (event.target === this) close()`."""
    stopped, closes_on_any_click = [], []
    for path in sorted(STATIC.glob("*.js")) + [STATIC / "index.html"]:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r'onclick="event\.stopPropagation\(\);?"', line):
                stopped.append(f"{path.name}:{number}")
            for tag in re.findall(r'<div [^>]*(?:modal-backdrop|id="mSheet")[^`]*?>', line.replace("=>", "")):
                handler = re.search(r'onclick="([^"]*)"', tag)
                if handler and not handler.group(1).startswith("if (event.target === this) "):
                    closes_on_any_click.append(f"{path.name}:{number}: {handler.group(1)}")
    assert stopped == [] and closes_on_any_click == []
    signing = _read("pallia_signing.js")
    assert "event.target === event.currentTarget" in signing and 'addEventListener("click", closeZipSignModal)' not in signing


def test_the_document_fires_the_handlers_once():
    page = _read("index.html")
    assert page.count('onFire(event, "click")') == 1 and page.count('onFire(event, "change")') == 1


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is not installed on this PC")
def test_the_words_the_helpers_give():
    """Checked in Node: the output is built from the ISO text and the month tables, never from a locale."""
    script = _read("util.js") + """
const out = {
  esc: esc("O'Brien <b> & \\"x\\""), escNull: esc(null),
  num: fmtNum(1234567.891, { places: 2 }), numExact: fmtNum(1234.5, { places: 2, exact: true }),
  numBlank: fmtNum(""), numNull: fmtNum(null, { blank: "none" }), numNaN: fmtNum("abc"),
  money: fmtMoney(1234.5, { places: 2 }), moneyZero: fmtMoney(0), moneyMinus: fmtMoney(-1234.5, { places: 2 }),
  moneyBlank: fmtMoney(null), moneyBare: fmtMoney(99.5, { symbol: "", places: 2, exact: true }),
  day: dayText("2026-12-07"), dayStamp: dayText("2026-12-07T14:30:00"), dayJunk: dayText("soon"),
  short: dayShort("2026-09-01"), week: dayWeek("2026-11-19"), weekLong: dayWeek("2026-12-24", true),
  dmy: dmyText("2026-12-07"), month: monthText("2026-12"), monthShort: monthText("2026-12-15", true), monthNone: monthText(""),
  when: whenText("2026-12-07T14:30"), whenYear: whenText("2026-12-07T14:30", { year: true }),
  whenSec: whenText("2026-12-07T14:30:05", { seconds: true }), whenZ: whenText("2026-12-07T09:00:00Z"),
  whenOffset: whenText("2026-12-07T09:00:00+00:00"), whenMicro: whenText("2026-12-07T09:00:00.123456"), whenJunk: whenText("2026-12-07"),
  shift: shiftDay("2026-12-31", 1), shiftBack: shiftDay("2026-03-01", -1),
  today: istToday(), istDate: istDate(new Date("2026-12-24T19:00:00Z")),
  onAttr: onAttr("vmPapers", "O'Brien <x>", 3, true),
};
process.stdout.write(JSON.stringify(out));
"""
    got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert got == {
        "esc": "O&#39;Brien &lt;b&gt; &amp; &quot;x&quot;", "escNull": "",
        "num": "12,34,567.89", "numExact": "1,234.50", "numBlank": "–", "numNull": "none", "numNaN": "–",
        "money": "₹1,234.5", "moneyZero": "₹0", "moneyMinus": "-₹1,234.5", "moneyBlank": "–", "moneyBare": "99.50",
        "day": "7 Dec 2026", "dayStamp": "7 Dec 2026", "dayJunk": "soon",
        "short": "1 Sep", "week": "Thu 19 Nov", "weekLong": "Thursday, 24 December",
        "dmy": "07/12/2026", "month": "December 2026", "monthShort": "Dec 2026", "monthNone": "",
        "when": "7 Dec, 14:30", "whenYear": "7 Dec 2026, 14:30", "whenSec": "7 Dec, 14:30:05", "whenZ": "7 Dec, 14:30",
        "whenOffset": "7 Dec, 14:30", "whenMicro": "7 Dec, 09:00", "whenJunk": "",
        "shift": "2027-01-01", "shiftBack": "2026-02-28",
        "today": got["today"], "istDate": "2026-12-25",
        "onAttr": 'data-fn="vmPapers" data-args="[&quot;O&#39;Brien &lt;x&gt;&quot;,3,true]"',
    }
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", got["today"])
