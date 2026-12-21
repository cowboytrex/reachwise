"""Reviewer differential check of the live service's plans against oracle.py (spec §1 rules 3-4,
§10, §11, §14). usage: python3 planner_check.py BASE_URL SEED DAYS
Each day: scans/changes/advisories random; plan with random slots; the service plan is checked
for rule 3/4 violations (oracle.problems) and its after-plan loss is compared with the §14 policy
on the same state (oracle.policy). Exposures and summary are compared with the oracle every day."""
import json
import random
import sys
import urllib.request
import uuid
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle  # noqa: E402

BASE = sys.argv[1].rstrip("/")
SEED = int(sys.argv[2])
DAYS = int(sys.argv[3])
rng = random.Random(SEED)


def call(m, p, tok, body=None, key=None):
    d = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + p, data=d, method=m)
    if d is not None:
        r.add_header("Content-Type", "application/json")
    if tok:
        r.add_header("Authorization", "Bearer " + tok)
    if key:
        r.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(r, timeout=5) as x:
            raw = x.read()
            return x.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def K():
    return uuid.uuid4().hex


import os as _os
NP = int(_os.environ.get("NPKG", "4"))
NV = int(_os.environ.get("NVER", "6"))
ND = int(_os.environ.get("NDEP", "6"))
PK = [f"p{i}" for i in range(NP)]
VS = [f"1.{i}.0" for i in range(NV)]
TEAMS = ["t1", "t2"]
DEPS = [f"d{i}" for i in range(ND)]
reset = {"teams": [{"team_id": t, "token": "tk-" + t} for t in TEAMS],
         "deployments": [{"deployment_id": d, "team_id": TEAMS[i % 2],
                          "criticality": rng.randint(1, 5),
                          "windows": sorted(rng.sample(range(7), rng.randint(1, 7)))}
                         for i, d in enumerate(DEPS)],
         "feed_token": "feed", "scanner_token": "scan", "ops_token": "ops"}
assert call("POST", "/_test/reset", None, reset)[0] == 204
m = oracle.Model(reset)
fails = []
day = 0
advs = 0
for pk in PK:
    for v in VS:
        assert call("POST", "/releases", "feed", {"package": pk, "version": v, "day": 0}, K())[0] == 201
        m.release(pk, v, 0)
for day in range(DAYS):
    # advisories
    for _ in range(rng.randint(0, 2)):
        advs += 1
        aid = f"A{advs}"
        pk = rng.choice(PK)
        lo, hi = sorted(rng.sample(range(NV), 2))
        ranges = [{"introduced": VS[lo], "fixed": VS[hi]}]
        if rng.random() < 0.3:
            ranges.append({"introduced": None, "fixed": VS[rng.randint(0, NV - 1)]})
        sev, lik = rng.randint(0, 100), rng.randint(0, 1000)
        body = {"advisory_id": aid, "package": pk, "ranges": ranges, "severity": sev,
                "likelihood": lik, "day": day}
        s, _ = call("POST", "/advisories", "feed", body, K())
        if s == 201:
            m.advisory(aid, pk, ranges, sev, lik, day)
        else:
            fails.append(f"day {day}: advisory {aid} status {s}")
    # exploits
    if day and rng.random() < 0.4 and m.adv:
        aid = rng.choice(sorted(m.adv))
        if m.adv[aid]["xday"] is None:
            s, _ = call("POST", f"/advisories/{aid}/exploited", "feed", {"day": day}, K())
            if s == 200:
                m.exploit(aid, day)
    # scans (random subset of deployments)
    for d in DEPS:
        if rng.random() < 0.7:
            pkgs = {p: rng.choice(VS) for p in rng.sample(PK, rng.randint(0, 4))}
            body = {"day": day, "packages": [{"package": p, "version": v} for p, v in pkgs.items()]}
            s, _ = call("POST", f"/deployments/{d}/scans", "scan", body, K())
            if s == 200:
                m.scan(d, pkgs, day)
            else:
                fails.append(f"day {day}: scan {d} status {s}")
    # a change now and then
    if rng.random() < 0.2:
        d = rng.choice(DEPS)
        crit = rng.randint(1, 5)
        s, _ = call("POST", f"/deployments/{d}/changes", "ops",
                    {"day": day, "criticality": crit}, K())
        if s == 200:
            m.change(d, day, crit=crit)
    # plan
    slots = rng.randint(0, int(_os.environ.get("MAXSLOTS", "6")))
    s, b = call("POST", "/plans", "ops", {"day": day, "slots": slots}, K())
    if s != 201:
        fails.append(f"day {day}: plan status {s} {b}")
        continue
    ups = b["plan"]["upgrades"]
    problems = m.problems(ups, day, slots)
    if problems:
        fails.append(f"day {day}: plan rule breach {problems}")
    svc = {(u["deployment_id"], u["package"]): u["version"] for u in ups}
    pol = m.policy(day, slots)
    loss_svc = m.after_loss(svc, day)
    loss_pol = m.after_loss(pol, day)
    tag = "" if loss_svc <= loss_pol else "  <-- WORSE than §14 policy"
    print(f"day {day:2d} slots {slots} service {len(ups)} upgrades loss {loss_svc} "
          f"policy {len(pol)} upgrades loss {loss_pol}{tag}", flush=True)
    if loss_svc > loss_pol:
        fails.append(f"day {day}: loss {loss_svc} > policy {loss_pol}")
    # apply the service plan's upgrades to the world the way the teams do: scan the result
    per_dep = {}
    for (d, p), v in svc.items():
        per_dep.setdefault(d, {})[p] = v
    for d in DEPS:
        pk = dict(m.deps[d]["pk"])
        pk.update(per_dep.get(d, {}))
        if pk != m.deps[d]["pk"]:
            body = {"day": day, "packages": [{"package": p, "version": v} for p, v in sorted(pk.items())]}
            s, _ = call("POST", f"/deployments/{d}/scans", "scan", body, K())
            if s == 200:
                m.scan(d, pk, day)
            else:
                fails.append(f"day {day}: post-plan scan {d} status {s}")
    # compare views every day
    s, ex = call("GET", "/exposures?limit=500", "ops")
    got = ex["exposures"] if s == 200 else None
    want = m.exposures()
    if got != want:
        fails.append(f"day {day}: exposures differ (service {len(got or [])} oracle {len(want)})")
    s, sm = call("GET", "/summary", "ops")
    if sm != m.summary():
        fails.append(f"day {day}: summary service {sm} oracle {m.summary()}")

print(f"seed {SEED} days {DAYS}: {len(fails)} failures")
for f in fails[:20]:
    print("  " + f)
sys.exit(1 if fails else 0)
