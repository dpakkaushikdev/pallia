"""An error can be found afterwards (Q-7, 24 Dec 2026): a reference on every request, a logged and counted 500, JSON logs."""
from __future__ import annotations

import json
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from loguru import logger

from app.config import Settings, settings
from app.database import SessionLocal, engine, get_db
from app.main import app
from app.models import ApiUsageEvent
from app.services import eee_taxi_health as health
from app.utils.logging_config import json_line

SECRET = "1234-5678-9012"


@pytest.fixture()
def broken(monkeypatch):
    """The needs-setup route with its code broken: no login, and nothing handles the error."""
    def fail():
        aadhaar = SECRET
        raise KeyError(f"no such driver {aadhaar}")
    monkeypatch.setitem(app.dependency_overrides, get_db, fail)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def test_an_unhandled_error_is_json_with_a_reference_counted_and_findable(broken):
    lines = []
    sink = logger.add(lambda message: lines.append(json.loads(json_line(message.record))), diagnose=False)
    try:
        answer = broken.get("/api/auth/needs-setup")
    finally:
        logger.remove(sink)
    body, reference = answer.json(), answer.headers["X-Request-ID"]
    assert answer.status_code == 500 and body["request_id"] == reference and reference in body["detail"]
    assert answer.headers["X-Content-Type-Options"] == "nosniff" and answer.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert SECRET not in answer.text
    with SessionLocal() as db:
        row = db.query(ApiUsageEvent).filter(ApiUsageEvent.request_id == reference).one()
        assert row.status_code == 500 and row.error.startswith("KeyError") and SECRET not in row.error
        found = health.failed_requests(db)[0]
        assert found["request_id"] == reference and found["at"].endswith("Z") and "+" not in found["at"]
        assert sum(line["errors"] for line in health.requests_by_minute(db, minutes=5)) >= 1   # the alarm sees it now
    logged = next(line for line in lines if line["message"].startswith("Unhandled error"))
    assert logged["request_id"] == reference and "KeyError" in logged["traceback"]


def test_every_answer_has_its_own_reference_and_the_headers_a_refused_one_too(monkeypatch):
    from app import main
    with TestClient(app) as client:
        first, second = client.get("/healthz"), client.get("/healthz")
        assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
        monkeypatch.setattr(main.limiter_signed_out, "allow", lambda key: (False, 7))
        refused = client.get("/api/auth/needs-setup")
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "7"
    assert refused.headers["X-Request-ID"] and refused.headers["X-Content-Type-Options"] == "nosniff"


def test_where_it_broke_names_our_line_and_not_the_words():
    from app.main import _where_it_broke
    with pytest.raises(KeyError) as caught:
        json_line({})
    assert _where_it_broke(caught.value).startswith("KeyError in app/utils/logging_config.py:")


def test_on_vercel_a_log_line_is_one_json_object_and_a_traceback_prints_no_values():
    code = ("from app.utils.logging_config import setup_logging\nfrom loguru import logger\nsetup_logging()\n"
            f"def save():\n    password = {SECRET!r}\n    return password + 1\n"
            "with logger.contextualize(request_id='abc'):\n    try:\n        save()\n    except TypeError:\n        logger.exception('broke {}', 'here')\n")
    import os
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, encoding="utf-8",
                          env={**os.environ, "LOG_TO_FILE": "false", "PYTHONIOENCODING": "utf-8"})
    assert done.returncode == 0, done.stderr[-800:]
    last = [json.loads(line) for line in done.stdout.splitlines()][-1]
    assert last["request_id"] == "abc" and last["level"] == "ERROR" and last["message"] == "broke here" and "TypeError" in last["traceback"]
    assert SECRET not in done.stdout


def test_a_database_error_does_not_quote_the_row():
    assert engine.hide_parameters is True


def test_the_live_database_is_refused_with_the_shipped_secret():
    with pytest.raises(RuntimeError, match="AUTH_JWT_SECRET"):
        Settings(_env_file=None, supabase_db_url="postgresql://x", auth_jwt_secret="changeme").refuse_unsafe()
    Settings(_env_file=None, supabase_db_url="postgresql://x", auth_jwt_secret="a real one").refuse_unsafe()
    Settings(_env_file=None, supabase_db_url="", auth_jwt_secret="changeme").refuse_unsafe()   # a PC's own database


def test_the_rules_moved_into_settings_with_the_figures_they_had():
    """Moving a figure must not change a salary. These are HR's and the user's; change one only on their word."""
    fresh = Settings(_env_file=None)
    assert (fresh.salary_base, fresh.salary_base_nips, fresh.salary_ot_rate, fresh.salary_weekly_offs) == (20000, 21000, 60, {15: 8, 12: 4, 11: 4})
    assert (fresh.salary_attendance_incentive, fresh.salary_quality_incentive, fresh.salary_senior_incentive) == (3000, 2000, 2000)
    assert (fresh.salary_attendance_incentive_tata_play, fresh.salary_quality_incentive_tata_play, fresh.salary_senior_incentive_tata_play) == (1000, 1000, 1000)
    assert (fresh.salary_senior_trip_fare, fresh.salary_senior_days_tata_play, fresh.salary_tata_play_share) == (65000, 20, 35)
    assert (fresh.salary_top_revenue_incentives, fresh.salary_parking_challan_let_off, fresh.salary_small_penalty) == ((3000, 2000, 1000), 500, 200)
    assert (fresh.login_lock_after, fresh.login_lock_minutes, fresh.health_flood_per_5_min, fresh.worker_threads) == (8, 15, 300, 80)
    from app.services import eee_taxi_salary as salary
    assert salary.BASE_SALARY == settings.salary_base and salary.SENIOR_TRIP_FARE == settings.salary_senior_trip_fare


def test_a_setting_can_be_turned_from_the_environment(monkeypatch):
    monkeypatch.setenv("SALARY_OT_RATE", "70")
    monkeypatch.setenv("SALARY_WEEKLY_OFFS", '{"15": 7, "12": 4, "11": 4}')
    changed = Settings(_env_file=None)
    assert changed.salary_ot_rate == 70 and changed.salary_weekly_offs[15] == 7
