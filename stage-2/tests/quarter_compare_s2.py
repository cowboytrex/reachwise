"""Per-seed quarter loss: service planner vs E17 policy, one run each. Imports only play_quarter.
Usage: python tests/quarter_compare_s2.py [first last]   (default 0 29)"""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def loss(seed, baseline):
    cmd = [sys.executable, os.path.join(HERE, "play_quarter.py"), str(seed)]
    if baseline:
        cmd.append("--baseline")
    out = subprocess.run(cmd, capture_output=True, text=True)
    for line in out.stdout.splitlines():
        if line.startswith("seed"):
            return int(line.split()[3 + 1 - 1 + 0] if False else line.split()[4])
    return None


if __name__ == "__main__":
    a, b = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 29)
    worse = 0
    print("seed service e17 verdict")
    for s in range(a, b + 1):
        sv, e17 = loss(s, False), loss(s, True)
        v = "ERR" if sv is None or e17 is None else ("OK" if sv <= e17 else "WORSE")
        worse += v != "OK"
        print(s, sv, e17, v, flush=True)
    print("not-ok seeds:", worse)
