"""The shared page code (app/static/pg.js, 19 Dec 2026) and the rules a page on the standard must keep.

The user, 19 Dec 2026: "make pages as same as possible". pg.js is what makes that cheap — one stat card,
one row, one table, one page turner for every page. These guard the three ways it can quietly break.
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


def _text(path):
    """Any file of the project, for a test that spans the browser and the server."""
    return (Path(__file__).resolve().parents[1] / path).read_text(encoding="utf-8")


# ── UI-4 icons (19 Dec 2026) ──────────────────────────────────────────────────

def _shell_icons():
    """Every page's and every group's glyph name, from SHELL_GROUPS in shell.js."""
    code = _read("shell.js")
    block = code[code.index("const SHELL_GROUPS = ["):code.index("\n];", code.index("const SHELL_GROUPS = ["))]
    pages, groups = {}, {}
    for line in block.splitlines():
        found = re.search(r'\{ id: "([\w.-]+)", label: "[^"]*", title: "[^"]*", icon: "([\w-]+)"', line)
        if found:
            groups[found.group(1)] = found.group(2)
            continue
        found = re.search(r'\{ id: "([\w.-]+)", label: "[^"]*", icon: "([\w-]+)"', line)
        if found:
            pages[found.group(1)] = found.group(2)
    # A group line carries title: and no address of its own; 19 Dec 2026 took business: off it,
    # as every group is now a module in its own right.
    assert len(pages) > 35 and len(groups) == 12
    return pages, groups


def test_no_two_pages_wear_the_same_icon():
    """UI-4: a tile is read by its glyph before its label, so two pages sharing one is two pages that look
    like the same page. The group glyphs exist so that a group of several pages is not also one of
    them; a group of one page IS that page on the rail (railPick opens it, with no flyout), so it
    wears that page's glyph."""
    pages, groups = _shell_icons()
    seen = {}
    for page, icon in pages.items():
        seen.setdefault(icon, []).append(page)
    assert sorted(one for one in seen.values() if len(one) > 1) == []
    code = _read("shell.js")
    block = code[code.index("const SHELL_GROUPS = ["):]
    for group, icon in groups.items():
        inside = re.search(r'\{ id: "%s", label.*?\n  \] \}' % re.escape(group), block, re.S).group(0)
        inside = inside.split("pages: [")[1]
        if inside.count("{ id:") == 1:
            continue
        assert 'icon: "%s"' % icon not in inside, group


def test_every_icon_a_page_names_is_drawn():
    pages, groups = _shell_icons()
    code = _read("shell.js")
    drawn = set(re.findall(r"^  '?([\w-]+)'?: '", code, re.M))
    missing = sorted({*pages.values(), *groups.values()} - drawn)
    assert missing == []


# ── UI-9 one stat card (19 Dec 2026) ─────────────────────────────────────────

# What each page called its own copy of pgStat before UI-9 retired them.
RETIRED_CARDS = ("akStat", "akPlainStat", "gtStat", "bxStat", "vmStat", "mstDashCard", "dyCard")
CARD_PAGES = ("eee_assets.js", "eee_gate.js", "eee_expenses.js", "eee_vehicles.js", "eee_masters.js",
              "eee_day.js", "eee_driver_master.js")


def test_no_page_writes_its_own_stat_card():
    """Six pages each hand-wrote the same card, so they drifted: one was clickable and another was not, one
    had a corner radius the next lacked, and a fix to one fixed none of the others. pgCards is the card."""
    for name in CARD_PAGES:
        code = _read(name)
        for gone in RETIRED_CARDS:
            assert f"function {gone}(" not in code, (name, gone)
        assert "pgCards(" in code, name


# The strip of stat cards at the top of each page. (#akItemCards is the phone's list of item rows, and
# #ccDash and the rate masters' #*Dash strips are drawn by the same call.)
CARD_STRIPS = ("#akCards", "#akBillCards", "#akIssueCards", "#gtCards", "#bxCards", "#vmCards", "#dyCards")


def test_the_cards_of_a_page_are_drawn_by_pgcards_not_by_innerhtml():
    """A card wired with its own inline onclick puts the key in an HTML attribute, which is what pgOn was
    built to stop. No stat strip may have its innerHTML assigned any more."""
    for name in CARD_PAGES:
        code = _read(name)
        for strip in CARD_STRIPS:
            assert f'$("{strip}").innerHTML' not in code, (name, strip)
    drawn = "".join(_read(name) for name in CARD_PAGES)
    for strip in CARD_STRIPS:
        assert f'pgCards("{strip}"' in drawn, strip


