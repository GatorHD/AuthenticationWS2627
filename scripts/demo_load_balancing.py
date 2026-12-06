"""Demo: load balancing over stateless backend instances.

    python scripts/demo_load_balancing.py [BASE_URL] [EMAIL PASSWORD]

1. Sends 10 requests through the nginx gateway and counts which instance answered.
2. With EMAIL and PASSWORD: logs in (step 1) and reads the login back several times.
   The requests land on different instances, but the login is the same every time,
   because it lives in the database and not in an instance.
Only the Python standard library is needed.
"""
import collections
import http.cookiejar
import json
import sys
import urllib.request

base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8080"
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    with opener.open(req) as resp:
        text = resp.read().decode()
        return resp.headers["X-Instance"], json.loads(text) if text else None


print(f"1) 10 requests to {base}/api/health")
counts = collections.Counter(call("GET", "/api/health")[0] for _ in range(10))
for instance, n in counts.items():
    print(f"   {instance}: {n} answers")
print(f"   -> {len(counts)} instance(s) share the load\n")

if len(sys.argv) > 3:
    email, password = sys.argv[2], sys.argv[3]
    print(f"2) Login step 1 as {email}, then read the login back 6 times")
    instance, login = call("POST", "/api/v1/auth/login", {"email": email, "password": password})
    print(f"   login on {instance}: state={login['state']}")
    for _ in range(6):
        instance, login = call("GET", "/api/v1/auth/login")
        print(f"   read on  {instance}: state={login['state']}, account={login['email']}")
    call("POST", "/api/v1/auth/logout")
    print("   -> same login on every instance: the backend is stateless")
