"""Seed trace for the v2.1 per-day rule (design/stage-2-contract-v2.md section 10).

For each planning day it records candidate (a) = planner's own plan and candidate (b) = E17
policy plan: each candidate's after-plan loss (planner._after_loss) and which exposures
(deployment, advisory) the candidate closes (held now, not held after its upgrades). It also
records which candidate make_plan chose.

Usage: python tests/trace_seed_candidates.py SEED
"""
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.environ.get("CHALLENGE_TEST_DIR", "/Users/Careese/reachwise-run/"
                "starfield-buildathon-2026/challenges/exposure/test"))
import world_1 as sim  # noqa: E402
from app import main as appmain  # noqa: E402
from app import planner  # noqa: E402
from app.engine import Engine  # noqa: E402
import play_quarter as pq  # noqa: E402

LOG = []


def _held_pairs(state, upgrades):
    """Set of (deployment_id, advisory_id) holding once `upgrades` is carried out."""
    new_pk = {(u["deployment_id"], u["ecosystem"], u["package"]): u["version"] for u in upgrades}
    pairs = set()
    for dep_id in state.dep_order:
        dep = state.deps[dep_id]
        for (eco, pkg), run_text in dep.packages.items():
            text = new_pk.get((dep_id, eco, pkg), run_text)
            for aid in state.cover(eco, pkg, text):
                pairs.add((dep_id, aid))
    return pairs


def _now_pairs(state):
    out = set()
    for dep_id in state.dep_order:
        for aid in state.exposures[dep_id]:
            out.add((dep_id, aid))
    return out


_orig_make_plan = planner.make_plan


def _traced_make_plan(state, day, slots):
    a = planner._plan_own(state, day, slots)
    b = planner._plan_policy(state, day, slots)
    now = _now_pairs(state)
    rec = {"day": day}
    for name, plan in (("a", a), ("b", b)):
        valid = planner._valid(state, day, slots, plan)
        loss = planner._after_loss(state, day, plan) if valid else None
        closed = sorted(now - _held_pairs(state, plan)) if valid else None
        rec[name] = {"valid": valid, "loss": loss, "closes": closed, "plan": plan}
    chosen = _orig_make_plan(state, day, slots)
    rec["chosen"] = "a" if chosen == rec["a"]["plan"] and rec["a"]["valid"] else "b"
    LOG.append(rec)
    return chosen


def trace(seed):
    planner.make_plan = _traced_make_plan
    import app.engine as eng
    eng.planner.make_plan = _traced_make_plan
    data = tempfile.mkdtemp()
    appmain.Handler.engine = Engine(data)
    server = appmain.Server(("127.0.0.1", 0), appmain.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    http = sim.Http(base)
    world = sim.World(sim.make_quarter(seed), http)
    while not world.finished():
        world.step()
    sim.audit(world)
    server.shutdown()
    print("seed", seed, "quarter_loss", world.result.loss)
    for r in LOG:
        a, b = r["a"], r["b"]
        print("day %3d chosen=%s a_loss=%s a_valid=%s a_closes=%s | b_loss=%s b_valid=%s b_closes=%s" % (
            r["day"], r["chosen"], a["loss"], a["valid"], a["closes"],
            b["loss"], b["valid"], b["closes"]))


if __name__ == "__main__":
    trace(int(sys.argv[1]))