def test_the_day_report_is_on_the_one_card_too():
    """.mis-card was a second card standard living only on the Day report."""
    assert "mis-card" not in _read("eee_day.js")


# ── UI-7 the module tier (19 Dec 2026) ───────────────────────────────────────

def _shell_groups():
    """Each group of SHELL_GROUPS as its source line, by id."""
    code = _read("shell.js")
    block = code[code.index("const SHELL_GROUPS = ["):code.index("\n];", code.index("const SHELL_GROUPS = ["))]
    # A group's header runs from its id to its pages, over more than one line since UI-7.
    found = dict(re.findall(r'\{ id: "([\w.-]+)", label: "[^"]*", title: "[^"]*", icon: "[\w-]+"(.*?)pages: \[',
                            block, re.S))
    return found, block


def test_the_home_fills_the_window():
    """The user, 19 Dec 2026: "half of my window is empty". #homePane was capped at 1180px, and the first
    fix (margin-inline:auto) was worse: it is a flex item of #contentArea, where an auto cross-axis margin
    cancels the stretch and shrinks the pane to its content (775px of 1298px). Width plus align-self is
    what centres a flex item without narrowing it."""
    css = _read("shell.css")
    rule = re.search(r"#homePane \{[^}]*\}", css).group(0)
    assert "width: 100%" in rule and "align-self: center" in rule
    assert "margin-inline: auto" not in rule
    assert "max-width: 2200px" in rule      # the same cap the pages use, so a line is never a monitor wide


# ── the Control room's two zones (22 Dec 2026) ────────────────────────────────


def test_the_home_has_a_zone_no_period_chip_moves():
    """The user, 22 Dec 2026: "make sure some things matter for today only ... need fix wont change with
    filter it s for current data", then "today first the top bar". So the dashboard is two zones: the band
    across the top and Needs someone are the state of things (``_shell.sum``), and everything under the
    chips is the period (``_shell.periods``)."""
    code = _read("shell.js")
    assert "HOME_PERIODS" in code and "function homePeriodPick(" in code
    for chip in ("today", "yesterday", "month", "last_month"):
        assert f'id: "{chip}"' in code, chip
    # The band and Needs someone are built from the summary, never from the period block.
    band = code[code.index("function homeToday("):code.index("// ---- the revenue panel")]
    assert "per." not in band and "_shell.period" not in band
    dash = code[code.index("function homeDash("):code.index('// "8% more than')]
    attention = dash[dash.index("const attention = ["):dash.index("const attentionHtml")]
    assert "per." not in attention and "_shell.period" not in attention
    # The band comes before the chips, which come before everything they move.
    assert dash.index("homeToday(sum)") < dash.index("${period}") < dash.index("homeRevenue(per)")
    assert ".dash-today > * {" in _read("shell.css")


def test_a_period_chip_is_asked_for_once_and_then_kept():
    """A chip is itself the deliberate press, so it fetches at once -- but the browser keeps what each one
    answered, and the chip the home opens on rides with the summary, so a sign-in is still one request."""
    code = _read("shell.js")
    assert "periods: {}" in code                                     # the cache
    assert "if (_shell.periods[name]) return Promise.resolve" in code  # held: no second request
    assert "shellKeepPeriod(_shell.sum.period)" in code              # the opening chip rides with /summary
    assert "if (!held) shellPeriod(name)" in code                    # and only a new chip is asked for


def test_the_home_chips_wear_the_apps_one_chip():
    """One chip look for the whole app: .mis-chip, lit by the single .mis-chip.on rule in index.html."""
    code = _read("shell.js")
    assert 'class="mis-chip${_shell.period === one.id ? " on" : ""}"' in code
    assert "dash-chip.on" not in _read("shell.css")   # no second lit-chip rule of the home's own


def test_the_two_columns_of_the_dashboard_are_the_same_height():
    """The user, 22 Dec 2026: "there is empty space between today by client and day wise revenue". The
    band was ``align-items: start`` with a fixed-height chart beside a list that grows a row at a time, so
    the shorter column left a gap. Both cards now stretch and the bars take the slack."""
    css = _read("shell.css")
    assert "#homePane .dash-main { align-items: stretch; }" in css
    assert "#homePane .dash-main > .dash-card { display: flex; flex-direction: column; }" in css
    assert re.search(r"\.dash-trend \{[^}]*flex: 1[^}]*\}", css)
    # ... and only on the home: three Overview tabs draw with the same classes and must not move.
    rule = re.search(r"^\.dash-main \{[^}]*\}", css, re.M).group(0)
    assert "align-items: start" in rule


