"""The limit on one caller (24 Dec 2026): a phone in a loop sent seven requests a second for hours and took the app
down; past the limit a caller is answered 429 at no cost to anyone else."""
from fastapi.testclient import TestClient
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app import main
from app.main import app
from app.services.rate_limit import RateLimiter


def test_the_limiter_counts_a_sliding_minute_a_caller():
    limiter = RateLimiter(3)
    assert [limiter.allow("a", now=t)[0] for t in (0, 1, 2)] == [True, True, True]
    refused, wait = limiter.allow("a", now=3)
    assert not refused and 55 <= wait <= 61
    assert limiter.allow("b", now=3)[0]            # another caller is not held back by the first
    assert limiter.allow("a", now=61)[0]           # the first call has slid out of the window
    assert RateLimiter(0).allow("anyone")[0]       # 0 switches it off


def test_a_caller_past_the_limit_is_answered_429_with_retry_after_and_nothing_is_done():
    kept = main.limiter.per_minute, main.limiter_signed_out.per_minute
    main.limiter.per_minute = main.limiter_signed_out.per_minute = 3
    main.limiter.reset(); main.limiter_signed_out.reset()
    try:
        with TestClient(app) as client:
            for _ in range(3):
                assert client.get("/api/auth/needs-setup").status_code == 200
            refused = client.get("/api/auth/needs-setup")
            assert refused.status_code == 429
            assert refused.headers["Retry-After"].isdigit() and "Too many requests" in refused.json()["detail"]
            # The page, its files and the service worker are never counted: a refused phone can still reload.
            assert client.get("/").status_code == 200 and client.get("/sw.js").status_code == 200
    finally:
        main.limiter.per_minute, main.limiter_signed_out.per_minute = kept
        main.limiter.reset(); main.limiter_signed_out.reset()


def test_the_limit_is_on_by_default_and_tests_run_above_it():
    from app.config import Settings
    assert Settings.model_fields["rate_limit_per_minute"].default == 120
    assert main.limiter.per_minute >= 1000   # tests/conftest.py raises it; the suite hammers one account
    assert main.limiter_signed_out.per_minute == main.limiter.per_minute * 5   # a hub's WiFi is one address for a hundred phones


def test_a_pool_that_cannot_give_a_connection_is_a_503_not_a_hung_function():
    @app.get("/__test_pool_busy")
    def busy():
        raise PoolTimeoutError("QueuePool limit reached")
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            reply = client.get("/__test_pool_busy")
            assert reply.status_code == 503 and reply.headers["Retry-After"] == "5"
            assert "busy" in reply.json()["detail"]
    finally:
        app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", "") != "/__test_pool_busy"]
