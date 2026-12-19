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


def test_the_mis_page_version_is_the_one_the_page_is_served_with():
    """The MIS banner "This page has been updated since you opened it" compares the ?v= in the browser's own
    script tag with /mis/lookups' page_version. Until 19 Dec 2026 the API read the placeholder out of
    index.html, which no browser is ever served (_versioned_index replaces it with a hash), so the two never
    matched: the banner stood on every MIS page and reloading could not clear it."""
    import re as _re

    from app.api.eee_taxi_mis import _page_version
    from app.main import _versioned_index

    served = _re.search(rb"eee_mis\.js\?v=([A-Za-z0-9._-]+)", _versioned_index())
    assert served, "index.html has no eee_mis.js script tag"
    assert served[1].decode() == _page_version()


def test_a_refusal_with_no_json_reason_still_says_something():
    """HTTP/2 has no status text, so on Vercel res.statusText is always "". api() must fall back to the status
    code, or a gateway error reaches the user as an empty message with nothing to report."""
    from pathlib import Path as _Path

    page = (_Path(__file__).resolve().parents[1] / "app" / "static" / "index.html").read_text(encoding="utf-8")
    assert "new Error(msg || res.statusText)" not in page
    assert "The server answered ${res.status}" in page
