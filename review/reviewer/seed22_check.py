"""Reviewer: seed-22 divergence check on 65e6b19. Prints per-day loss and open exposures for svc and policy."""
import json, sys, tempfile, importlib.util, os
ROOT = "/Users/Careese/reachwise-run/band-work/result"
sys.path.insert(0, os.path.join(ROOT, "stage-1")); sys.path.insert(0, os.path.join(ROOT, "review/stage-1"))
from app.engine import Engine
import oracle
spec = importlib.util.spec_from_file_location("qc", os.path.join(ROOT, "../checks/builder-diff/quarter_compare.py"))
qc = importlib.util.module_from_spec(spec); spec.loader.exec_module(qc)

def trace(seed, mode):
    reset, pk, init, days = qc.world(seed)
    e = Engine(tempfile.mkdtemp(), fsync=False)
    assert e.handle("POST", "/_test/reset", {}, {}, json.dumps(reset).encode())[0] == 204
    m = oracle.Model(reset); n = [0]
    def post(path, body, tok):
        n[0] += 1
        return e.handle("POST", path, {}, {"authorization": "Bearer " + tok, "idempotency-key": "k%d" % n[0]}, json.dumps(body).encode())
    for p in pk:
        for v in range(8):
            if post("/releases", {"package": p, "version": "1.%d.0" % v, "day": 0}, "f")[0] == 201: m.release(p, "1.%d.0" % v, 0)
    running = {d: dict(r) for d, r in init.items()}
    for d, r in running.items():
        post("/deployments/%s/scans" % d, {"day": 0, "packages": [{"package": p, "version": v} for p, v in sorted(r.items())]}, "s"); m.scan(d, r, 0)
    out = []
    for day, ev in enumerate(days, start=1):
        for p, v in ev["releases"]:
            if v not in m.rel.get(p, ()) and post("/releases", {"package": p, "version": v, "day": day}, "f")[0] == 201: m.release(p, v, day)
        for a, p, rg, sev, lik in ev["advisories"]:
            if post("/advisories", {"advisory_id": a, "package": p, "ranges": rg, "severity": sev, "likelihood": lik, "day": day}, "f")[0] == 201: m.advisory(a, p, rg, sev, lik, day)
        for a in ev["exploits"]:
            if a is not None and ("A%03d" % a) in m.adv and m.adv["A%03d" % a]["xday"] is None:
                post("/advisories/A%03d/exploited" % a, {"day": day}, "f"); m.exploit("A%03d" % a, day)
        for d, c in ev["changes"]:
            post("/deployments/%s/changes" % d, {"day": day, "criticality": c}, "o"); m.change(d, day, crit=c)
        slots = ev["slots"]
        if mode == "svc":
            st, r = post("/plans", {"day": day, "slots": slots}, "o"); ups = r["plan"]["upgrades"]
            up = {(u["deployment_id"], u["package"]): u["version"] for u in ups}
        else:
            up = m.policy(day, slots)
        loss = m.after_loss(up, day)
        for d in sorted({d for d, _ in up}):
            for (dd, p), v in up.items():
                if dd == d: running[d][p] = v
            post("/deployments/%s/scans" % d, {"day": day, "packages": [{"package": p, "version": v} for p, v in sorted(running[d].items())]}, "s")
            m.scan(d, dict(running[d]), day)
        out.append((day, slots, len(up), loss, len(m.exposures())))
    return out

for mode in ("svc", "policy"):
    t = trace(22, mode)
    print(mode, "total", sum(x[3] for x in t), "open_end", t[-1][4])
    print("  day slots ups loss open")
    for x in t[14:30]:
        print("  ", *x)
