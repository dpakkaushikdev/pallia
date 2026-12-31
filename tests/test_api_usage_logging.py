"""The per-request usage log is written before the answer goes out, never in a thread after it (23 Dec 2026).

On Vercel an instance is frozen the moment it has answered; a background thread frozen inside its transaction
held a pooler backend "idle in transaction" for as long as the instance slept, and enough of them stopped every
login (a 37-second wait, then a bare 500). These hold the two facts that stop it coming back.
"""
import inspect

from fastapi.testclient import TestClient

from app import main
from app.database import SessionLocal
from app.main import app
from app.models import ApiUsageEvent


def test_the_usage_event_is_on_the_table_the_moment_the_response_is_back():
    with TestClient(app) as client:
        with SessionLocal() as db:
            before = db.query(ApiUsageEvent).filter(ApiUsageEvent.path == "/api/auth/me").count()
        assert client.get("/api/auth/me").status_code == 401
        # No sleep, no executor to flush: the row is there because the response waited for it.
        with SessionLocal() as db:
            after = db.query(ApiUsageEvent).filter(ApiUsageEvent.path == "/api/auth/me").count()
        assert after == before + 1


def test_nothing_about_the_usage_log_runs_after_the_response():
    assert not hasattr(main, "_usage_executor")
    source = inspect.getsource(main.capture_api_usage)
    assert "await run_in_threadpool(_record_usage" in source
    assert ".submit(" not in source and "BackgroundTask" not in source


def test_a_static_file_is_never_logged():
    """A static file is not user activity, and the write it would cost is the one that failed first."""
    assert "/static/" in main._UNTRACKED_PATHS


def test_the_page_itself_costs_no_database_write():
    """With the pool full the sign-in page must still open: the page, its service worker and the app link file
    are answered without a row in the usage log (31 Dec 2026; the limiter already left them alone)."""
    with TestClient(app) as client:
        with SessionLocal() as db:
            before = db.query(ApiUsageEvent).count()
        assert client.get("/").status_code == 200
        assert client.get("/sw.js").status_code == 200
        assert client.get("/.well-known/assetlinks.json").status_code == 200
        with SessionLocal() as db:
            assert db.query(ApiUsageEvent).count() == before


def test_every_request_session_is_closed_before_the_response_is_sent():
    """FastAPI 0.118+ runs a yield dependency's exit code AFTER the response by default (scope="request"), which
    on Vercel is inside the freeze window: get_db's close() -- the rollback -- could be frozen with the instance
    and leave the transaction open through the pooler. scope="function" closes it before the answer goes out."""
    import pathlib
    import re
    bare = []
    for path in pathlib.Path("app").rglob("*.py"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"Depends\(get_db\)", line):
                bare.append(f"{path}:{n}")
    assert not bare, "a request session that closes after the response: " + ", ".join(bare[:5])
