"""Vercel bills the CPU a request burns, and a cold start pays for every import the app makes.

On 21 Dec 2026 the free allowance ran out and the account was hours from being paused. The app imported
openpyxl, reportlab, PIL and httpx while it loaded, so a request that only listed trips still paid for the
Excel writer and the PDF engine: 2.81 s of CPU a cold start, against 5 to 20 ms for the request itself.
Moving those imports into the functions that use them took the cold start to 1.55 s.

This guards the rule, in a process of its own because by the time the suite runs, other tests have long
since imported half of them.
"""
import os
import subprocess
import sys

HEAVY = ("openpyxl", "reportlab.platypus", "reportlab.lib.styles", "PIL.Image", "httpx", "pypdf", "alembic")
PROBE = (
    "import sys, app.main\n"
    "print(','.join(name for name in " + repr(HEAVY) + " if name in sys.modules))\n"
)


def _quiet_env() -> dict:
    env = dict(os.environ)
    for key in ("SUPABASE_DB_URL", "SUPABASE_URL", "SUPABASE_KEY", "TRUEIN_SUBSCRIPTION_KEY",
                "TRUEIN_ACCESS_KEY_ID", "TRUEIN_SECRET_ACCESS_KEY", "INTELLICAR_USERNAME", "INTELLICAR_PASSWORD"):
        env[key] = ""
    env["DATABASE_URL"] = "sqlite:///./data/cold_start_check.db"
    env["PYTHONPATH"] = os.getcwd()
    return env


def test_a_cold_start_does_not_load_the_excel_writer_or_the_pdf_engine():
    done = subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, env=_quiet_env(), timeout=180)
    assert done.returncode == 0, done.stderr[-2000:]
    last = (done.stdout.strip().splitlines() or [""])[-1]      # empty output is the happy path
    loaded = [one for one in last.split(",") if one]
    assert loaded == [], f"the app loads {loaded} on every cold start; import them inside the functions that use them"