def test_the_top_cards_follow_the_period_and_say_what_is_not_closed_yet():
    """The user, 22 Dec 2026: "today by client isnt moving with any filter ?". Top clients reads the
    period block like everything else in that zone, and because a duty is closed the next day it says how
    many are still open rather than printing a column of zeroes that reads as "nothing earned"."""
    code = _read("shell.js")
    clients = code[code.index("function homeClients("):code.index("// ---- the podium")]
    assert "function homeMix(" in code and "function homeHours(" in code
    assert "per.clients" in clients and "per.label" in clients
    assert "still open" in clients and "none closed yet" in clients
    assert "homeClients(per)" in code and "homePodium(per)" in code   # both take the period, not the summary


def test_the_top_drivers_lead_the_page_with_a_big_face_in_a_ring():
    """The user, 22 Dec 2026: "Shouldnt top 3 Drivers be at top with a better boundry around a bigger face
    picture ... there face could have been shown as already available". The photo is the hiring one the
    Driver master and the trip form already show, fetched once a visit by eee_faces.js."""
    code = _read("shell.js")
    assert 'driverFace(one.name, one.photo, "podium")' in code
    assert 'facesWatch($("#homePane"))' in code
    # The podium is drawn before the period figures, which are drawn before "Right now".
    # The order of the page is the order of the template it returns, not of the consts above it.
    page = code[code.index('return `<div class="dash">'):code.index('// "8% more than')]
    assert page.index("homeToday(sum)") < page.index("${period}") < page.index("homeRevenue(per)")
    period = code[code.index("const period = can("):code.index('return `<div class="dash">')]
    assert "homePodium(per)" in period      # and the podium is the first thing under the chips
    css = _read("shell.css")
    assert ".pod-ring .drv-face { width: 100%; height: 100%;" in css
    assert ".pod-ring b { position: absolute" in css
    assert ".dash-today" in css
    assert ".drv-face.podium {width:100%;height:100%;font-size:24px;}" in _read("app.css")


def test_the_trend_carries_the_stretch_before_it_and_the_average():
    """The user's pick of 22 Dec 2026, the analytics board: the period drawn against the same number of
    days immediately before it, so "are we ahead?" needs no arithmetic, with the average across both and
    a run rate for a month in progress."""
    code = _read("shell.js")
    assert "function homeTrend(" in code and "function homePace(" in code
    assert "per.before_days" in code and "const average = Math.round(" in code
    # The run rate is only offered for a month that is under way: a finished one needs no guess.
    pace = code[code.index("function homePace("):code.index("// The trend, with the stretch")]
    assert 'per.period !== "month"' in pace and "sofar >= whole" in pace
    css = _read("shell.css")
    assert ".dash-legend .was::before" in css and ".dash-trend svg {" in css
    service = _text("app/services/eee_taxi_home_summary.py")
    assert "def _series(" in service and "before_days" in service


def test_the_two_analysis_cards_are_on_the_home():
    """His pick of 22 Dec 2026: earnings an hour against the team's own line, and how much of the fleet
    worked the period beside what came back in cash."""
    code = _read("shell.js")
    assert "function homeHourly(" in code and "function homeFleetCash(" in code
    assert "homeHourly(per)" in code and "homeFleetCash(per, sum)" in code
    css = _read("shell.css")
    assert ".dash-band.bad {" in css and ".dash-dial .ring {" in css
    # The thresholds are the Day report's, so the home and the ops team's sheet cannot drift apart.
    service = _text("app/services/eee_taxi_home_summary.py")
    assert "from app.services.eee_taxi_day_report import EPH_FAIR, EPH_GOOD" in service
    assert "rate >= EPH_GOOD" in service and "rate >= EPH_FAIR" in service


def test_a_top_row_carries_its_key_in_an_attribute_and_not_in_an_onclick():
    """A client called "Bird's Eye" would break an inline onclick, which is the rule pgOn exists for."""
    code = _read("shell.js")
    row = code[code.index("function homeRankRow("):code.index("// Where the period")]
    assert "data-client=" in row and "onclick" not in row
    assert 'event.target.closest("[data-client]")' in code


def test_every_module_says_what_it_is_for():
    """A card is a module's whole introduction, so each one carries a line of its own."""
    groups, _ = _shell_groups()
    assert len(groups) == 12
    assert sorted(id for id, rest in groups.items() if "blurb:" not in rest) == []


