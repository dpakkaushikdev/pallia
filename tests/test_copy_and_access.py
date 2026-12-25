"""Q-17 (25 Dec 2026): one verb for deleting, a name on every box, a ring on what the keyboard is on, and cards that say
figures and not sentences.

The user: "Delete not remove, also check there is lots and lots of unnecessary explanations on cards and pages. remove
that too". What a page has to explain is behind its "i"; a card keeps its label, its figure and a line of figures."""
import re
from html.parser import HTMLParser
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def _read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def _scripts():
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(STATIC.glob("*.js"))}


def _no_comments(code):
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.S)
    code = re.sub(r"<!--.*?-->", "", code, flags=re.S)
    return re.sub(r"(^|\s)//[^\n]*", r"\1", code)


# "Remove" still stands where nothing is deleted, and nowhere else. Each line says what the word does there.
NOT_A_DELETE = (
    "Remove from pipeline", "Removed from the pipeline",          # the trip stays in the MIS
    '"remove", "Remove"', "<b>Remove</b> leaves the challan out", "Remove all", "Choose Remove or Replace",   # left out of an upload
    '"Undo" : "Remove"', "Remove them, or fix the CSV", "Remove no trips", "Remove any that are wrong",        # left out of an invoice run
    "from selection",                                               # a cab unticked on the Pallia verification page
)


def test_what_deletes_a_record_says_delete():
    """A button, its question and the message after it use one verb. It had been Delete on the rows and Remove in the
    forms, the pop-ups and the phone's cards, for the same thing."""
    offenders = []
    pages = {**_scripts(), "index.html": _read("index.html")}
    for name, code in pages.items():
        text = _no_comments(code)
        for found in re.finditer(r"(?<![A-Za-z])Removed?\b", text):
            around = text[max(0, found.start() - 60): found.end() + 60]
            if not any(phrase in around for phrase in NOT_A_DELETE):
                offenders.append(f"{name}: ...{' '.join(around.split())[40:110]}...")
        for found in re.finditer(r"\bremoved\.[`\"']", text):          # "Line removed." as the last word of a message
            if "${s.removed} removed." not in text[found.start() - 30: found.end()]:   # what Truein's sync did, not a press
                offenders.append(f"{name}: {text[found.start() - 40: found.end()]}")
    assert offenders == []
    assert 'id="chDelete" onclick="chRemove()">Delete</button>' in pages["index.html"]
    assert pages["eee_mobile.js"].count('okText: "Delete"') == 1 and "Deleted." in pages["eee_mobile.js"]


