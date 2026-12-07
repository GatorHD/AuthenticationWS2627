"""Observability: structured logs with a request ID, and metrics for Prometheus.

Every request carries an ID (X-Request-ID). nginx creates it, the backend takes it over,
writes it into every log line and sends it back. One ID therefore links the gateway's
access log line with all log lines of the backend instance that handled the request.
"""
import contextvars
import json
import logging
import socket

from prometheus_client import Counter, Gauge, Histogram

INSTANCE = socket.gethostname()
request_id: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


class JsonFormatter(logging.Formatter):
    """One JSON object per line: easy to search and to collect with log tools."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S") + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "instance": INSTANCE,
            "request_id": request_id.get(),
            "message": record.getMessage(),
        }
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.formatter.converter = __import__("time").gmtime   # UTC timestamps
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    # uvicorn's own access log would duplicate our request line
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers[:] = []
        logging.getLogger(name).propagate = True


# --- Metrics (scraped by Prometheus from every instance) ------------------------

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests handled", ["method", "route", "status"])
HTTP_LATENCY = Histogram("http_request_duration_seconds", "Time to answer a request", ["route"],
                         buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
LOGINS = Counter("mfa_logins_total", "Completed logins (both factors)", ["method"])
LOGIN_FAILURES = Counter("mfa_login_failures_total", "Failed login steps", ["step"])
LOCKOUTS = Counter("mfa_lockouts_total", "Addresses locked after too many failures")
MAIL_QUEUE = Gauge("mfa_mail_queue", "Mails in the Redis queue", ["state"])
