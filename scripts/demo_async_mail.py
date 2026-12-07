"""Demo: asynchronous mail through the Redis queue (producer / consumer).

    python scripts/demo_async_mail.py BASE_URL MAILPIT_URL EMAIL PASSWORD
    e.g. python scripts/demo_async_mail.py http://localhost:8080 http://localhost:8025 admin@mfa.local admin

1. Stops the mail server (Mailpit).
2. Requests a login code: the answer still comes at once, the mail waits in the queue
   and the mail-worker retries with growing pauses.
3. Starts the mail server again and waits until the mail arrives.
Needs Docker Compose and the Python standard library.
"""
import http.cookiejar
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
base, mailpit, email, password = (sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/"), sys.argv[3], sys.argv[4])
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def compose(*args):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def post(path, body=None):
    req = urllib.request.Request(base + path, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    start = time.monotonic()
    with opener.open(req, timeout=15) as resp:
        resp.read()
        return resp.status, time.monotonic() - start


def queue_sizes():
    out = compose("exec", "-T", "redis", "redis-cli", "--no-raw", "eval",
                  "return {redis.call('llen','mail:queue'), redis.call('llen','mail:processing'), "
                  "redis.call('zcard','mail:retry')}", "0")
    queued, processing, retry = (int(line.split(")")[-1].strip().split()[-1]) for line in out.strip().splitlines())
    return f"queued={queued} processing={processing} waiting-for-retry={retry}"


def login_code_mails():
    with urllib.request.urlopen(f"{mailpit}/api/v1/messages?limit=50", timeout=5) as resp:
        messages = json.load(resp)["messages"]
    return {m["ID"] for m in messages
            if m["Subject"].startswith("Your login code") and any(t["Address"] == email for t in m["To"])}


before = login_code_mails()
print("1) Stopping the mail server (Mailpit)")
compose("stop", "mail")

print("2) Login step 1 and request a login code")
status, _ = post("/api/v1/auth/login", {"email": email, "password": password})
status, seconds = post("/api/v1/auth/login/mail-code")
print(f"   POST /auth/login/mail-code -> {status} in {seconds * 1000:.0f} ms (the mail server is down!)")
time.sleep(5)
print(f"   after 5 s: {queue_sizes()}")
print("   mail-worker log:")
for line in compose("logs", "--since", "20s", "mail-worker").strip().splitlines()[-3:]:
    print("     " + line.split("|", 1)[-1].strip())

print("3) Starting the mail server again")
compose("start", "mail")
start = time.monotonic()
while time.monotonic() - start < 90:
    try:
        if login_code_mails() - before:
            print(f"   the login code arrived {time.monotonic() - start:.0f} s after the restart")
            print(f"   now: {queue_sizes()}")
            break
    except OSError:
        pass                     # Mailpit still starting
    time.sleep(1)
else:
    print("   no mail after 90 s")
post("/api/v1/auth/logout")
