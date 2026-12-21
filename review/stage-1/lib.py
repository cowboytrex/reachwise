"""Tiny black-box HTTP + test-runner helpers for the stage-1 review (stdlib only)."""
import http.client
import json
import re
import subprocess
import sys
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

HOST, PORT = "127.0.0.1", 8080
RESTART_CMD = None
SLOW = []          # (method, path, ms) requests that took >= 1000 ms (not reset/import)
TESTS = []         # (name, kind, fn)
IDEM = re.compile(r"^/(releases|advisories|advisories/[^/]+/exploited|tokens|plans|"
                  r"deployments/[^/]+/(scans|changes))$")


class R:
    def __init__(self, status, text, ms):
        self.status, self.text, self.ms = status, text, ms
        try:
            self.body = json.loads(text) if text else None
        except ValueError:
            self.body = None

    def __repr__(self):
        return f"<{self.status} {self.text[:200]}>"


def call(method, path, tok=None, body=None, key=True, headers=None, raw=None, timeout=15):
    h = {}
    if tok is not None:
        h["Authorization"] = "Bearer " + tok
    data = None
    if raw is not None:
        data = raw if isinstance(raw, bytes) else raw.encode()
        h["Content-Type"] = "application/json"
    elif body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if method == "POST" and key is not False and IDEM.match(path.split("?")[0]):
        h["Idempotency-Key"] = key if isinstance(key, str) else uuid.uuid4().hex
    h.update(headers or {})
    c = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    t = time.time()
    try:
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        text = r.read().decode("utf-8", "replace")
        ms = (time.time() - t) * 1000
    finally:
        c.close()
    if ms >= 1000 and "/_test/" not in path:
        SLOW.append((method, path, round(ms)))
    return R(r.status, text, ms)


# --- tokens of the current fixture ---------------------------------------
T = {}
BASE_RESET = {
    "teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t1", "criticality": 2, "windows": [1]},
        {"deployment_id": "d3", "team_id": "t2", "criticality": 1, "windows": [0, 1, 2, 3, 4, 5, 6]}],
    "feed_token": "feed-0", "scanner_token": "scan-0", "ops_token": "ops-0"}


def reset(cfg=None):
    cfg = cfg or BASE_RESET
    r = call("POST", "/_test/reset", body=cfg, timeout=20)
    ok(r.status == 204, f"reset expected 204 got {r}")
    T.clear()
    T.update(feed=cfg["feed_token"], scan=cfg["scanner_token"], ops=cfg["ops_token"])
    for t in cfg["teams"]:
        T[t["team_id"]] = t["token"]
    return cfg


def post(role, path, body, key=True, **kw):
    return call("POST", path, T[role], body, key=key, **kw)


def get(role, path, **kw):
    return call("GET", path, T[role], **kw)


def release(pkg, ver, day=0, **kw):
    return post("feed", "/releases", {"package": pkg, "version": ver, "day": day}, **kw)


def advisory(aid, pkg, ranges, sev=75, lik=100, day=0, **kw):
    return post("feed", "/advisories", {"advisory_id": aid, "package": pkg, "ranges": ranges,
                                        "severity": sev, "likelihood": lik, "day": day}, **kw)


def rng(i=None, f=None):
    return {"introduced": i, "fixed": f}


def scan(dep, pkgs, day=0, **kw):
    return post("scan", f"/deployments/{dep}/scans",
                {"day": day, "packages": [{"package": p, "version": v} for p, v in pkgs]}, **kw)


def plan(day, slots, **kw):
    return post("ops", "/plans", {"day": day, "slots": slots}, **kw)


def exposures(role="ops", **params):
    import urllib.parse as _u
    q = "&".join(f"{k}={_u.quote(str(v), safe='/')}" for k, v in params.items())
    return get(role, "/exposures" + ("?" + q if q else ""))


def all_exposures(role="ops", limit=None):
    out, after = [], None
    for _ in range(10000):
        p = {}
        if limit:
            p["limit"] = limit
        if after:
            p["after"] = after
        r = exposures(role, **p)
        ok(r.status == 200, f"/exposures -> {r}")
        out += r.body["exposures"]
        if not r.body["has_more"]:
            return out
        last = r.body["exposures"][-1]
        after = f"{last['deployment_id']}/{last['advisory_id']}"
    raise AssertionError("pagination never ended")


def libz(day=0, dep="d1", ver="1.0.0", sev=75):
    """libz 1.0.0 + 1.2.0 released, A1 [1.0.0,1.2.0) published, dep scanned at ver."""
    for v in ("1.0.0", "1.2.0"):
        ok(release("libz", v, day).status == 201, "setup release")
    ok(advisory("A1", "libz", [rng("1.0.0", "1.2.0")], sev, 100, day).status == 201, "setup adv")
    ok(scan(dep, [("libz", ver)], day).status == 200, "setup scan")


# --- assertions ------------------------------------------------------------
def ok(cond, msg="assertion failed"):
    if not cond:
        raise AssertionError(msg)


def eq(a, b, msg=""):
    if a != b:
        raise AssertionError(f"{msg} expected {b!r} got {a!r}")


def err(r, status, code=None):
    ok(r.status == status, f"expected {status} {code or ''} got {r}")
    if status >= 400:
        e = (r.body or {}).get("error") if isinstance(r.body, dict) else None
        ok(isinstance(e, dict) and isinstance(e.get("code"), str) and isinstance(e.get("message"), str),
           f"bad error shape {r}")
        if code:
            eq(e["code"], code, f"error code in {r}")


def good(r, status=200):
    ok(r.status == status, f"expected {status} got {r}")
    return r.body


def pmap(fn, items, workers=50):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, items))


# --- registry / runner -----------------------------------------------------
def test(kind="hard"):
    def deco(fn):
        TESTS.append((fn.__name__, kind, fn))
        return fn
    return deco


class Skip(Exception):
    pass


def wait_health(limit=60):
    t = time.time()
    while time.time() - t < limit:
        try:
            if call("GET", "/health", timeout=2).status == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise AssertionError("service not healthy after restart within %ss" % limit)


def restart():
    if not RESTART_CMD:
        raise Skip("no --restart-cmd given")
    subprocess.run(RESTART_CMD, shell=True, check=False)
    wait_health()


def run(only=None, skip=None):
    res = {"PASS": [], "FAIL": [], "WARN": [], "SKIP": []}
    for name, kind, fn in TESTS:
        if only and not any(o in name for o in only):
            continue
        if skip and any(s in name for s in skip):
            continue
        t = time.time()
        try:
            fn()
            res["PASS"].append(name)
            print(f"PASS  {name} ({time.time()-t:.1f}s)", flush=True)
        except Skip as e:
            res["SKIP"].append(name)
            print(f"SKIP  {name}: {e}", flush=True)
        except Exception as e:  # noqa
            tb = traceback.extract_tb(sys.exc_info()[2])[-1]
            label = "FAIL" if kind == "hard" else "WARN"
            res[label].append(name)
            print(f"{label}  {name}: {type(e).__name__}: {e} [line {tb.lineno}]", flush=True)
    return res
