"""Black-box HTTP tests: boots the real server on an ephemeral port with a temp data dir."""
import http.client
import itertools
import json
import os
import random
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED, SCANNER, OPS = "feedtok", "scantok", "opstok"
RESET = {
    "teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
    "deployments": [
        {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]},
        {"deployment_id": "d2", "team_id": "t2", "criticality": 1, "windows": [1]},
        {"deployment_id": "d10", "team_id": "t1", "criticality": 5, "windows": [0, 1, 2, 3, 4, 5, 6]},
    ],
    "feed_token": FEED, "scanner_token": SCANNER, "ops_token": OPS,
}
counter = itertools.count()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Server:
    def __init__(self, data_dir):
        self.dir, self.port, self.proc = data_dir, free_port(), None

    def start(self):
        env = dict(os.environ, PORT=str(self.port), DATA_DIR=self.dir)
        self.stderr_path = os.path.join(self.dir, "stderr.log")
        self.proc = subprocess.Popen([sys.executable, "-m", "app.main"], cwd=ROOT, env=env,
                                     stderr=open(self.stderr_path, "wb"))
        for _ in range(200):
            try:
                if self.call("GET", "/health")[0] == 200:
                    return
            except OSError:
                time.sleep(0.05)
        self.proc.poll()
        raise RuntimeError("server did not start")

    def kill9(self):
        self.proc.send_signal(signal.SIGKILL)
        self.proc.wait()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait()

    def call(self, method, path, body=None, token=None, key="auto", raw=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = dict(headers or {})
        if token is not None:
            h["Authorization"] = "Bearer " + token
        if method == "POST" and key == "auto":
            key = "k%d" % next(counter)
        if key:
            h["Idempotency-Key"] = key
        data = raw if raw is not None else (None if body is None else json.dumps(body))
        if isinstance(data, str):
            data = data.encode()
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        text = r.read()
        conn.close()
        return r.status, (json.loads(text) if text else None)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = Server(self.tmp.name)
        self.s.start()
        self.reset()

    def tearDown(self):
        self.s.stop()
        self.tmp.cleanup()

    def reset(self, body=None):
        st, _ = self.s.call("POST", "/_test/reset", body or RESET, key=None)
        self.assertEqual(st, 204)

    def feed(self, path, body, **kw):
        return self.s.call("POST", path, body, token=kw.pop("token", FEED), **kw)

    def ops(self, path, body, **kw):
        return self.s.call("POST", path, body, token=kw.pop("token", OPS), **kw)

    def scan(self, dep, day, pkgs, **kw):
        return self.s.call("POST", "/deployments/%s/scans" % dep,
                           {"day": day, "packages": [{"package": p, "version": v}
                                                     for p, v in pkgs]},
                           token=SCANNER, **kw)

    def get(self, path, token=OPS):
        return self.s.call("GET", path, token=token)

    def release(self, pkg, ver, day=0):
        st, _ = self.feed("/releases", {"package": pkg, "version": ver, "day": day})
        self.assertEqual(st, 201)

    def advisory(self, aid, pkg, ranges, sev=75, like=100, day=0):
        return self.feed("/advisories", {"advisory_id": aid, "package": pkg, "ranges": ranges,
                                         "severity": sev, "likelihood": like, "day": day})

    def code(self, resp):
        return resp[1]["error"]["code"]


R = [{"introduced": "1.0.0", "fixed": "1.2.0"}]


class Basics(Base):
    def test_auth_order(self):
        self.assertEqual(self.s.call("GET", "/summary")[0], 401)
        self.assertEqual(self.s.call("GET", "/summary", token="nope")[0], 401)
        self.assertEqual(self.s.call("GET", "/summary", token=FEED)[0], 403)
        # token before role before path id before body
        st, b = self.s.call("POST", "/deployments/zzz/scans", {"bad": 1}, token=OPS)
        self.assertEqual((st, b["error"]["code"]), (403, "forbidden"))
        st, b = self.s.call("POST", "/deployments/zzz/scans", {"bad": 1}, token=SCANNER)
        self.assertEqual((st, b["error"]["code"]), (404, "not_found"))
        st, b = self.s.call("POST", "/deployments/d1/scans", {"bad": 1}, token=SCANNER)
        self.assertEqual((st, b["error"]["code"]), (422, "validation_failed"))

    def test_team_scoping(self):
        self.assertEqual(self.get("/deployments/d1", "tok-t1")[0], 200)
        self.assertEqual(self.get("/deployments/d2", "tok-t1")[0], 404)
        self.assertEqual(self.get("/exposures?deployment_id=d2", "tok-t1")[0], 404)
        self.assertEqual(self.get("/exposures?deployment_id=nope")[0], 404)
        self.assertEqual(self.get("/summary", "tok-t1")[0], 403)
        self.assertEqual(self.s.call("POST", "/plans", {"day": 0, "slots": 1},
                                     token="tok-t1")[0], 403)

    def test_release_and_advisory(self):
        st, b = self.feed("/releases", {"package": "libz", "version": "1.0.0", "day": 0})
        self.assertEqual((st, b), (201, {"release": {"package": "libz", "version": "1.0.0",
                                                     "day": 0}}))
        self.assertEqual(self.code(self.feed("/releases", {"package": "libz",
                                                           "version": "1.0.0", "day": 0})),
                         "already_released")
        for bad in ("01.0.0", "1.0", "1.0.0 ", "1.0.0\n", "1.2.3.4", "+1.0.0", "1.0.-1",
                    "1234567890.0.0", "", None, 1):
            st, _ = self.feed("/releases", {"package": "libz", "version": bad, "day": 0})
            self.assertEqual(st, 422, bad)
        for bad in ("Libz", "-a", "", "a" * 65, "a_b"):
            self.assertEqual(self.feed("/releases", {"package": bad, "version": "1.0.0",
                                                     "day": 0})[0], 422, bad)
        for day in (-1, 1.5, "1", True, None):
            self.assertEqual(self.feed("/releases", {"package": "p", "version": "1.0.0",
                                                     "day": day})[0], 422, day)
        self.assertEqual(self.feed("/releases", {"package": "p", "version": "1.0.0", "day": 0,
                                                 "x": 1})[0], 422)
        st, b = self.advisory("A1", "libz", R, 75, 120, 3)
        self.assertEqual(st, 201)
        self.assertEqual(b["advisory"], {"advisory_id": "A1", "package": "libz", "ranges": R,
                                         "severity": 75, "likelihood": 120,
                                         "published_day": 3, "exploited_day": None})
        self.assertEqual(self.code(self.advisory("A1", "libz", R)), "stale_time")
        self.assertEqual(self.code(self.advisory("A1", "libz", R, day=3)), "already_exists")
        for rg in ([], [{"introduced": "1.0.0", "fixed": "1.0.0"}],
                   [{"introduced": "2.0.0", "fixed": "1.0.0"}], [{"introduced": "1.0.0"}],
                   [{"introduced": "1.0.0", "fixed": None, "x": 1}], R * 11, "x"):
            self.assertEqual(self.advisory("A2", "libz", rg, day=3)[0], 422, rg)
        self.assertEqual(self.advisory("A2", "libz", [{"introduced": None, "fixed": None}],
                                       day=3)[0], 201)
        for sev, like in ((101, 1), (-1, 1), (1, 1001), (1, -1), (1.5, 1)):
            self.assertEqual(self.advisory("A3", "libz", R, sev, like, 3)[0], 422)
        st, b = self.feed("/advisories/A1/exploited", {"day": 9})
        self.assertEqual((st, b["advisory"]["exploited_day"]), (200, 9))
        self.assertEqual(self.code(self.feed("/advisories/A1/exploited", {"day": 9})),
                         "already_exploited")
        self.assertEqual(self.feed("/advisories/NOPE/exploited", {"day": 9})[0], 404)
        self.assertEqual(self.get("/advisories/A1")[1]["advisory"]["exploited_day"], 9)
        self.assertEqual(self.get("/advisories/NOPE")[0], 404)
        self.assertEqual(self.get("/advisories/A1", FEED)[0], 403)

    def test_scan_exposure_lifecycle(self):
        for v in ("1.0.0", "1.1.0", "1.2.0"):
            self.release("libz", v)
        self.assertEqual(self.advisory("A1", "libz", R, 75, 100, 0)[0], 201)
        st, b = self.scan("d1", 4, [("libz", "1.0.0")])
        self.assertEqual(st, 200)
        self.assertEqual(b["deployment"], {"deployment_id": "d1", "team_id": "t1",
                                           "criticality": 3, "windows": [0, 3],
                                           "packages": [{"package": "libz", "version": "1.0.0"}],
                                           "last_scan_day": 4})
        st, b = self.get("/exposures")
        self.assertEqual(b["exposures"], [{"deployment_id": "d1", "advisory_id": "A1",
                                           "package": "libz", "version": "1.0.0",
                                           "opened_day": 4, "fix_by": 34, "exploited": False,
                                           "overdue": False}])
        # still inside the range at another version: same exposure, version refreshed
        self.scan("d1", 5, [("libz", "1.1.0")])
        e = self.get("/exposures")[1]["exposures"][0]
        self.assertEqual((e["version"], e["opened_day"], e["fix_by"]), ("1.1.0", 4, 34))
        self.scan("d1", 6, [("libz", "1.2.0")])
        self.assertEqual(self.get("/exposures")[1]["exposures"], [])
        # exposure that holds again is a new one
        self.scan("d1", 40, [("libz", "1.0.0")])
        e = self.get("/exposures")[1]["exposures"][0]
        self.assertEqual((e["opened_day"], e["fix_by"]), (40, 70))
        # scan errors
        self.assertEqual(self.code(self.scan("d1", 41, [("libz", "9.9.9")])), "unknown_release")
        self.assertEqual(self.scan("d1", 41, [("libz", "1.0.0"), ("libz", "1.1.0")])[0], 422)
        self.assertEqual(self.get("/deployments/d1")[1]["deployment"]["last_scan_day"], 40)
        st, b = self.scan("d1", 41, [])
        self.assertEqual(b["deployment"]["packages"], [])
        self.assertEqual(self.get("/exposures")[1]["exposures"], [])

    def test_publish_opens_exposure_and_overdue_weights(self):
        self.release("libz", "1.0.0")
        self.release("libz", "1.2.0")
        self.scan("d1", 0, [("libz", "1.0.0")])
        self.advisory("A1", "libz", R, 90, 100, 2)
        e = self.get("/exposures")[1]["exposures"][0]
        self.assertEqual((e["opened_day"], e["fix_by"]), (2, 9))
        self.assertEqual(self.get("/summary")[1], {"day": 2, "open_exposures": 1, "overdue": 0,
                                                   "exploited_open": 0, "risk": 3 * 90})
        self.feed("/advisories/A1/exploited", {"day": 9})
        self.assertEqual(self.get("/summary")[1]["risk"], 3 * 90 * 10)
        self.ops("/deployments/d1/changes", {"day": 10, "criticality": 5})
        s = self.get("/summary")[1]
        self.assertEqual(s, {"day": 10, "open_exposures": 1, "overdue": 1, "exploited_open": 1,
                             "risk": 5 * 90 * 10 * 5})
        self.assertEqual(self.get("/exposures")[1]["exposures"][0]["fix_by"], 9)

    def test_changes(self):
        for body in ({"day": 1}, {"day": 1, "criticality": 0}, {"day": 1, "windows": []},
                     {"day": 1, "windows": [1, 1]}, {"day": 1, "windows": [7]},
                     {"day": 1, "criticality": 2, "x": 1}):
            self.assertEqual(self.ops("/deployments/d1/changes", body)[0], 422, body)
        st, b = self.ops("/deployments/d1/changes", {"day": 5, "windows": [4, 2]})
        self.assertEqual((st, b["deployment"]["windows"], b["deployment"]["criticality"]),
                         (200, [4, 2], 3))
        self.assertEqual(self.ops("/deployments/d1/changes", {"day": 4, "criticality": 1})[0],
                         409)

    def test_stale_time_only_rises_on_success(self):
        self.assertEqual(self.feed("/releases", {"package": "p", "version": "1.0.0",
                                                 "day": 50})[0], 201)
        # a refusal with a higher day does not raise the highest accepted day
        self.assertEqual(self.code(self.feed("/releases", {"package": "p", "version": "1.0.0",
                                                           "day": 99})), "already_released")
        self.assertEqual(self.feed("/releases", {"package": "p", "version": "1.0.1",
                                                 "day": 50})[0], 201)
        self.assertEqual(self.code(self.feed("/releases", {"package": "p", "version": "1.0.2",
                                                           "day": 49})), "stale_time")
        self.assertEqual(self.get("/summary")[1]["day"], 50)
        self.assertEqual(self.feed("/releases", {"package": "p", "version": "1.0.2",
                                                 "day": 10 ** 30})[0], 201)
        self.assertEqual(self.get("/summary")[1]["day"], 10 ** 30)

    def test_tokens(self):
        st, b = self.ops("/tokens", {"team_id": "t1", "token": "new-t1", "day": 12})
        self.assertEqual((st, b), (200, {"token": {"team_id": "t1", "day": 12}}))
        self.assertEqual(self.get("/deployments/d1", "tok-t1")[0], 401)
        self.assertEqual(self.get("/deployments/d1", "new-t1")[0], 200)
        st, b = self.ops("/tokens", {"role": "feed", "token": "new-feed", "day": 12})
        self.assertEqual((st, b), (200, {"token": {"role": "feed", "day": 12}}))
        self.assertEqual(self.feed("/releases", {"package": "p", "version": "1.0.0",
                                                 "day": 12})[0], 401)
        self.assertEqual(self.feed("/releases", {"package": "p", "version": "1.0.0", "day": 12},
                                   token="new-feed")[0], 201)
        for taken in ("tok-t1", "new-t1", FEED, "new-feed", OPS, "tok-t2"):
            self.assertEqual(self.code(self.ops("/tokens", {"team_id": "t2", "token": taken,
                                                            "day": 12})), "token_taken")
        self.assertEqual(self.code(self.ops("/tokens", {"team_id": "zz", "token": "x1",
                                                        "day": 12})), "not_found")
        for bad in ({"token": "x", "day": 1}, {"role": "feed", "team_id": "t1", "token": "x",
                                               "day": 1},
                    {"role": "ops", "token": "x", "day": 1}, {"feed": True, "token": "x",
                                                              "day": 1},
                    {"role": "feed", "token": "", "day": 1},
                    {"role": "feed", "token": "x", "day": 1, "extra": 1}):
            self.assertEqual(self.ops("/tokens", bad)[0], 422, bad)

    def test_idempotency(self):
        body = {"package": "libz", "version": "1.0.0", "day": 5}
        first = self.feed("/releases", body, key="K1")
        self.assertEqual(first[0], 201)
        self.assertEqual(self.feed("/releases", body, key="K1"), first)
        # the repeat is recognised before stale_time, after the highest day rose
        self.feed("/releases", {"package": "p", "version": "1.0.0", "day": 9})
        self.assertEqual(self.feed("/releases", body, key="K1"), first)
        self.assertEqual(self.code(self.feed("/releases", {**body, "version": "1.0.1"},
                                             key="K1")), "idempotency_key_reuse")
        self.assertEqual(self.code(self.feed("/advisories", {"advisory_id": "Z", "package": "p", "ranges": R,
                                                       "severity": 1, "likelihood": 1, "day": 9}, key="K1")),
                         "idempotency_key_reuse")
        # refusals are replayed too
        refused = self.feed("/releases", {"package": "q", "version": "1.0.0", "day": 1},
                            key="K2")
        self.assertEqual(self.code(refused), "stale_time")
        self.assertEqual(self.feed("/releases", {"package": "q", "version": "1.0.0", "day": 1},
                                   key="K2"), refused)
        # scoped to the caller, not the token
        self.assertEqual(self.ops("/plans", {"day": 9, "slots": 1}, key="K1")[0], 201)
        self.ops("/tokens", {"role": "feed", "token": "feed2", "day": 9}, key="K9")
        self.assertEqual(self.feed("/releases", body, key="K1", token="feed2"), first)
        for k in (None, "", "k" * 201):
            self.assertEqual(self.feed("/releases", {"package": "z", "version": "1.0.0",
                                                     "day": 9}, key=k, token="feed2")[0], 422)
        self.assertEqual(self.feed("/releases", {"package": "z", "version": "1.0.0", "day": 9},
                                   key="k" * 200, token="feed2")[0], 201)

    def test_malformed_json_and_duplicate_keys(self):
        self.assertEqual(self.feed("/releases", None, raw="{nope")[0], 422)
        self.assertEqual(self.feed("/releases", None, raw="[]")[0], 422)
        self.assertEqual(self.feed("/releases", None, raw="")[0], 422)
        self.assertEqual(self.feed("/releases", None,
                                   raw='{"package":"p","package":"q","version":"1.0.0","day":0}'
                                   )[0], 422)

    def test_exposure_paging(self):
        self.release("a", "1.0.0")
        self.release("a", "2.0.0")
        for n in ("A10", "A2", "A1", "B", "a-lower"):
            self.advisory(n, "a", [{"introduced": None, "fixed": "2.0.0"}], 50)
        for d in ("d1", "d10", "d2"):
            self.scan(d, 0, [("a", "1.0.0")])
        full = self.get("/exposures?limit=500")[1]
        keys = [(e["deployment_id"], e["advisory_id"]) for e in full["exposures"]]
        self.assertEqual(len(keys), 15)
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(keys[0], ("d1", "A1"))
        seen, after, pages = [], None, 0
        while True:
            q = "/exposures?limit=4" + ("&after=" + after if after else "")
            body = self.get(q)[1]
            pages += 1
            seen += [(e["deployment_id"], e["advisory_id"]) for e in body["exposures"]]
            if not body["has_more"]:
                break
            last = body["exposures"][-1]
            after = last["deployment_id"] + "/" + last["advisory_id"]
        self.assertEqual((seen, pages), (keys, 4))
        self.assertEqual(self.get("/exposures?limit=5&after=d10/zzz")[1]["exposures"][0]
                         ["deployment_id"], "d2")
        exact = self.get("/exposures?limit=15")[1]
        self.assertEqual((len(exact["exposures"]), exact["has_more"]), (15, False))
        for q in ("limit=0", "limit=501", "limit=abc", "limit=1.5", "limit=", "limit=-1",
                  "after=d1", "after=d1/A/B", "after=/A1", "after=d1/", "after=d%201/A1"):
            self.assertEqual(self.get("/exposures?" + q)[0], 422, q)
        # team scoping
        t1 = self.get("/exposures", "tok-t1")[1]["exposures"]
        self.assertEqual({e["deployment_id"] for e in t1}, {"d1", "d10"})
        self.assertEqual(self.get("/exposures?deployment_id=d1", "tok-t1")[0], 200)

    def test_plan_basics(self):
        for v in ("1.0.0", "1.2.0", "1.3.0"):
            self.release("libz", v)
        self.advisory("A1", "libz", R)
        self.scan("d1", 0, [("libz", "1.0.0")])
        self.scan("d2", 0, [("libz", "1.0.0")])
        self.scan("d10", 0, [("libz", "1.0.0")])
        st, b = self.ops("/plans", {"day": 7, "slots": 5})
        self.assertEqual(st, 201)
        self.assertEqual(sorted(u["deployment_id"] for u in b["plan"]["upgrades"]),
                         ["d1", "d10"])          # d2 has window 1 only; day 7 % 7 == 0
        self.assertTrue(all(u["version"] == "1.3.0" for u in b["plan"]["upgrades"]))
        self.assertEqual(self.code(self.ops("/plans", {"day": 7, "slots": 1})),
                         "already_planned")
        self.assertEqual(self.get("/deployments/d1")[1]["deployment"]["packages"],
                         [{"package": "libz", "version": "1.0.0"}])
        self.assertEqual(self.ops("/plans", {"day": 8, "slots": 0})[1]["plan"]["upgrades"], [])
        for slots in (-1, 1001, 1.0, "1", None):
            self.assertEqual(self.ops("/plans", {"day": 9, "slots": slots})[0], 422)
        self.assertEqual(self.code(self.ops("/plans", {"day": 1, "slots": 1})), "stale_time")

    def test_plan_prefers_big_closers_and_avoids_new_exposure(self):
        for v in ("1.0.0", "1.1.0", "1.2.0", "2.0.0"):
            self.release("p", v)
        # 1.1.0 would close A1 but sits in A2; 1.2.0 closes both
        self.advisory("A1", "p", [{"introduced": "1.0.0", "fixed": "1.1.0"}], 40)
        self.advisory("A2", "p", [{"introduced": "1.1.0", "fixed": "1.2.0"}], 40)
        self.scan("d1", 0, [("p", "1.0.0")])
        up = self.ops("/plans", {"day": 0, "slots": 1})[1]["plan"]["upgrades"]
        self.assertEqual(up, [{"deployment_id": "d1", "package": "p", "version": "2.0.0"}])

    def test_property_rules_3_and_4(self):
        rng = random.Random(7)
        pkgs = ["pa", "pb", "pc"]
        vers = ["1.0.0", "1.1.0", "1.2.0", "1.10.0", "2.0.0"]
        key = lambda v: tuple(map(int, v.split(".")))
        rel = {p: [] for p in pkgs}
        for p in pkgs:
            for v in vers:
                if rng.random() < 0.85:
                    self.release(p, v)
                    rel[p].append(v)
        advs = {}
        for i in range(8):
            lo = rng.choice([None] + vers[:3])
            hi = rng.choice([None] + vers[1:])
            if lo and hi and key(lo) >= key(hi):
                lo = None
            ranges = [{"introduced": lo, "fixed": hi}]
            self.advisory("A%d" % i, rng.choice(pkgs), ranges, rng.randint(0, 100),
                          rng.randint(0, 1000))
            advs["A%d" % i] = ranges
        for d in ("d1", "d2", "d10"):
            run = [(p, rng.choice(rel[p])) for p in pkgs if rel[p]]
            self.assertEqual(self.scan(d, 0, run)[0], 200)
        for day, slots in ((0, 1), (1, 2), (2, 10), (3, 0), (4, 100)):
            exp_before = self.get("/exposures?limit=500")[1]["exposures"]
            plan = self.ops("/plans", {"day": day, "slots": slots})[1]["plan"]
            ups = plan["upgrades"]
            self.assertLessEqual(len(ups), slots)
            self.assertEqual(len({(u["deployment_id"], u["package"]) for u in ups}), len(ups))
            deps = {d: self.get("/deployments/" + d)[1]["deployment"] for d in ("d1", "d2", "d10")}
            for u in ups:
                dep = deps[u["deployment_id"]]
                self.assertIn(day % 7, dep["windows"])
                run = {x["package"]: x["version"] for x in dep["packages"]}
                self.assertIn(u["package"], run)
                self.assertGreater(key(u["version"]), key(run[u["package"]]))
                self.assertIn(u["version"], rel[u["package"]])
            if len(ups) < slots:
                taken = {(u["deployment_id"], u["package"]) for u in ups}
                for e in exp_before:
                    dep = deps[e["deployment_id"]]
                    if day % 7 not in dep["windows"] or (e["deployment_id"], e["package"]) in taken:
                        continue
                    for v in rel[e["package"]]:
                        if key(v) > key(e["version"]) and not self._inside(v, advs[e["advisory_id"]]):
                            self.fail("slot left empty while %s would close %s" %
                                      (v, e["advisory_id"]))

    @staticmethod
    def _inside(v, ranges):
        t = tuple(map(int, v.split(".")))
        f = lambda s: tuple(map(int, s.split(".")))
        return any((r["introduced"] is None or t >= f(r["introduced"])) and
                   (r["fixed"] is None or t < f(r["fixed"])) for r in ranges)


class Reset(Base):
    def test_invalid_reset_changes_nothing(self):
        self.release("libz", "1.0.0")
        bad = [{}, {**RESET, "extra": 1}, {**RESET, "ops_token": FEED},
               {**RESET, "teams": [{"team_id": "t1", "token": "a"},
                                   {"team_id": "t1", "token": "b"}]},
               {**RESET, "deployments": [{"deployment_id": "d", "team_id": "nope",
                                          "criticality": 3, "windows": [0]}]},
               {**RESET, "deployments": [{"deployment_id": "d", "team_id": "t1",
                                          "criticality": 6, "windows": [0]}]},
               {**RESET, "deployments": [{"deployment_id": "d", "team_id": "t1",
                                          "criticality": 3, "windows": []}]},
               {**RESET, "deployments": [{"deployment_id": "d", "team_id": "t1",
                                          "criticality": 3, "windows": [1, 1]}]},
               {**RESET, "feed_token": ""}]
        for body in bad:
            self.assertEqual(self.s.call("POST", "/_test/reset", body, key=None)[0], 422)
        self.assertEqual(self.feed("/releases", {"package": "libz", "version": "1.0.0",
                                                 "day": 0})[0], 409)
        self.reset()
        self.assertEqual(self.feed("/releases", {"package": "libz", "version": "1.0.0",
                                                 "day": 0})[0], 201)
        self.assertEqual(self.get("/summary")[1], {"day": 0, "open_exposures": 0, "overdue": 0,
                                                   "exploited_open": 0, "risk": 0})


class Durability(Base):
    def populate(self):
        for v in ("1.0.0", "1.2.0"):
            self.release("libz", v, 1)
        self.advisory("A1", "libz", R, 75, 120, 3)
        self.scan("d1", 4, [("libz", "1.0.0")])
        self.feed("/advisories/A1/exploited", {"day": 9}, key="EX")
        self.ops("/tokens", {"team_id": "t1", "token": "rot", "day": 10}, key="TK")
        self.plan = self.ops("/plans", {"day": 12, "slots": 3}, key="PL")

    def snapshot(self):
        return [self.get(p) for p in ("/summary", "/exposures", "/deployments/d1",
                                      "/advisories/A1")] + [self.get("/deployments/d1", "rot")]

    def test_kill9_restart(self):
        self.populate()
        before = self.snapshot()
        self.s.kill9()
        self.s.start()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.get("/deployments/d1", "tok-t1")[0], 401)
        self.assertEqual(self.ops("/plans", {"day": 12, "slots": 3}, key="PL"), self.plan)
        self.assertEqual(self.code(self.ops("/plans", {"day": 13, "slots": 3}, key="PL")),
                         "idempotency_key_reuse")
        self.assertEqual(self.code(self.ops("/tokens", {"team_id": "t1", "token": "tok-t1",
                                                        "day": 13})), "token_taken")
        self.assertEqual(self.code(self.feed("/releases", {"package": "libz",
                                                           "version": "1.2.0", "day": 20})),
                         "already_released")

    def test_torn_final_line_is_dropped(self):
        self.populate()
        before = self.snapshot()
        self.s.kill9()
        with open(os.path.join(self.tmp.name, "wal.jsonl"), "ab") as f:
            f.write(b'{"t":"op","n":"rel')
        self.s.start()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.feed("/releases", {"package": "q", "version": "1.0.0",
                                                 "day": 20})[0], 201)

    def test_corrupt_middle_line_is_not_truncated(self):
        self.populate()
        self.s.kill9()
        path = os.path.join(self.tmp.name, "wal.jsonl")
        with open(path, "rb") as f:
            lines = f.read().split(b"\n")
        size_before = os.path.getsize(path)
        lines.insert(1, b'{"t":"op","n":"rel')  # a complete, corrupt line in the middle
        with open(path, "wb") as f:
            f.write(b"\n".join(lines))
        size_mid = os.path.getsize(path)
        self.assertGreater(size_mid, size_before)
        with open(path, "rb") as f:
            bytes_mid = f.read()
        self.s.proc = None
        try:
            self.s.start()
            started = True
        except RuntimeError as e:
            started = False
        # the process must exit non-zero and name the corrupt line on stderr
        rc = self.s.proc.wait(timeout=5)
        self.assertNotEqual(rc, 0)
        with open(self.s.stderr_path, "rb") as f:
            self.assertIn(b"line 2", f.read())
        self.assertFalse(started)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), bytes_mid)
        self.assertEqual(os.path.getsize(path), size_mid)

    def test_export_import_round_trip(self):
        self.populate()
        st, doc = self.s.call("GET", "/_test/export", key=None)
        self.assertEqual(st, 200)
        before = self.snapshot()
        self.reset()
        self.assertEqual(self.get("/exposures")[1]["exposures"], [])
        self.assertEqual(self.s.call("POST", "/_test/import", doc, key=None)[0], 204)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.s.call("GET", "/_test/export", key=None)[1], doc)
        self.assertEqual(self.ops("/plans", {"day": 12, "slots": 3}, key="PL"), self.plan)
        # a restart after an import still has it
        self.s.kill9()
        self.s.start()
        self.assertEqual(self.snapshot(), before)

    def test_foreign_documents_rejected(self):
        self.populate()
        before = self.snapshot()
        _, doc = self.s.call("GET", "/_test/export", key=None)
        tampered = json.loads(json.dumps(doc))
        tampered["operations"][0]["b"]["day"] = 7
        for bad in ({}, [], RESET, {"format": "x"}, tampered,
                    {**doc, "highest_day": 99}, {k: v for k, v in doc.items() if k != "reset"}):
            self.assertEqual(self.s.call("POST", "/_test/import", bad, key=None)[0], 422)
        self.assertEqual(self.s.call("POST", "/_test/import", None, raw="garbage", key=None)[0],
                         422)
        self.assertEqual(self.snapshot(), before)


class Concurrency(Base):
    def test_50_parallel(self):
        self.release("libz", "1.0.0")
        slow = []

        def one(i):
            t = time.time()
            r = self.feed("/releases", {"package": "p%d" % (i % 25), "version": "1.0.0",
                                        "day": 1}, key="same-%d" % (i % 25))
            slow.append(time.time() - t)
            return r

        with ThreadPoolExecutor(50) as pool:
            out = list(pool.map(one, range(100)))
        self.assertTrue(all(r[0] == 201 for r in out))      # repeats return the first answer
        self.assertLess(max(slow), 1.0)
        self.assertEqual(self.get("/summary")[0], 200)


if __name__ == "__main__":
    unittest.main()
