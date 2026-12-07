"""Mail queue in Redis: the backend puts mails in, the mail-worker sends them.

Keys (prefix "mail" by default):
  <prefix>:queue       list of mails waiting to be sent (new mails are pushed on the left)
  <prefix>:processing  list of mails a worker has taken but not finished yet
  <prefix>:retry       sorted set of failed mails, score = time of the next attempt
  <prefix>:dead        list of mails that failed too often (kept for inspection)

Taking a mail moves it atomically from queue to processing (BLMOVE). If the worker
crashes while sending, the mail is still in processing and goes back to the queue
when the worker starts again: no mail is lost (at-least-once delivery).
"""
import json
import time
from dataclasses import asdict, dataclass

import redis


@dataclass
class Mail:
    to: str
    subject: str
    body: str
    attempts: int = 0


class MailQueue:
    def __init__(self, client: redis.Redis, prefix: str = "mail") -> None:
        self.redis = client
        self.queue = f"{prefix}:queue"
        self.processing = f"{prefix}:processing"
        self.retry_set = f"{prefix}:retry"
        self.dead = f"{prefix}:dead"

    def enqueue(self, mail: Mail) -> None:
        self.redis.lpush(self.queue, json.dumps(asdict(mail)))

    def take(self, timeout: float = 5) -> tuple[str, Mail] | None:
        """Wait up to timeout seconds for the next mail; it moves to processing."""
        raw = self.redis.blmove(self.queue, self.processing, timeout, "RIGHT", "LEFT")
        if raw is None:
            return None
        return raw, Mail(**json.loads(raw))

    def done(self, raw: str) -> None:
        self.redis.lrem(self.processing, 1, raw)

    def retry_later(self, raw: str, mail: Mail, delay: float) -> None:
        """Failed attempt: count it and schedule the next one after delay seconds."""
        mail.attempts += 1
        with self.redis.pipeline() as pipe:   # MULTI/EXEC: both or neither
            pipe.lrem(self.processing, 1, raw)
            pipe.zadd(self.retry_set, {json.dumps(asdict(mail)): time.time() + delay})
            pipe.execute()

    def give_up(self, raw: str, mail: Mail) -> None:
        with self.redis.pipeline() as pipe:
            pipe.lrem(self.processing, 1, raw)
            pipe.lpush(self.dead, json.dumps(asdict(mail)))
            pipe.execute()

    def requeue_due(self, now: float | None = None) -> int:
        """Move retries whose time has come back into the queue. Returns how many."""
        now = time.time() if now is None else now
        moved = 0
        for raw in self.redis.zrangebyscore(self.retry_set, 0, now):
            if self.redis.zrem(self.retry_set, raw):   # only one worker wins each mail
                self.redis.rpush(self.queue, raw)      # right end: it is taken next
                moved += 1
        return moved

    def recover(self) -> int:
        """At worker start: mails left in processing by a crashed worker go back."""
        moved = 0
        while self.redis.lmove(self.processing, self.queue, "RIGHT", "RIGHT") is not None:
            moved += 1
        return moved

    def sizes(self) -> dict:
        return {"queued": self.redis.llen(self.queue), "processing": self.redis.llen(self.processing),
                "retry": self.redis.zcard(self.retry_set), "dead": self.redis.llen(self.dead)}