def test_a_modules_figures_are_a_block_the_summary_sends():
    """`stat` is a pure lookup into UI-6's reply, so every module that draws figures must be a block
    eee_taxi_home_summary builds, and every block must have a module to show it."""
    groups, block = _shell_groups()
    drawing = {id for id, rest in groups.items() if "stat:" in rest}
    service = _text("app/services/eee_taxi_home_summary.py")
    # the keys of the blocks dict in summary(): "ops": _ops(...), "hr": {**_hr(...), **_people(...)}, ...
    start = service.index("    blocks = {")
    block = service[start:service.index("\n    }", start)]
    sent = set(re.findall(r'"([\w-]+)":', block))
    # "mis" is a block of its own that no module is named for since 24 Dec 2026: the Trip MIS square (Operations) and the
    # Day report's (Reports) read it out of the whole reply.
    assert drawing == sent - {"mis"} and "all.mis.trips_today" in _read("shell.js"), (drawing, sent)
    # The figures are read off the block, never off the whole reply: a card cannot reach into another module.
    assert "group.stat(_shell.sum[group.id] || {})" in _read("shell.js")


def test_the_app_has_one_icon_system_and_one_logo():
    """UI-4 deleted the sidebar's own drawings (_ico, TAB_DEFS[].icon, the eeeSubs glyphs) and moved the
    logo into shell.js as SHELL_BRAND, so shellBuild no longer reads it out of the hidden sidebar."""
    page = _read("index.html")
    assert "_ico" not in page
    assert 'class="sb-icon"' not in page
    assert '<div class="sb-logo">' not in page
    shell = _read("shell.js")
    assert "const SHELL_BRAND" in shell and "${SHELL_BRAND}" in shell
    assert "#sidebar .sb-logo" not in shell


def test_a_badge_is_drawn_once_and_shared():
    """The five corner marks are SHELL_BADGE, so "added" or "done" looks the same on every icon that
    carries it; shellSvg appends the one a glyph is registered for."""
    shell = _read("shell.js")
    badges = set(re.findall(r"^  (\w+): '", shell[shell.index("const SHELL_BADGE = {"):shell.index("};", shell.index("const SHELL_BADGE = {"))], re.M))
    assert badges == {"plus", "check", "clock", "money", "wrench"}
    worn = shell[shell.index("const SHELL_BADGED = {"):shell.index("};", shell.index("const SHELL_BADGED = {"))]
    assert set(re.findall(r':\s*"(\w+)"', worn)) <= badges
    assert "SHELL_BADGE[badge]" in shell


# ── UI-5: the hidden sidebar is gone (19 Dec 2026) ────────────────────────────

def test_the_hidden_sidebar_and_its_machinery_are_gone():
    """The rail and the home screen replaced the sidebar on 14 Dec 2026, but it was still built on every
    sign-in because four things read it. All four are rehomed — the logo to SHELL_BRAND (UI-4), deep links
    to shellByAddress and the defaults to shellDefaults (UI-3), the open mark to railSync — so it went."""
    page = _read("index.html") + _read("admin_users.js")   # the Users page's script left index.html on 24 Dec 2026 (Q-4)
    for gone in ('<aside id="sidebar">', "function buildSidebar(", "function sidebarLink(",
                 "function addHrPages(", "function addOpsPages(", "function addMaintPages(",
                 "hrPagesOpen", "opsPagesOpen", "maintPagesOpen",
                 "function eeeTabOpen(", "EEE_TAB_PAGES", "function visibleTabs(", "eeeSubs"):
        assert gone not in page, gone
    for kept in ("const TAB_DEFS", "function canAccess(", "function eeeCan(", "function canAccessEee(",
                 "function canAccessHr(", "const OPS_PAGES", "const OPS_SECTIONS", "const MAINT_PAGES",
                 "const MAINT_TABS", "function maintOpen(", "const EEE_SUB_DEFS", "const EEE_PAGES",
                 "const OPS_RIGHT", "const MST_RIGHT"):
        assert kept in page, kept
    # and nothing marks a page open in it any more
    assert ".sb-item" not in _read("shell.js") and "sb-hr-item" not in _read("eee_hr_attendance.js")
    assert "#sidebar" not in _read("shell.css")


# ── UI-11 Overview and Data (19 Dec 2026) ────────────────────────────────────

# A master on the standard: Overview is what it is now, Data is the list. The user: "the master doesnt
# change so rapidly with time, so the dashboard dont need date filters just a static dashboard".
UI11_MASTERS = (("eee_vehicles.js", "vm"), ("eee_driver_master.js", "dm"))


def test_a_master_has_overview_and_data():
    page = _read("index.html")
    for name, prefix in UI11_MASTERS:
        code = _read(name)
        assert f'pgTabs({{ key: "{prefix}"' in code, name
        for part in (f"#{prefix}Tabs", f"#{prefix}Overview", f"#{prefix}Data"):
            assert f'id="{part[1:]}"' in page, (name, part)


