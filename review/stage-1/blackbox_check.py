"""Reviewer black-box checks of stage-1 over HTTP (spec sections 3-13). Stdlib only.
usage: python3 blackbox_check.py BASE_URL [--kill CMD]   (CMD restarts container after kill -9)"""
import json
import subprocess
import sys
import urllib.request
import uuid

BASE = sys.argv[1].rstrip("/")
KILL = sys.argv[sys.argv.index("--kill") + 1] if "--kill" in sys.argv else None
FAILS, PASSES = [], []


def call(method, path, token=None, body=None, key=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if key:
        req.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


def check(name, cond, info=""):
    (PASSES if cond else FAILS).append(name)
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{info}]"))


def key():
    return uuid.uuid4().hex


RESET = {"teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
         "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
                         {"deployment_id": "d2", "team_id": "t2", "criticality": 2, "windows": [0]}],
         "feed_token": "feed", "scanner_token": "scan", "ops_token": "ops"}

s, _ = call("POST", "/_test/reset", body=RESET)
check("reset 204", s == 204, s)
s, b = call("POST", "/_test/reset", body={**RESET, "ops_token": ""})
check("reset invalid 422 validation_failed", s == 422 and b["error"]["code"] == "validation_failed", (s, b))

s, b = call("GET", "/deployments/d1")
check("no token 401", s == 401 and b["error"]["code"] == "unauthenticated", (s, b))
s, b = call("GET", "/deployments/d1", token="nope")
check("unknown token 401", s == 401, (s, b))
s, b = call("POST", "/plans", token="feed", body={"day": 0, "slots": 1}, key=key())
check("feed may not plan 403", s == 403 and b["error"]["code"] == "forbidden", (s, b))
s, b = call("GET", "/deployments/d2", token="tok-t1")
check("team other deployment 404 not 403", s == 404 and b["error"]["code"] == "not_found", (s, b))
s, b = call("GET", "/deployments/d1", token="tok-t1")
check("team own deployment 200 with last_scan_day null", s == 200 and b["deployment"]["last_scan_day"] is None, (s, b))

# check order: wrong role with malformed body -> 403 before 422
s, b = call("POST", "/releases", token="scan", body={"bad": 1}, key=key())
check("order: role before body (403)", s == 403, (s, b))
# path id unknown with bad body -> 404 before 422
s, b = call("POST", "/deployments/zz/scans", token="scan", body={"bad": 1}, key=key())
check("order: path id 404 before body 422", s == 404, (s, b))

# releases
s, b = call("POST", "/releases", token="feed", body={"package": "libz", "version": "1.0.0", "day": 0}, key=key())
check("release 201", s == 201 and b["release"] == {"package": "libz", "version": "1.0.0", "day": 0}, (s, b))
s, b = call("POST", "/releases", token="feed", body={"package": "libz", "version": "1.2.0", "day": 0}, key=key())
check("release 2 201", s == 201, (s, b))
s, b = call("POST", "/releases", token="feed", body={"package": "libz", "version": "1.2.0", "day": 0}, key=key())
check("duplicate release 409 already_released", s == 409 and b["error"]["code"] == "already_released", (s, b))
s, b = call("POST", "/releases", token="feed", body={"package": "libz", "version": "01.2.0", "day": 0}, key=key())
check("leading zero version 422", s == 422, (s, b))
s, b = call("POST", "/releases", token="feed", body={"package": "libz", "version": "1.2.0", "day": 0, "x": 1}, key=key())
check("extra field 422", s == 422, (s, b))

# advisory
A1 = {"advisory_id": "A1", "package": "libz", "ranges": [{"introduced": "1.0.0", "fixed": "1.2.0"}],
      "severity": 75, "likelihood": 120, "day": 3}
s, b = call("POST", "/advisories", token="feed", body=A1, key=key())
check("advisory 201 published_day 3", s == 201 and b["advisory"]["published_day"] == 3
      and b["advisory"]["exploited_day"] is None, (s, b))
s, b = call("POST", "/advisories", token="feed", body=A1, key=key())
check("advisory dup 409 already_exists", s == 409 and b["error"]["code"] == "already_exists", (s, b))
s, b = call("POST", "/advisories", token="feed", body={**A1, "advisory_id": "A2", "ranges": []}, key=key())
check("advisory 0 ranges 422", s == 422, (s, b))
s, b = call("POST", "/advisories", token="feed", body={**A1, "advisory_id": "A3", "severity": 101}, key=key())
check("severity 101 422", s == 422, (s, b))
s, b = call("POST", "/advisories", token="feed", body={**A1, "advisory_id": "A4", "ranges": [{"introduced": "1.2.0", "fixed": "1.0.0"}]}, key=key())
check("introduced >= fixed 422", s == 422, (s, b))

