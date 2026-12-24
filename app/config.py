"""Application settings loaded from environment / .env file.

All knobs are documented in `.env.example`. Reading config from a single
module keeps secrets out of source files and lets us swap values per
environment (dev, staging, prod) without code changes.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App ---
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    log_level: str = "INFO"
    # Set LOG_TO_FILE=false on serverless hosts; logs then go to stdout only.
    log_to_file: bool = True

    # --- Storage ---
    database_url: str = "sqlite:///./data/app.db"
    log_dir: Path = Path("./logs")

    # --- Truein ---
    # Truein (attendance system) "API Access Key"; the EEE-Taxi driver master is copied from its staff list.
    truein_subscription_key: str = ""
    # Truein's second key pair, for its token APIs: the attendance summary behind the HR salary sheet.
    truein_access_key_id: str = ""
    truein_secret_access_key: str = ""
    # Where HR signs in to Truein to correct a punch: the Attendance page's "Open Truein" button goes here.
    truein_dashboard_url: str = "https://dashboard.truein.com/account/login"
    # Intellicar (the trackers in the cabs): where each vehicle is, how far it ran, its battery.
    # https://docs.intellicar.in/standard-api
    intellicar_username: str = ""
    intellicar_password: str = ""
    intellicar_base_url: str = "https://apiplatform.intellicar.in"
    # The secret Intellicar's data push sends in the X-Intellicar-Secret header (POST /api/intellicar/push);
    # empty means the push is refused. Set it on Vercel as well, and give Intellicar the URL and the header.
    intellicar_push_secret: str = ""
    # The secret Vercel's cron sends as "Authorization: Bearer ..." to /api/cron/* (23 Dec 2026): Vercel adds the
    # header by itself when the CRON_SECRET variable is set on the project; empty means every cron call is refused.
    cron_secret: str = ""
    # Requests one account (or, signed out, one address) may make a minute before the rest are answered 429 (24 Dec
    # 2026: one phone in a loop sent seven a second and took the app down). 0 switches the limit off.
    rate_limit_per_minute: int = 120
    # A driver's own login stays signed in this long on his phone (24 Dec 2026): a phone app, not an office desk.
    driver_token_days: int = 30

    # The largest photo or PDF taken anywhere (the user, 24 Dec 2026). Vercel refuses a request over about 4.5 MB.
    max_upload_mb: int = 4

    # --- Limits and warnings (Q-7, 24 Dec 2026): the knobs one wants to turn during an incident. On Vercel a changed
    # variable takes effect at the next deployment; "Redeploy" there is enough, no code change. ---
    worker_threads: int = 80            # the thread pool of every plain endpoint and the request log
    login_lock_after: int = 8           # wrong passwords in a row that lock an account ...
    login_lock_minutes: int = 15        # ... for this long
    health_stuck_seconds: int = 60      # a session idle in a transaction this long was left behind by a request
    health_flood_per_5_min: int = 300   # one account past this in five minutes is a loop or a script, not a person
    health_slow_ms: int = 5000          # a request slower than this is worth a line on the Health page
    health_errors_per_5_min: int = 10   # server errors in five minutes worth a warning
    health_keep_log_days: int = 90      # the request log is pruned behind this
    truein_sync_minutes: int = 30
    truein_attendance_minutes: int = 10   # Truein allows one punches call every 40 seconds, shared with AppSheet
    fleet_day_sync_hours: int = 2       # a cab's running today: one of its 24 history calls (12 a day)

    # --- Salary rules (HR's note of 25 Nov 2026 and the user's changes since; CLAUDE.md, "salary logic"). A change
    # reaches every month not yet submitted; a submitted month keeps the sheet it was submitted with. ---
    salary_base: int = 20000
    salary_base_nips: int = 21000
    salary_ot_rate: int = 60            # rupees for an hour of overtime, the same for everyone
    salary_weekly_offs: dict[int, int] = {15: 8, 12: 4, 11: 4}   # hours a day -> days off a month
    salary_attendance_incentive: int = 3000
    salary_attendance_incentive_tata_play: int = 1000
    salary_quality_incentive: int = 2000
    salary_quality_incentive_tata_play: int = 1000
    salary_senior_incentive: int = 2000
    salary_senior_incentive_tata_play: int = 1000
    salary_senior_trip_fare: int = 65000   # the month's Trip Fare a driver (not Tata Play) needs for the senior incentive
    salary_senior_days_tata_play: int = 20   # days present a Tata Play driver needs for it
    salary_top_revenue_incentives: tuple[int, ...] = (3000, 2000, 1000)   # the month's 1st, 2nd and 3rd by revenue
    salary_tata_play_share: int = 35    # per cent of a Tata Play driver's Trip Fare in the MIS, on top of the salary
    salary_parking_challan_let_off: int = 500   # a parking challan up to this does not cost the quality incentive
    salary_small_penalty: int = 200     # nor does a debit line of this amount

    # --- EEE-Taxi ---
    eee_taxi_output_dir: Path = Path("./data/eee_taxi")
    mtoken_pkcs11_lib: str = r"C:\Windows\System32\CryptoIDA_pkcs11.dll"

    # --- Authentication ---
    auth_jwt_secret: str = "changeme"
    auth_token_expire_minutes: int = 480

    # --- External verification APIs ---
    auth_token_surepass: str = ""

    # --- Supabase ---
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_analytics_table: str = "api_usage_events"
    # Private Supabase Storage bucket for invoice PDFs and uploaded documents.
    # Used when SUPABASE_URL and SUPABASE_KEY (service role) are also set.
    file_storage_bucket: str = "billing-files"
    # Postgres connection string from Supabase's Connect dialog. When set it
    # replaces DATABASE_URL, so the app stores everything in Supabase.
    supabase_db_url: str = ""

    @field_validator("log_dir", mode="before")
    @classmethod
    def _expand_path(cls, v) -> Path:
        return Path(v).expanduser().resolve()

    def refuse_unsafe(self) -> None:
        """Called at startup: the shipped default secret would let anyone sign a token as any user."""
        if self.uses_supabase_db and self.auth_jwt_secret in ("", "changeme"):
            raise RuntimeError("AUTH_JWT_SECRET is not set: refusing to start against the live database")

    @property
    def uses_supabase_db(self) -> bool:
        return bool(self.supabase_db_url)

    @property
    def sqlalchemy_database_url(self) -> str:
        """The URL the engine connects to, with the psycopg (v3) driver for Postgres."""
        if not self.uses_supabase_db:
            return self.database_url
        url = self.supabase_db_url
        for scheme in ("postgresql://", "postgres://"):
            if url.startswith(scheme):
                return "postgresql+psycopg://" + url[len(scheme):]
        return url

    def ensure_dirs(self) -> None:
        """Create runtime directories if missing. Called once on startup."""
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.eee_taxi_output_dir.mkdir(parents=True, exist_ok=True)
        # SQLite file directory
        if self.sqlalchemy_database_url.startswith("sqlite"):
            db_path = self.sqlalchemy_database_url.split("///", 1)[-1]
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
