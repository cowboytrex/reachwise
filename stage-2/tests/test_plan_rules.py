"""Seeded randomized check of plan rules 3 and 4 (stage-1 section 1) with the stage-2 slot model.
Each plan is checked against the state read back through the public state object, using the
version comparators directly (not the planner's own code)."""
import random
import sys
import os
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app import versions  # noqa: E402
from app.engine import Engine  # noqa: E402
from app.validate import in_ranges  # noqa: E402

ECOS = ["plain", "wren", "heron", "crane"]
TEXTS = {"plain": ["1.0.0", "1.1.0", "1.2.0", "2.0.0"],
         "wren": ["1.0.0", "1.1.0-rc.1", "1.1.0", "2.0.0+b1"],
         "heron": ["1.0", "1.1rc1", "1.1", "2.0", "1!0.5"],
         "crane": ["1.0", "1.0-1", "1.1~rc1", "1.1", "2.0-1"]}


def closes(eco, text, ranges):
    return not in_ranges(versions.make(eco, text), ranges)


class Rules(unittest.TestCase):
    def run_world(self, seed):
        rng = random.Random(seed)
        days = 25
        nd = 6
        teams = [{"team_id": "t1", "token": "tt1"}]
        deps = [{"deployment_id": "d%d" % i, "team_id": "t1", "criticality": rng.randint(1, 5),
                 "windows": sorted(rng.sample(range(7), rng.randint(2, 7)))} for i in range(nd)]
        reset = {"teams": teams, "deployments": deps, "feed_token": "f", "scanner_token": "s",
                 "ops_token": "o"}
        e = Engine(tempfile.mkdtemp(), fsync=False)
        n = [0]

        def call(method, path, tok, body):
            n[0] += 1
            return e.handle(method, path, {}, {"authorization": "Bearer " + tok,
                                              "idempotency-key": "k%d" % n[0]},
                            __import__("json").dumps(body).encode())

        e.handle("POST", "/_test/reset", {}, {}, __import__("json").dumps(reset).encode())
        pkgs = ["p%d" % i for i in range(3)]
        for eco in ECOS:
            for p in pkgs:
                for t in TEXTS[eco][:2]:
                    body = {"package": p, "version": t, "day": 0}
                    if eco != "plain":
                        body["ecosystem"] = eco
                    call("POST", "/releases", "f", body)
        running = {}
        for d in deps:
            pk = []
            for eco in ECOS:
                for p in pkgs:
                    if rng.random() < 0.5:
                        pk.append({"ecosystem": eco, "package": p,
                                   "version": rng.choice(TEXTS[eco][:2])})
            running[d["deployment_id"]] = pk
            call("POST", "/deployments/%s/scans" % d["deployment_id"], "s",
                 {"day": 0, "packages": [{k: v for k, v in x.items()} for x in pk]})
        aid = 0
        for day in range(1, days + 1):
            if rng.random() < 0.5:
                eco = rng.choice(ECOS)
                t = rng.choice(TEXTS[eco])
                body = {"package": rng.choice(pkgs), "version": t, "day": day}
                if eco != "plain":
                    body["ecosystem"] = eco
                call("POST", "/releases", "f", body)
            if rng.random() < 0.5:
                aid += 1
                eco = rng.choice(ECOS)
                texts = TEXTS[eco]
                i = rng.randrange(len(texts) - 1)
                rng_ = [{"introduced": None, "fixed": texts[i + 1]}] if rng.random() < 0.5 else \
                    [{"introduced": texts[i], "fixed": texts[i + 1]}]
                try:
                    stv = rng_[0]
                    if stv["introduced"] is not None:
                        assert versions.make(eco, stv["introduced"]) < versions.make(eco, stv["fixed"])
                except AssertionError:
                    rng_ = [{"introduced": None, "fixed": texts[i + 1]}]
                body = {"advisory_id": "A%d" % aid, "ecosystem": eco,
                        "package": rng.choice(pkgs), "ranges": rng_,
                        "severity": rng.randint(0, 100), "likelihood": 100, "day": day}
                call("POST", "/advisories", "f", body)
            if rng.random() < 0.2:
                call("POST", "/yanks", "f", {"ecosystem": rng.choice(ECOS),
                                              "package": rng.choice(pkgs),
                                              "version": rng.choice(TEXTS["plain"]),
                                              "day": day})
            if rng.random() < 0.2:
                d = rng.choice(deps)["deployment_id"]
                call("POST", "/freezes", "tt1", {"deployment_id": d, "from": day,
                                                 "until": day + rng.randint(0, 2), "day": day})
            slots = rng.randint(0, 6)
            st, b = call("POST", "/plans", "o", {"day": day, "slots": slots})
            self.assertEqual(st, 201)
            self.check(e, b["plan"], day, slots)
            # carry out the plan: scan every deployment that got upgrades
            ups = {}
            for u in b["plan"]["upgrades"]:
                ups.setdefault(u["deployment_id"], []).append(u)
            for d, us in ups.items():
                cur = {(x["ecosystem"], x["package"]): x["version"] for x in running[d]}
                for u in us:
                    cur[(u["ecosystem"], u["package"])] = u["version"]
                running[d] = [{"ecosystem": k[0], "package": k[1], "version": v}
                              for k, v in sorted(cur.items())]
                st, _ = call("POST", "/deployments/%s/scans" % d, "s",
                             {"day": day, "packages": running[d]})
                self.assertEqual(st, 200)
        return e

    def check(self, e, plan, day, slots):
        st = e.state
        ups = plan["upgrades"]
        groups, pairs, count = set(), set(), 0
        for u in ups:
            eco, pkg, d = u["ecosystem"], u["package"], u["deployment_id"]
            dep = st.deps[d]
            self.assertIn(day % 7, dep.windows)
            self.assertFalse(dep.frozen(day))
            self.assertNotIn((d, eco, pkg), pairs)
            pairs.add((d, eco, pkg))
            self.assertIn((eco, pkg), dep.packages)
            rec = st.find_release(eco, pkg, versions.make(eco, u["version"]))
            self.assertIsNotNone(rec)
            self.assertIsNone(rec.yank_day)
            self.assertLess(versions.make(eco, dep.packages[(eco, pkg)]), rec.ver)
            g = (eco, pkg, rec.text)
            if eco == "plain" or g not in groups:
                count += 1
            groups.add(g)
        self.assertLessEqual(count, slots)
        if count < slots:
            used = {(d, eco, pkg) for (d, eco, pkg) in pairs}
            for d in st.dep_order:
                dep = st.deps[d]
                if day % 7 not in dep.windows or dep.frozen(day):
                    continue
                for aid, ex in st.exposures[d].items():
                    key = (d, ex["ecosystem"], ex["package"])
                    if key in used:
                        continue
                    for r in st.targets_after(ex["ecosystem"], ex["package"],
                                              versions.make(ex["ecosystem"], ex["version"])):
                        if closes(ex["ecosystem"], r.text, st.advisories[aid][1]):
                            self.fail("rule 4: %s %s open and closable with %d<%d slots"
                                      % (d, aid, count, slots))

    def test_seeded_worlds(self):
        for seed in range(6):
            self.run_world(seed)


if __name__ == "__main__":
    unittest.main()
