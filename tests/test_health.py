"""Admin -> Health and the health job (24 Dec 2026): the signature of both outages read off what the app records."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import ApiUsageEvent, EeeTaxiNotification, User, UserRole
from app.services import eee_taxi_health as health
from app.utils.clock import utcnow
from tests.conftest import make_user


@pytest.fixture()
def client():
    with TestClient(app) as c:
        with SessionLocal() as db:
            db.query(EeeTaxiNotification).filter(EeeTaxiNotification.kind == "health").delete()
            db.query(ApiUsageEvent).delete()
            db.commit()
        yield c


def _login(client, email, role="admin"):
    make_user(email, role=role, permissions=["eee_taxi"])
    token = client.post("/api/auth/login", json={"email": email, "password": "Password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_the_health_page_is_an_admins_and_reads_requests_by_minute_and_account(client):
    admin = _login(client, "health-admin@test.com")
    staff = _login(client, "health-staff@test.com", role="user")
    assert client.get("/api/admin/health", headers=staff).status_code == 403
    for _ in range(4):
        client.get("/api/auth/me", headers=staff)

    body = client.get("/api/admin/health", headers=admin).json()

    assert body["requests_5_min"] >= 5 and body["errors_5_min"] == 0
    assert body["by_minute"] and all({"minute", "requests", "errors", "slowest_ms"} <= set(line) for line in body["by_minute"])
    busiest = body["by_account"][0]
    assert busiest["email"] == "health-staff@test.com" and busiest["requests"] >= 4 and busiest["top_path"] == "/api/auth/me"
    assert body["stuck"]["available"] is False and body["stuck"]["count"] == 0   # SQLite has no pooler
    assert "description" in body["pool"] and isinstance(body["jobs"], list) and body["warnings"] == []
    assert body["limits"]["flood_per_5_min"] == health.FLOOD_PER_5_MIN
    # Every request carries how long it took, the figure the log lacked on both outage mornings.
    with SessionLocal() as db:
        took = [row.duration_ms for row in db.query(ApiUsageEvent).all()]
    assert took and all(isinstance(ms, int) and ms >= 0 for ms in took)


def test_the_job_tells_every_admin_once_about_a_flood_and_prunes_the_log(client):
    _login(client, "health-admin@test.com")
    _login(client, "health-admin-2@test.com")
    with SessionLocal() as db:
        flooder = db.query(User).filter(User.email == "health-admin-2@test.com").first()
        now = utcnow()
        db.add_all([ApiUsageEvent(user_id=flooder.id, path="/api/eee-taxi/me/home", method="GET", status_code=200, duration_ms=50,
                                  created_at=now - timedelta(seconds=10)) for _ in range(health.FLOOD_PER_5_MIN)])
        db.add(ApiUsageEvent(user_id=None, path="/old", method="GET", status_code=200, created_at=now - timedelta(days=health.KEEP_LOG_DAYS + 1)))
        db.commit()

        first = health.check(db, now=now)
        again = health.check(db, now=now + timedelta(minutes=2))   # the flood still in the window

        assert first["findings"] == [f"health-admin-2@test.com sent {health.FLOOD_PER_5_MIN} requests in 5 minutes"]
        admins = db.query(User).filter(User.role == UserRole.ADMIN, User.is_active.is_(True)).count()
        assert admins >= 2 and first["told"] == admins and first["pruned"] == 1   # every admin, the old row gone
        assert again["findings"] == first["findings"] and again["told"] == 0   # not repeated within REMIND_MINUTES
        # One request more and the warning's words carry another number: it is still the same warning, told once.
        db.add(ApiUsageEvent(user_id=flooder.id, path="/api/eee-taxi/me/home", method="GET", status_code=200, created_at=now - timedelta(seconds=5)))
        db.commit()
        more = health.check(db, now=now + timedelta(minutes=3))
        assert more["findings"] != first["findings"] and more["told"] == 0
        notes = db.query(EeeTaxiNotification).filter(EeeTaxiNotification.kind == "health").all()
        assert len(notes) == admins and all("close and reopen the app" in note.text for note in notes)
        assert db.query(ApiUsageEvent).filter(ApiUsageEvent.path == "/old").count() == 0
        warnings = health.recent_warnings(db)
        assert len(warnings) == 1 and warnings[0]["what"] == "Health warning"


def test_the_cron_runs_the_check_and_the_vercel_schedule_has_it():
    import json
    from pathlib import Path
    crons = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text())["crons"]
    assert {"path": "/api/cron/health", "schedule": "*/5 * * * *"} in crons
