"""Rights by page for EEE-Taxi users (the user, 9 Dec 2026)."""
import importlib
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.conftest import make_user

from app.services import eee_rights as r

ROUTERS = ("eee_taxi eee_taxi_documents eee_taxi_rates rate_cards eee_taxi_cost_centres eee_taxi_clients eee_taxi_tally "
           "eee_taxi_vehicles eee_taxi_drivers eee_taxi_hr eee_taxi_hiring eee_taxi_challans eee_taxi_driver_entries "
           "eee_taxi_cash_collection eee_taxi_assets eee_taxi_revenue eee_taxi_mis eee_taxi_khata eee_taxi_driver_portal "
           "eee_taxi_fleet eee_taxi_gate eee_taxi_expenses eee_taxi_expense_master eee_taxi_notifications eee_taxi_masters eee_taxi_home "
           "eee_taxi_app_attendance eee_taxi_maintenance eee_taxi_spares eee_taxi_rental").split()


def _user(perms, role="user"):
    return SimpleNamespace(role=role, permissions=perms)


def _need(method, path, section=None, entry=None):
    return r.required(method, f"/api/eee-taxi{path}", section, lambda _id: entry)


def test_every_eee_route_has_a_right():
    for name in ROUTERS:
        for route in importlib.import_module(f"app.api.{name}").router.routes:
            for method in route.methods:
                path = route.path.replace("{", "").replace("}", "")
                _need(method, path.split("/api/eee-taxi", 1)[1])   # raises LookupError when a route is missing


def test_old_ticks_keep_what_they_gave():
    eee = r.rights_of(_user(["eee_taxi"]))
    assert eee["mis.trips"] == "saed" and eee["maint.challan"] == "saed"
    assert eee["ops.debit_credit"] == "sae"      # removing was admin only
    assert eee["hr.salary"] == ""
    both = r.rights_of(_user(["eee_taxi", "eee_hr"]))
    assert both["hr.salary"] == "sae"
    assert set(r.rights_of(_user([], role="admin")).values()) == {"saed"}


def test_rights_are_saved_and_read_back():
    perms = r.to_permissions({"mis.trips": "ae", "hr.attendance": "s"})
    assert perms[:2] == ["eee_taxi", "eee_hr"]
    got = r.rights_of(_user(perms))
    assert got["mis.trips"] == "sae"              # add or edit brings see
    assert got["hr.attendance"] == "s" and got["ops.debit_credit"] == ""
    assert "eee_hr" not in r.to_permissions({"mis.trips": "s"})
    with pytest.raises(ValueError):
        r.to_permissions({"mis.trips": ""})
    with pytest.raises(ValueError):
        r.to_permissions({"nope": "s"})


def test_the_office_mark_is_for_everyone_but_signing_and_api_alone():
    """``eee_taxi`` opens the Reports and the lists of the forms; one type changed to the taxi's pages brings it to its users."""
    assert r.to_permissions({"api.verify": "s", "sign.invoices": "sa"})[0].startswith("r:")
    assert r.to_permissions({"api.verify": "s", "accounts.khata": "s"})[0] == "eee_taxi"
    assert r.to_permissions({}, "t1", {"api.verify": "s"}) == ["g:t1"]
    assert r.to_permissions({}, "t1", {"api.verify": "s", "mis.trips": "s"}) == ["eee_taxi", "g:t1"]
    assert r.to_permissions({}, "driver", {}) == ["eee_taxi", "g:driver"]


def test_the_page_has_the_same_modules_and_pages_and_no_business():
    page = Path("app/static/index.html").read_text(encoding="utf-8")
    script = Path("app/static/admin_users.js").read_text(encoding="utf-8")
    listed = re.findall(r'\["([a-z_]+\.[a-z_]+)", "([^"]+)", "([^"]+)"', script[script.index("const EEE_PAGES"): script.index("];", script.index("const EEE_PAGES"))])
    assert [(key, group, name) for key, group, name in listed] == list(r.PAGES)
    for gone in ("umBusiness", "Choose business first", "PALLIA_MODULES", "USER_PALLIA_MODULES", 'id="umRole"'):
        assert gone not in page + script, gone


def test_requests_map_to_page_and_action():
    assert _need("GET", "/drivers") is None
    assert _need("PUT", "/drivers") == (("masters.drivers",), "e")
    assert _need("POST", "/mis") == (("mis.trips",), "a")
    assert _need("PUT", "/mis/abc") == (("mis.trips",), "e")
    # An open trip goes with the Edit right; the endpoint asks for Delete when a closed one is chosen.
    assert _need("POST", "/mis/delete") == (("mis.trips",), "e")
    assert _need("POST", "/mis/quote") == (("mis.trips",), "s")
    assert _need("DELETE", "/challans/7") == (("maint.challan",), "d")
    assert _need("POST", "/challans/7/payment") == (("maint.challan",), "e")
    assert _need("POST", "/hr/salary/adjustments") == (("hr.salary",), "e")
    assert _need("GET", "/vehicles/export") == (("masters.vehicles", "maint.master"), "s")


