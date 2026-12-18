"""The page's script tags carry a hash of each file (app/main.py, 18 Dec 2026), so nobody bumps a version by hand,
and every answer carries the security headers."""
import hashlib
import re

from fastapi.testclient import TestClient

from app.main import STATIC_DIR, app


def test_each_script_tag_carries_a_hash_of_its_file_and_answers_carry_the_headers():
    with TestClient(app) as c:
        reply = c.get("/")
        html = reply.text
        found = re.search(r"/static/eee_mis\.js\?v=([0-9a-f]{10})", html)
        assert found and found.group(1) == hashlib.sha1((STATIC_DIR / "eee_mis.js").read_bytes()).hexdigest()[:10]
        assert not re.search(r"\?v=2026", html)      # no hand-set date is left on a file that exists
        assert reply.headers["x-content-type-options"] == "nosniff" and reply.headers["x-frame-options"] == "SAMEORIGIN"
        assert c.get("/api/auth/needs-setup").headers["referrer-policy"] == "strict-origin-when-cross-origin"
