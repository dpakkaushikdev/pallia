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