def test_a_masters_dashboard_has_no_date_filter():
    """A master is what the fleet or the team is now, not a report of a period, so no period chips and no
    From/To boxes here. The dates belong on Cash Collection, Debit Credit, Attendance, Salary and the MIS."""
    page = _read("index.html")
    for name, prefix in UI11_MASTERS:
        section = re.search(rf'<section id="mst[A-Za-z]+" class="hidden pg">.*?id="{prefix}Data".*?</section>',
                            page, re.S)
        assert section, name
        assert 'type="date"' not in section.group(0), name
        assert 'type="month"' not in section.group(0), name


def test_every_figure_on_a_masters_overview_opens_the_rows_behind_it():
    """A number that cannot be opened is a dead end: every bar and every row of the Overview switches to
    Data with those rows shown."""
    for name, prefix in UI11_MASTERS:
        code = _read(name)
        assert f'pgTab("{prefix}", "data")' in code, name
        assert "pgBreakdown(" in code, name


# The driver master was the last page written inline in index.html, and the last caller of these.
RETIRED_MASTER_HELPERS = ("mstCards", "mstFillFilter", "mstBreakdown", "mstExpiry", "mstRowActions")


def test_the_driver_masters_own_card_and_filters_are_gone():
    page = _read("index.html")
    for gone in RETIRED_MASTER_HELPERS:
        assert f"function {gone}(" not in page, gone
    assert "function dmRender" not in page, "the driver master has its own file now"
    assert 'src="/static/eee_driver_master.js' in page


def test_a_master_saves_a_row_at_once_with_no_edit_mode():
    """The user, 19 Dec 2026: "as edit delete, add all are permission based ... use some standard approch
    like other erp do". No page-wide Edit button, and nothing waits for a Save."""
    for name, prefix in UI11_MASTERS:
        code = _read(name)
        assert f"{prefix}SaveRows(" in code, name
        assert f"function {prefix}StartEdit" not in code, name
        assert f"_{prefix}.editing" not in code, name


# ── The quick-period chip you pressed is lit (21 Dec 2026) ───────────────────

QUICK_CHIP_PAGES = (("eee_mis.js", "#misPresets"), ("eee_day.js", "#dyPane .dy-days .pg-chips"), ("eee_revenue.js", "#drDays"))


def test_every_quick_period_row_lights_the_chip_the_boxes_hold():
    """The user, on the MIS: "why yesterday isnt highlighted how user will know he has chosen the yesterday
    filter it should be same at other places as well". One helper marks the chip whose range the date boxes
    hold, on every page that has such a row."""
    for name, container in QUICK_CHIP_PAGES:
        assert f'pgMarkChips("{container}"' in _read(name), name
    page = _read("index.html")
    for key in ("yesterday", "today", "tomorrow", "month", "lastMonth"):
        assert f'data-key="{key}" onclick="misPreset(' in page, key
    for key in ("-1", "0", "-2"):
        assert f'data-key="{key}" onclick="dyPickDay(' in page, key


def test_a_lit_chip_has_one_rule_for_every_page():
    page = _read("app.css")
    rules = re.findall(r"^\s*([^{\n]*\.mis-chip\.on[^{\n]*)\{", page, re.M)
    assert rules == [".mis-chip.on, .mis-chip.on:hover "], rules


# ── A module's page of squares (21 Dec 2026) ────────────────────────────────

OPS_PAGES_WITH_A_FIGURE = ("ops.debit_credit", "ops.uniform_kit", "ops.cash_collection",
                           "ops.cash_pending", "ops.in_out", "ops.fleet")


def test_a_module_page_is_squares_with_the_pages_own_figure():
    """The user, 21 Dec 2026: "can we have cards with some KPIs on top, square sized card", then "3 color
    band is ok". Each Operations page carries its own figure, so the strip of module stats that used to sit
    above the tiles is gone: a number is never in two places."""
    code = _read("shell.js")
    block = code[code.index('{ id: "ops",'):code.index('{ id: "reports",')]
    for page in OPS_PAGES_WITH_A_FIGURE:
        where = block.index(f'id: "{page}"')
        assert "kpi: sum =>" in block[where:where + 420], page
    assert 'class="mod-sq' in code and 'class="mod-band"' in code
    assert "mod-stats big" not in code       # the strip the squares replaced
    assert "mod-art" not in code             # a page with no figure gives the band the room instead


