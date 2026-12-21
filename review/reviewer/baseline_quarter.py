"""Reviewer A-P5 check, offline: run the §14 starting policy as its OWN quarter trajectory with the
independent oracle (oracle.py), using the same seeded event stream as planner_check.py. Events do not
depend on plans (every request in planner_check succeeds), so the baseline trajectory sees the same
advisories, exploits, scans and changes. Only the post-plan scans (what teams run after upgrades)
differ. Prints the quarter loss of the baseline trajectory.
usage: python3 baseline_quarter.py SEED DAYS
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "stage-1"))
import oracle  # noqa: E402  (independent model, review/stage-1/oracle.py)

SEED = int(sys.argv[1])
DAYS = int(sys.argv[2])
rng = random.Random(SEED)

# same generator and same order of rng draws as planner_check.py
PK = [f"p{i}" for i in range(4)]
VS = [f"1.{i}.0" for i in range(6)]
TEAMS = ["t1", "t2"]
DEPS = [f"d{i}" for i in range(6)]
reset = {"teams": [{"team_id": t, "token": "tk-" + t} for t in TEAMS],
         "deployments": [{"deployment_id": d, "team_id": TEAMS[i % 2],
                          "criticality": rng.randint(1, 5),
                          "windows": sorted(rng.sample(range(7), rng.randint(1, 7)))}
                         for i, d in enumerate(DEPS)],
         "feed_token": "feed", "scanner_token": "scan", "ops_token": "ops"}


m = oracle.Model(reset)
for pk in PK:
    for v in VS:
        m.release(pk, v, 0)
advs = 0
total = 0
for day in range(DAYS):
    for _ in range(rng.randint(0, 2)):
        advs += 1
        aid = f"A{advs}"
        pk = rng.choice(PK)
        lo, hi = sorted(rng.sample(range(6), 2))
        ranges = [{"introduced": VS[lo], "fixed": VS[hi]}]
        if rng.random() < 0.3:
            ranges.append({"introduced": None, "fixed": VS[rng.randint(0, 5)]})
        sev, lik = rng.randint(0, 100), rng.randint(0, 1000)
        m.advisory(aid, pk, ranges, sev, lik, day)
    if day and rng.random() < 0.4 and m.adv:
        aid = rng.choice(sorted(m.adv))
        if m.adv[aid]["xday"] is None:
            m.exploit(aid, day)
    for d in DEPS:
        if rng.random() < 0.7:
            pkgs = {p: rng.choice(VS) for p in rng.sample(PK, rng.randint(0, 4))}
            m.scan(d, pkgs, day)
    if rng.random() < 0.2:
        d = rng.choice(DEPS)
        crit = rng.randint(1, 5)
        m.change(d, day, crit=crit)
    slots = rng.randint(0, 6)
    pol = m.policy(day, slots)
    total += m.after_loss(pol, day)
    per_dep = {}
    for (d, p), v in pol.items():
        per_dep.setdefault(d, {})[p] = v
    for d in DEPS:
        pk = dict(m.deps[d]["pk"])
        pk.update(per_dep.get(d, {}))
        if pk != m.deps[d]["pk"]:
            m.scan(d, pk, day)
print(f"baseline seed {SEED} days {DAYS}: quarter loss {total}")
