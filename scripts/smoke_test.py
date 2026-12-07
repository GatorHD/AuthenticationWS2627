"""Smoke test: the whole system end to end, through the gateway, like a browser would.

    python scripts/smoke_test.py [BASE_URL] [MAILPIT_URL]
    defaults: http://localhost:8080 http://localhost:8025

Registers a new account, confirms it with the link from the mail, logs in with a mail
code, sets up the authenticator app, logs in with the app, resets the password and
checks lockout, roles and the gateway. Codes and links are read from Mailpit's API.
Exit code 0 if every step passed. Only the Python standard library is needed.
"""
import base64
import hashlib
import hmac
import http.cookiejar
import json
import re
import struct
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080").rstrip("/")
MAILPIT = (sys.argv[2] if len(sys.argv) > 2 else "http://localhost:8025").rstrip("/")
EMAIL = f"smoke-{int(time.time())}@example.org"
PASSWORD, NEW_PASSWORD = "smoke-password-1", "smoke-password-2"

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
failures = 0
instances = set()


class Response:
    def __init__(self, status, headers, body):
        self.status, self.headers = status, headers
        self.json = json.loads(body) if body and "json" in headers.get("Content-Type", "") else None


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with opener.open(req, timeout=15) as resp:
            result = Response(resp.status, resp.headers, resp.read().decode())
    except urllib.error.HTTPError as err:
        result = Response(err.code, err.headers, err.read().decode())
    if result.headers.get("X-Instance"):
        instances.add(result.headers["X-Instance"])
    return result


def check(name, condition, detail=""):
    global failures
    print(f"  {'PASS' if condition else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not condition else ""))
    failures += 0 if condition else 1
    return condition


def mail(subject_start, after=0.0, timeout=30):
    """Text of the newest mail to EMAIL with this subject, received after `after`."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        with urllib.request.urlopen(f"{MAILPIT}/api/v1/messages?limit=50", timeout=5) as resp:
            for m in json.load(resp)["messages"]:
                created = time.mktime(time.strptime(m["Created"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
                if (m["Subject"].startswith(subject_start) and created >= after - 2
                        and any(t["Address"] == EMAIL for t in m["To"])):
                    with urllib.request.urlopen(f"{MAILPIT}/api/v1/message/{m['ID']}", timeout=5) as one:
                        return json.load(one)["Text"]
        time.sleep(0.5)
    return ""


def totp(secret, offset=0):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    mac = hmac.new(key, struct.pack(">Q", int(time.time() // 30) + offset), hashlib.sha1).digest()
    o = mac[-1] & 15
    return str((struct.unpack(">I", mac[o:o + 4])[0] & 0x7FFFFFFF) % 10**6).zfill(6)


def login_with_mail_code(password):
    started = time.time()
    r = call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": password})
    if r.status != 200:
        return r
    call("POST", "/api/v1/auth/login/mail-code")
    code = re.search(r"code is (\d{6})", mail("Your login code", started))
    return call("POST", "/api/v1/auth/login/verify", {"method": "mail", "code": code.group(1) if code else ""})


print(f"Smoke test against {BASE} (mail: {MAILPIT}), account {EMAIL}\n")

print("System")
r = call("GET", "/api/ready")
check("database and mail queue are ready", r.status == 200 and r.json == {"status": "ready", "database": "ok", "mail_queue": "ok"}, r.json)
check("answers carry X-Request-ID and X-Instance", bool(r.headers.get("X-Request-ID") and r.headers.get("X-Instance")))
check("gateway blocks /api/metrics", call("GET", "/api/metrics").status == 404)
check("start page is served", call("GET", "/").status == 200)

print("Registration")
started = time.time()
r = call("POST", "/api/v1/users", {"email": EMAIL, "password": PASSWORD, "repeat": PASSWORD})
check("register answers 202", r.status == 202, r.status)
check("login before confirming is refused (403)",
      call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": PASSWORD}).status == 403)
link = re.search(r"\?verify=([\w-]+)", mail("Confirm your email address", started))
check("confirmation mail arrives", bool(link))
check("confirmation link works (204)", link and call("POST", "/api/v1/users/verify", {"token": link.group(1)}).status == 204)

print("Login with a mail code")
check("wrong password is refused (401)", call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": "wrong-password"}).status == 401)
r = login_with_mail_code(PASSWORD)
check("password + mail code log in", r.status == 200, r.status)
me = call("GET", "/api/v1/me").json or {}
check("/me shows the account and method mail", me.get("email") == EMAIL and me.get("mfa_method") == "mail", me)
check("admin views are forbidden for users (403)", call("GET", "/api/v1/admin/users").status == 403)

print("Authenticator app")
setup = call("POST", "/api/v1/me/totp").json or {}
check("setup returns secret and QR code", "secret" in setup and setup.get("qr_code", "").startswith("data:image/svg+xml"))
check("first app code activates the app (204)", call("POST", "/api/v1/me/totp/confirm", {"code": totp(setup.get("secret", "A"))}).status == 204)
call("POST", "/api/v1/auth/logout")
check("after logout /me is 401", call("GET", "/api/v1/me").status == 401)
r = call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": PASSWORD})
check("app is offered as second factor", (r.json or {}).get("methods") == ["app", "mail"], r.json)
code = totp(setup.get("secret", "A"), 1)
check("login with the next app code", call("POST", "/api/v1/auth/login/verify", {"method": "app", "code": code}).status == 200)
check("history lists both logins", len(call("GET", "/api/v1/me/logins").json or []) == 2)
call("POST", "/api/v1/auth/logout")
call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": PASSWORD})
check("a used app code is refused (401)", call("POST", "/api/v1/auth/login/verify", {"method": "app", "code": code}).status == 401)
call("POST", "/api/v1/auth/logout")

print("Password reset")
started = time.time()
check("reset request answers 202", call("POST", "/api/v1/password-resets", {"email": EMAIL}).status == 202)
token = re.search(r"\?reset=([\w-]+)", mail("Reset your password", started))
check("reset mail arrives", bool(token))
body = {"password": NEW_PASSWORD, "repeat": NEW_PASSWORD}
check("new password is set (204)", token and call("PUT", f"/api/v1/password-resets/{token.group(1)}", body).status == 204)
check("the link works only once (400)", token and call("PUT", f"/api/v1/password-resets/{token.group(1)}", body).status == 400)
check("old password no longer works", call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": PASSWORD}).status == 401)
r = call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": NEW_PASSWORD})
check("new password works, app still active", r.status == 200 and (r.json or {}).get("methods") == ["app", "mail"])
call("POST", "/api/v1/auth/logout")

print("Lockout")
# Paced, so the gateway's rate limit (5 per second) does not answer 429 instead.
# The old-password attempt above already counted, so the lock may come one try earlier.
time.sleep(2)
statuses = []
for _ in range(5):
    statuses.append(call("POST", "/api/v1/auth/login", {"email": EMAIL, "password": "wrong-password"}).status)
    if statuses[-1] != 401:
        break
    time.sleep(0.5)
check("wrong passwords count, the account locks within 5 tries (423)",
      statuses[-1] == 423 and set(statuses[:-1]) <= {401}, statuses)
time.sleep(1)
check("rate limit at the gateway answers 429 for a burst",
      429 in [call("POST", "/api/v1/auth/login", {"email": "x@example.org", "password": "x"}).status for _ in range(20)])

print("Load balancing")
for _ in range(6):
    call("GET", "/api/health")
check("more than one backend instance answered", len(instances) > 1, sorted(instances))

print(f"\n{'ALL PASSED' if not failures else f'{failures} FAILED'}")
sys.exit(1 if failures else 0)