def test_a_square_keeps_its_shape_whatever_it_holds():
    """A square has a fixed height, so a wrapped page name would eat the figure above it, and a page with
    no figure must not leave the drawing stranded above a gap."""
    css = _read("shell.css")
    assert ".mod-sq {" in css and "aspect-ratio: 1 / 1" in css
    assert ".mod-foot > span { white-space: nowrap" in css
    assert ".mod-sq.plain .mod-band { height:" in css
    # The band falls back to the flat tone where color-mix is not understood.
    band = css[css.index(".mod-band {"):css.index(".mod-band i {")]
    assert "background: var(--tone);" in band and "color-mix" in band


def test_nothing_is_read_from_the_server_until_get_data_is_pressed():
    """The user, 17 and 23 Dec 2026: a control that costs a server request waits for Get data; one that only narrows
    what is already loaded applies at once. The MIS used to fetch on every client tick, column filter, pause in the
    search and change of the dashboard's month; Branch expenses on its Month box; Challans and Debit Credit loaded
    their whole table on open."""
    mis = _read("eee_mis.js")
    assert "setTimeout(misRefilter" not in mis and "MIS_CLIENT_DELAY" not in mis
    assert "render: misRender," in mis                     # a column filter or sort redraws; Get data asks
    assert "function misOnSearch() { misShowDates(); }" in mis
    assert "function misAsk()" in mis and "asked.filters" in mis
    page = _read("index.html")
    for control in ('onchange="bxMonthChanged()"', 'id="bxGet"',
                    'id="chFrom"', 'id="chGet"', 'id="dcFrom"', 'id="dcGet"', 'onchange="dcPeriodChanged()"'):
        assert control in page, control
    for gone in ('onchange="misSetDash()"', 'onchange="bxLoad()"', 'id="chYear"', 'onchange="dcFilter()"'):
        assert gone not in page, gone
    for name in ("eee_challans.js", "eee_ops.js", "eee_cash.js"):
        assert 'params.set("date_from"' in _read(name), name   # the list is the dates asked for, never the table whole
    assert ".btn.get-data:not(.secondary)" in _read("app.css")   # every Get data lights the same way


def test_the_home_never_redraws_itself_on_a_summary_that_did_not_land():
    """24 Dec 2026: a driver's login of an office user type looped the home -- shellSummary gives a driver
    null, _shell.sum stayed unset, and each redraw fetched /me/home again. One phone, 5,879 requests in
    three hours, the pooler full of idle transactions, nobody could sign in. The redraw must be guarded by
    the summary having landed, and a driver must never ask for one."""
    shell = _read("shell.js")
    assert "if (!driver && !_shell.sum && groups.some(" in shell
    assert "shellSummary().then(sum => { if (sum && _shell.home) homeRender(); });" in shell
    assert "shellSummary().then(() => { if (_shell.home) homeRender(); });" not in shell


def test_the_browser_brakes_a_page_in_a_loop_and_the_server_never_holds_a_session_through_truein():
    """24 Dec 2026, after one phone's loop and two mornings of a full pooler: the page's one request helper
    refuses an address asked for too often; no request handler syncs Truein inside the request (the cron does,
    holding nothing anyone waits on); the pool is small and fails fast."""
    page = _read("index.html")
    assert "const API_BRAKE_MAX = 40, API_BRAKE_WINDOW_MS = 10000;" in page and "apiBrake(path);" in page
    root = STATIC.parents[1]
    for api_file in (root / "app" / "api").glob("eee_taxi_*.py"):
        assert "sync_if_stale(" not in api_file.read_text(encoding="utf-8"), api_file.name
        assert "refresh=True" not in api_file.read_text(encoding="utf-8"), api_file.name
    cron = (root / "app" / "api" / "cron.py").read_text(encoding="utf-8")
    assert "sync_if_stale(db)" in cron and "attendance_today(db, refresh=True)" in cron
    database = (root / "app" / "database.py").read_text(encoding="utf-8")
    assert '"pool_size": 2, "max_overflow": 3, "pool_timeout": 10' in database
    main = (root / "app" / "main.py").read_text(encoding="utf-8")
    assert "@app.exception_handler(PoolTimeoutError)" in main and "async def throttle(" in main
    assert "current_default_thread_limiter().total_tokens = THREADS" in main


def test_back_steps_through_the_pages_and_the_session_slides_while_in_use():
    """24 Dec 2026: the user asked for the phone's native Back, and was being signed out mid-work by an 8-hour
    token. Every page open is a history entry (no pushed copy of the same URL in shellOpen), Back opens the
    previous page or closes a pop-up and stays, and the page renews its token while in front of someone."""
    page = _read("index.html")
    assert 'history[oneStep ? "replaceState" : "pushState"]' in page and "function navOpenCurrent()" in page
    assert "function authKeepAlive()" in page and 'api("/api/auth/refresh", { method: "POST" })' in page
    assert 'document.visibilityState !== "visible"' in page
    assert 'history.pushState({ m: "page" }, "", location.href)' not in _read("shell.js")
    mobile = _read("eee_mobile.js")
    assert "navOpenCurrent();" in mobile and "navStay();" in mobile and 'history.pushState({ m: "page" }' not in mobile


