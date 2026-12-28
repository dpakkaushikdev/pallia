"""One taxi for every wait of the app (the user, 28 Dec 2026: "when we open home page till the time map not loads we get a
empty dashbaord better show a taxi animation ... same goes at all places where ever there is a delay"). It is drawn by
``appWait`` in util.js and driven by ``api()``, so a page neither draws nor clears a loader of its own."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"
CODE = {path.name: path.read_text(encoding="utf-8") for path in [*STATIC.glob("*.js"), STATIC / "index.html"]}


def test_every_read_of_the_app_shows_the_taxi_and_no_page_has_a_loader_of_its_own():
    core = CODE["index.html"]
    assert "const done = appWaitFor(opts);" in core and "finally { done(); }" in core
    everything = "\n".join([*CODE.values(), *(path.read_text(encoding="utf-8") for path in STATIC.glob("*.css"))])
    for old in ("mis-loader", "mis-loading", "LoaderText", "ueLoader", "pgTaxi"):
        assert old not in everything, f"{old}: a second loader beside the one in util.js"
    assert everything.count('class="taxi-cab"') == 2          # util.js, and the opening screen, which stands before any script


def test_a_file_or_an_excel_is_fetched_behind_the_same_taxi():
    for name, code in CODE.items():
        for line in code.splitlines():
            if re.search(r"await fetch\(", line) and re.search(r"/export|/proof|/bill\b|/evidence", line):
                raise AssertionError(f"{name}: use waitFetch(words, url, options): {line.strip()[:120]}")


def test_the_home_is_never_an_empty_dashboard():
    shell = CODE["shell.js"]
    dash = shell[shell.index("function homeDash("):shell.index("function homeAgainst(")]
    waits, lost, drawn = dash.index("if (!_shell.sum) return"), dash.index("if (_shell.sumError) return"), dash.index("homeToday(sum)")
    assert waits < lost < drawn and 'appTaxi("Getting the dashboard…")' in dash and 'onclick="homeAgain()"' in dash
    out = shell[shell.index("function shellSignedOut("):shell.index("function shellLanding(")]
    assert "sum: null" in out and "periods: {}" in out        # the next one to sign in on this browser reads their own figures
    boot = CODE["index.html"]
    assert boot.index('id="bootTaxi"') < boot.index('id="loginPage"') and boot.count('$("#bootTaxi").hidden = true') >= 4


def test_the_taxi_waits_a_moment_stays_through_reads_in_a_row_and_leaves_with_its_page():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    probe = """
let now = 0; const timers = []; Date.now = () => now;
global.setTimeout = (fn, ms) => { timers.push({ fn, at: now + ms, on: true }); return timers.length; };
global.clearTimeout = id => { if (id) timers[id - 1].on = false; };
const go = ms => { const end = now + ms; for (;;) { const next = timers.filter(t => t.on && t.at <= end).sort((a, b) => a.at - b.at)[0]; if (!next) break; now = next.at; next.on = false; next.fn(); } now = end; };
let box = null, popups = [];
global.document = { getElementById: () => box, querySelectorAll: () => popups, createElement: () => ({ remove() { box = null; } }), body: { appendChild(one) { box = one; } } };
%s
const seen = () => (box ? box.innerHTML.match(/<span>(.*?)<\\/span>/)[1] : ""), out = {};
let done = appWaitFor({}); go(200); done(); go(500); out.quick = seen();
done = appWaitFor({ wait: "Getting <b>" }); go(300); out.shown = seen(); done(); go(100); done = appWaitFor({}); go(1000); out.row = seen(); done(); go(1000); out.over = seen();
done = appWaitFor({}); go(300); appWaitClear(); go(1000); out.left = seen(); done(); go(1000); out.late = seen();
popups = [{ getClientRects: () => [1] }]; done = appWaitFor({}); go(300); out.popup = seen(); done(); go(1000); popups = [];
const quiet = [appWaitFor({ wait: false }), appWaitFor({ method: "POST" }), appWaitFor({ method: "PUT" })]; go(500); out.quiet = seen(); quiet.forEach(end => end());
done = appWaitFor({ method: "POST", wait: "Syncing" }); go(500); out.asked = seen(); done(); go(1000);
console.log(JSON.stringify(out));
""" % CODE["util.js"]
    ran = subprocess.run(["node", "-"], input=probe, capture_output=True, text=True, encoding="utf-8")
    assert ran.returncode == 0, ran.stderr
    assert json.loads(ran.stdout) == {"quick": "", "shown": "Getting &lt;b&gt;", "row": "Getting the data…", "over": "", "left": "", "late": "",
                                      "popup": "", "quiet": "", "asked": "Syncing"}
