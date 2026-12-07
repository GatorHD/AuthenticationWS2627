"""Mail queue and worker against the real Redis container, on keys of their own."""
import os
import uuid

import pytest
import redis

from app import mail_worker
from app.mail_queue import Mail, MailQueue
from app.mailer import MailQueueDown, send_mail
from app.config import Settings


@pytest.fixture
def queue():
    url = os.environ.get("REDIS_URL")
    if not url:
        pytest.skip("REDIS_URL not set: run the tests with docker compose run --rm backend pytest")
    client = redis.Redis.from_url(url, decode_responses=True)
    prefix = f"test-{uuid.uuid4().hex}"           # never touches the real queue of the running worker
    yield MailQueue(client, prefix)
    for key in client.scan_iter(f"{prefix}:*"):
        client.delete(key)


def _sender(log, fail=False):
    def send(to, subject, body):
        if fail:
            raise ConnectionRefusedError()
        log.append((to, subject, body))
    return send


def test_a_queued_mail_is_sent_and_removed(queue):
    queue.enqueue(Mail("a@example.org", "Hello", "Body"))
    sent = []
    assert mail_worker.process_one(queue, _sender(sent), timeout=1) == "sent"
    assert sent == [("a@example.org", "Hello", "Body")]
    assert queue.sizes() == {"queued": 0, "processing": 0, "retry": 0, "dead": 0}


def test_mails_are_sent_in_order(queue):
    for i in range(3):
        queue.enqueue(Mail("a@example.org", f"Mail {i}", ""))
    sent = []
    while mail_worker.process_one(queue, _sender(sent), timeout=0.2):
        pass
    assert [s[1] for s in sent] == ["Mail 0", "Mail 1", "Mail 2"]


def test_a_failed_mail_waits_and_is_tried_again(queue):
    queue.enqueue(Mail("a@example.org", "Hello", "Body"))
    assert mail_worker.process_one(queue, _sender([], fail=True), timeout=1) == "retry"
    assert queue.sizes() == {"queued": 0, "processing": 0, "retry": 1, "dead": 0}
    assert queue.requeue_due() == 0                         # not due yet (2 s backoff)
    assert queue.requeue_due(now=10**12) == 1               # due: back into the queue
    sent = []
    assert mail_worker.process_one(queue, _sender(sent), timeout=1) == "sent"
    assert sent[0][0] == "a@example.org"


def test_after_too_many_attempts_the_mail_goes_to_dead(queue):
    queue.enqueue(Mail("a@example.org", "Hello", "Body", attempts=mail_worker.MAX_ATTEMPTS - 1))
    assert mail_worker.process_one(queue, _sender([], fail=True), timeout=1) == "dead"
    assert queue.sizes()["dead"] == 1


def test_mails_of_a_crashed_worker_are_recovered(queue):
    queue.enqueue(Mail("a@example.org", "Hello", "Body"))
    assert queue.take(timeout=1) is not None                # taken, then the worker "crashes"
    assert queue.sizes()["processing"] == 1
    assert queue.recover() == 1
    assert queue.sizes() == {"queued": 1, "processing": 0, "retry": 0, "dead": 0}


def test_backoff_grows_and_is_capped():
    assert [mail_worker.backoff(n) for n in (1, 2, 3, 6, 10)] == [2, 4, 8, 60, 60]


def test_send_mail_reports_a_missing_queue_as_os_error():
    settings = Settings.from_env()
    settings = Settings(**{**settings.__dict__, "redis_url": "redis://127.0.0.1:1/0"})
    with pytest.raises(MailQueueDown):
        send_mail(settings, "a@example.org", "Hello", "Body")
    assert issubclass(MailQueueDown, OSError)


def test_smtp_send_reaches_mailpit():
    """The worker's delivery path, against the real Mailpit container."""
    import json
    import socket
    import urllib.request

    from app.mailer import smtp_send
    try:
        socket.gethostbyname("mail")
    except OSError:
        pytest.skip("Mailpit (host 'mail') not reachable: run the tests with docker compose")
    to = f"smtp-test-{uuid.uuid4().hex[:8]}@example.org"
    settings = Settings(**{**Settings.from_env().__dict__, "smtp_host": "mail", "smtp_port": 1025})
    smtp_send(settings, to, "SMTP test", "Hello from the test")
    with urllib.request.urlopen("http://mail:8025/api/v1/messages?limit=20", timeout=5) as resp:
        subjects = [m["Subject"] for m in json.load(resp)["messages"] if m["To"][0]["Address"] == to]
    assert subjects == ["SMTP test"]
