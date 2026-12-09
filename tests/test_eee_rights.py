"""Rights by page for EEE-Taxi users (the user, 9 Dec 2026)."""
import importlib
from types import SimpleNamespace

import pytest

from app.services import eee_rights as r

ROUTERS = ("eee_taxi eee_taxi_documents eee_taxi_rates ey_rates eee_taxi_cost_centres eee_taxi_clients eee_taxi_tally "
           "eee_taxi_vehicles eee_taxi_drivers eee_taxi_hr eee_taxi_challans eee_taxi_driver_entries "
           "eee_taxi_cash_collection eee_taxi_assets eee_taxi_revenue eee_taxi_mis").split()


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


def test_requests_map_to_page_and_action():
    assert _need("GET", "/drivers") is None
    assert _need("PUT", "/drivers") == (("masters.drivers",), "e")
    assert _need("POST", "/mis") == (("mis.trips",), "a")
    assert _need("PUT", "/mis/abc") == (("mis.trips",), "e")
    assert _need("POST", "/mis/delete") == (("mis.trips",), "d")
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
        c.post("/api/auth/register", json={"email": "admin@test.com", "password": "Password123"})
        yield c


@pytest.fixture(scope="module")
def admin(client):
    return _login(client, "admin@test.com")


def _make(client, admin, email, rights):
    resp = client.post("/api/auth/register", headers=admin, json={
        "email": email, "password": "Password123", "role": "user", "business": "eee_taxi", "rights": rights})
    assert resp.status_code in (201, 409), resp.text
    return _login(client, email)


def test_director_sees_but_cannot_change(client, admin):
    viewer = _make(client, admin, "rights-viewer@test.com", {key: "s" for key in r.PAGE_KEYS})
    me = client.get("/api/auth/me", headers=viewer).json()
    assert me["rights"]["hr.salary"] == "s" and me["rights"]["mis.trips"] == "s"
    assert client.get("/api/eee-taxi/challans", headers=viewer).status_code == 200
    refused = client.post("/api/eee-taxi/mis/delete", headers=viewer, json={"ids": ["x"]})
    assert refused.status_code == 403 and "delete from MIS, Trips" in refused.json()["detail"]
    assert client.put("/api/eee-taxi/drivers", headers=viewer, json={}).status_code == 403


def test_page_without_see_is_closed(client, admin):
    dispatcher = _make(client, admin, "rights-dispatcher@test.com", {"mis.trips": "sae", "ops.debit_credit": "sa"})
    assert client.get("/api/eee-taxi/challans", headers=dispatcher).status_code == 403
    assert client.get("/api/eee-taxi/drivers", headers=dispatcher).status_code == 200   # the forms' lists
    assert client.get("/api/eee-taxi/hr/attendance", headers=dispatcher).status_code == 403


def test_admin_sets_rights_and_user_changes_password(client, admin):
    user = _make(client, admin, "rights-change@test.com", {"mis.trips": "s"})
    uid = client.get("/api/auth/me", headers=user).json()["id"]
    resp = client.patch(f"/api/auth/users/{uid}", headers=admin, json={"business": "eee_taxi", "rights": {"maint.challan": "sa"}})
    assert resp.status_code == 200 and resp.json()["rights"]["maint.challan"] == "sa" and resp.json()["rights"]["mis.trips"] == ""
    assert client.patch(f"/api/auth/users/{uid}", headers=admin, json={"business": "eee_taxi", "rights": {}}).status_code == 400
    bad = client.post("/api/auth/me/password", headers=user, json={"current_password": "wrong", "new_password": "NewPass123"})
    assert bad.status_code == 400
    ok = client.post("/api/auth/me/password", headers=user, json={"current_password": "Password123", "new_password": "NewPass123"})
    assert ok.status_code == 204
    _login(client, "rights-change@test.com", "NewPass123")
