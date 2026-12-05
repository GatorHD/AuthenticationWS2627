"""Configuration from environment variables (12-factor): the same image runs everywhere."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    admin_email: str
    admin_password: str
    db_connect_attempts: int

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get(
                "DATABASE_URL", "postgresql://mfa:mfa-dev-password@localhost:5432/mfa"),
            admin_email=os.environ.get("ADMIN_EMAIL", "admin@mfa.local"),
            admin_password=os.environ.get("ADMIN_PASSWORD", "admin"),
            db_connect_attempts=int(os.environ.get("DB_CONNECT_ATTEMPTS", "30")),
        )