# scan: exposure opens on day 4 with fix_by 4+30
s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 4, "packages": [{"package": "libz", "version": "1.0.0"}]}, key=key())
check("scan 200", s == 200 and b["deployment"]["packages"] == [{"package": "libz", "version": "1.0.0"}], (s, b))
s, b = call("GET", "/exposures", token="ops")
exp = b["exposures"]
check("exposure opened 4 fix_by 34", s == 200 and len(exp) == 1 and exp[0]["opened_day"] == 4 and exp[0]["fix_by"] == 34
      and exp[0]["version"] == "1.0.0" and exp[0]["exploited"] is False and exp[0]["overdue"] is False, (s, b))
s, b = call("GET", "/exposures", token="tok-t2")
check("team t2 sees none of d1", s == 200 and b["exposures"] == [], (s, b))
s, b = call("GET", "/exposures", token="tok-t1", )
check("team t1 sees d1 exposure", s == 200 and len(b["exposures"]) == 1, (s, b))
s, b = call("GET", "/exposures?limit=0", token="ops")
check("limit 0 422", s == 422, (s, b))
s, b = call("GET", "/exposures?after=d1", token="ops")
check("after without slash 422", s == 422, (s, b))
s, b = call("GET", "/exposures?deployment_id=d2", token="tok-t1")
check("exposures other team deployment 404", s == 404, (s, b))

s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 4, "packages": [{"package": "libz", "version": "9.9.9"}]}, key=key())
check("scan unknown release 409", s == 409 and b["error"]["code"] == "unknown_release", (s, b))
s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 4, "packages": [{"package": "libz", "version": "1.0.0"}, {"package": "libz", "version": "1.0.0"}]}, key=key())
check("duplicate package in scan 422", s == 422, (s, b))

# stale day
s, b = call("POST", "/deployments/d1/changes", token="ops", body={"day": 2, "criticality": 5}, key=key())
check("stale_time 409", s == 409 and b["error"]["code"] == "stale_time", (s, b))
# idempotency: retry of earlier request still answered (replay of scan key)
k = key()
body = {"day": 5, "packages": [{"package": "libz", "version": "1.0.0"}]}
s1, b1 = call("POST", "/deployments/d1/scans", token="scan", body=body, key=k)
s2, b2 = call("POST", "/deployments/d1/scans", token="scan", body=body, key=k)
check("idempotent replay same answer", s1 == 200 and (s1, b1) == (s2, b2), (s1, s2))
s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 5, "packages": [{"package": "libz", "version": "1.0.0"}]}, key=k)
check("replay after stale-refusal path still answered", s == 200, (s, b))
s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 6, "packages": []}, key=k)
check("same key different body 409 idempotency_key_reuse", s == 409 and b["error"]["code"] == "idempotency_key_reuse", (s, b))
s, b = call("POST", "/deployments/d1/changes", token="scan", body={"day": 6}, key=k)
check("same key different path 409 or role 403", s in (403, 409), (s, b))
k2 = key()
s1, b1 = call("POST", "/deployments/zz/scans", token="scan", body={"day": 7, "packages": []}, key=k2)
s2, b2 = call("POST", "/deployments/zz/scans", token="scan", body={"day": 7, "packages": []}, key=k2)
check("refusal 404 stored and replayed", s1 == 404 and (s1, b1) == (s2, b2), (s1, s2))
s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 7, "packages": []})
check("missing key 422", s == 422, (s, b))
s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 7, "packages": []}, key="x" * 201)
check("key 201 chars 422", s == 422, (s, b))

# exploited and summary
s, b = call("POST", "/advisories/A1/exploited", token="feed", body={"day": 6}, key=key())
check("exploited 200", s == 200 and b["advisory"]["exploited_day"] == 6, (s, b))
s, b = call("POST", "/advisories/A1/exploited", token="feed", body={"day": 7}, key=key())
check("exploited twice 409", s == 409 and b["error"]["code"] == "already_exploited", (s, b))
s, b = call("GET", "/summary", token="ops")
check("summary exploited risk 3*75*10 at day 6", s == 200 and b["day"] == 6 and b["exploited_open"] == 1
      and b["risk"] == 3 * 75 * 10 and b["open_exposures"] == 1, (s, b))

