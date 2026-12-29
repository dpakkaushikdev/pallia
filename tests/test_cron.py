"""Vercel's cron (23 Dec 2026): the secret it must carry, and what each job does with the store."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.models import EeeTaxiVehicle
from tests.conftest import seed_vehicles
from app.config import settings
from app.database import SessionLocal, init_db
from app.main import app
from app.models import EeeTaxiVehicleDay, EeeTaxiVehicleMaster, EeeTaxiVehicleState
from app.services import eee_taxi_fleet as fleet
from app.services import intellicar
from app.services.eee_taxi_mis_query import ist_today
from app.utils.clock import utcnow

EV, ICE = "DL01AB0011", "HR55AX1890"


@pytest.fixture()
def secret(monkeypatch):
    monkeypatch.setattr(settings, "cron_secret", "cron-test-secret")
    return {"Authorization": "Bearer cron-test-secret"}


@pytest.fixture()
def fleet_db(monkeypatch):
    """Two cabs in the master, a configured tracker, a clean store."""
    init_db()
    monkeypatch.setattr(intellicar.settings, "intellicar_username", "fleet")
    monkeypatch.setattr(intellicar.settings, "intellicar_password", "secret")
    with SessionLocal() as db:
        for model in (EeeTaxiVehicleDay, EeeTaxiVehicleState, EeeTaxiVehicleMaster, EeeTaxiVehicle):
            db.query(model).delete()
        seed_vehicles(db, [{"vehicle_no": EV, "make": "TIGOR-EV"}, {"vehicle_no": ICE, "make": "CITREON -EC3"}])
        db.commit()
    yield
    with SessionLocal() as db:
        for model in (EeeTaxiVehicleDay, EeeTaxiVehicleState, EeeTaxiVehicleMaster, EeeTaxiVehicle):
            db.query(model).delete()
        db.commit()


# ---- the door ----

def test_a_cron_call_needs_the_secret_vercel_sends(monkeypatch, secret):
    with TestClient(app) as client:
        assert client.get("/api/cron/truein").status_code == 401
        assert client.get("/api/cron/truein", headers={"Authorization": "Bearer wrong"}).status_code == 401
        monkeypatch.setattr(settings, "cron_secret", "")
        assert client.get("/api/cron/truein", headers=secret).status_code == 503   # not set up: refused, never open


# ---- today's km, cab by cab ----

def test_todays_running_is_asked_cab_by_cab_because_the_fleet_call_answers_zero_for_today(fleet_db, monkeypatch):
    asked = []

    def travelled(cab, start, end):
        asked.append(cab)
        return {"distance": 42.5, "startodo": 1000.0, "endodo": 1042.5} if cab == EV else {"distance": 0}

    monkeypatch.setattr(intellicar, "distance_travelled", travelled)
    monkeypatch.setattr(intellicar, "distance_bulk", lambda start, end, vehicles=None: {EV: 0.0, ICE: 0.0})
    with SessionLocal() as db:
        done = fleet.sync_today(db)
        assert done["asked"] == 2 and done["updated"] == 2 and done["failed"] == 0 and sorted(asked) == sorted([EV, ICE])
        row = db.get(EeeTaxiVehicleDay, (EV, ist_today()))
        assert (row.distance_km, row.start_odo, row.end_odo, row.source) == (42.5, 1000.0, 1042.5, "each")
        # Within SYNC_EVERY a cab is not asked again: 12 of its 24 history calls a day, no more.
        assert fleet.sync_today(db)["asked"] == 0
        assert fleet.sync_today(db, now=utcnow() + fleet.SYNC_EVERY + timedelta(minutes=1))["asked"] == 2
        # And the fleet-wide call no longer touches today's rows, which it would write as 0.
        fleet.sync_days(db, force=True)
        assert db.get(EeeTaxiVehicleDay, (EV, ist_today())).distance_km == 42.5


def test_a_dead_tracker_is_stamped_so_it_is_not_asked_every_run(fleet_db, monkeypatch):
    def travelled(cab, start, end):
        if cab == ICE:
            raise intellicar.IntellicarError("no device")
        return {"distance": 3.0}

    monkeypatch.setattr(intellicar, "distance_travelled", travelled)
    with SessionLocal() as db:
        done = fleet.sync_today(db)
        assert done["asked"] == 2 and done["updated"] == 1 and done["failed"] == 1
        assert fleet.sync_today(db)["asked"] == 0


def test_yesterdays_final_figure_still_comes_from_the_fleet_wide_call_once(fleet_db, monkeypatch):
    calls = []

    def bulk(start, end, vehicles=None):
        calls.append((start, end))
        return {EV: 142.5}

    monkeypatch.setattr(intellicar, "distance_bulk", bulk)
    yesterday = ist_today() - timedelta(days=1)
    with SessionLocal() as db:
        assert fleet.sync_days(db)["synced"] == [yesterday.isoformat()]
        assert db.get(EeeTaxiVehicleDay, (EV, yesterday)).distance_km == 142.5
        assert db.get(EeeTaxiVehicleDay, (ICE, yesterday)).distance_km == 0.0
        assert fleet.sync_days(db)["synced"] == [] and len(calls) == 1      # read after the day was over: final
        assert calls[0][1] == fleet.day_bounds(yesterday)[1]                # the whole day, never "up to now"


# ---- words on the positions of standing cabs ----

def test_standing_cabs_get_their_place_in_words_a_few_a_run_and_a_moving_cab_by_its_locality_last(fleet_db, monkeypatch):
    looked = []
    monkeypatch.setattr(fleet, "_geocode", lambda lat, lng, zoom=16: looked.append((lat, lng, zoom)) or f"Road near {lat:.3f}, Locality, City")
    monkeypatch.setattr(fleet.time, "sleep", lambda s: None)
    now = utcnow()
    with SessionLocal() as db:
        db.add(EeeTaxiVehicleState(vehicle_no=EV, lat=28.51, lng=77.17, ignition=False, speed=0, seen_at=now))                 # parked
        db.add(EeeTaxiVehicleState(vehicle_no=ICE, lat=28.60, lng=77.20, ignition=True, speed=40, seen_at=now))                # moving
        db.add(EeeTaxiVehicleState(vehicle_no="HR55ZZ0001", lat=28.70, lng=77.30, ignition=False, seen_at=now - timedelta(hours=9)))  # no signal
        db.add(EeeTaxiVehicleState(vehicle_no="HR55ZZ0002", lat=28.45, lng=77.05, ignition=True, speed=0.2, seen_at=now))     # engine on, standing
        db.commit()
        done = fleet.name_places(db, most=1, now=now)
        assert done == {"named": 1, "failed": 0, "waiting": 3} and looked == [(28.51, 77.17, 16)]   # the parked cab first
        assert db.get(EeeTaxiVehicleState, EV).place == "Road near 28.510, Locality, City"
        done = fleet.name_places(db, most=8, now=now)
        assert done == {"named": 3, "failed": 0, "waiting": 0}
        # then the one standing with its engine on, then no signal, and the moving cab last, by its locality alone
        assert looked[1:] == [(28.45, 77.05, 16), (28.70, 77.30, 16), (28.60, 77.20, fleet.MOVING_ZOOM)]
        assert fleet.name_places(db, now=now)["named"] == 0                                    # nothing left to name
        # The cab moved on: its words no longer fit, so it is named again at the new spot.
        row = db.get(EeeTaxiVehicleState, EV)
        row.lat = 28.60
        db.commit()
        assert fleet.name_places(db, now=now)["named"] == 1 and db.get(EeeTaxiVehicleState, EV).place.startswith("Road near 28.600")


def test_a_moving_cab_reads_near_the_closest_words_and_costs_no_lookup(fleet_db, monkeypatch):
    monkeypatch.setattr(fleet, "_geocode", lambda *a, **k: pytest.fail("no lookup for a cab with words near it"))
    now = utcnow()
    with SessionLocal() as db:
        db.add(EeeTaxiVehicleState(vehicle_no=EV, lat=28.510, lng=77.170, ignition=False, seen_at=now,
                                   place="Aruna Asaf Ali Marg, Vasant Kunj, New Delhi", place_lat=28.510, place_lng=77.170))
        db.add(EeeTaxiVehicleState(vehicle_no=ICE, lat=28.518, lng=77.170, ignition=True, speed=40, seen_at=now))   # moving, ~900 m away
        db.commit()
        known = fleet.named_spots(db, [])
        assert fleet.near_place(known, db.get(EeeTaxiVehicleState, ICE)) == "Near Vasant Kunj, New Delhi"   # the road is dropped
        assert fleet.name_places(db, now=now)["named"] == 0
        row = db.get(EeeTaxiVehicleState, ICE)
        row.lat = 28.60                                                       # 10 km off: nothing near it
        db.commit()
        assert fleet.near_place(fleet.named_spots(db, []), row) is None


# ---- the three jobs through the door ----

def test_the_three_jobs_run_their_syncs(secret, monkeypatch):
    ran = []
    monkeypatch.setattr(fleet, "refresh_state", lambda db, budget_seconds, workers=1: ran.append(("refresh", budget_seconds, workers)) or {"asked": 0, "skipped": ""})
    monkeypatch.setattr(fleet, "name_places", lambda db, most, budget_seconds: ran.append(("places", most)) or {"named": 0, "failed": 0, "waiting": 0})
    monkeypatch.setattr(fleet, "sync_today", lambda db, budget_seconds: ran.append(("today", budget_seconds)) or {"asked": 0})
    monkeypatch.setattr(fleet, "sync_days", lambda db: ran.append("days") or {"synced": []})
    monkeypatch.setattr(fleet, "prune", lambda db: ran.append("prune") or 0)
    monkeypatch.setattr("app.api.cron.sync_if_stale", lambda db: ran.append("master"))
    monkeypatch.setattr("app.api.cron.attendance_today", lambda db, refresh=False: ran.append("punches") or {"EEEDVK0528": {"in": "08:55", "out": ""}})
    with TestClient(app) as client:
        assert client.get("/api/cron/fleet-state", headers=secret).status_code == 200
        assert client.get("/api/cron/fleet-places", headers=secret).status_code == 200
        assert client.get("/api/cron/fleet-days", headers=secret).status_code == 200
        out = client.get("/api/cron/truein", headers=secret)
        assert out.status_code == 200 and out.json()["punched_in"] == 1
    assert ran == [("refresh", 55.0, 3), ("places", 45), ("today", 45.0), "days", "prune", "master", "punches"]


def test_one_run_of_a_job_at_a_time_and_a_lapsed_lease_is_taken_over():
    from app.services import eee_taxi_jobs as jobs
    init_db()
    with SessionLocal() as db:
        db.query(jobs.Run).delete()
        db.commit()
        assert jobs.take(db, "t-job") is True
        assert jobs.take(db, "t-job") is False                  # in progress
        jobs.release(db, "t-job", {"asked": 3})
        assert jobs.take(db, "t-job") is True                   # finished: free again
        assert jobs.last_runs(db)[0]["running"] is True
        # A run that died mid-way: once its lease has lapsed the next one takes over.
        run = db.get(jobs.Run, "t-job")
        run.started_at = utcnow() - timedelta(minutes=30)
        db.commit()
        assert jobs.take(db, "t-job", lease=timedelta(minutes=8)) is True
        jobs.release(db, "t-job", "done")
        db.query(jobs.Run).delete()
        db.commit()


def test_a_job_already_running_is_skipped_and_a_failure_is_released_with_its_reason(secret, monkeypatch):
    from app.services import eee_taxi_jobs as jobs
    monkeypatch.setattr(fleet, "sync_today", lambda db, budget_seconds: (_ for _ in ()).throw(RuntimeError("tracker exploded")))
    with TestClient(app) as client:
        with SessionLocal() as db:
            db.query(jobs.Run).delete()
            db.commit()
            assert jobs.take(db, "fleet-days") is True            # someone else is in the middle of it
        assert client.get("/api/cron/fleet-days", headers=secret).json() == {"skipped": "another run of this job is in progress"}
        with SessionLocal() as db:
            jobs.release(db, "fleet-days", "done")
        failed = client.get("/api/cron/fleet-days", headers=secret)
        assert failed.status_code == 500 and "tracker exploded" in failed.json()["detail"]
        status = client.get("/api/cron/status", headers=secret).json()["runs"]
        mine = next(run for run in status if run["name"] == "fleet-days")
        assert mine["running"] is False and mine["note"].startswith("failed: tracker exploded")   # released, with the reason
        with SessionLocal() as db:
            db.query(jobs.Run).delete()
            db.commit()


def test_two_overlapping_runs_cannot_collide_on_a_cabs_row(fleet_db, monkeypatch):
    """The other run inserts the cab's row while this one is still asking the tracker: this run's commit of
    its own copy is refused, theirs stands, and this run goes on to the next cab instead of answering 500."""
    def travelled(cab, start, end):
        if cab == EV:
            with SessionLocal() as other:
                other.add(EeeTaxiVehicleDay(vehicle_no=EV, day=ist_today(), distance_km=7.0, source="each", updated_at=utcnow()))
                other.commit()
        return {"distance": 5.0}

    monkeypatch.setattr(intellicar, "distance_travelled", travelled)
    with SessionLocal() as db:
        done = fleet.sync_today(db)
        assert done["asked"] == 2 and done["updated"] == 1 and done["failed"] == 0
        assert db.get(EeeTaxiVehicleDay, (EV, ist_today())).distance_km == 7.0     # the other run's
        assert db.get(EeeTaxiVehicleDay, (ICE, ist_today())).distance_km == 5.0    # ours


def test_the_schedules_point_at_the_three_jobs():
    import json
    import pathlib
    crons = json.loads(pathlib.Path("vercel.json").read_text(encoding="utf-8"))["crons"]
    paths = {one["path"] for one in crons}
    assert paths == {"/api/cron/fleet-state", "/api/cron/fleet-places", "/api/cron/fleet-days", "/api/cron/truein", "/api/cron/health"}
    for one in crons:
        assert len(one["schedule"].split()) == 5


def test_the_cron_asks_the_whole_fleet_three_cabs_at_once_and_applies_the_answers_itself(fleet_db, monkeypatch):
    import threading
    threads, asked = set(), []
    monkeypatch.setattr(fleet.intellicar, "is_configured", lambda: True)
    def location(no):
        threads.add(threading.get_ident()); asked.append(no)
        if no == ICE:
            raise fleet.intellicar.IntellicarError("no answer")
        return {"lat": 28.5, "lng": 77.1, "speed": 0, "ignition": 0, "commtime": int(utcnow().timestamp() * 1000)}
    monkeypatch.setattr(fleet.intellicar, "last_location", location)
    monkeypatch.setattr(fleet.intellicar, "latest_can", lambda no: {"soc": 64})
    with SessionLocal() as db:
        done = fleet.refresh_state(db, budget_seconds=30, workers=3)
        assert sorted(asked) == sorted([EV, ICE]) and done["asked"] == 2 and done["failed"] == 1 and done["remaining"] == 0
        assert threading.get_ident() not in threads                       # Intellicar was asked off this thread
        assert db.get(EeeTaxiVehicleState, EV).lat == 28.5 and db.get(EeeTaxiVehicleState, ICE).updated_at is not None
        assert fleet.refresh_state(db, budget_seconds=30, workers=3)["asked"] == 0   # nobody is due again within 2 minutes


def test_a_run_of_words_stops_at_its_budget(fleet_db, monkeypatch):
    monkeypatch.setattr(fleet, "_geocode", lambda lat, lng, zoom=16: "Road, Locality, City")
    monkeypatch.setattr(fleet.time, "sleep", lambda s: None)
    now = utcnow()
    with SessionLocal() as db:
        db.add(EeeTaxiVehicleState(vehicle_no=EV, lat=28.51, lng=77.17, ignition=False, seen_at=now))
        db.add(EeeTaxiVehicleState(vehicle_no=ICE, lat=28.80, lng=77.40, ignition=False, seen_at=now))
        db.commit()
        assert fleet.name_places(db, most=45, now=now, budget_seconds=-1) == {"named": 0, "failed": 0, "waiting": 2}