def test_an_entry_is_checked_on_its_own_page():
    assert _need("POST", "/driver-entries", section="maintenance") == (("maint.debit",), "a")
    assert _need("GET", "/driver-entries") == (("ops.debit_credit",), "s")
    # the entry's own section wins over what the request says
    assert _need("DELETE", "/driver-entries/x1", section="", entry="cash") == (("ops.cash_pending",), "d")
    assert _need("GET", "/driver-entries/x1/evidence", entry="uniform") == (("ops.uniform_kit",), "s")


def test_see_only_user_is_refused_changes():
    viewer = r.rights_of(_user(r.to_permissions({key: "s" for key in r.PAGE_KEYS})))
    assert r.allowed(viewer, ("mis.trips",), "s")
    assert not r.allowed(viewer, ("mis.trips",), "a")
    assert "Ask an admin" in r.refusal(("mis.trips",), "a")


# ── Through the API ─────────────────────────────────────────────────────────
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def _login(client, email, password="Password123"):
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        make_user("admin@test.com")
        yield c


@pytest.fixture(scope="module")
def admin(client):
    return _login(client, "admin@test.com")


def _make(client, admin, email, rights):
    resp = client.post("/api/auth/register", headers=admin, json={
        "email": email, "password": "Password123", "role": "user", "rights": rights})
    assert resp.status_code in (201, 409), resp.text
    return _login(client, email)


def test_director_sees_but_cannot_change(client, admin):
    viewer = _make(client, admin, "rights-viewer@test.com", {key: "s" for key in r.PAGE_KEYS})
    me = client.get("/api/auth/me", headers=viewer).json()
    assert me["rights"]["hr.salary"] == "s" and me["rights"]["mis.trips"] == "s"
    assert client.get("/api/eee-taxi/challans", headers=viewer).status_code == 200
    refused = client.post("/api/eee-taxi/mis/delete", headers=viewer, json={"ids": ["x"]})
    assert refused.status_code == 403 and "change Operations, Trip MIS" in refused.json()["detail"]
    assert client.put("/api/eee-taxi/drivers", headers=viewer, json={}).status_code == 403


def test_page_without_see_is_closed(client, admin):
    dispatcher = _make(client, admin, "rights-dispatcher@test.com", {"mis.trips": "sae", "ops.debit_credit": "sa"})
    assert client.get("/api/eee-taxi/challans", headers=dispatcher).status_code == 403
    assert client.get("/api/eee-taxi/drivers", headers=dispatcher).status_code == 200   # the forms' lists
    assert client.get("/api/eee-taxi/hr/attendance", headers=dispatcher).status_code == 403


def test_admin_sets_rights_and_user_changes_password(client, admin):
    user = _make(client, admin, "rights-change@test.com", {"mis.trips": "s"})
    uid = client.get("/api/auth/me", headers=user).json()["id"]
    resp = client.patch(f"/api/auth/users/{uid}", headers=admin, json={"rights": {"maint.challan": "sa"}})
    assert resp.status_code == 200 and resp.json()["rights"]["maint.challan"] == "sa" and resp.json()["rights"]["mis.trips"] == ""
    assert client.patch(f"/api/auth/users/{uid}", headers=admin, json={"rights": {}}).status_code == 400
    bad = client.post("/api/auth/me/password", headers=user, json={"current_password": "wrong", "new_password": "NewPass123"})
    assert bad.status_code == 400
    ok = client.post("/api/auth/me/password", headers=user, json={"current_password": "Password123", "new_password": "NewPass123"})
    assert ok.status_code == 204
    _login(client, "rights-change@test.com", "NewPass123")


# ── User types: a type's rights, with the user's own ticks on top ──────────
def test_own_ticks_add_to_the_type_and_never_take_away():
    group = {"mis.trips": "sae", "ops.debit_credit": "s"}
    perms = r.to_permissions({"mis.trips": "s", "ops.debit_credit": "sa", "maint.challan": "s"}, "g1", group)
    assert "g:g1" in perms and "r:ops.debit_credit=a" in perms and "r:maint.challan=s" in perms
    assert not any(item.startswith("r:mis.trips") for item in perms)      # nothing beyond the type there
    got = r.rights_of(_user(perms), group)
    assert got["mis.trips"] == "sae" and got["ops.debit_credit"] == "sa" and got["maint.challan"] == "s"
    assert r.to_permissions({}, "g1", {}) == ["eee_taxi", "g:g1"]           # a type alone is enough, even an empty one


def _group(client, admin, name):
    return next(g for g in client.get("/api/auth/groups", headers=admin).json() if g["name"] == name)


def test_types_master_starts_with_the_users_types(client, admin):
    names = {g["name"] for g in client.get("/api/auth/groups", headers=admin).json()}
    assert {"Dispatcher", "Director", "HR", "Guard", "Driver", "Maintenance", "Office staff"} <= names
    assert _group(client, admin, "Driver")["rights"]["mis.trips"] == ""


