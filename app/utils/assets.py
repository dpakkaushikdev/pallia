"""The version a script tag carries: a hash of the file's own bytes.

``/`` serves index.html with every ``?v=`` replaced by one of these (``_versioned_index`` in app/main.py), so a
changed script is fetched afresh without anyone bumping a number by hand and an unchanged one stays cached.

Anything that has to answer "which version is this browser running?" must compute it the same way. The MIS
asks, so an open tab can tell the dispatcher the page has moved on under them (``/mis/lookups`` ->
``page_version``). Before 19 Dec 2026 that read the placeholder out of index.html instead, which no browser
is ever served, so the two never matched and the "This page has been updated" banner could not be cleared by
reloading. Use ``script_version`` on both sides and they agree by construction.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
_cache: dict[str, tuple[int, str]] = {}


def script_version(name: str, static_dir: Path | None = None) -> str:
    """The ``?v=`` a script tag is served with, or "" when the file is not there.

    Cached on the file's own timestamp, so an edit during a local run is picked up at once and a long-lived
    process does not hash the file on every request.
    """
    path = (static_dir or STATIC_DIR) / name
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return ""
    held = _cache.get(name)
    if held and held[0] == stamp:
        return held[1]
    version = hashlib.sha1(path.read_bytes()).hexdigest()[:10]
    _cache[name] = (stamp, version)
    return version