def test_a_page_that_polls_stops_when_nobody_is_looking():
    """Vercel bills the CPU of every call, and the Fleet page polled twice a minute whether or not the tab
    was in front of anyone (21 Dec 2026, the day the free allowance ran out)."""
    fleet = _read("eee_fleet.js")
    assert 'document.visibilityState !== "visible"' in fleet
    assert "FL_IDLE_STOP_MS" in fleet
    assert "const FL_EVERY_MS = 60000;" in fleet


def test_the_mis_is_its_trips_under_two_rows_and_adds_up_no_dashboard():
    """24 Dec 2026, Q-10: six toolbars and 37 controls stood above the first trip; the uploads, the Excel and the layout are
    in the menu. The same day its Overview tab went at the user's word ("i didnt like a separate dashboard and data tabs"):
    the page is the trips, and the figures are Reports, Business dashboard."""
    page, mis = _read("index.html"), _read("eee_mis.js")
    pane = page[page.index('id="pane-eee-mis"'):page.index('id="misPagerBottom"')]
    assert pane.count('class="pg-filters"') == 1, "one asking row"
    menu = pane[pane.index('id="misMenu"'):pane.index('id="misHelp"')]
    for item in ("Upload MMT file", "Upload MongoDB file", "Upload Uber file", "Download Excel", "Desk table", "Full sheet"):
        assert item in menu, item
    for gone in ("misDispatcher", "misUploadBtn", "misMongoBtn", "misUberBtn", "misExport", "misLayout", "misRange", "misDashTitle"):
        assert f'id="{gone}"' not in page and f'"#{gone}"' not in mis, gone
    for gone in ("misTabs", "misOverview", "misCards", "misLoadDash", "misLoadTab", "/mis/dashboard"):
        assert gone not in pane and gone not in mis, gone


def test_the_mis_adds_its_trips_up_in_six_cards():
    """The user, 24 Dec 2026: "i am not seeing the CARD it is just showing number i would love to see bigger numbers in
    card ... No need of Fare and Reveneue as both look same". The cards come with the list and cost no request of their own."""
    page, mis, css = _read("index.html"), _read("eee_mis.js"), _read("app.css")
    assert page.index('id="misAsk"') < page.index('id="misSums"') < page.index('id="misViews"'), "asked, added up, listed"
    assert 'pgCards("#misSums", misSumCards(sum));' in mis
    cards = mis[mis.index("function misSumCards("):]
    cards = cards[:cards.index("\n}\n")]
    assert re.findall(r'label: "([^"]+)"', cards) == ["Trips", "Kms", "Run duration", "Fare", "Daily Rental", "Total"]
    assert "total_trip_fare" not in cards and "api(" not in cards
    for gone in ("misMoney\"", "mis-money", "mis-sum ", "misSumSplit"):
        assert gone not in page and gone not in mis and gone not in css, gone
    assert ".btn.get-data.secondary {" in css, "Get data is blue on every page, lit or not"


def test_a_clients_figure_opens_that_clients_trips():
    """From 23 to 24 Dec 2026 a rate card's figure and a Top clients row ticked the client and listed everybody's trips:
    a tick waits for Get data. The click is the asking, for the dates the figure counted."""
    masters, shell, mis = _read("eee_masters.js"), _read("shell.js"), _read("eee_mis.js")
    assert "misOpenFor(client, from, to);" in masters and "mstToMis(c.client, body.from, body.to)" in masters
    assert "mstToMis(client.dataset.client, per.from, per.to)" in shell
    want = mis[mis.index("function misWant("):]
    assert "misAsk();" in want[:want.index("\n}\n")]


# ---- Q-11, 24 Dec 2026: every list goes through pgRender ----

def _scripts():
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(STATIC.glob("*.js"))}


def _bodies():
    """The markup of each .pg-body of the page."""
    page, found = _read("index.html"), []
    for start in re.finditer(r'<div class="pg-body[^>]*>', page):
        depth = 0
        for tag in re.finditer(r"<(/?)div\b", page[start.start():]):   # to the </div> that closes it
            depth += -1 if tag.group(1) else 1
            if depth == 0:
                found.append(page[start.start():start.start() + tag.start()])
                break
    return found


