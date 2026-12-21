#!/usr/bin/env python3
"""Black-box verification of exposure stage 1. See REVIEW_PLAN.md.
usage: verify.py --base http://127.0.0.1:8080 [--restart-cmd CMD] [--only SUBSTR ...] [--skip SUBSTR ...]"""
import argparse
import sys
import urllib.parse

import lib

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8080")
ap.add_argument("--restart-cmd", default=None)
ap.add_argument("--only", nargs="*")
ap.add_argument("--skip", nargs="*")
a = ap.parse_args()
u = urllib.parse.urlparse(a.base)
lib.HOST, lib.PORT, lib.RESTART_CMD = u.hostname, u.port or 80, a.restart_cmd

import tests_a, tests_b, tests_c  # noqa: E402,F401  (register tests)

lib.wait_health(60)
res = lib.run(a.only, a.skip)
print()
print({k: len(v) for k, v in res.items()})
if lib.SLOW:
    print("LATENCY FAIL: requests >= 1s:", lib.SLOW[:10])
for k in ("FAIL", "WARN", "SKIP"):
    if res[k]:
        print(k, res[k])
sys.exit(1 if res["FAIL"] or lib.SLOW else 0)