def test_user_of_a_type_and_one_given_more(client, admin):
    dispatcher = _group(client, admin, "Dispatcher")
    made = client.post("/api/auth/register", headers=admin, json={
        "email": "type-plain@test.com", "password": "Password123", "group_id": dispatcher["id"]})
    assert made.status_code == 201, made.text
    assert made.json()["group_name"] == "Dispatcher" and made.json()["extra"] == {}
    more = client.post("/api/auth/register", headers=admin, json={
        "email": "type-more@test.com", "password": "Password123",
        "group_id": dispatcher["id"], "rights": {"maint.challan": "sa"}}).json()
    assert more["extra"] == {"maint.challan": "sa"} and more["rights"]["mis.trips"] == "sae"
    plain, extra = _login(client, "type-plain@test.com"), _login(client, "type-more@test.com")
    assert client.get("/api/eee-taxi/challans", headers=plain).status_code == 403
    assert client.get("/api/eee-taxi/challans", headers=extra).status_code == 200


def test_changing_a_type_changes_its_users(client, admin):
    made = client.post("/api/auth/groups", headers=admin, json={"name": "Night desk", "rights": {"mis.trips": "s"}})
    assert made.status_code == 201, made.text
    gid = made.json()["id"]
    assert client.post("/api/auth/groups", headers=admin, json={"name": "night desk"}).status_code == 400   # the name is taken
    client.post("/api/auth/register", headers=admin, json={
        "email": "type-night@test.com", "password": "Password123", "group_id": gid})
    user = _login(client, "type-night@test.com")
    assert client.get("/api/eee-taxi/hr/attendance?date_from=2026-11-01&date_to=2026-11-02", headers=user).status_code == 403
    changed = client.put(f"/api/auth/groups/{gid}", headers=admin, json={"name": "Night desk", "rights": {"mis.trips": "s", "hr.attendance": "s"}})
    assert changed.status_code == 200 and changed.json()["users"] == 1
    assert client.get("/api/auth/me", headers=user).json()["rights"]["hr.attendance"] == "s"
    assert client.get("/api/eee-taxi/hr/attendance?date_from=2026-11-01&date_to=2026-11-02", headers=user).status_code != 403
    assert client.delete(f"/api/auth/groups/{gid}", headers=admin).status_code == 400       # a user is of this type
    uid = client.get("/api/auth/me", headers=user).json()["id"]
    moved = client.patch(f"/api/auth/users/{uid}", headers=admin, json={"group_id": _group(client, admin, "Guard")["id"]})
    assert moved.json()["group_name"] == "Guard" and moved.json()["rights"]["mis.trips"] == ""
    assert client.delete(f"/api/auth/groups/{gid}", headers=admin).status_code == 204
    assert client.get("/api/auth/groups", headers=user).status_code == 403                 # the master is the admin's


def test_admin_is_given_and_taken_like_a_type(client, admin):
    made = client.post("/api/auth/register", headers=admin, json={
        "email": "type-promote@test.com", "password": "Password123",
        "group_id": _group(client, admin, "Guard")["id"]}).json()
    up = client.patch(f"/api/auth/users/{made['id']}", headers=admin, json={"role": "admin"})
    assert up.status_code == 200 and up.json()["role"] == "admin" and up.json()["rights"]["hr.salary"] == "saed"
    down = client.patch(f"/api/auth/users/{made['id']}", headers=admin, json={
        "role": "user", "group_id": _group(client, admin, "Guard")["id"], "rights": {}})
    assert down.json()["role"] == "user" and down.json()["group_name"] == "Guard" and down.json()["rights"]["hr.salary"] == ""
    me = client.get("/api/auth/me", headers=admin).json()
    own = client.patch(f"/api/auth/users/{me['id']}", headers=admin, json={"role": "user"})
    assert own.status_code == 400 and "your own account" in own.json()["detail"]


def test_an_item_of_the_stores_is_added_with_add_and_changed_with_edit():
    # The user, 29 Dec 2026: an item is added from inside a bill, which whoever enters bills (Add) may do.
    assert _need("POST", "/spares/items") == (("maint.spares",), "a")
    assert _need("PUT", "/spares/items/abc") == (("maint.spares",), "e")



def test_a_page_that_draws_a_drivers_face_may_fetch_it():
    """The guard's IN/OUT drew faces it was refused (30 Dec 2026): a page that draws one is among the photo route's pages."""
    from app.services.eee_rights import PHOTO_PAGES
    for page in ("ops.in_out", "ops.rental", "maint.jobs", "accounts.khata", "hr.attendance", "hr.salary"):
        assert page in PHOTO_PAGES


def test_an_admin_does_not_switch_off_their_own_account(client, admin):
    """The last admin switched off by a slip of their own hand would leave nobody to switch them on again."""
    me = client.get("/api/auth/me", headers=admin).json()
    off = client.patch(f"/api/auth/users/{me['id']}", headers=admin, json={"is_active": False})
    assert off.status_code == 400 and "your own account" in off.json()["detail"]
    assert client.get("/api/auth/me", headers=admin).status_code == 200
