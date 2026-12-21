"""Reviewer K-1/K-2 check: SIGKILL the container while requests are in flight, restart, and verify
that every acknowledged (2xx) response is still true: replaying its Idempotency-Key with the same
body returns the same answer, and the acknowledged scans are reflected in the deployment state.
usage: python3 kill_during_load.py BASE_URL KILL_CMD
"""
import json
import random
import subprocess
import sys
import threading
import time
import urllib.request
import uuid

BASE = sys.argv[1].rstrip("/")
KILL = sys.argv[2]
rng = random.Random(7)
TOK = {"feed": "feed", "scanner": "scan", "ops": "ops"}
DEPS = [f"d{i:02d}" for i in range(1, 21)]
PKGS = [f"p{i}" for i in range(10)]
VERS = [f"1.{i}.0" for i in range(4)]


def call(m, p, tok=None, body=None, key=None, timeout=5):
    d = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + p, data=d, method=m)
    if d is not None:
        r.add_header("Content-Type", "application/json")
    if tok:
        r.add_header("Authorization", "Bearer " + tok)
    if key:
        r.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as x:
            raw = x.read()
            return x.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw else None)
    except OSError:
        return None, None


reset = {"teams": [{"team_id": "t1", "token": "tk1"}],
         "deployments": [{"deployment_id": d, "team_id": "t1", "criticality": 3, "windows": [0, 1, 2, 3, 4, 5, 6]}
                         for d in DEPS],
         "feed_token": TOK["feed"], "scanner_token": TOK["scanner"], "ops_token": TOK["ops"]}
assert call("POST", "/_test/reset", body=reset)[0] == 204
for p in PKGS:
    for v in VERS:
        assert call("POST", "/releases", TOK["feed"], {"package": p, "version": v, "day": 0}, uuid.uuid4().hex)[0] == 201
acked = []          # (key, path, body, status, answer)
lock = threading.Lock()
stop = threading.Event()
day = [0]


def worker():
    while not stop.is_set():
        d = rng.choice(DEPS)
        pk = rng.sample(PKGS, rng.randint(0, 5))
        body = {"day": day[0], "packages": [{"package": p, "version": rng.choice(VERS)} for p in pk]}
        key = uuid.uuid4().hex
        s, ans = call("POST", f"/deployments/{d}/scans", TOK["scanner"], body, key, timeout=3)
        if s is not None and 200 <= s < 300:
            with lock:
                acked.append((key, f"/deployments/{d}/scans", body, s, ans))
        if s is None:
            time.sleep(0.01)


threads = [threading.Thread(target=worker, daemon=True) for _ in range(20)]
for t in threads:
    t.start()
time.sleep(3)
with lock:
    before_kill = len(acked)
subprocess.run(KILL, shell=True, check=True)     # SIGKILL mid-load
stop.set()
for t in threads:
    t.join(timeout=10)
print(f"acknowledged before kill: {before_kill}, total acknowledged: {len(acked)}")
t0 = time.time()
while time.time() - t0 < 60:
    s, _ = call("GET", "/health", timeout=1)
    if s == 200:
        break
    time.sleep(0.05)
print(f"healthy after {time.time() - t0:.2f}s")
bad = []
for key, path, body, status, ans in acked:
    s, again = call("POST", path, TOK["scanner"], body, key)
    if (s, again) != (status, ans):
        bad.append((path, status, s))
print(f"replay of {len(acked)} acknowledged keys: {len(acked) - len(bad)} identical, {len(bad)} differ")
for b in bad[:5]:
    print("  DIFF", b)
# K-2: per-deployment last_scan_day equals the newest acknowledged scan day for that deployment
last = {}
for key, path, body, status, ans in acked:
    d = path.split("/")[2]
    last[d] = max(last.get(d, -1), body["day"])
mism = []
for d in DEPS:
    s, ans = call("GET", f"/deployments/{d}", TOK["ops"])
    if d in last and (s != 200 or ans["deployment"]["last_scan_day"] != last[d]):
        mism.append((d, last[d], ans and ans.get("deployment", {}).get("last_scan_day")))
print(f"deployment last_scan_day vs acknowledged: {len(DEPS) - len(mism)} ok, {len(mism)} mismatched")
for m in mism[:5]:
    print("  MISMATCH", m)
ok = not bad and not mism
print("VERDICT", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
