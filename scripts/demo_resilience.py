"""Demo: resilience when parts of the system fail.

    python scripts/demo_resilience.py [BASE_URL] [EMAIL PASSWORD]

Scenario 1: one backend instance is stopped. The gateway keeps answering through the
            other instance; a login started before keeps working.
Scenario 2: the database is stopped. The backend answers quickly with 503 instead of
            hanging; once the database is back it recovers by itself, no restart.

Needs Docker Compose (run it from anywhere in the project) and the Python standard library.
"""
import http.cookiejar
import json
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8080"
credentials = sys.argv[2:4] if len(sys.argv) > 3 else None
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def compose(*args):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout.strip()


def call(method, path, body=None):
    """Returns (status, instance, detail or JSON, seconds)."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    start = time.monotonic()
    try:
        with opener.open(req, timeout=15) as resp:
            text = resp.read().decode()
            return resp.status, resp.headers["X-Instance"], json.loads(text) if text else None, time.monotonic() - start
    except urllib.error.HTTPError as err:
        payload = json.loads(err.read().decode() or "{}")
        return err.code, err.headers.get("X-Instance"), payload.get("detail"), time.monotonic() - start


def wait_healthy(container, limit=60):
    """Seconds until the container's own healthcheck reports healthy."""
    start = time.monotonic()
    while time.monotonic() - start < limit:
        state = subprocess.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", container],
                               capture_output=True, text=True).stdout.strip()
        if state == "healthy":
            return time.monotonic() - start
        time.sleep(1)
    raise SystemExit("container did not become healthy")


def wait_ready(limit=60):
    start = time.monotonic()
    while time.monotonic() - start < limit:
        try:
            if call("GET", "/api/ready")[0] == 200:
                return time.monotonic() - start
        except OSError:
            pass
        time.sleep(1)
    raise SystemExit("system did not become ready")


print("Scenario 1: one backend instance fails")
instances = compose("ps", "-q", "backend").split()
if len(instances) < 2:
    raise SystemExit("needs at least 2 backend instances (BACKEND_REPLICAS)")
if credentials:
    status, *_ = call("POST", "/api/v1/auth/login", {"email": credentials[0], "password": credentials[1]})
    print(f"   login step 1 before the failure: {status}")
victim = instances[0]
print(f"   stopping backend container {victim[:12]} ...")
subprocess.run(["docker", "stop", victim], check=True, capture_output=True)
results = [call("GET", "/api/v1/auth/login" if credentials else "/api/health") for _ in range(10)]
ok = sum(1 for status, *_ in results if status == 200)
print(f"   10 requests while it is down: {ok} answered with 200, by {sorted({r[1] for r in results if r[1]})}")
print(f"   statuses: {[r[0] for r in results]}, slowest {max(r[3] for r in results):.1f}s")
subprocess.run(["docker", "start", victim], check=True, capture_output=True)
print(f"   started again, healthy after {wait_healthy(victim):.1f}s and back in the rotation\n")
if credentials:
    call("POST", "/api/v1/auth/logout")

print("Scenario 2: the database fails")
compose("stop", "db")
status, instance, detail, seconds = call("GET", "/api/ready")
print(f"   /api/ready         -> {status} in {seconds:.1f}s")
status, instance, detail, seconds = call("POST", "/api/v1/auth/login", {"email": "x@example.org", "password": "x"})
print(f"   POST /auth/login   -> {status} in {seconds:.1f}s: {detail}")
compose("start", "db")
print(f"   database started again; backend ready after {wait_ready():.1f}s without a restart")
status, *_ = call("POST", "/api/v1/auth/login", {"email": "x@example.org", "password": "x"})
print(f"   POST /auth/login   -> {status} (the backend works again)")
