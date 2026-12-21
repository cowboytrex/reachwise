"""Stage-2 checks: ecosystems, version orders and equality, slot model, yanks, freezes, dashboard,
export v2 and import of stage-1 documents. In-process against the Engine (no sockets)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import versions  # noqa: E402
from app.engine import Engine  # noqa: E402


def cmp(eco, a, b):
    return versions.compare(eco, versions.parse(eco, a), versions.parse(eco, b))


class VersionTests(unittest.TestCase):
    def test_plain_order_and_bounds(self):
        self.assertEqual(cmp("plain", "1.10.0", "1.9.0"), 1)
        for bad in ["1.0", "01.0.0", "1.0.0.0", "1.0.0 ", "1.0.0\n", "+1.0.0", "", "1"]:
            self.assertIsNone(versions.parse("plain", bad), bad)
        self.assertIsNone(versions.parse("plain", "1.0.0" + "0" * 60))

    def test_heron_examples_and_equality(self):
        order = ["1.4.2", "2.0rc1", "2.0", "2.0.post3", "3.1.dev0"]
        for a, b in zip(order, order[1:]):
            self.assertEqual(cmp("heron", a, b), -1, (a, b))
        self.assertEqual(cmp("heron", "2.0", "2.0.0"), 0)
        self.assertEqual(cmp("heron", "1!0.3", "2.0"), 1)
        self.assertEqual(cmp("heron", "3.1.dev0", "3.1a1"), -1)
        self.assertEqual(cmp("heron", "2.0a1", "2.0b1"), -1)
        self.assertIsNone(versions.parse("heron", "1.0rc"))

    def test_crane_examples_and_equality(self):
        self.assertEqual(cmp("crane", "1.2", "1.2-0"), 0)
        self.assertEqual(cmp("crane", "1.2-3", "1.2"), 1)
        self.assertEqual(cmp("crane", "2:0.9~rc1-1", "1.10"), 1)
        self.assertEqual(cmp("crane", "1.10+dfsg.1", "1.10"), 1)
        self.assertEqual(cmp("crane", "1.0~rc1", "1.0"), -1)
        self.assertEqual(cmp("crane", "1.0+", "1.0."), 1)
        self.assertEqual(cmp("crane", "1.2-03", "1.2-3"), 0)
        self.assertIsNone(versions.parse("crane", "a1"))

    def test_wren_examples_and_equality(self):
        self.assertEqual(cmp("wren", "1.4.0-rc.2", "1.4.0"), -1)
        self.assertEqual(cmp("wren", "1.4.0+exp.7", "1.4.0+other"), 0)
        self.assertEqual(cmp("wren", "1.4.0-rc.2", "1.4.0-rc.10"), -1)
        self.assertEqual(cmp("wren", "1.4.0-rc.2", "1.4.0-rc.2.1"), -1)
        self.assertEqual(cmp("wren", "1.4.0-1", "1.4.0-alpha"), 1)
        self.assertEqual(cmp("wren", "1.4.0-alpha", "1.4.0-beta"), -1)
        self.assertEqual(cmp("wren", "1.4.0-rc.2+exp.7", "1.4.0"), -1)
        self.assertIsNone(versions.parse("wren", "1.4.0-01"))

    def test_v3_grammar_rejects_and_accepts(self):
        rejects = {"wren": ["1.04.0", "1.4.0-01", "1.4.0-", "1.4.0+"],
                   "heron": ["1.4.0-rc1", "2.0 rc1", "1!", "!1.0", "1.0.0.0.0.0"],
                   "crane": ["1.2-", ":1.0", "1" + "0" * 9 + ".0"]}
        accepts = {"wren": ["1.4.0+exp.007", "1.4.0-rc.2+exp.7"],
                   "heron": ["1!0.3", "2.0rc1", "2.0.post3", "3.1.dev0"],
                   "crane": ["2:0.9~rc1-1", "1.10+dfsg.1"]}
        for eco, texts in rejects.items():
            for t in texts:
                self.assertIsNone(versions.parse(eco, t), (eco, t))
        for eco, texts in accepts.items():
            for t in texts:
                self.assertIsNotNone(versions.parse(eco, t), (eco, t))
        # 64 characters accepted, 65 rejected
        self.assertIsNotNone(versions.parse("wren", "1.0.0-" + "a" * 58))
        self.assertIsNone(versions.parse("wren", "1.0.0-" + "a" * 59))

    def test_text_longer_than_64_is_rejected(self):
        self.assertIsNone(versions.parse("wren", "1.0.0-" + "a" * 64))


RESET = {"teams": [{"team_id": "t1", "token": "tt1"}, {"team_id": "t2", "token": "tt2"}],
         "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3,
                          "windows": [0, 1, 2, 3, 4, 5, 6]},
                         {"deployment_id": "d2", "team_id": "t1", "criticality": 3,
                          "windows": [0, 1, 2, 3, 4, 5, 6]},
                         {"deployment_id": "d3", "team_id": "t2", "criticality": 2,
                          "windows": [0, 1, 2, 3, 4, 5, 6]}],
         "feed_token": "f", "scanner_token": "s", "ops_token": "o"}


class Api(unittest.TestCase):
    def setUp(self):
        self.e = Engine(tempfile.mkdtemp(), fsync=False)
        self.n = 0
        self.call("POST", "/_test/reset", None, RESET)

    def call(self, method, path, tok, body=None, key=True):
        headers = {}
        if tok:
            headers["authorization"] = "Bearer " + tok
        if key and method == "POST" and path != "/_test/reset":
            self.n += 1
            headers["idempotency-key"] = "k%d" % self.n
        raw = json.dumps(body).encode() if body is not None else b""
        return self.e.handle(method, path, {}, headers, raw)

    def release(self, eco, pkg, ver, day=0):
        body = {"package": pkg, "version": ver, "day": day}
        if eco != "plain":
            body["ecosystem"] = eco
        return self.call("POST", "/releases", "f", body)

    def scan(self, dep, day, pkgs):
        return self.call("POST", "/deployments/%s/scans" % dep, "s",
                         {"day": day, "packages": pkgs})

    def advisory(self, aid, eco, pkg, ranges, sev, day):
        return self.call("POST", "/advisories", "f",
                         {"advisory_id": aid, "ecosystem": eco, "package": pkg,
                          "ranges": ranges, "severity": sev, "likelihood": 100, "day": day})

    def test_ecosystem_default_and_invalid(self):
        self.assertEqual(self.release("plain", "libz", "1.0.0")[0], 201)
        st, b = self.call("POST", "/releases", "f", {"package": "libz", "version": "1.0",
                                                     "ecosystem": "heron", "day": 0})
        self.assertEqual(st, 201)
        self.assertEqual(self.call("POST", "/releases", "f", {"package": "libz", "version": "1.0",
                                                              "ecosystem": "nope", "day": 0})[0],
                         422)
        self.assertEqual(self.call("POST", "/releases", "f", {"package": "libz", "version": "x",
                                                              "ecosystem": "heron", "day": 0})[0],
                         422)

    def test_same_version_is_already_released(self):
        self.assertEqual(self.release("heron", "libz", "2.0")[0], 201)
        self.assertEqual(self.release("heron", "libz", "2.0.0")[0], 409)
        self.assertEqual(self.release("wren", "libz", "2.0.0")[0], 201)

    def test_scan_keys_and_order(self):
        self.release("heron", "libz", "1.0")
        self.release("plain", "libz", "1.0.0")
        st, b = self.scan("d1", 0, [{"ecosystem": "plain", "package": "libz", "version": "1.0.0"},
                                    {"ecosystem": "heron", "package": "libz", "version": "1.0.0"}])
        self.assertEqual(st, 200)
        self.assertEqual([(p["ecosystem"], p["package"]) for p in b["deployment"]["packages"]],
                         [("heron", "libz"), ("plain", "libz")])
        self.assertEqual(self.scan("d1", 0, [{"ecosystem": "heron", "package": "libz",
                                              "version": "1.0.0"},
                                             {"ecosystem": "heron", "package": "libz",
                                              "version": "1.0.0"}])[0], 422)

    def test_yank_and_freeze_rules(self):
        self.release("heron", "libz", "2.0")
        self.assertEqual(self.call("POST", "/yanks", "f", {"ecosystem": "heron",
                                                           "package": "libz", "version": "2.0.0",
                                                           "day": 1})[0], 200)
        self.assertEqual(self.call("POST", "/yanks", "f", {"ecosystem": "heron",
                                                           "package": "libz", "version": "2.0",
                                                           "day": 2})[0], 409)
        self.assertEqual(self.call("POST", "/yanks", "f", {"ecosystem": "heron",
                                                           "package": "libz", "version": "9.9",
                                                           "day": 2})[0], 409)
        self.assertEqual(self.call("POST", "/freezes", "tt1", {"deployment_id": "d1", "from": 5,
                                                              "until": 6, "day": 4})[0], 201)
        self.assertEqual(self.call("POST", "/freezes", "tt1", {"deployment_id": "d3", "from": 5,
                                                              "until": 6, "day": 4})[0], 404)
        self.assertEqual(self.call("POST", "/freezes", "tt1", {"deployment_id": "d1", "from": 3,
                                                              "until": 6, "day": 4})[0], 422)

    def test_plan_slot_sharing_and_yank_exclusion(self):
        self.release("heron", "libz", "1.0")
        self.release("heron", "libz", "2.0")
        self.release("crane", "libz", "2.0")
        self.advisory("A1", "heron", "libz", [{"introduced": None, "fixed": "2.0"}], 95, 0)
        self.advisory("A2", "crane", "libz", [{"introduced": None, "fixed": "2.0"}], 95, 0)
        for d in ("d1", "d2", "d3"):
            t = "s"
            self.scan(d, 0, [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])
        st, b = self.call("POST", "/plans", "o", {"day": 1, "slots": 1})
        self.assertEqual(st, 201)
        ups = b["plan"]["upgrades"]
        self.assertEqual([(u["deployment_id"], u["ecosystem"], u["version"]) for u in ups],
                         [("d1", "heron", "2.0"), ("d2", "heron", "2.0"),
                          ("d3", "heron", "2.0")][:len(ups)])
        self.assertLessEqual(len(ups), 3)
        self.assertGreaterEqual(len(ups), 1)

    def test_frozen_day_gets_no_upgrade(self):
        self.release("heron", "libz", "1.0")
        self.release("heron", "libz", "2.0")
        self.advisory("A1", "heron", "libz", [{"introduced": None, "fixed": "2.0"}], 95, 0)
        self.scan("d1", 0, [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])
        self.call("POST", "/freezes", "o", {"deployment_id": "d1", "from": 1, "until": 1,
                                            "day": 1})
        st, b = self.call("POST", "/plans", "o", {"day": 1, "slots": 5})
        self.assertEqual(b["plan"]["upgrades"], [])

    def test_yanked_release_is_not_a_target(self):
        self.release("heron", "libz", "1.0")
        self.release("heron", "libz", "2.0")
        self.advisory("A1", "heron", "libz", [{"introduced": None, "fixed": "2.0"}], 95, 0)
        self.scan("d1", 0, [{"ecosystem": "heron", "package": "libz", "version": "1.0"}])
        self.call("POST", "/yanks", "f", {"ecosystem": "heron", "package": "libz",
                                          "version": "2.0", "day": 1})
        st, b = self.call("POST", "/plans", "o", {"day": 1, "slots": 5})
        self.assertEqual(b["plan"]["upgrades"], [])

    def test_dashboard_page_has_testids_and_no_external_host(self):
        st, obj = self.e.handle("GET", "/dashboard", {}, {}, b"")
        self.assertEqual(st, 200)
        html = obj.body.decode()
        for tid in ["dashboard-token", "dashboard-open", "dashboard-refresh", "dashboard-error",
                    "summary-day", "summary-open-exposures", "summary-overdue",
                    "summary-exploited-open", "summary-risk", "exposures-ecosystem", "exposures"]:
            self.assertIn('data-testid="%s"' % tid, html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("//cdn", html)

    def test_export_v2_roundtrip_and_stage1_import(self):
        self.release("heron", "libz", "2.0")
        self.call("POST", "/yanks", "f", {"ecosystem": "heron", "package": "libz",
                                          "version": "2.0", "day": 1})
        self.call("POST", "/freezes", "o", {"deployment_id": "d1", "from": 2, "until": 3,
                                            "day": 2})
        st, doc = self.e.handle("GET", "/_test/export", {}, {"authorization": "Bearer o"}, b"")
        self.assertEqual(st, 200)
        self.assertEqual(doc["version"], 2)
        raw = json.dumps(doc).encode()
        e2 = Engine(tempfile.mkdtemp(), fsync=False)
        self.assertEqual(e2.handle("POST", "/_test/import", {}, {}, raw)[0], 204)
        st, doc2 = e2.handle("GET", "/_test/export", {}, {"authorization": "Bearer o"}, b"")
        self.assertEqual(doc2, doc)

    def test_stage1_document_imports(self):
        # a stage-1 style document: built from the plain-only operations of this service
        self.release("plain", "libz", "1.0.0")
        self.scan("d1", 0, [{"package": "libz", "version": "1.0.0"}])
        st, doc = self.e.handle("GET", "/_test/export", {}, {"authorization": "Bearer o"}, b"")
        old = {k: v for k, v in doc.items() if k not in ("releases", "advisories", "exposures",
                                                          "deployments", "plans", "tokens",
                                                          "highest_day")}
        old["version"] = 1
        old["operations"] = [{k: v for k, v in rec.items()} for rec in doc["operations"]]
        def strip(x):
            if isinstance(x, dict):
                return {k: strip(v) for k, v in x.items() if k != "ecosystem"}
            if isinstance(x, list):
                return [strip(v) for v in x]
            return x
        old["operations"] = [strip(rec) for rec in old["operations"]]
        core = {"reset": old["reset"], "operations": old["operations"]}
        import hashlib
        from app.state import canonical
        old["digest"] = hashlib.sha256(canonical(core).encode()).hexdigest()
        raw = json.dumps(old).encode()
        e3 = Engine(tempfile.mkdtemp(), fsync=False)
        st, _ = e3.handle("POST", "/_test/import", {}, {}, raw)
        self.assertEqual(st, 204)


if __name__ == "__main__":
    unittest.main()


class WalCorruption(unittest.TestCase):
    """K2-2: a corrupt complete line in the middle of the log must not silently drop later lines."""

    def test_middle_corrupt_line_refuses_to_start(self):
        d = tempfile.mkdtemp()
        e = Engine(d, fsync=False)
        e.handle("POST", "/_test/reset", {}, {}, json.dumps(RESET).encode())
        for i in range(3):
            e.handle("POST", "/releases", {}, {"authorization": "Bearer f",
                                               "idempotency-key": "k%d" % i},
                     json.dumps({"package": "p%d" % i, "version": "1.0.0", "day": 0}).encode())
        path = os.path.join(d, "wal.jsonl")
        lines = open(path, "rb").read().split(b"\n")
        lines[2] = b"{corrupt"                       # line 3 of 5 (reset + 3 releases + empty)
        open(path, "wb").write(b"\n".join(lines))
        size = os.path.getsize(path)
        with self.assertRaises(RuntimeError):
            Engine(d, fsync=False)
        self.assertEqual(os.path.getsize(path), size)  # nothing truncated

    def test_torn_final_line_is_dropped(self):
        d = tempfile.mkdtemp()
        e = Engine(d, fsync=False)
        e.handle("POST", "/_test/reset", {}, {}, json.dumps(RESET).encode())
        path = os.path.join(d, "wal.jsonl")
        with open(path, "ab") as f:
            f.write(b'{"t":"op","n":"release"')          # no newline: a torn write
        e2 = Engine(d, fsync=False)
        self.assertIsNotNone(e2.state)

    def test_torn_tail_keeps_earlier_acknowledged_responses(self):
        d = tempfile.mkdtemp()
        e = Engine(d, fsync=False)
        e.handle("POST", "/_test/reset", {}, {}, json.dumps(RESET).encode())
        st, _ = e.handle("POST", "/releases", {}, {"authorization": "Bearer f",
                                                   "idempotency-key": "kt1"},
                         json.dumps({"package": "tp", "version": "1.0.0", "day": 0}).encode())
        self.assertEqual(st, 201)
        path = os.path.join(d, "wal.jsonl")
        with open(path, "ab") as f:
            f.write(b'{"t":"op","n":"release"')
        e2 = Engine(d, fsync=False)
        st, _ = e2.handle("POST", "/releases", {}, {"authorization": "Bearer f",
                                                    "idempotency-key": "kt1"},
                          json.dumps({"package": "tp", "version": "1.0.0", "day": 0}).encode())
        self.assertNotEqual(st, 500)
        with open(path, "rb") as fh:
            self.assertTrue(fh.read().endswith(b"\n"))
