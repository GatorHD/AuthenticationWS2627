"""Configuration from environment variables (12-factor): the same image runs everywhere."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    admin_email: str
    admin_password: str
    db_connect_attempts: int
    smtp_host: str
    smtp_port: int
    mail_from: str
    app_base_url: str          # used in the links sent by mail
    cookie_secure: bool        # true behind HTTPS; local http needs false
    lockout_enabled: bool      # false only for the brute-force experiment
    redis_url: str             # mail queue

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get(
                "DATABASE_URL", "postgresql://mfa:mfa-dev-password@localhost:5432/mfa"),
            admin_email=os.environ.get("ADMIN_EMAIL", "admin@mfa.local"),
            admin_password=os.environ.get("ADMIN_PASSWORD", "admin"),
            db_connect_attempts=int(os.environ.get("DB_CONNECT_ATTEMPTS", "30")),
            smtp_host=os.environ.get("SMTP_HOST", "localhost"),
            smtp_port=int(os.environ.get("SMTP_PORT", "1025")),
            mail_from=os.environ.get("MAIL_FROM", "MFA Service <no-reply@mfa.local>"),
            app_base_url=os.environ.get("APP_BASE_URL", "http://localhost:8080").rstrip("/"),
            cookie_secure=os.environ.get("COOKIE_SECURE", "false").lower() == "true",
            lockout_enabled=os.environ.get("LOCKOUT_ENABLED", "true").lower() != "false",
            redis_url=os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
        )
