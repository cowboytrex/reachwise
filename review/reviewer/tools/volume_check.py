"""Reviewer full-volume timing check for stage-1 (spec §2 limits; Architect A-S2).
Builds the maximum data set over HTTP (20 teams, 300 deployments, 100 packages, 3000 releases,
600 advisories, 180 days, one scan per deployment per day with up to 30 packages, one plan per
day), then measures: cold start after kill -9 + start, export, import, and the slowest request
while 50 requests are in flight. Stdlib only.
usage: python3 volume_check.py BASE_URL RESTART_CMD
"""
import http.client
import json
import random
import sys
import threading
import time
import uuid
import concurrent.futures as cf
from urllib.parse import urlparse

BASE = urlparse(sys.argv[1])
RESTART = sys.argv[2]
rng = random.Random(20260501)
LOCAL = threading.local()


def conn():
    if getattr(LOCAL, "c", None) is None:
        LOCAL.c = http.client.HTTPConnection(BASE.hostname, BASE.port, timeout=30)
    return LOCAL.c


def call(method, path, token=None, body=None, key=None):
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if key:
        headers["Idempotency-Key"] = key
    t = time.perf_counter()
    for attempt in range(2):
        try:
            c = conn()
            c.request(method, path, body=data, headers=headers)
            r = c.getresponse()
            raw = r.read()
            break
        except (http.client.HTTPException, OSError):
            LOCAL.c = None
            if attempt:
                raise
    dt = time.perf_counter() - t
    return r.status, raw, dt


def jcall(*a, **k):
    s, raw, dt = call(*a, **k)
    return s, (json.loads(raw) if raw else None), dt


TEAMS = [f"t{i:02d}" for i in range(1, 21)]
DEPS = [f"d{i:03d}" for i in range(1, 301)]
PKGS = [f"pkg-{i:03d}" for i in range(1, 101)]
VERS = [f"1.{i}.0" for i in range(30)]
TOK = {"feed": "feed-tok", "scanner": "scan-tok", "ops": "ops-tok"}


def reset_body():
    deps = []
    for i, d in enumerate(DEPS):
        wins = sorted(rng.sample(range(7), rng.randint(1, 7)))
        deps.append({"deployment_id": d, "team_id": TEAMS[i % 20],
                     "criticality": rng.randint(1, 5), "windows": wins})
    return {"teams": [{"team_id": t, "token": f"team-{t}"} for t in TEAMS],
            "deployments": deps, "feed_token": TOK["feed"],
            "scanner_token": TOK["scanner"], "ops_token": TOK["ops"]}


def timed(label, fn):
    t = time.perf_counter()
    out = fn()
    print(f"{label}: {time.perf_counter() - t:.2f}s", flush=True)
    return out


