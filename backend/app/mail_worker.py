"""Mail worker: takes mails from the Redis queue and delivers them over SMTP.

Runs in its own container:  python -m app.mail_worker

If the mail server is down, a mail is tried again with growing pauses (2, 4, 8 ... up to
60 seconds). After MAX_ATTEMPTS it is moved to the dead list. Mails taken but not
finished by a crashed worker go back to the queue at the next start.
"""
import logging
import signal
import time

import redis
from prometheus_client import Counter, start_http_server

from app.config import Settings
from app.mail_queue import MailQueue
from app.mailer import smtp_send
from app.observability import MAIL_QUEUE as QUEUE
from app.observability import setup_logging

log = logging.getLogger("mail-worker")

METRICS_PORT = 9100   # Prometheus reads http://mail-worker:9100/metrics
MAILS = Counter("mfa_mails_total", "Mails handled by the worker", ["result"])   # sent, retry, dead

MAX_ATTEMPTS = 10


def backoff(attempts: int) -> float:
    """Pause before the next attempt: 2, 4, 8, ... seconds, at most 60."""
    return min(2 ** attempts, 60)


def process_one(queue: MailQueue, send, timeout: float = 5) -> str | None:
    """Handle at most one mail. Returns 'sent', 'retry', 'dead' or None (queue empty)."""
    item = queue.take(timeout)
    if item is None:
        return None
    raw, mail = item
    try:
        send(mail.to, mail.subject, mail.body)
    except OSError as exc:
        if mail.attempts + 1 >= MAX_ATTEMPTS:
            queue.give_up(raw, mail)
            MAILS.labels("dead").inc()
            log.error("Gave up on a mail to %s after %d attempts (%s)", mail.to, MAX_ATTEMPTS, exc.__class__.__name__)
            return "dead"
        delay = backoff(mail.attempts + 1)
        queue.retry_later(raw, mail, delay)
        MAILS.labels("retry").inc()
        # The subject is not logged: it may contain a login code.
        log.warning("Mail to %s failed (%s), attempt %d, next try in %.0fs",
                    mail.to, exc.__class__.__name__, mail.attempts, delay)
        return "retry"
    queue.done(raw)
    MAILS.labels("sent").inc()
    log.info("Sent a mail to %s%s", mail.to, f" after {mail.attempts} failed attempts" if mail.attempts else "")
    return "sent"


def main() -> None:
    setup_logging()
    start_http_server(METRICS_PORT)
    settings = Settings.from_env()
    client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)
    queue = MailQueue(client)
    running = True

    def stop(*_args):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)   # docker stop: finish the current mail, then exit

    def send(to, subject, body):
        smtp_send(settings, to, subject, body)

    while running:
        try:
            if (recovered := queue.recover()):
                log.info("Put %d unfinished mail(s) back into the queue", recovered)
            log.info("Waiting for mails")
            while running:
                queue.requeue_due()
                for state, size in queue.sizes().items():
                    QUEUE.labels(state).set(size)
                process_one(queue, send, timeout=2)
        except redis.RedisError as exc:   # Redis down: wait and connect again
            log.warning("Redis not reachable (%s), retrying in 3s", exc.__class__.__name__)
            time.sleep(3)
    log.info("Stopped")


if __name__ == "__main__":
    main()