def test_every_list_is_drawn_by_the_shared_code():
    """One function draws a heading, its rows, the phone's cards, the total and the pages from one array of columns, so
    a heading can never stand over another column's figures. Until this day thirteen pages wrote their own rows, and on
    seven of them "Columns..." moved the headings and left the figures where they were."""
    ids = set()
    for block in _bodies():
        ids |= set(re.findall(r'<tbody id="(\w+)"', block)) | set(re.findall(r'<div class="pg-list[^"]*" id="(\w+)"', block))
    assert len(ids) > 40
    offenders = [f"{name}: #{one}" for name, code in _scripts().items() if name != "pg.js" for one in ids
                 if re.search(rf'\$\("#{one}"\)\.(innerHTML\s*=|insertAdjacentHTML|replaceChildren|append)', code)]
    assert offenders == []


def test_every_page_with_a_filtered_list_offers_columns():
    """Which columns show and in what order is the reader's, on every list alike: the page's "..." menu has Columns."""
    page = _read("index.html")
    menus = dict(re.findall(r'<div class="pg-menu" id="(\w+)">(.*?)</div>\s*</div>', page, re.S))
    with_a_list = {"misMenu", "hrMenu", "chMenu", "drMenu", "dyMenu", "bxMenu", "mjMenu", "spMenu", "khMenu", "gtMenu", "akMenu",
                   "dcMenu", "cxMenu", "vmMenu", "dmMenu", "umMenu"}
    assert with_a_list <= set(menus)
    assert sorted(name for name in with_a_list if "Columns" not in menus[name]) == []


def test_a_rows_buttons_are_the_same_on_every_list():
    """pgAct draws a row's button. It had been a boxed button on nine pages, a blue word on six and a pink block on two."""
    offenders = []
    for name, code in _scripts().items():
        for who, body in re.findall(r"\nfunction (\w+Acts)\([^)]*\) \{\r?\n(.*?)\n\}", code, re.S):
            if who != "mActs" and "<button" in body:   # the phone's own cards have icons
                offenders.append(f"{name}: {who}")
    assert offenders == []


def test_every_function_a_button_of_the_page_names_exists():
    """Job cards' "Clear filters" named a function nobody had written, so it did nothing and said nothing."""
    page, code = _read("index.html"), "\n".join(_scripts().values()) + _read("index.html")
    defined = set(re.findall(r"\bfunction\s+(\w+)\s*\(", code)) | set(re.findall(r"\b(?:const|let|var)\s+(\w+)\s*=", code))
    named = {fn for attr in re.findall(r'\son[a-z]+="([^"]+)"', page) for fn in re.findall(r"(?<![.\w$])([A-Za-z_]\w*)\s*\(", attr)}
    assert sorted(named - defined - {"if", "return", "confirm", "Number", "String", "Boolean"}) == []


def test_every_page_has_a_title_of_its_own():
    """Branch expenses opened under the Khata book's title: its tab was in no list of titles, so the last one stayed."""
    page = _read("index.html")
    titled = set(re.findall(r'\{ id: "([\w-]+)",\s+label:', page))
    panes = set(re.findall(r'class="tab-pane[^"]*" id="pane-([\w-]+)"', page))
    assert len(panes) > 20
    assert sorted(panes - titled - {"eee-me"}) == []


def test_the_filters_dialog_nobody_opened_is_gone():
    """pg.js had carried one since 19 Dec 2026 and no page ever called it: a page asks in its own row of boxes."""
    code = "\n".join(_scripts().values())
    for gone in ("pgFiltersOpen", "pgFiltersSearch", "pgFiltersDirty", "misHeadCell", "misRenderPager", "misDeskRow", "misSheetRow"):
        assert gone not in code, gone


def test_a_minus_stands_before_the_rupee():
    assert "symbol: \"Rs \"" not in "\n".join(_scripts().values())
    assert 'text.startsWith("-") ? "-" + symbol' in _read("util.js")


def test_no_rule_of_a_stylesheet_is_left_without_a_selector():
    """Half a rule stayed in eee_mobile.css from Q-5 to Q-11. A browser drops the rule after it, without a word: the
    phone's photo buttons had lost their size."""
    for path in sorted(STATIC.glob("*.css")):
        css, depth, start = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S), 0, 0
        css = re.sub(r"@import[^\n]*", "", css)
        for at, sign in enumerate(css):
            if sign == "{":
                if depth == 0:
                    assert ";" not in css[start:at], f"{path.name}: {css[start:at].strip()[:90]}"
                depth += 1
            elif sign == "}":
                depth, start = depth - 1, at + 1
                assert depth >= 0, f"{path.name}: a closing brace too many before {css[at:at + 60]!r}"
        assert depth == 0 and not css[start:].strip(), path.name
