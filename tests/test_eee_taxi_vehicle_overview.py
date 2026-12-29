"""The vehicle master's Overview (22 Dec 2026): the month's figures by cab, rights-filtered, and IN/OUT by the gate."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.models import EeeTaxiVehicle
from app.database import SessionLocal, init_db
from app.main import app
from app.models import (EeeTaxiBranch, EeeTaxiBranchSpot, EeeTaxiChallan, EeeTaxiGateEntry, EeeTaxiJobCard, EeeTaxiMisTrip,
                        EeeTaxiVehicleDay, EeeTaxiVehicleMaster, EeeTaxiVehicleState, User, UserRole)
from app.services import eee_taxi_vehicle_overview as ov
from app.services.auth import get_password_hash
from app.services.eee_rights import to_permissions
from app.services.eee_taxi_driver_entries import now_ist
from app.services.eee_taxi_mis_query import ist_today
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows

API = "/api/eee-taxi/vehicles"
ONE, TWO, THREE = "DL52GD3006", "HR55AW7250", "HR55AX1890"
HUB = (28.51031165575, 77.1716100850372)
ALL = {"masters.vehicles": "s", "mis.trips": "s", "maint.challan": "s", "maint.jobs": "s"}


@pytest.fixture()
def seeded():
    """Three cabs: ONE ran and earned, with a challan and standing at the hub; TWO is OUT by the gate for 30
    hours and on an open job card; THREE did nothing at all."""
    init_db()     # the service tests run before any TestClient has made the tables
    today = ist_today()
    with SessionLocal() as db:
        for model in (EeeTaxiVehicleDay, EeeTaxiMisTrip, EeeTaxiChallan, EeeTaxiJobCard, EeeTaxiGateEntry,
                      EeeTaxiBranchSpot, EeeTaxiBranch, EeeTaxiVehicleState, EeeTaxiVehicleMaster, EeeTaxiVehicle):
            db.query(model).delete()
        save_vehicle_rows(db, [VehicleRow(vehicle_no=ONE, make="TIGOR-EV", registration_date="17/01/2023"),
                               VehicleRow(vehicle_no=TWO, make="CITREON -EC3"),
                               VehicleRow(vehicle_no=THREE, make="TIGOR-EV")], "test")
        db.add_all([EeeTaxiVehicleDay(vehicle_no=ONE, day=today, distance_km=120.5),
                    EeeTaxiVehicleDay(vehicle_no=ONE, day=today - timedelta(days=1), distance_km=80.0),
                    EeeTaxiVehicleDay(vehicle_no=TWO, day=today, distance_km=0.0)])
        for fare, cab, hired in (("1800", ONE, ""), ("900", ONE, ""), ("5000", "UP16XX1111", "Yes")):
            db.add(EeeTaxiMisTrip(company_name="EY", trip_date=today, created_by="test",
                                  data={"date": today.isoformat(), "company_name": "EY", "cab_no": cab, "trip_fare": fare, "hired": hired}))
        db.add(EeeTaxiChallan(challan_no="CH1", vehicle_no=ONE, amount=500, paid=False, offence_at=datetime.utcnow(), created_by="test"))
        db.add(EeeTaxiChallan(challan_no="CH2", vehicle_no=ONE, amount=1000, paid=True, offence_at=datetime.utcnow(), created_by="test"))
        db.add(EeeTaxiJobCard(number="JC-2026-0001", vehicle_no=TWO, status="open"))
        db.add(EeeTaxiJobCard(number="JC-2026-0002", vehicle_no=THREE, status="closed", closed_at=datetime.utcnow()))
        db.add(EeeTaxiGateEntry(vehicle_no=TWO, status="out", out_at=now_ist() - timedelta(hours=30), driver_name="BOBY"))
        branch = EeeTaxiBranch(name="Vasant Kunj", active=True)
        db.add(branch)
        db.flush()
        db.add(EeeTaxiBranchSpot(branch_id=branch.id, label="Hub", lat=HUB[0], lng=HUB[1], radius_m=600))
        db.add(EeeTaxiVehicleState(vehicle_no=ONE, lat=HUB[0] + 0.001, lng=HUB[1], seen_at=datetime.utcnow(), soc=61))
        db.add(EeeTaxiVehicleState(vehicle_no=TWO, lat=28.46, lng=77.07, seen_at=datetime.utcnow(), soc=12))
        db.commit()
    yield
    with SessionLocal() as db:
        for model in (EeeTaxiVehicleDay, EeeTaxiMisTrip, EeeTaxiChallan, EeeTaxiJobCard, EeeTaxiGateEntry,
                      EeeTaxiBranchSpot, EeeTaxiBranch, EeeTaxiVehicleState, EeeTaxiVehicleMaster, EeeTaxiVehicle):
            db.query(model).delete()
        db.commit()


def test_the_month_by_cab_km_revenue_challans_job_cards_and_the_hub(seeded):
    with SessionLocal() as db:
        out = ov.overview(db, ALL)
    assert out["km"] == {ONE: {"km": 200.5, "days": 2}}          # a 0 km day does not count as running
    assert out["revenue"] == {ONE: {"fare": 2700, "trips": 2}}    # the hired plate is nobody's cab
    assert out["challans"] == {ONE: {"n": 1, "amount": 500}}      # the paid one is done with
    assert out["jobs"] == {TWO: {"n": 1, "number": "JC-2026-0001"}}
    assert out["hub"] == {"spots": 1, "at_hub": [ONE]}
    assert set(out["out"]) == {TWO} and out["out"][TWO]["driver"] == "BOBY" and 29 < out["out"][TWO]["hours"] < 31
    assert out["month"]["first"].endswith("-01")


def test_a_figure_from_a_page_the_user_may_not_see_is_absent_not_zero(seeded):
    with SessionLocal() as db:
        out = ov.overview(db, {"masters.vehicles": "s"})
    assert "revenue" not in out and "challans" not in out and "jobs" not in out
    assert out["km"] and out["hub"]["spots"] == 1 and TWO in out["out"]   # the master's own figures stay


def test_with_no_branch_location_nothing_is_at_the_hub(seeded):
    with SessionLocal() as db:
        db.query(EeeTaxiBranchSpot).delete()
        db.commit()
        assert ov.overview(db, ALL)["hub"] == {"spots": 0, "at_hub": []}


def test_in_out_is_the_gate_alone(seeded):
    with SessionLocal() as db:
        assert set(ov.out_now(db)) == {TWO}
        db.query(EeeTaxiGateEntry).delete()
        db.commit()
        assert ov.out_now(db) == {}


def _headers(client, email, rights, role=UserRole.USER):
    with SessionLocal() as db:
        db.query(User).filter(User.email == email).delete()
        db.add(User(email=email, hashed_password=get_password_hash("Password123"), role=role, is_active=True,
                    permissions=to_permissions(rights) if rights else ["eee_taxi"]))
        db.commit()
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": "Bearer " + token}


def test_the_endpoint_needs_see_on_the_vehicle_master_and_filters_by_the_rest(seeded):
    with TestClient(app) as client:
        seer = _headers(client, "ovseer@vm.test.com", {"masters.vehicles": "s"})
        out = client.get(f"{API}/overview", headers=seer)
        assert out.status_code == 200, out.text
        assert "revenue" not in out.json() and out.json()["km"][ONE]["km"] == 200.5
        boss = _headers(client, "ovboss@vm.test.com", None, role=UserRole.ADMIN)
        assert client.get(f"{API}/overview", headers=boss).json()["revenue"] == {ONE: {"fare": 2700, "trips": 2}}
        other = _headers(client, "ovother@vm.test.com", {"mis.trips": "s"})
        assert client.get(f"{API}/overview", headers=other).status_code == 403
        # The master's own full read carries the gate's OUT list, which is what the IN/OUT column reads.
        assert set(client.get(f"{API}?full=1", headers=seer).json()["out"]) == {TWO}
        assert "out" not in client.get(API, headers=seer).json()   # the forms' light read stays light


def test_a_cab_inside_a_branch_spot_reads_its_name_by_the_punchs_own_geofence(seeded, monkeypatch):
    """The user, 29 Dec 2026: "Use same geofencin for vehicle that you will use for driver attendance". ONE stands
    111 m from the Hub, inside its 600 m: its Location is the spot's name, never OpenStreetMap's, and the punch's
    rule decides it. TWO is 13 km away and keeps whatever words it had."""
    from app.services import eee_taxi_app_attendance as att
    from app.services import eee_taxi_fleet as fleet
    monkeypatch.setattr(fleet, "_geocode", lambda lat, lng: pytest.fail("a cab at a spot is never looked up"))
    with SessionLocal() as db:
        spots = att.active_spots(db)
        one = db.get(EeeTaxiVehicleState, ONE)
        two = db.get(EeeTaxiVehicleState, TWO)
        near = att.nearest_of(spots, one.lat, one.lng)
        assert att.inside(near[1], near[2]) and att.fence_at(spots, one.lat, one.lng) is not None
        assert fleet.fence_place(spots, one) == "Vasant Kunj Hub" and fleet.fence_place(spots, two) is None
        assert fleet.place_of(db, one) == "Vasant Kunj Hub"
        cabs = {cab["vehicle_no"]: cab for cab in fleet.page(db)["cabs"]}
        assert cabs[ONE]["place"] == "Vasant Kunj Hub" and cabs[ONE]["at_spot"] == "Vasant Kunj Hub"
        assert cabs[TWO]["at_spot"] is None
        # a phone's stated accuracy is forgiven for a punch, and a tracker states none
        spot = near[1]
        assert att.inside(spot, spot.radius_m + 50, accuracy=60) and not att.inside(spot, spot.radius_m + 50)
        # a switched-off branch fences nothing, for a cab as for a punch
        db.query(EeeTaxiBranch).update({"active": False})
        db.commit()
        assert fleet.fence_place(att.active_spots(db), one) is None
