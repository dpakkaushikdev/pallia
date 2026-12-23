"""The Fleet page's store (the user, 16 Dec 2026): where each cab is, how far it ran today, a day's trail,
Intellicar's push, and the budgeted poll. Intellicar itself is answered for by the tests."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, init_db
from app.main import app
from app.models import EeeTaxiMisTrip, EeeTaxiVehicleDay, EeeTaxiVehiclePoint, EeeTaxiVehicleState, User, UserRole
from app.services import eee_taxi_fleet as fleet
from app.services import intellicar
from app.services.auth import get_password_hash
from app.services.eee_taxi_mis_query import IST_OFFSET, ist_today
from app.services.eee_taxi_vehicles import VehicleRow, save_vehicle_rows

EV, ICE = "DL01AB0011", "DL01AB0022"
API = "/api/eee-taxi/fleet"


def _ms(when: datetime) -> int:
    return intellicar.epoch_ms(when)


@pytest.fixture()
def db(monkeypatch):
    init_db()
    with SessionLocal() as session:
        for model in (EeeTaxiVehicleState, EeeTaxiVehicleDay, EeeTaxiVehiclePoint):
            session.query(model).delete()
        session.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.created_by == "fleet-test").delete(synchronize_session=False)
        save_vehicle_rows(session, [VehicleRow(vehicle_no=EV, make="TIGOR-EV"), VehicleRow(vehicle_no=ICE, make="DZIRE")], "test")
        if session.query(User).filter(User.email == "fleet-admin@test.com").first() is None:
            session.add(User(email="fleet-admin@test.com", hashed_password=get_password_hash("Password123"), role=UserRole.ADMIN, is_active=True))
        session.commit()
        monkeypatch.setattr(intellicar.settings, "intellicar_username", "fleet")
        monkeypatch.setattr(intellicar.settings, "intellicar_password", "secret")
        yield session
        session.rollback()
        for model in (EeeTaxiVehicleState, EeeTaxiVehicleDay, EeeTaxiVehiclePoint):
            session.query(model).delete()
        session.query(EeeTaxiMisTrip).filter(EeeTaxiMisTrip.created_by == "fleet-test").delete(synchronize_session=False)
        session.commit()


@pytest.fixture()
def tracker(monkeypatch):
    """Intellicar as the tests want it: a position and a battery a cab, a day's distance, a trail, and a count of calls."""
    now = datetime.utcnow()
    calls = {"location": 0, "can": 0, "bulk": 0, "travelled": 0, "history": 0}
    positions = {EV: {"lat": 28.52, "lng": 77.17, "speed": 32, "heading": 90, "ignstatus": "on", "commtime": _ms(now), "vehbattery": 12.6},
                 ICE: {"lat": 28.60, "lng": 77.20, "speed": 0, "ignstatus": "off", "commtime": _ms(now - timedelta(minutes=20))}}
    cans = {EV: {"soc": {"value": 62, "timestamp": _ms(now)}, "odometer": {"value": 148561.8}, "dte": {"value": 156},
                 "charging_status": {"value": 1}, "ttc_hour_info": {"value": 1}, "ttc_min_info": {"value": 20}}}

    def location(cab):
        calls["location"] += 1
        if cab not in positions:
            raise intellicar.IntellicarError("Intellicar said: Error fetching last GPS status.")
        return positions[cab]

    def can(cab):
        calls["can"] += 1
        return cans.get(cab, {})

    def bulk(start, end, vehicles=None):
        calls["bulk"] += 1
        return {EV: 142.5, ICE: 0.0, "HR55ZZ0000": 300.0}

    def travelled(cab, start, end):
        calls["travelled"] += 1
        return {"distance": 142.5, "startodo": 148419.3, "endodo": 148561.8} if cab == EV else {"distance": 0}

    def history(cab, start, end):
        calls["history"] += 1
        base = start + timedelta(hours=3)
        # Ten fixes 10 s and about 5 m apart: a crawl. Thinning keeps the first and then one a minute.
        return [{"lat": 28.5200 + n * 0.00005, "lng": 77.17, "speed": 2, "ignstatus": "on", "commtime": _ms(base + timedelta(seconds=10 * n))} for n in range(10)]

    monkeypatch.setattr(intellicar, "last_location", location)
    monkeypatch.setattr(intellicar, "latest_can", can)
    monkeypatch.setattr(intellicar, "distance_bulk", bulk)
    monkeypatch.setattr(intellicar, "distance_travelled", travelled)
    monkeypatch.setattr(intellicar, "gps_history", history)
    return calls


