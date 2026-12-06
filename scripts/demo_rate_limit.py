"""Demo: rate limiting at the gateway.

    python scripts/demo_rate_limit.py [BASE_URL] [REQUESTS]

Sends REQUESTS (default 40) login attempts at the same time for an address that does
not exist. nginx lets 5 per second plus a burst of 10 through; the rest gets 429
before it reaches the backend. Only the Python standard library is needed.
"""
import collections
import concurrent.futures
import json
import sys
import urllib.error
import urllib.request

base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8080"
total = int(sys.argv[2]) if len(sys.argv) > 2 else 40
body = json.dumps({"email": "rate-limit-demo@example.org", "password": "wrong"}).encode()


def attempt(_):
    req = urllib.request.Request(base + "/api/v1/auth/login", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status
    except urllib.error.HTTPError as err:
        return err.code


with concurrent.futures.ThreadPoolExecutor(max_workers=total) as pool:
    codes = collections.Counter(pool.map(attempt, range(total)))

print(f"{total} login attempts at once to {base}")
for code, n in sorted(codes.items()):
    meaning = {401: "wrong login (reached the backend)", 423: "locked (reached the backend)",
               429: "too many requests (stopped by nginx)"}.get(code, "")
    print(f"   {code}: {n:3}  {meaning}")
