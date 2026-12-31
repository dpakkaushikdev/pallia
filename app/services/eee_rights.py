"""Who may see, add, edit or delete on each page of the app (the user, 9 Dec 2026).

One list for every module since 28 Dec 2026 (the user: "all module are same no need of bifurcation ... there is only
one business"): Signing and API stand in it beside the rest, and one account may hold any of them together.

A user's rights are kept in their ``permissions`` list, one entry a page: ``"r:ops.debit_credit=sae"``
(s see, a add, e edit, d delete). A user of a type (``"g:<type id>"``, app/services/eee_user_groups.py) has the
type's rights, and their own entries add to them. A user with neither has the rights of the two old ticks:
``eee_taxi`` gives every page but HR, ``eee_hr`` gives HR, and removing stays admin only where it was; ``billing``,
``accounts`` and ``api`` are the ticks Signing and API had before that day (``OLD_TICKS``).
Admins have every right. Every EEE-Taxi request is checked here (``required``), not only the buttons.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable

SEE, ADD, EDIT, DELETE = "s", "a", "e", "d"
ACTIONS = (SEE, ADD, EDIT, DELETE)
ACTION_WORDS = {SEE: "see", ADD: "add to", EDIT: "change", DELETE: "delete from"}
PREFIX = "r:"
GROUP_PREFIX = "g:"   # the user's type (EeeTaxiUserGroup id)

# (key, group, page) in the order of the Users page.
PAGES = (
    ("mis.trips", "Operations", "Trip MIS"),   # first of Operations since 24 Dec 2026; its key is the old one
    ("ops.debit_credit", "Operations", "Driver Debit Credit"),
    ("ops.uniform_kit", "Operations", "Uniform & Kit"),
    ("ops.cash_collection", "Operations", "Cash Collection"),
    ("ops.cash_pending", "Operations", "Cash Pending"),
    ("ops.in_out", "Operations", "IN/OUT"),   # the hub gate: a cab out with a driver, and back in (18 Dec 2026)
    ("ops.fleet", "Operations", "Fleet"),     # where every cab is, from the Intellicar trackers (16 Dec 2026)
    ("ops.rental", "Operations", "Rental"),   # the Daily Rental drivers: deposit, cab, rent and its report (29 Dec 2026)
    ("billing.invoices", "Billing", "Invoices"),
    ("billing.history", "Billing", "Invoice History"),
    ("billing.tally", "Billing", "Tally Export"),
    ("billing.documents", "Billing", "Documents"),
    ("maint.master", "Maintenance", "Master"),
    ("maint.challan", "Maintenance", "Challan"),
    ("maint.debit", "Maintenance", "Maintenance Debit"),
    ("maint.jobs", "Maintenance", "Job cards"),   # issues with a cab and the work orders they become (21 Dec 2026)
    ("maint.spares", "Maintenance", "Spares"),    # the workshop's own stock, issued against a job card (21 Dec 2026)
    # One tick, kept as Edit, and no page: whoever has it holds the maintenance cash, and what they give or spend in
    # cash comes out of it and not out of the cash in hand (eee_taxi_approvals, 31 Dec 2026).
    ("maint.cash", "Maintenance", "Maintenance cash"),
    ("hr.salary", "HR", "Salary"),
    ("hr.attendance", "HR", "Attendance"),
    ("hr.hiring", "HR", "Driver Hiring"),
    ("masters.rates", "Masters", "Rate cards"),
    ("masters.clients", "Masters", "Client entities"),
    ("masters.cost_centres", "Masters", "Cost centres"),
    ("masters.vehicles", "Masters", "Vehicle master"),
    ("masters.drivers", "Masters", "Driver master"),
    ("masters.attendance", "Masters", "Attendance master"),   # branches with their locations, and the shifts (20 Dec 2026)
    ("masters.expenses", "Masters", "Expense master"),   # what an expense can be for, under two headings (28 Dec 2026)
    ("accounts.khata", "Accounts", "Khata book"),   # the cash in hand (the user, 15 Dec 2026)
    ("accounts.expenses", "Accounts", "Expense Book"),   # what a branch spends (18 and 28 Dec 2026)
    # One tick, kept as Edit, and no page: whoever has it is the accounts manager (eee_taxi_approvals, 28 Dec 2026).
    ("accounts.approve", "Accounts", "Approve and pay"),
    # Signing runs in the browser against the PC's own helper: See opens the page, Add signs.
    ("sign.invoices", "Signing", "Invoice Signing"),
    ("sign.accounts", "Signing", "Accounts Signing"),
    # The vehicle verification: See opens it, Add makes a lookup (it costs money); its own vehicle list and rates; what it used.
    ("api.verify", "API", "Verification API"),
    ("api.master", "API", "Verification Master"),
    ("api.dashboard", "API", "API Dashboard"),
)
PAGE_KEYS = tuple(key for key, _, _ in PAGES)
# A page that no longer has a tick. Reports (the Business dashboard, Driver Revenue, the Day report) are open to every
# EEE-Taxi office account since 24 Dec 2026 (the user: "Dashboard and Reports should be for all"). Rights saved before
# that day still name it, and so does a Users page left open: it is dropped, not refused.
RETIRED = frozenset({"mis.revenue"})
PAGE_NAMES = {key: f"{group}, {page}" for key, group, page in PAGES}
HR_PAGES = ("hr.salary", "hr.attendance", "hr.hiring")
# What an account had before Signing and API stood in this list, and what it is worth now. The API Dashboard was admin only.
OLD_TICKS = {"sign.invoices": "billing", "sign.accounts": "accounts", "api.verify": "api", "api.master": "api"}
# Whoever has these pages and no other sees them alone: not the Reports, nor the lists the taxi's own forms read.
ALONE = ("sign.invoices", "sign.accounts", "api.verify", "api.master", "api.dashboard")
# One tick each and no page: who approves money, who holds the maintenance cash. No "all" button and no old tick gives one.
ONE_TICKS = ("accounts.approve", "maint.cash")
# Removing was admin only on these before rights by page: a user on the old ticks still cannot.
LEGACY_NO_DELETE = frozenset({"ops.debit_credit", "ops.uniform_kit", "ops.cash_collection",
                              "ops.cash_pending", "maint.debit", "billing.history"})
# The page of each kind of Driver Debit Credit entry (its ``section``).
SECTION_PAGES = {"": "ops.debit_credit", "maintenance": "maint.debit", "uniform": "ops.uniform_kit",
                 "cash": "ops.cash_pending"}

OPEN = "open"     # any EEE-Taxi user: lists the forms need (drivers, vehicles, clients, rate cards)


def clean(actions: str) -> str:
    """The actions in s, a, e, d order; any of add, edit or delete brings see with it."""
    found = {act for act in actions or "" if act in ACTIONS}
    if found - {SEE}:
        found.add(SEE)
    return "".join(act for act in ACTIONS if act in found)


def has_own_rights(permissions: Iterable | None) -> bool:
    """Rights by page (a type or the user's own ticks), not the two old ticks."""
    return any(isinstance(item, str) and item.startswith((PREFIX, GROUP_PREFIX)) for item in permissions or [])


def group_id_of(permissions: Iterable | None) -> str | None:
    for item in permissions or []:
        if isinstance(item, str) and item.startswith(GROUP_PREFIX):
            return item[len(GROUP_PREFIX):] or None
    return None


def own_ticks(permissions: Iterable | None) -> dict[str, str]:
    """The user's own entries: all their rights with no type, what they have beyond the type with one."""
    found = {}
    for item in permissions or []:
        if isinstance(item, str) and item.startswith(PREFIX):
            key, _, acts = item[len(PREFIX):].partition("=")
            if key in PAGE_KEYS and acts:
                found[key] = "".join(act for act in ACTIONS if act in acts)
    return found


def clean_rights(rights: dict[str, str] | None) -> dict[str, str]:
    """Every page with its actions cleaned; an unknown page is an error."""
    rights = rights or {}
    unknown = set(rights) - set(PAGE_KEYS) - RETIRED
    if unknown:
        raise ValueError(f"Unknown page: {', '.join(sorted(unknown))}.")
    return {key: clean(rights.get(key, "")) for key in PAGE_KEYS}


def _role(user) -> str:
    return getattr(user.role, "value", user.role)


def rights_of(user, group_rights: dict[str, str] | None = None) -> dict[str, str]:
    """Every page with the user's actions on it ("" for none). ``group_rights`` is the rights of the user's
    type when they have one: the user's own ticks add to it and never take away."""
    if _role(user) == "admin":
        return {key: "saed" for key in PAGE_KEYS}
    perms = user.permissions or []
    if has_own_rights(perms):
        base = (group_rights or {}) if group_id_of(perms) else {}
        own = own_ticks(perms)
        return {key: clean(base.get(key, "") + own.get(key, "")) for key in PAGE_KEYS}
    eee, hr = "eee_taxi" in perms, "eee_hr" in perms
    found = {}
    for key in PAGE_KEYS:
        if key in OLD_TICKS or key in ALONE or key in ONE_TICKS:
            found[key] = "saed" if OLD_TICKS.get(key) in perms else ""
            continue
        on = hr if key in HR_PAGES else eee
        found[key] = "" if not on else "sae" if key in LEGACY_NO_DELETE or key in HR_PAGES else "saed"
    return found


def _taxi_mark(pages: Iterable[str]) -> list[str]:
    """``eee_taxi`` marks an account of the office at large (the Reports, the lists of the forms, a driver's own pages):
    everyone but whoever has only Signing or API."""
    pages = set(pages)
    return [] if pages and pages <= set(ALONE) else ["eee_taxi"]


def to_permissions(rights: dict[str, str], group_id: str | None = None,
                   group_rights: dict[str, str] | None = None) -> list[str]:
    """The permissions list kept for a user. With a type, ``rights`` are the user's ticks and only
    what goes beyond the type is kept (a type alone is enough); with none, they are all the user's rights."""
    kept = clean_rights(rights)
    if group_id:
        base = clean_rights(group_rights)
        extra = {key: "".join(act for act in kept[key] if act not in base[key]) for key in PAGE_KEYS}
        hr = any(base[key] or extra[key] for key in HR_PAGES)
        perms = [*_taxi_mark(key for key in PAGE_KEYS if base[key] or extra[key]), *(["eee_hr"] if hr else []), f"{GROUP_PREFIX}{group_id}"]
        return perms + [f"{PREFIX}{key}={extra[key]}" for key in PAGE_KEYS if extra[key]]
    if not any(kept.values()):
        raise ValueError("Choose a user type, or tick See on at least one page.")
    perms = _taxi_mark(key for key in PAGE_KEYS if kept[key])
    if any(kept[key] for key in HR_PAGES):
        perms.append("eee_hr")
    return perms + [f"{PREFIX}{key}={kept[key]}" for key in PAGE_KEYS]


# ── What each request needs ─────────────────────────────────────────────────
_ID = r"[^/]+"
# The addresses the rate cards had before 24 Dec 2026, for a page still open (app/api/rate_cards.py, FORMER).
_FORMER_RATES = r"rates|ey/rates|mis/(mongodb|capgemini|dalmia|decathlon)-rates"
# Whoever sees one of these may read the figures of the masters: the month's trips and revenue of a rate card's client,
# the count of entities and cost centres. The masters themselves are lists the forms need, and open to every account.
MASTER_PAGES = ("masters.rates", "masters.clients", "masters.cost_centres", "masters.vehicles", "masters.drivers", "maint.master")
VEHICLE_PAGES = ("masters.vehicles", "maint.master")   # the vehicle master is a page of Masters and of Maintenance
_ACT = {"GET": SEE, "POST": ADD, "PUT": EDIT, "PATCH": EDIT, "DELETE": DELETE}

# Whoever sees one of these sees a driver's photo (the forms and lists that show his face).
# Every page that draws a driver's face (30 Dec 2026: the guard's IN/OUT asked 463 times in a morning and was refused each,
# so his phone showed initials; Rental, Job cards, the Khata book, Attendance and Salary the same).
PHOTO_PAGES = ("mis.trips", "masters.drivers", "hr.hiring", "ops.debit_credit", "ops.uniform_kit", "ops.cash_collection",
               "ops.cash_pending", "maint.challan", "maint.debit", "ops.in_out", "ops.rental", "maint.jobs", "accounts.khata",
               "hr.attendance", "hr.salary")

# (methods or "*", path after /api/eee-taxi, pages (any one will do) or OPEN, action or None for the method's own)
_RULES: list[tuple[str, str, tuple[str, ...] | str, str | None]] = [
    # Lists every form reads; their own pages check changes below.
    ("GET", r"/(drivers|vehicles|clients|cost-centres|mis/lookups)", OPEN, None),
    ("GET", rf"/(rate-cards/{_ID}|{_FORMER_RATES})", OPEN, None),
    # Billing: invoices
    ("POST", r"/(calculate|fare-check|preview)", ("billing.invoices",), SEE),
    ("POST", r"/batch", ("billing.invoices",), ADD),
    ("POST", rf"/batch/{_ID}/generate-next", ("billing.invoices",), ADD),
    ("POST", rf"/batch/{_ID}/invoice/{_ID}/(signed|sign-failed)", ("billing.invoices",), ADD),
    ("GET", r"/batch/.+", ("billing.invoices",), SEE),
    # Billing: documents (Document and Document History)
    ("POST", r"/documents/bulk-delete", ("billing.documents",), DELETE),
    ("POST", rf"/documents/{_ID}/(cancel|save|files)", ("billing.documents",), EDIT),
    ("*", r"/documents(/.*)?", ("billing.documents",), None),
    # Billing: Tally export and invoice history
    ("GET", r"/tally/preview", ("billing.tally",), SEE),
    ("POST", r"/tally/export", ("billing.tally",), ADD),
    ("GET", r"/tally/history", ("billing.history",), SEE),
    ("POST", r"/tally/history/download", ("billing.history",), SEE),
    ("DELETE", rf"/tally/invoices/{_ID}", ("billing.history",), DELETE),
    # Masters
    ("PUT", rf"/(rate-cards/{_ID}|{_FORMER_RATES})", ("masters.rates",), EDIT),
    ("GET", rf"/rate-cards/{_ID}/history", ("masters.rates",), SEE),
    ("*", r"/cost-centres(/import-tally)?", ("masters.cost_centres",), EDIT),
    ("*", r"/clients(/import)?", ("masters.clients",), EDIT),
    ("POST", r"/mis/clients", ("mis.trips", "masters.clients"), ADD),
    ("GET", r"/vehicles/(export|overview)", VEHICLE_PAGES, SEE),
    # A cab or a driver by itself (Q-18, 25 Dec 2026): POST adds, PUT changes, DELETE deletes, each by its own tick.
    # Until the masters were rows every change was the whole list and needed Edit, whatever it did.
    ("*", rf"/vehicles/rows(/{_ID})?", VEHICLE_PAGES, None),
    ("*", rf"/drivers/rows(/{_ID})?", ("masters.drivers",), None),
    ("*", r"/vehicles(/import-csv|/dispatchers)?", ("masters.vehicles", "maint.master"), EDIT),
    # The vehicle master's documents and a cab's place in words (18 Dec 2026): See reads, Add uploads, Edit replaces,
    # Delete removes. The summary of the Masters page (its dashboards) is for anyone who sees a master.
    ("GET", rf"/vehicles/{_ID}/(docs(/{_ID})?|place)", ("masters.vehicles", "maint.master"), SEE),
    ("POST", rf"/vehicles/{_ID}/docs", ("masters.vehicles", "maint.master"), ADD),
    ("PUT", rf"/vehicles/{_ID}/docs/{_ID}", ("masters.vehicles", "maint.master"), EDIT),
    ("DELETE", rf"/vehicles/{_ID}/docs/{_ID}", ("masters.vehicles", "maint.master"), DELETE),
    ("GET", r"/masters/summary", MASTER_PAGES, SEE),
    ("GET", r"/drivers/export", ("masters.drivers",), SEE),
    # A driver's photo (never another document of his file): beside his name in the trip form, the driver master,
    # the Driver Hiring list, and the driver list of every form that picks a driver (eee_driver_pick.js).
    ("GET", rf"/drivers/photos/{_ID}", PHOTO_PAGES, SEE),
    # A Daily Rental driver's deposit and cab: seen and changed from the Driver master.
    ("GET", rf"/drivers/{_ID}/rental(/proof)?", ("masters.drivers",), SEE),
    ("*", rf"/drivers/{_ID}/rental(/proof)?", ("masters.drivers",), EDIT),
    # A driver's own login, made and read by an admin (admin only in the endpoint as well); /logins makes every
    # Active driver's at once, with the password rule.
    ("*", r"/drivers/logins(/plan)?", ("masters.drivers",), EDIT),
    ("*", rf"/drivers/{_ID}/login", ("masters.drivers",), EDIT),
    # A driver's own pages: open to the driver's login (the endpoint asks for a driver behind the account).
    ("*", r"/me(/.*)?", OPEN, None),
    ("*", r"/drivers(/sync)?", ("masters.drivers",), EDIT),
    # HR
    ("GET", r"/hr/attendance", ("hr.attendance",), SEE),
    # Attendance in this app: our punches beside Truein's (See on Attendance); the master of branches and shifts.
    ("GET", r"/hr/app-punches(/.*)?", ("hr.attendance",), SEE),
    ("PUT", r"/hr/app-punches/[^/]+", ("hr.attendance",), EDIT),         # HR corrects a punch's time, with a reason
    ("POST", r"/hr/app-punches", ("hr.attendance",), ADD),                # HR adds a punch the driver could not make
    ("POST", r"/hr/app-punches/[^/]+/remove", ("hr.attendance",), DELETE),  # a wrong punch: kept, marked removed
    ("GET", r"/attendance-master", ("masters.attendance",), SEE),
    ("PUT", r"/attendance-master/(branches|shifts)", ("masters.attendance",), EDIT),
    ("GET", r"/hr/salary(/.*)?", ("hr.salary",), SEE),
    ("POST", r"/hr/salary/.+", ("hr.salary",), EDIT),
    ("DELETE", r"/hr/salary/payments/[^/]+", ("hr.salary",), DELETE),   # a due paid, entered by mistake
    ("*", r"/hr/hiring(/.*)?", ("hr.hiring",), None),   # GET see, POST a new document, PUT change, DELETE remove
    # Maintenance: challans
    ("POST", r"/challans(/upload)?", ("maint.challan",), ADD),
    ("*", rf"/challans/{_ID}/payment", ("maint.challan",), EDIT),
    ("*", r"/challans(/.*)?", ("maint.challan",), None),
    # Operations: cash collection, uniform and kit (the asset inventory)
    ("*", r"/cash-collections(/.*)?", ("ops.cash_collection",), None),
    ("GET", r"/assets(/.*)?", ("ops.uniform_kit",), SEE),
    ("*", r"/assets/(items|opening)(/.*)?", ("ops.uniform_kit",), EDIT),   # admin only in the endpoint as well
    ("POST", r"/assets/(bills|issues)", ("ops.uniform_kit",), ADD),
    ("POST", rf"/assets/docs/{_ID}/paid", ("ops.uniform_kit",), ADD),        # paying a bill is part of entering it
    ("POST", rf"/assets/docs/{_ID}/unpaid", ("ops.uniform_kit",), DELETE),   # taking a payment back
    ("DELETE", rf"/assets/docs/{_ID}", ("ops.uniform_kit",), DELETE),
    # Operations: the hub gate, IN/OUT (18 Dec 2026). The guard has See and Add: taking a cab out, bringing it in
    # and its photos are all Add; a correction of a reading is Edit; removing an entry Delete.
    ("GET", r"/gate(/.*)?", ("ops.in_out",), SEE),
    ("POST", rf"/gate(/{_ID}/(in|photos/.+))?", ("ops.in_out",), ADD),
    ("PUT", rf"/gate/{_ID}", ("ops.in_out",), EDIT),
    ("DELETE", rf"/gate/{_ID}", ("ops.in_out",), DELETE),
    # Maintenance: issues and job cards (21 Dec 2026). Anyone of the office may file an issue with a cab (a driver
    # files his from /me/issues); deciding one is the maintenance manager's: Edit on the page.
    ("GET", r"/maint/lookups", OPEN, None),
    ("POST", r"/maint/requests", OPEN, None),
    ("POST", rf"/maint/requests/{_ID}/(approve|decline)", ("maint.jobs",), EDIT),
    ("POST", rf"/maint/jobs/{_ID}/status", ("maint.jobs",), EDIT),
    ("PUT", r"/maint/(workshops|mechanics|categories)", ("maint.jobs",), EDIT),
    # An Outside bill and its payment (30 Dec 2026) are seen by the maintenance team and by the accounts manager, who pays
    # it: the endpoints check either. Asking the accounts to load the maintenance wallet is the manager's (Edit).
    ("GET", rf"/maint/(bills|jobs/{_ID}/bill(/payment)?)", OPEN, None),
    ("POST", rf"/maint/jobs/{_ID}/bill/pay", OPEN, None),
    ("POST", r"/maint/wallet/ask", ("maint.jobs",), EDIT),
    ("*", r"/maint(/.*)?", ("maint.jobs",), None),
    # Maintenance: the spares stock (21 Dec 2026). The opening count is an admin's in the endpoint as well.
    ("GET", r"/spares/items/[^/]+/movements", ("maint.spares",), SEE),
    ("POST", r"/spares/items", ("maint.spares",), ADD),     # an item more is Add, as a row of a master (29 Dec 2026: added from a bill)
    ("*", r"/spares/items(/.*)?", ("maint.spares",), EDIT),
    ("PUT", r"/spares/opening", ("maint.spares",), EDIT),
    ("GET", r"/spares(/.*)?", ("maint.spares",), SEE),
    ("POST", r"/spares/(bills|issues)", ("maint.spares",), ADD),
    ("DELETE", r"/spares/docs/[^/]+", ("maint.spares",), DELETE),
    # Accounts: the Expense Book (18 Dec 2026). Approving, rejecting and paying are the accounts manager's, who is not any
    # admin (eee_taxi_approvals checks it again). What an expense can be for is the Expense master's own page. What is
    # already kept is changed by the super admin alone: the endpoints ask for that.
    ("GET", r"/expenses(/.*)?", ("accounts.expenses", "accounts.khata"), SEE),
    ("POST", rf"/expenses/{_ID}/(approve|reject|paid)", ("accounts.approve",), EDIT),
    ("PUT", rf"/expenses/{_ID}", ("accounts.expenses",), ADD),       # whoever entered it, while it waits
    ("*", r"/expense-master(/.*)?", ("masters.expenses",), None),
    ("*", r"/expenses(/.*)?", ("accounts.expenses",), None),
    # The home screen's figures (UI-6): no page of its own, because what it answers is decided page by
    # page inside the service — a module the user cannot see is not in the reply and runs no query.
    ("GET", r"/home/(summary|period)", OPEN, None),
    # One driver's or one cab's dashboard is the Overview of its master; what is on it follows the page each figure is of.
    ("GET", r"/about/driver(/month|/attendance)?", ("masters.drivers",), SEE),
    ("GET", r"/about/cab(/month)?", ("masters.vehicles", "maint.master"), SEE),
    # An office user's own notifications: the endpoint reads the account's own and nothing else.
    ("*", r"/notifications(/.*)?", OPEN, None),
    # Accounts: the khata book. Its lines and the opening balance are the super admin's in the endpoints; money is asked
    # for (and withdrawn) with Add, and sent by the accounts manager.
    ("POST", r"/khata/requests", ("accounts.khata",), ADD),
    ("DELETE", rf"/khata/requests/{_ID}", ("accounts.khata",), ADD),
    ("POST", rf"/khata/requests/{_ID}/(pay|reject)", ("accounts.approve",), EDIT),
    ("*", r"/khata(/.*)?", ("accounts.khata",), None),
    # Operations: the Fleet page. Everything on it reads the trackers (a refresh or a sync writes only what
    # Intellicar says), so See is enough for all of it.
    ("*", r"/fleet(/.*)?", ("ops.fleet",), SEE),
    # Operations: Rental (29 Dec 2026). Putting a driver on rental, his deposit, its proof and his cab are the duty, Add;
    # the page and its report are See.
    ("GET", r"/rental(/.*)?", ("ops.rental",), SEE),
    ("*", r"/rental(/.*)?", ("ops.rental",), ADD),
    # MIS
    # Reports: every office account reads them (24 Dec 2026). A driver's own login is refused before this list is read.
    ("*", r"/reports/business(/export)?", OPEN, None),   # the export is a POST of the tables on screen: it writes nothing
    ("GET", r"/revenue/.+", OPEN, None),
    ("GET", r"/mis/day(/export)?", OPEN, None),
    ("POST", r"/mis/(quote|zone)", ("mis.trips",), SEE),
    # An open trip is a booking still to be run: whoever may change it may delete it (the user, 18 Dec 2026).
    # The endpoint asks for Delete on top when any of the trips chosen is closed.
    ("POST", r"/mis/delete", ("mis.trips",), EDIT),
    # The recycle bin (22 Dec 2026): seeing what was deleted is See, putting it back is Edit, the
    # same right the delete took. A dispatcher can undo his own mistake without finding an admin.
    ("GET", r"/mis/bin", ("mis.trips",), SEE),
    ("POST", r"/mis/bin/restore(-rows)?", ("mis.trips",), EDIT),
    # A trip's supporting documents, filed from the close form (the user, 22 Dec 2026: "when user closes a
    # trip he should get option to attach the docuemnts"). The dispatcher at close is the one who has them,
    # and he has Edit on MIS Trips and usually nothing on the Documents tab -- so filing one here is Edit on
    # the trip, not a Documents right (my reading). Reading what is already filed is See; the GPS map asks
    # the tracker and writes the document, so it is Edit.
    ("GET", rf"/mis/{_ID}/documents(/{_ID})?", ("mis.trips",), SEE),
    ("POST", rf"/mis/{_ID}/documents", ("mis.trips",), EDIT),
    ("DELETE", rf"/mis/{_ID}/documents/{_ID}", ("mis.trips",), EDIT),
    ("POST", rf"/mis/{_ID}/gps-map(/preview|/keep)?", ("mis.trips",), EDIT),
    ("POST", rf"/mis/{_ID}/tracker-km", ("mis.trips",), EDIT),
    ("POST", r"/mis/pipeline", ("mis.trips",), EDIT),
    ("POST", r"/mis/(copy|upload-mmt|upload-mongodb|upload-uber)", ("mis.trips",), ADD),
    ("*", rf"/mis(/dashboard|/summary|/values|/places|/export|/{_ID})?", ("mis.trips",), None),
]
_COMPILED = [(methods, re.compile(f"^{pattern}$"), pages, act) for methods, pattern, pages, act in _RULES]
_ENTRIES = re.compile(r"^/driver-entries(?:/(?P<rest>.+))?$")


def required(method: str, path: str, section: str | None,
             entry_section: Callable[[str], str | None]) -> tuple[tuple[str, ...], str] | None:
    """The pages (any one will do) and the action a request needs; None when any EEE-Taxi user may.

    ``section`` is the request's ``?section=``; ``entry_section(id)`` reads a Driver Debit Credit entry's own,
    so an entry is checked against the page it belongs to whatever the request says.
    """
    method = method.upper()
    tail = path.split("/api/eee-taxi", 1)[1] if "/api/eee-taxi" in path else path
    tail = tail.rstrip("/") or "/"
    entries = _ENTRIES.match(tail)
    if entries:
        rest = entries.group("rest") or ""
        if rest.startswith("types"):
            return None   # the debit credit master: admin only in the endpoint
        if rest == "cash-by-day":
            return ("ops.cash_pending",), SEE
        if rest == "export":   # the Excel of the entries shown (24 Dec 2026): See on the page asking, a POST of ids
            return (SECTION_PAGES.get(section or "", "ops.debit_credit"),), SEE
        own = entry_section(rest.split("/", 1)[0]) if rest else None
        page = SECTION_PAGES.get(own if own is not None else (section or ""), "ops.debit_credit")
        act = SEE if rest.endswith("/evidence") else _ACT.get(method, SEE)
        return (page,), act
    for methods, pattern, pages, act in _COMPILED:
        if methods != "*" and methods != method:
            continue
        if pattern.match(tail):
            if pages == OPEN:
                return None
            return pages, act or _ACT.get(method, SEE)
    raise LookupError(f"No right is set for {method} {tail}.")


def allowed(rights: dict[str, str], pages: Iterable[str], act: str) -> bool:
    return any(act in rights.get(page, "") for page in pages)


def refusal(pages: Iterable[str], act: str) -> str:
    names = " or ".join(PAGE_NAMES[page] for page in pages)
    return f"You do not have the right to {ACTION_WORDS[act]} {names}. Ask an admin to tick it on the Users page."
