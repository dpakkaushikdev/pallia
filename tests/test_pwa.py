"""The site is installable as an app: the manifest, its icons, the service worker at the root and the offline page."""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def test_manifest_icons_worker_and_offline_page_are_served():
    with TestClient(app) as client:
        manifest = client.get("/static/manifest.webmanifest")
        assert manifest.status_code == 200
        assert manifest.headers["content-type"].startswith("application/manifest+json")
        data = manifest.json()
        assert data["scope"] == "/" and data["display"] == "standalone" and data["start_url"].startswith("/")
        for icon in data["icons"]:
            assert client.get(icon["src"]).status_code == 200, icon["src"]
        assert any(icon.get("purpose") == "maskable" for icon in data["icons"])

        worker = client.get("/sw.js")
        assert worker.status_code == 200
        assert worker.headers["content-type"].startswith("application/javascript")
        assert worker.headers["cache-control"] == "no-cache"   # a new worker must be picked up on the next visit
        assert "offline.html" in worker.text

        assert client.get("/static/offline.html").status_code == 200
        assert client.get("/static/icons/apple-touch-icon.png").status_code == 200


def test_page_points_at_the_manifest_and_registers_the_worker():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'rel="manifest" href="/static/manifest.webmanifest"' in page
    assert 'name="theme-color"' in page
    assert 'serviceWorker.register("/sw.js")' in page


def test_worker_keeps_nothing_but_the_offline_page():
    """A push must still reach everyone at once: the worker caches no script, style or data."""
    worker = (STATIC / "sw.js").read_text(encoding="utf-8")
    assert worker.count("cache.add") == 1
    assert 'event.request.mode !== "navigate") return' in worker
