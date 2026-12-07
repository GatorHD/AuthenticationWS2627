"""Sending mail.

The backend does not talk to the mail server any more: send_mail() only puts the mail
into the Redis queue and returns at once (asynchronous, producer). The mail-worker
container takes it from there and delivers it with smtp_send() (consumer). A slow or
failing mail server therefore never slows down or breaks a request.
"""
import smtplib
from email.message import EmailMessage
from functools import lru_cache

import redis

from app.config import Settings
from app.mail_queue import Mail, MailQueue


class MailQueueDown(OSError):
    """The mail queue (Redis) is not reachable; an OSError like other connection errors."""


@lru_cache
def _queue(redis_url: str) -> MailQueue:
    return MailQueue(redis.Redis.from_url(redis_url, decode_responses=True,
                                          socket_connect_timeout=2, socket_timeout=2))


def send_mail(settings: Settings, to: str, subject: str, body: str) -> None:
    """Queue a mail for the mail-worker."""
    try:
        _queue(settings.redis_url).enqueue(Mail(to, subject, body))
    except redis.RedisError as exc:
        raise MailQueueDown(str(exc)) from exc


def smtp_send(settings: Settings, to: str, subject: str, body: str) -> None:
    """Deliver one mail over SMTP (Mailpit in the local setup). Used by the mail-worker."""
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.mail_from
    msg["To"] = to
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.send_message(msg)