def _login(client):
    reply = client.post("/api/auth/login", json={"email": "fleet-admin@test.com", "password": "Password123"})
    return {"Authorization": f"Bearer {reply.json()['access_token']}"}


def test_the_poll_fills_the_state_and_the_page_reads_it(db, tracker):
    done = fleet.refresh_state(db)
    assert done["asked"] == 2 and done["updated"] == 2 and done["failed"] == 0 and tracker["location"] == 2
    page = fleet.page(db)
    by = {cab["vehicle_no"]: cab for cab in page["cabs"]}
    assert by[EV]["status"] == "moving" and by[EV]["soc"] == 62 and by[EV]["dte"] == 156 and by[EV]["charging"] is True
    assert by[EV]["ttc_minutes"] == 80 and by[EV]["odometer"] == 148561.8 and by[EV]["veh_battery"] == 12.6
    assert by[ICE]["status"] == "parked" and by[ICE]["soc"] is None
    assert page["totals"]["moving"] == 1 and page["totals"]["parked"] == 1 and page["totals"]["ev"] == 1 and page["totals"]["charging"] == 1
    # Asked again at once, nobody is due: Intellicar is not called.
    assert fleet.refresh_state(db)["asked"] == 0 and tracker["location"] == 2


def test_a_cab_quiet_for_hours_has_no_signal_and_a_failing_tracker_does_not_starve_the_rest(db, tracker, monkeypatch):
    fleet.refresh_state(db)
    later = datetime.utcnow() + timedelta(hours=7)
    assert fleet.status_of(db.get(EeeTaxiVehicleState, EV), later) == "no_signal"
    # One tracker answers nothing: counted failed, the other still updated, and both get an updated_at.
    monkeypatch.setattr(intellicar, "last_location", lambda cab: (_ for _ in ()).throw(intellicar.IntellicarError("gone")) if cab == ICE else {"lat": 28.5, "lng": 77.1, "speed": 0, "ignstatus": "off", "commtime": _ms(later)})
    done = fleet.refresh_state(db, now=later)
    assert done == {"asked": 2, "updated": 1, "failed": 1, "remaining": 0, "skipped": ""}


def test_yesterdays_running_comes_from_one_fleet_wide_call_and_todays_cab_by_cab(db, tracker):
    """The fleet-wide call answers only for finished days (23 Dec 2026: it gave 0 for every cab today, all
    day), so yesterday is one call, final, and today is asked cab by cab."""
    done = fleet.sync_days(db)
    assert done["synced"] == [(ist_today() - timedelta(days=1)).isoformat()] and tracker["bulk"] == 1
    today = fleet.sync_today(db)
    assert today["asked"] == 2 and today["updated"] == 2 and tracker["travelled"] == 2
    page = fleet.page(db)
    assert {cab["vehicle_no"]: cab["km_today"] for cab in page["cabs"]} == {EV: 142.5, ICE: 0.0}
    assert page["totals"]["km_today"] == 142.5
    assert db.query(EeeTaxiVehicleDay).count() == 4   # two cabs, two days; the plate not in the master is left out
    # Yesterday was read after it was over, so never again; today's cabs wait out SYNC_EVERY before another ask.
    assert fleet.sync_days(db)["synced"] == [] and tracker["bulk"] == 1
    assert fleet.sync_today(db)["asked"] == 0 and tracker["travelled"] == 2


def test_the_driver_on_a_cab_today_comes_from_the_mis(db, tracker):
    today = ist_today()
    db.add(EeeTaxiMisTrip(company_name="Capgemini", route_no="R1", trip_date=today, created_by="fleet-test",
                          data={"cab_no": "dl01 ab 0011", "driver_name": "Aman Mishra", "driver_id": "EEED/VK/0001", "company_name": "Capgemini",
                                "pickup_time": "09:00", "drop_time": "11:00"}))
    db.add(EeeTaxiMisTrip(company_name="PWC", route_no="R2", trip_date=today, created_by="fleet-test",
                          data={"cab_no": "DL01AB0011", "driver_name": "Aman Mishra", "driver_id": "EEED/VK/0001", "company_name": "PWC",
                                "pickup_time": "14:00"}))
    db.commit()
    drivers = fleet.drivers_today(db, today)
    assert drivers[EV]["company"] == "PWC" and drivers[EV]["open"] is True   # the open trip wins over the closed one
    assert ICE not in drivers


