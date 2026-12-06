"""How rows look in the API: the same values the original app showed in its tables."""
from datetime import datetime, timezone

METHOD_NAMES = {"mail": "Mail", "app": "App"}


def utc(moment: datetime) -> str:
    """ISO 8601 in UTC with seconds, e.g. 2026-12-06T12:21:05+00:00."""
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def login_rows(rows) -> list[dict]:
    return [{"time": utc(at), "account": email, "method": METHOD_NAMES.get(method, method)}
            for email, method, at in rows]