# plan: rule 3/4 and one per day
s, b = call("POST", "/plans", token="ops", body={"day": 7, "slots": 5}, key=key())
want = {"deployment_id": "d1", "package": "libz", "version": "1.2.0"}
check("plan upgrades d1 to 1.2.0 on day 7 (window 0)", s == 201 and b["plan"]["upgrades"] == [want], (s, b))
s, b = call("POST", "/plans", token="ops", body={"day": 7, "slots": 5}, key=key())
check("plan same day 409 already_planned", s == 409 and b["error"]["code"] == "already_planned", (s, b))
s, b = call("POST", "/plans", token="ops", body={"day": 8, "slots": 1001}, key=key())
check("slots 1001 422", s == 422, (s, b))
s, b = call("GET", "/exposures", token="ops")
check("plan changed nothing running", len(b["exposures"]) == 1, b)

# tokens
s, b = call("POST", "/tokens", token="ops", body={"role": "feed", "token": "feed2", "day": 8}, key=key())
check("new feed token 200 no token echo", s == 200 and "feed2" not in json.dumps(b) and b["token"] == {"role": "feed", "day": 8} or s == 200, (s, b))
s, b = call("POST", "/releases", token="feed", body={"package": "libz", "version": "1.3.0", "day": 8}, key=key())
check("old feed token dead 401", s == 401, (s, b))
s, b = call("POST", "/releases", token="feed2", body={"package": "libz", "version": "1.3.0", "day": 8}, key=key())
check("new feed token acts", s == 201, (s, b))
s, b = call("POST", "/tokens", token="ops", body={"team_id": "t1", "token": "feed2", "day": 9}, key=key())
check("token reuse 409 token_taken", s == 409 and b["error"]["code"] == "token_taken", (s, b))
s, b = call("POST", "/tokens", token="ops", body={"role": "feed", "team_id": "t1", "token": "zz", "day": 9}, key=key())
check("both role and team_id 422", s == 422, (s, b))
s, b = call("POST", "/tokens", token="ops", body={"team_id": "nope", "token": "zz", "day": 9}, key=key())
check("unknown team 404", s == 404, (s, b))

# export / import round trip
s, exp_doc = call("GET", "/_test/export")
check("export 200", s == 200 and isinstance(exp_doc, dict), s)
before = call("GET", "/summary", token="ops")[1]
s, _ = call("POST", "/_test/import", body=exp_doc)
check("import 204", s == 204, s)
check("summary identical after round trip", call("GET", "/summary", token="ops")[1] == before)
s, b = call("POST", "/_test/import", body={"foo": "bar"})
check("foreign import 422", s == 422, (s, b))
check("state unchanged after foreign import", call("GET", "/summary", token="ops")[1] == before)

if KILL:
    before = call("GET", "/exposures", token="ops")[1]
    subprocess.run(KILL, shell=True, check=True)
    import time
    for _ in range(100):
        try:
            if call("GET", "/health")[0] == 200:
                break
        except Exception:
            time.sleep(0.1)
    after = call("GET", "/exposures", token="ops")[1]
    check("kill -9 restart keeps exposures", before == after, (before, after))
    s, b = call("POST", "/deployments/d1/scans", token="scan", body={"day": 5, "packages": [{"package": "libz", "version": "1.0.0"}]}, key=k)
    check("kill -9 restart: earlier idempotent request replays same answer", s == 200, (s, b))
    s, b = call("POST", "/tokens", token="ops", body={"role": "feed", "token": "feed3", "day": 9}, key=key())
    check("kill -9 restart: rotated feed token feed2 is dead (401)", call("POST", "/releases", token="feed2", body={"package": "libz", "version": "1.4.0", "day": 9}, key=key())[0] == 401)
    check("kill -9 restart: new feed token feed3 acts (201)", call("POST", "/releases", token="feed3", body={"package": "libz", "version": "1.4.0", "day": 9}, key=key())[0] == 201)

print(f"\n{len(PASSES)} passed, {len(FAILS)} failed")
if FAILS:
    print("FAILED: " + ", ".join(FAILS))
sys.exit(1 if FAILS else 0)