def test_the_push_moves_the_state_and_thins_the_trail(db, tracker, monkeypatch):
    now = datetime.utcnow().replace(microsecond=0)
    monkeypatch.setattr(fleet.settings, "intellicar_push_secret", "shh")
    with TestClient(app) as client:
        assert client.post("/api/intellicar/push", json={}, headers={"X-Intellicar-Secret": "wrong"}).status_code == 401
        payload = {"bulkData": [
            {"vehicleno": EV, "type": "gps", "data": {"lat": 28.5, "lng": 77.1, "speed": 10, "ignstatus": 1, "time": _ms(now)}},
            {"vehicleno": EV, "type": "gps", "data": {"lat": 28.50005, "lng": 77.1, "speed": 11, "ignstatus": 1, "time": _ms(now + timedelta(seconds=10))}},   # 5 m on: not kept
            {"vehicleno": EV, "type": "gps", "data": {"lat": 28.501, "lng": 77.1, "speed": 12, "ignstatus": 1, "time": _ms(now + timedelta(seconds=20))}},     # 110 m on: kept
            {"vehicleno": EV, "type": "gps", "data": {"lat": 28.501, "lng": 77.1, "speed": 0, "ignstatus": 0, "time": _ms(now + timedelta(seconds=30))}},      # ignition off: kept
            {"vehicleno": EV, "type": "can", "data": {"soc": 58, "charging_status": 0, "odometer": 148600.2, "time": _ms(now + timedelta(seconds=30))}},
            {"vehicleno": "HR55ZZ0000", "type": "gps", "data": {"lat": 28.5, "lng": 77.1, "time": _ms(now)}},   # not in the master
        ]}
        reply = client.post("/api/intellicar/push", json=payload, headers={"X-Intellicar-Secret": "shh"})
        assert reply.status_code == 200, reply.text
        assert reply.json() == {"gps": 4, "can": 1, "points": 3, "ignored": 1, "records": 6}
    db.expire_all()
    row = db.get(EeeTaxiVehicleState, EV)
    assert (row.lat, row.ignition, row.soc, row.charging, row.odometer, row.source) == (28.501, False, 58, False, 148600.2, "push")
    assert row.seen_at == now + timedelta(seconds=30)
    assert db.query(EeeTaxiVehiclePoint).filter(EeeTaxiVehiclePoint.vehicle_no == EV).count() == 3
    # A cab Intellicar pushes is fresh: the poll leaves it alone.
    assert fleet.refresh_state(db)["asked"] == 1 and tracker["location"] == 1
    # Without a secret on the server the push is refused outright.
    monkeypatch.setattr(fleet.settings, "intellicar_push_secret", "")
    with TestClient(app) as client:
        assert client.post("/api/intellicar/push", json=payload, headers={"X-Intellicar-Secret": "shh"}).status_code == 503


def test_a_days_trail_is_read_from_intellicar_once_and_kept(db, tracker):
    day = ist_today()
    first = fleet.trail(db, EV, day)
    assert first["from_store"] is False and tracker["history"] == 1
    assert len(first["points"]) == 2              # the first fix, then the one a minute later; the crawl between is dropped
    assert db.query(EeeTaxiVehiclePoint).filter(EeeTaxiVehiclePoint.vehicle_no == EV).count() == len(first["points"])
    again = fleet.trail(db, "dl01 ab 0011", day)
    assert again["from_store"] is True and tracker["history"] == 1 and again["points"] == first["points"]
    # Pruning keeps the week and drops what is older.
    old = EeeTaxiVehiclePoint(vehicle_no=ICE, at=datetime.utcnow() - timedelta(days=8), lat=28.6, lng=77.2)
    db.add(old)
    db.commit()
    assert fleet.prune(db) == 1


def test_the_page_and_its_routes_need_see_on_the_fleet_page(db, tracker):
    with TestClient(app) as client:
        admin = _login(client)
        page = client.get(API, headers=admin).json()
        assert page["totals"]["cabs"] == 2 and page["configured"] is True
        refreshed = client.get(f"{API}/refresh?budget=5", headers=admin).json()
        assert refreshed["refresh"]["asked"] == 2
        assert client.get(f"{API}/sync", headers=admin).json()["cabs"] == 2
        assert client.get(f"{API}/trail?vehicle_no={EV}&day=2099-01-01", headers=admin).status_code == 400
        assert client.get(f"{API}/trail?vehicle_no={EV}", headers=admin).json()["vehicle_no"] == EV
        assert client.get(API).status_code == 401


def test_india_s_day_and_the_distance_between_two_points():
    start, end = fleet.day_bounds(ist_today())
    assert end - start == timedelta(days=1) and start + IST_OFFSET == datetime.combine(ist_today(), datetime.min.time())
    assert round(fleet.haversine_m(28.5, 77.1, 28.501, 77.1)) == 111
