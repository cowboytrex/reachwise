"""Play a simulated quarter (official world_1.py, read-only) against this service in-process
and print the loss. Usage (with the challenge venv, which has httpx):

  python tests/play_quarter.py [seed ...] [--baseline]

--baseline swaps in the spec section 14 starting policy so the two losses can be compared.
"""
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
CHALLENGE = os.environ.get("CHALLENGE_TEST_DIR", "/Users/Careese/reachwise-run/"
                           "starfield-buildathon-2026/challenges/exposure/test")
sys.path.insert(0, CHALLENGE)

import world_1 as sim  # noqa: E402
from app import main as appmain, planner  # noqa: E402
from app.engine import Engine  # noqa: E402
from app import versions  # noqa: E402


def baseline_plan(state, day, slots):
    """Spec section 14 starting policy on the current state/versions API: in-window
    exposures, heaviest weight first; for each, the lowest newer released version (not yanked,
    per state.targets_after) outside the advisory's ranges (per state.cover); first per
    (deployment, package), stopping at `slots` upgrades."""
    wd = day % 7
    rows = []
    for dep_id in state.dep_order:
        dep = state.deps[dep_id]
        if wd not in dep.windows:
            continue
        for aid, e in state.exposures[dep_id].items():
            eco, pkg = e["ecosystem"], e["package"]
            run = versions.make(eco, e["version"])
            outs = [r for r in state.targets_after(eco, pkg, run)
                    if aid not in state.cover(eco, pkg, r.text)]
            if outs:
                rows.append((-state.weight(dep, aid, e, day), dep_id, aid, pkg, eco, outs[0].text))
    rows.sort(key=lambda r: r[:4])
    taken, out = set(), []
    for _, d, a, p, eco, v in rows:
        if len(out) >= slots:
            break
        if (d, p) not in taken:
            taken.add((d, p))
            out.append({"deployment_id": d, "package": p, "version": v})
    return out


def policy_plan(state, day, slots):
    # E17 policy plan = candidate (b) of section 7 rule 1, on the service state (not the stub above).
    return planner._plan_policy(state, day, slots)


def run(seed, baseline):
    if baseline:
        planner.make_plan = policy_plan
        import app.engine as eng
        eng.planner.make_plan = policy_plan
    data = tempfile.mkdtemp()
    appmain.Handler.engine = Engine(data)
    server = appmain.Server(("127.0.0.1", 0), appmain.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    http = sim.Http(base)
    world = sim.World(sim.make_quarter(seed), http)
    result = world.play()
    sim.audit(world)
    print("seed", seed, "baseline" if baseline else "builder", "loss", result.loss,
          "days", result.days, "calls", http.calls, "slowest %.3f" % http.slowest)
    server.shutdown()
    return result.loss


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for s in args or ["1"]:
        run(int(s), "--baseline" in sys.argv)