def main():
    worst = {"scan": 0.0, "plan": 0.0, "other": 0.0}
    s, _, _ = call("POST", "/_test/reset", token=None, body=reset_body())
    assert s == 204, s
    print("reset 204", flush=True)

    def feed(path, body, tok, kind):
        s, b, dt = jcall("POST", path, tok, body, uuid.uuid4().hex)
        worst[kind] = max(worst[kind], dt)
        assert s in (200, 201), (path, s, b)

    for p in PKGS:
        for v in VERS:
            feed("/releases", {"package": p, "version": v, "day": 0}, TOK["feed"], "other")
    print("3000 releases", flush=True)

    adv_ids = [f"A{i:03d}" for i in range(1, 601)]
    adv_by_day = {d: [] for d in range(180)}
    for i, a in enumerate(adv_ids):
        adv_by_day[i * 180 // 600].append(a)
    adv_info = {}
    exploit_pending = []
    t0 = time.perf_counter()
    for day in range(180):
        for a in adv_by_day[day]:
            p = rng.choice(PKGS)
            ranges = []
            for _ in range(rng.randint(1, 3)):
                lo, hi = sorted(rng.sample(range(30), 2))
                ranges.append({"introduced": VERS[lo], "fixed": VERS[hi]})
            # keep introduced < fixed (distinct sorted pairs guarantee that)
            body = {"advisory_id": a, "package": p, "ranges": ranges,
                    "severity": rng.randint(0, 100), "likelihood": rng.randint(0, 1000), "day": day}
            feed("/advisories", body, TOK["feed"], "other")
            adv_info[a] = body
        if day % 9 == 0:
            for a in adv_by_day[day][:1]:
                exploit_pending.append((a, day))
        # exploit flags on the day after publication, for a few advisories
        for a, _ in list(exploit_pending):
            feed(f"/advisories/{a}/exploited", {"day": day}, TOK["feed"], "other")
            exploit_pending.remove((a, _))
        # scans: every deployment, up to 30 packages, random released versions
        for d in DEPS:
            pk = rng.sample(PKGS, rng.randint(0, 30))
            packages = [{"package": p, "version": rng.choice(VERS)} for p in pk]
            feed(f"/deployments/{d}/scans", {"day": day, "packages": packages},
                 TOK["scanner"], "scan")
        # one plan per day, 36 slots
        feed("/plans", {"day": day, "slots": 36}, TOK["ops"], "plan")
        if day % 30 == 0:
            print(f"day {day} done in {time.perf_counter() - t0:.1f}s", flush=True)
    print(f"build done in {time.perf_counter() - t0:.1f}s; worst scan {worst['scan']:.3f}s "
          f"plan {worst['plan']:.3f}s other {worst['other']:.3f}s", flush=True)

    s, summary, _ = jcall("GET", "/summary", TOK["ops"])
    print("summary", summary, flush=True)

    # cold start after kill -9
    timed("kill -9 + start", lambda: __import__("subprocess").run(RESTART, shell=True, check=True))
    t = time.perf_counter()
    while True:
        try:
            if call("GET", "/health")[0] == 200:
                break
        except OSError:
            LOCAL.c = None
        if time.perf_counter() - t > 60:
            raise SystemExit("not healthy in 60s")
        time.sleep(0.02)
    print(f"cold start to first healthy response: {time.perf_counter() - t:.2f}s", flush=True)
    s2, summary2, _ = jcall("GET", "/summary", TOK["ops"])
    print("summary after restart identical:", summary2 == summary, flush=True)

    s, doc_raw, dt = call("GET", "/_test/export")
    print(f"export {s} {len(doc_raw)/1e6:.1f} MB in {dt:.2f}s", flush=True)
    c = http.client.HTTPConnection(BASE.hostname, BASE.port, timeout=60)
    t = time.perf_counter()
    try:
        c.request("POST", "/_test/import", body=doc_raw, headers={"Content-Type": "application/json"})
        r = c.getresponse(); r.read()
        print(f"import {r.status} in {time.perf_counter() - t:.2f}s", flush=True)
    except OSError as exc:
        print(f"import failed after {time.perf_counter() - t:.2f}s: {exc!r} (server closed the body early)", flush=True)
    s3, summary3, _ = jcall("GET", "/summary", TOK["ops"])
    print("summary after import identical:", summary3 == summary, flush=True)

    # slowest request while 50 requests are in flight
    stop = threading.Event()
    lat = []

    def busy():
        while not stop.is_set():
            d = rng.choice(DEPS)
            packages = [{"package": p, "version": rng.choice(VERS)}
                        for p in rng.sample(PKGS, 30)]
            _, _, dt2 = call("POST", f"/deployments/{d}/scans", TOK["scanner"],
                             {"day": 179, "packages": packages}, uuid.uuid4().hex)
            lat.append(dt2)

    with cf.ThreadPoolExecutor(49) as ex:
        futs = [ex.submit(busy) for _ in range(49)]
        probes = []
        for _ in range(30):
            _, _, dt3 = call("GET", "/exposures?limit=500", TOK["ops"])
            probes.append(dt3)
            _, _, dt4 = call("GET", "/summary", TOK["ops"])
            probes.append(dt4)
        stop.set()
        for f in futs:
            f.result()
    print(f"in-flight (49 background scanners): slowest probe {max(probes):.3f}s, "
          f"slowest background scan {max(lat):.3f}s", flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
