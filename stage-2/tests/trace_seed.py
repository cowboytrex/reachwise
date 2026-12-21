"""Per-day loss trace for one seed: plays the quarter day by day against this service and
records, per day, the true after-plan loss (sum of spec §11 weights over truly held pairs).
Usage: python tests/trace_seed.py SEED [--baseline]"""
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
from app.engine import Engine  # noqa: E402
import play_quarter as pq  # noqa: E402


def trace(seed, baseline):
    if baseline:
        pq.planner.make_plan = pq.baseline_plan
        import app.engine as eng
        eng.planner.make_plan = pq.baseline_plan
    data = tempfile.mkdtemp()
    appmain.Handler.engine = Engine(data)
    server = appmain.Server(("127.0.0.1", 0), appmain.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % server.server_address[1]
    http = sim.Http(base)
    world = sim.World(sim.make_quarter(seed), http)
    rows, total = [], 0
    while not world.finished():
        before = world.result.loss
        world.step()
        day_loss = world.result.loss - before
        total += day_loss
        rows.append((world.day - 1, day_loss, total))
    sim.audit(world)
    server.shutdown()
    print("seed", seed, "baseline" if baseline else "builder", "quarter_loss", total)
    for day, dl, cum in rows:
        print("day %3d loss %10d cum %12d" % (day, dl, cum))
    return total


if __name__ == "__main__":
    seed = int(next(a for a in sys.argv[1:] if not a.startswith("--")))
    trace(seed, "--baseline" in sys.argv)