class _Boxes(HTMLParser):
    """Every box of the page with what names it, and every label with what it names."""
    VOID = {"input", "br", "img", "hr", "meta", "link", "source", "col", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.labels, self.boxes, self.open, self.named_by = [], [], [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("aria-labelledby"):
            self.named_by |= set(a["aria-labelledby"].split())
        if tag == "label":
            label = {"for": a.get("for"), "id": a.get("id"), "line": self.getpos()[0], "holds": False}
            self.labels.append(label)
            self.open.append(label)
        if tag in ("input", "select", "textarea"):
            kind = a.get("type", "text").lower()
            unseen = "hidden" in a or "hidden" in (a.get("class") or "").split()
            if kind in ("hidden", "button", "submit", "reset") or (kind == "file" and unseen):
                return
            for label in self.open:
                label["holds"] = True
            self.boxes.append({"a": a, "line": self.getpos()[0], "in_label": bool(self.open)})

    def handle_endtag(self, tag):
        if tag == "label" and self.open:
            self.open.pop()


def test_every_box_of_the_page_has_a_name():
    """A label that stands beside its box and is not tied to it names nothing: a screen reader says "edit text" and a
    press on the word does not reach the box. 33 were like that (the sign-in page, the invoice run, the PWC card)."""
    page = _Boxes()
    page.feed(_read("index.html"))
    ids = set(re.findall(r'\bid="([^"]+)"', _read("index.html")))
    tied = {label["for"] for label in page.labels if label["for"]}
    assert sorted(label["for"] for label in page.labels if label["for"] and label["for"] not in ids) == []
    loose = [label["line"] for label in page.labels if not label["for"] and not label["holds"] and label["id"] not in page.named_by]
    assert loose == []
    nameless = [f"line {box['line']}: {box['a'].get('id') or box['a'].get('data-rc') or box['a']}" for box in page.boxes
                if not (box["in_label"] or box["a"].get("aria-label") or box["a"].get("aria-labelledby") or box["a"].get("title")
                        or box["a"].get("id") in tied)]
    assert nameless == []
    # the rows a script draws inside a table have no label to carry a name, so each box says its own
    assert _read("eee_rates.js").count('aria-label="') >= 5 and 'aria-label="Rate for ${label}"' in _read("pallia_verification.js")


def test_the_home_shows_where_the_keyboard_is():
    """Eleven rules of the home, the rail's menu and a module's page switched the focus ring off and gave a two-pixel
    lift in its place, so somebody on a keyboard could not see where they were."""
    shell = _read("shell.css")
    assert not re.search(r"outline\s*:\s*(none|0)\b", shell)
    assert ":focus-visible { outline: 2px solid var(--accent)" in _read("app.css")          # the one ring, for everything
    assert ".dash-today > a:focus-visible { outline: 2px solid #fff" in shell                # white on the dark band
    assert "#railMenu button:focus-visible { outline: 2px solid #fff" in shell


def test_add_challan_is_a_button_of_the_page():
    """It was the first line of the "..." menu, where nobody looks for the way to add one. Both ways of adding show
    with the Add right, as on every list."""
    page = _read("index.html")
    head = page[page.index('<div id="chPane">'): page.index('id="chHelp"')]
    acts, menu = head[: head.index('class="pg-menu"')], head[head.index('class="pg-menu"'):]
    assert 'id="chAddBtn" onclick="chOpen()">Add challan</button>' in acts and 'id="chUploadBtn"' in acts
    assert "Add challan" not in menu and "Columns" in menu
    assert '["#chUploadBtn", "#chAddBtn"].forEach(id => { $(id).hidden = !eeeCan("maint.challan", "a"); });' in _read("eee_challans.js")


def test_a_colour_has_a_word():
    """The Deactive driver's name on the MIS is red and bold by the user's own word, with no pill; the word is there
    for whoever cannot see the red. A day of the driver's calendar says its state."""
    mis = _read("eee_mis.js")
    assert '<span class="ch-hide"> (Deactive)</span>' in mis and 'title="This driver is Deactive in the driver master.' in mis
    driver = _read("eee_driver.js")
    assert 'const DV_DAY_WORDS = { paired: "worked", open: "on duty", missed: "no punch-out", none: "no duty" }' in driver
    assert "DV_DAY_WORDS[c.state]" in driver


# A fixed line under a figure that is longer than this explains, and belongs behind the page's "i".
WORDS_A_NOTE = 5
STATE_NOTES = {
    "Not read from Truein just now",                               # Salary: the punches could not be read
    "a Daily Rental driver hands in no cash of rides",            # a driver's dashboard, drawn from the user's pictures
    "nothing has come from the tracker yet", "no trip today, not out of the hub",
    "nobody has typed their validity in", "km, as the tracker reads it",
    "Every right on every page, with the Users and User Rights screens. Fixed: it cannot be changed.",   # a user type's own note
}


def test_a_card_says_figures_and_not_sentences():
    """A card keeps its label, its figure and a line of figures. "Penalties and advances together", "Waiting for the
    maintenance manager" and some ninety more stood under the figures of thirty pages."""
    long_notes = []
    for name, code in _scripts().items():
        for note in re.findall(r'\bnote: "([^"]*)"', code):
            if len(note.split()) > WORDS_A_NOTE and note not in STATE_NOTES:
                long_notes.append(f"{name}: {note}")
    assert long_notes == []
    gone = {
        "eee_ops.js": ("Of these dates", "Penalties and advances together", "Not yet taken from a salary", "has left: to be recovered"),
        "eee_challans.js": ("By the day of the offence", "Waiting for payment", "Count against nobody"),
        "eee_hr.js": ("Before anything comes off", "Total less this row", "What goes to the drivers", "Paid on this sheet"),
        "eee_maint.js": ("waiting for the maintenance manager", "cabs away for repair"),
        "eee_gate.js": ("cabs away from the hub", "by the guard's readings"),
        "admin_users.js": ("Every account of both businesses", "Accounts not used yet"),
        "eee_driver_master.js": ("They keep their past records", "the MIS cannot match these"),
        "eee_vehicles.js": ("Worst first. Each row opens those cabs.", "nothing from the tracker for 6 h"),
        "shell.js": ("each one opens its page", "a fare appears when its duty is closed"),
        "eee_business.js": ("Press a month. Shift and press", "press a heading to sort"),
    }
    scripts = _scripts()
    assert [f"{name}: {words}" for name, all_words in gone.items() for words in all_words if words in scripts[name]] == []
    # the sentences a page still needs are behind its "i"
    page = _read("index.html")
    assert "counts as absent" in page[page.index('id="hrHelp"'): page.index('id="hrBand"')]
    assert "hold Shift" in page[page.index('id="bzHelp"'): page.index('id="bzPeriod"')]
    assert "Daily Rental drivers are left out" in scripts["eee_ops.js"] and "what a driver's own login is made from" in scripts["eee_driver_master.js"]
    # the older pages lost their descriptions and kept the one line somebody needs
    for words in ("All invoice records, including", "Deleting an invoice removes its record", "Review the invoice PDFs in your ZIP",
                  "Verify selected Pallia fleet registrations", "A fare typed on a trip still wins over the card", "Excel uploads use the first worksheet"):
        assert words not in page, words
    for words in ("Gateway of Tally → Import → Transactions", "Chart of Accounts → Cost Centres → Alt+E → Excel", "Only 1-page PDFs can be signed",
                  "Each lookup may incur a Surepass charge", "never reach the server"):
        assert words in page, words


def test_the_hidden_word_behind_the_red_scrolls_with_its_cell():
    """The word is absolutely placed. Without a placed parent of its own it hung off the card that holds the table, and
    on a phone the card slid sideways by fifty pixels (measured, 25 Dec 2026)."""
    css = _read("app.css")
    rule = css[css.index(".mis-deactive {"):]
    assert "position:relative" in rule[: rule.index("}")]


def test_the_question_dialog_ties_its_labels_to_its_boxes():
    """rcModal draws a label and a box a field; the label is `for` the box, by an id of the dialog's own, so a press
    on the words reaches the box and a screen reader names it."""
    page = _read("index.html")
    modal = page[page.index("function rcModal("): page.index("document.addEventListener(\"input\"")]
    assert 'for="${box}_${f.id}"' in modal
    assert modal.count('id="${box}_${f.id}"') == 3      # the select, the textarea and the input


def test_the_challans_header_is_tidy_on_a_phone():
    """Two buttons, an "i" and a menu do not fit 390px: the two buttons share the first row."""
    assert "body.m-on #chPane .pg-acts .btn { min-width: calc(50% - 4px); }" in _read("eee_mobile.css")


def test_the_salary_keeps_every_card():
    """The sentences went and the cards did not: the user, 25 Dec 2026, "rest all should be there"."""
    hr = _read("eee_hr.js")
    figures = hr[hr.index("const HR_FIGURES = ["): hr.index("function hrHas(")]
    assert len(re.findall(r"\{ key: \"\w+\", step: ", figures)) == 16
    for label in ("Total", "Pay after debits", "Net pay"):
        assert f'"{label}"' in hr
    assert all(key in hr for key in ('key: "drivers"', 'key: "grants"', 'key: "check"', 'key: "missed"'))
