"""Reviewer re-check of Builder's A-P5 policy-run totals (quarter_compare.py, 65e6b19).
Reuses Builder's world generator (scenario definition only) and reruns the POLICY trajectory with a
fresh oracle model that never touches the service: the policy plan is carried out in the model, the
running set is updated in the model, quarter loss = sum of oracle.after_loss. Also reruns the SERVICE
trajectory in-process with the same code path as quarter_compare.py for the chosen seeds, so both
numbers come from this session.
usage: python3 quarter_policy_indep.py FIRST LAST
"""
import importlib.util
import json
import os
import sys
import tempfile

ROOT = "/Users/Careese/reachwise-run/band-work/result"
REV = os.path.join(ROOT, "review/reviewer")
sys.path.insert(0, os.path.join(ROOT, "review/stage-1"))
import oracle  # noqa: E402  (review/stage-1/oracle.py, the same independent model as before)

spec = importlib.util.spec_from_file_location("qc", os.path.join(ROOT, "../checks/builder-diff/quarter_compare.py"))
qc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qc)


def policy_only(seed):
    reset, pk, init, days = qc.world(seed)
    m = oracle.Model(reset)
    for p in pk:
        for v in range(8):
            m.release(p, "1.%d.0" % v, 0)
    running = {d: dict(r) for d, r in init.items()}
    for d, r in running.items():
        m.scan(d, r, 0)
    aids = {}
    total = 0
    for day, ev in enumerate(days, start=1):
        for p, v in ev["releases"]:
            if v not in m.rel.get(p, ()):
                m.release(p, v, day)
        for a, p, rg, sev, lik in ev["advisories"]:
            m.advisory(a, p, rg, sev, lik, day)
        for a in ev["exploits"]:
            if a is not None:
                aid_s = "A%03d" % a
                if aid_s in m.adv and m.adv[aid_s]["xday"] is None:
                    m.exploit(aid_s, day)
        for d, c in ev["changes"]:
            m.change(d, day, crit=c)
        up = m.policy(day, ev["slots"])
        total += m.after_loss(up, day)
        touched = sorted({d for d, _ in up})
        for d in touched:
            for (dd, p), v in up.items():
                if dd == d:
                    running[d][p] = v
            m.scan(d, dict(running[d]), day)
    return total


if __name__ == "__main__":
    a, b = int(sys.argv[1]), int(sys.argv[2])
    tot_pol = tot_svc = 0
    for s in range(a, b):
        p = policy_only(s)
        sv, probs = qc.run(s, "svc")
        tot_pol += p
        tot_svc += sv
        print(f"seed {s} policy(indep)={p} svc(in-process)={sv} problems={len(probs)}", flush=True)
    print(f"TOTAL policy(indep)={tot_pol} svc(in-process)={tot_svc}")
