"""Behaviour tests: scans, exposures, changes, summary, plans, idempotency."""
from lib import *  # noqa


@test()
def scan_behaviour():
    reset()
    for p, v in (("libz", "1.0.0"), ("libz", "1.2.0"), ("aaa", "1.0.0"), ("mm", "3.0.0")):
        good(release(p, v, 0), 201)
    d = good(get("ops", "/deployments/d1"))["deployment"]
    eq(d, {"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3],
           "packages": [], "last_scan_day": None})
    b = good(scan("d1", [("mm", "3.0.0"), ("libz", "1.0.0"), ("aaa", "1.0.0")], 4))
    eq([p["package"] for p in b["deployment"]["packages"]], ["aaa", "libz", "mm"])
    eq(b["deployment"]["last_scan_day"], 4)
    eq(good(get("t1", "/deployments/d1")), b)
    # replace, not merge
    b = good(scan("d1", [("libz", "1.2.0")], 5))
    eq(b["deployment"]["packages"], [{"package": "libz", "version": "1.2.0"}])
    # empty means runs nothing, still a scan
    b = good(scan("d1", [], 6))
    eq((b["deployment"]["packages"], b["deployment"]["last_scan_day"]), ([], 6))
    # duplicates (even with different versions) are 422
    err(scan("d1", [("libz", "1.0.0"), ("libz", "1.2.0")], 7), 422, "validation_failed")
    err(scan("d1", [("libz", "1.0.0"), ("libz", "1.0.0")], 7), 422, "validation_failed")
    # unknown release is 409 and nothing changes (atomic), package known but version not
    good(scan("d1", [("libz", "1.0.0")], 7))
    err(scan("d1", [("aaa", "1.0.0"), ("libz", "1.1.0")], 8), 409, "unknown_release")
    err(scan("d1", [("nope", "1.0.0")], 8), 409, "unknown_release")
    d = good(get("ops", "/deployments/d1"))["deployment"]
    eq((d["packages"], d["last_scan_day"]), ([{"package": "libz", "version": "1.0.0"}], 7))
    err(scan("nope", [], 8), 404, "not_found")
    # a scan of one deployment does not touch another
    eq(good(get("ops", "/deployments/d2"))["deployment"]["packages"], [])


@test()
def exposure_open_close_reopen():
    reset()
    libz(day=4, sev=75)
    e = all_exposures()
    eq(e, [{"deployment_id": "d1", "advisory_id": "A1", "package": "libz", "version": "1.0.0",
            "opened_day": 4, "fix_by": 34, "exploited": False, "overdue": False}])
    # same version rescanned later: same exposure, same opened_day
    good(scan("d1", [("libz", "1.0.0")], 10))
    eq(all_exposures()[0]["opened_day"], 4)
    # moving to another version inside range: same exposure, new version, same dates
    good(release("libz", "1.1.0", 11), 201)
    good(scan("d1", [("libz", "1.1.0")], 12))
    e = all_exposures()
    eq((e[0]["version"], e[0]["opened_day"], e[0]["fix_by"]), ("1.1.0", 4, 34))
    # close
    good(scan("d1", [("libz", "1.2.0")], 13))
    eq(all_exposures(), [])
    # reopen: a NEW exposure
    good(scan("d1", [("libz", "1.0.0")], 20))
    e = all_exposures()
    eq((e[0]["opened_day"], e[0]["fix_by"]), (20, 50))
    # empty scan closes
    good(scan("d1", [], 21))
    eq(all_exposures(), [])


@test()
def exposure_open_by_publication():
    reset()
    good(release("libz", "1.0.0", 0), 201)
    good(scan("d1", [("libz", "1.0.0")], 2))
    good(scan("d3", [("libz", "1.0.0")], 3))
    good(advisory("A1", "libz", [rng("1.0.0", "1.2.0")], 95, 1, 9), 201)
    e = all_exposures()
    eq([(x["deployment_id"], x["opened_day"], x["fix_by"]) for x in e], [("d1", 9, 16), ("d3", 9, 16)])
    # advisory for a package nobody runs / out of range: no exposure
    good(advisory("A2", "libz", [rng("2.0.0", None)], 95, 1, 9), 201)
    good(advisory("A3", "nolib", [rng()], 95, 1, 9), 201)
    eq(len(all_exposures()), 2)
    # a release alone never makes a deployment run something
    good(release("nolib", "1.0.0", 10), 201)
    eq(len(all_exposures()), 2)
    good(scan("d2", [], 10))
    eq(len(all_exposures()), 2)


@test()
def exposure_fix_by_buckets():
    reset()
    good(release("p", "1.0.0", 0), 201)
    for i, (sev, days) in enumerate([(100, 7), (90, 7), (89, 30), (70, 30), (69, 90), (40, 90),
                                     (39, 180), (0, 180)]):
        good(advisory(f"S{i}", "p", [rng()], sev, 1, 5), 201)
    good(scan("d1", [("p", "1.0.0")], 5))
    got = {e["advisory_id"]: e["fix_by"] for e in all_exposures()}
    eq(got, {f"S{i}": 5 + d for i, d in enumerate([7, 7, 30, 30, 90, 90, 180, 180])})


@test()
def range_semantics():
    reset()
    vers = ["0.0.0", "0.9.0", "1.0.0", "1.1.0", "1.9.0", "1.10.0", "2.0.0", "3.0.0", "4.0.0"]
    for v in vers:
        good(release("p", v, 0), 201)
    adv = {"AN": [rng(None, None)],
           "AI": [rng("1.0.0", None)],
           "AF": [rng(None, "1.9.0")],
           "AB": [rng("1.0.0", "1.10.0")],
           "AM": [rng("0.9.0", "1.0.0"), rng("2.0.0", "3.0.0")]}   # gap between
    for k, v in adv.items():
        good(advisory(k, "p", v, 50, 1, 0), 201)
    expect = {}
    for v in vers:
        good(scan("d1", [("p", v)], 0))
        expect[v] = sorted(x["advisory_id"] for x in all_exposures())
    eq(expect["0.0.0"], ["AF", "AN"])
    eq(expect["0.9.0"], ["AF", "AM", "AN"])
    eq(expect["1.0.0"], ["AB", "AF", "AI", "AN"])          # introduced inclusive, 0.9-1.0 fixed exclusive
    eq(expect["1.9.0"], ["AB", "AI", "AN"])                # fixed exclusive
    eq(expect["1.10.0"], ["AI", "AN"])                     # numeric compare: 1.10.0 > 1.9.0 ; AB fixed 1.10.0 exclusive
    eq(expect["2.0.0"], ["AI", "AM", "AN"])
    eq(expect["3.0.0"], ["AI", "AN"])


@test()
def exposure_ordering_and_pagination():
    cfg = {"teams": [{"team_id": "t1", "token": "k1"}, {"team_id": "t2", "token": "k2"}],
           "deployments": [{"deployment_id": i, "team_id": "t1" if n % 2 else "t2", "criticality": 1,
                            "windows": [0]} for n, i in enumerate(["d10", "d2", "d1", "D3", "a-1", "d1.5"])],
           "feed_token": "f", "scanner_token": "s", "ops_token": "o"}
    reset(cfg)
    good(release("p", "1.0.0", 0), 201)
    for a in ("A2", "A10", "a1", "B1", "A1"):
        good(advisory(a, "p", [rng()], 50, 1, 0), 201)
    for d in cfg["deployments"]:
        good(scan(d["deployment_id"], [("p", "1.0.0")], 0))
    order = sorted((d["deployment_id"], a) for d in cfg["deployments"] for a in ("A2", "A10", "a1", "B1", "A1"))
    eq([(e["deployment_id"], e["advisory_id"]) for e in all_exposures()], order)
    for lim in (1, 2, 7, 500):
        eq([(e["deployment_id"], e["advisory_id"]) for e in all_exposures(limit=lim)], order, f"limit {lim}")
    r = exposures(limit=3)
    eq((len(r.body["exposures"]), r.body["has_more"]), (3, True))
    r = exposures(limit=len(order))
    eq((len(r.body["exposures"]), r.body["has_more"]), (len(order), False))
    r = exposures(limit=len(order) - 1)
    eq((len(r.body["exposures"]), r.body["has_more"]), (len(order) - 1, True))
    # default limit 100 and max 500 accepted
    eq(len(good(exposures())["exposures"]), len(order))
    good(exposures(limit=500))
    # after: strictly after, even for ids not present
    r = good(exposures(after="D3/zzz"))
    eq([(e["deployment_id"], e["advisory_id"]) for e in r["exposures"]], [x for x in order if x > ("D3", "zzz")])
    r = good(exposures(after="d1/A10"))
    eq(r["exposures"][0]["advisory_id"], "A2")
    # deployment filter
    r = good(exposures(deployment_id="d1"))
    eq(sorted(e["advisory_id"] for e in r["exposures"]), ["A1", "A10", "A2", "B1", "a1"])
    r = good(exposures(deployment_id="d1", limit=2, after="d1/A1"))
    eq([e["advisory_id"] for e in r["exposures"]], ["A10", "A2"])
    eq(r["has_more"], True)
    # validation
    for lim in ("0", "501", "-1", "abc", "", "1.5", "1e2"):
        err(exposures(limit=lim), 422, "validation_failed")
    for aft in ("d1", "d1/", "/A1", "d1/A1/x", "", "d 1/A1", "d1/A 1", "/", "d1//A1"):
        err(exposures(after=aft), 422, "validation_failed")
    # team sees only own
    t1 = {d["deployment_id"] for d in cfg["deployments"] if d["team_id"] == "t1"}
    T["t1"], T["t2"] = "k1", "k2"
    eq({e["deployment_id"] for e in all_exposures("t1")}, t1)
    eq({e["deployment_id"] for e in all_exposures("t1", limit=4)}, t1)
    err(exposures("t1", deployment_id="d10"), 404)    # d10 is team t2's? check below
    reset()


@test()
def exposure_overdue_and_exploited():
    reset()
    good(release("p", "1.0.0", 0), 201)
    good(advisory("A1", "p", [rng()], 90, 1, 0), 201)       # fix_by day 7 when opened day 0
    good(scan("d1", [("p", "1.0.0")], 0))
    for day in (0, 7):
        good(release("p", f"9.0.{day}", day), 201)
        e = all_exposures()[0]
        eq((e["overdue"], e["fix_by"]), (False, 7), f"day {day}")
    good(release("p", "9.0.8", 8), 201)
    e = all_exposures()[0]
    eq((e["overdue"], e["exploited"], e["fix_by"]), (True, False, 7))
    good(post("feed", "/advisories/A1/exploited", {"day": 8}))
    e = all_exposures()[0]
    eq((e["overdue"], e["exploited"]), (True, True))
    s = good(get("ops", "/summary"))
    eq(s, {"day": 8, "open_exposures": 1, "overdue": 1, "exploited_open": 1, "risk": 3 * 90 * 10 * 5})
    # team sees the same flags
    eq(all_exposures("t1")[0]["overdue"], True)


@test()
def change_behaviour():
    reset()
    libz(day=0, sev=75)
    good(scan("d2", [("libz", "1.0.0")], 0))
    d = good(post("ops", "/deployments/d1/changes", {"day": 1, "criticality": 5, "windows": [1, 4]}))["deployment"]
    eq(d["criticality"], 5); eq(d["windows"], [1, 4])
    eq(good(get("t1", "/deployments/d1"))["deployment"], d)
    d = good(post("ops", "/deployments/d1/changes", {"day": 2, "windows": [6]}))["deployment"]
    eq((d["criticality"], d["windows"]), (5, [6]))
    d = good(post("ops", "/deployments/d1/changes", {"day": 3, "criticality": 2}))["deployment"]
    eq((d["criticality"], d["windows"]), (2, [6]))
    err(post("ops", "/deployments/nope/changes", {"day": 3, "criticality": 2}), 404)
    # fix_by is not moved; weight uses new criticality
    e = [x for x in all_exposures() if x["deployment_id"] == "d1"][0]
    eq((e["opened_day"], e["fix_by"]), (0, 30))
    eq(good(get("ops", "/summary"))["risk"], 2 * 75 + 2 * 75)   # d1 crit 2, d2 crit 2
    good(post("ops", "/deployments/d1/changes", {"day": 4, "criticality": 4}))
    eq(good(get("ops", "/summary"))["risk"], 4 * 75 + 2 * 75)
    # windows in a plan use new windows: day 6 mod 7 = 6 in d1's [6]
    good(post("ops", "/deployments/d1/changes", {"day": 5, "windows": [6]}))
    p = good(plan(6, 5), 201)["plan"]
    eq(sorted((u["deployment_id"], u["package"]) for u in p["upgrades"]), [("d1", "libz")])


@test()
def summary_weights():
    reset()
    for v in ("1.0.0", "1.2.0"):
        good(release("libz", v, 0), 201)
    good(advisory("A1", "libz", [rng("1.0.0", "1.2.0")], 75, 1, 0), 201)    # fix_by 30
    good(advisory("A2", "libz", [rng(None, None)], 95, 1, 0), 201)          # fix_by 7
    good(scan("d1", [("libz", "1.0.0")], 0))       # crit 3
    good(scan("d2", [("libz", "1.2.0")], 0))       # crit 2: only A2
    s = good(get("ops", "/summary"))
    eq(s, {"day": 0, "open_exposures": 3, "overdue": 0, "exploited_open": 0,
           "risk": 3 * 75 + 3 * 95 + 2 * 95})
    good(post("feed", "/advisories/A2/exploited", {"day": 5}))
    s = good(get("ops", "/summary"))
    eq((s["exploited_open"], s["risk"]), (2, 3 * 75 + 10 * (3 * 95 + 2 * 95)))
    good(release("x", "1.0.0", 7), 201)                       # day 7 == fix_by(A2): not overdue
    s = good(get("ops", "/summary"))
    eq((s["day"], s["overdue"]), (7, 0))
    good(release("x", "1.0.1", 8), 201)                       # day 8: A2 overdue
    s = good(get("ops", "/summary"))
    eq((s["overdue"], s["risk"]), (2, 3 * 75 + 50 * (3 * 95 + 2 * 95)))
    good(release("x", "1.0.2", 31), 201)                      # A1 overdue too
    s = good(get("ops", "/summary"))
    eq((s["overdue"], s["open_exposures"], s["risk"]), (3, 3, 5 * 3 * 75 + 50 * (3 * 95 + 2 * 95)))
    # exploited_day <= d: flagged advisory with exploited day == current day counts x10 immediately
    good(post("feed", "/advisories/A1/exploited", {"day": 31}))
    s = good(get("ops", "/summary"))
    eq(s["risk"], 50 * (3 * 75 + 3 * 95 + 2 * 95))
    for role in ("t1", "feed", "scan"):
        err(get(role, "/summary"), 403)


@test()
def plan_validation_and_rules():
    reset()
    b = good(plan(0, 0), 201)
    eq(b, {"plan": {"day": 0, "slots": 0, "upgrades": []}})
    good(plan(1, 1000), 201)
    for role in ("feed", "scan", "t1"):
        err(post(role, "/plans", {"day": 3, "slots": 1}), 403)
    # rule 3: window / running / released / newer / one per (dep,pkg) / slots
    for p, v in (("a", "1.0.0"), ("a", "1.1.0"), ("a", "1.2.0"), ("b", "1.0.0"), ("b", "2.0.0"), ("c", "1.0.0")):
        good(release(p, v, 2), 201)
    good(advisory("A1", "a", [rng(None, "1.2.0")], 80, 1, 2), 201)
    good(advisory("A2", "a", [rng(None, "1.1.0")], 60, 1, 2), 201)
    good(advisory("B1", "b", [rng(None, "2.0.0")], 50, 1, 2), 201)
    good(advisory("C1", "c", [rng(None, None)], 50, 1, 2), 201)      # unclosable (no newer release)
    for d in ("d1", "d2", "d3"):
        good(scan(d, [("a", "1.0.0"), ("b", "1.0.0"), ("c", "1.0.0")], 2))
    # day 7 -> mod 0: d1 (0,3) and d3 (all) in window, d2 ([1]) not
    p = good(plan(7, 100), 201)["plan"]
    ups = {(u["deployment_id"], u["package"]): u["version"] for u in p["upgrades"]}
    eq(len(p["upgrades"]), len(ups), "duplicate upgrades")
    eq(sorted(ups), [("d1", "a"), ("d1", "b"), ("d3", "a"), ("d3", "b")])    # c has nothing newer; d2 not in window
    for (d, pk), v in ups.items():
        ok(v in {"a": ("1.2.0",), "b": ("2.0.0",)}[pk], f"{d}/{pk} -> {v} does not close its exposures")
    # a plan changes nothing
    d = good(get("ops", "/deployments/d1"))["deployment"]
    eq(d["packages"], [{"package": "a", "version": "1.0.0"}, {"package": "b", "version": "1.0.0"},
                       {"package": "c", "version": "1.0.0"}])
    eq(len(all_exposures()), 3 * 4)
    err(plan(7, 100), 409, "already_planned")
    # day 8 (mod 1): d2 and d3 are in window, d1 is not
    p = good(plan(8, 100), 201)["plan"]
    eq(sorted({u["deployment_id"] for u in p["upgrades"]}), ["d2", "d3"])
    # slots cap
    p = good(plan(9, 3), 201)["plan"]            # mod 2: only d3
    eq(len(p["upgrades"]), 2)                     # d3: a and b only -> 2 < 3 allowed (rule 4)
    p = good(plan(10, 1), 201)["plan"]            # mod 3: d1, d3
    eq(len(p["upgrades"]), 1)


@test()
def plan_rank_with_slots():
    reset()
    for p in ("p", "q"):
        for v in ("1.0.0", "2.0.0"):
            good(release(p, v, 0), 201)
    good(advisory("A1", "p", [rng(None, "2.0.0")], 50, 1, 0), 201)
    good(advisory("A2", "q", [rng(None, "2.0.0")], 50, 1, 0), 201)
    good(scan("d1", [("p", "1.0.0")], 0))          # crit 3 -> 150
    good(scan("d3", [("q", "1.0.0")], 0))          # crit 1 -> 50
    p = good(plan(0, 1), 201)["plan"]
    eq(p["upgrades"], [{"deployment_id": "d1", "package": "p", "version": "2.0.0"}])
    # exploited exposure outranks (x10)
    good(post("feed", "/advisories/A2/exploited", {"day": 1}))
    p = good(plan(1, 1), 201)["plan"] if False else None
    p = good(plan(3, 1), 201)["plan"]             # d1 window 3, d3 all
    eq(p["upgrades"], [{"deployment_id": "d3", "package": "q", "version": "2.0.0"}])


@test("soft")
def plan_quality_beats_policy():
    # (1) one upgrade closes two advisories on one deployment: better to use the single slot there
    reset()
    for v in ("1.0.0", "2.0.0"):
        good(release("p", v, 0), 201)
    good(advisory("A1", "p", [rng(None, "2.0.0")], 30, 1, 0), 201)
    good(advisory("A2", "p", [rng(None, "2.0.0")], 30, 1, 0), 201)
    good(advisory("B1", "p", [rng(None, "2.0.0")], 30, 1, 0), 201)
    good(scan("d1", [("p", "1.0.0")], 0))   # crit3: 90 each, 270 closed by one upgrade
    good(release("q", "1.0.0", 0), 201); good(release("q", "2.0.0", 0), 201)
    good(advisory("Q1", "q", [rng(None, "2.0.0")], 100, 1, 0), 201)
    good(scan("d3", [("q", "1.0.0")], 0))   # crit1: 100
    p = good(plan(0, 1), 201)["plan"]["upgrades"]
    eq(p, [{"deployment_id": "d1", "package": "p", "version": "2.0.0"}], "single slot should close the 270 pile, not the lone 100")
    # (2) target version must avoid opening a new exposure (oldest-outside-range would hit A3)
    reset()
    for v in ("1.0.0", "1.1.0", "1.2.0"):
        good(release("z", v, 0), 201)
    good(advisory("A1", "z", [rng("1.0.0", "1.1.0")], 60, 1, 0), 201)
    good(advisory("A3", "z", [rng("1.1.0", "1.2.0")], 60, 1, 0), 201)
    good(scan("d1", [("z", "1.0.0")], 0))
    p = good(plan(0, 1), 201)["plan"]["upgrades"]
    eq(p, [{"deployment_id": "d1", "package": "z", "version": "1.2.0"}], "target must avoid advisory A3")


def _cases():
    return [("releases", "/releases", "feed", {"package": "k", "version": "1.0.0", "day": 5}),
            ("advisories", "/advisories", "feed", {"advisory_id": "K1", "package": "k", "ranges": [rng()],
                                                    "severity": 1, "likelihood": 1, "day": 5}),
            ("scans", "/deployments/d1/scans", "scan", {"day": 5, "packages": []}),
            ("changes", "/deployments/d1/changes", "ops", {"day": 5, "criticality": 4}),
            ("plans", "/plans", "ops", {"day": 5, "slots": 2})]


@test()
def idem_replay_and_reuse():
    reset()
    for name, path, role, body in _cases():
        k = "key-" + name
        r1 = post(role, path, body, key=k)
        ok(r1.status in (200, 201), f"{name} first: {r1}")
        r2 = post(role, path, body, key=k)
        eq((r2.status, r2.body), (r1.status, r1.body), f"{name} replay")
        # reordered keys of the same body still the same body
        r2b = post(role, path, dict(reversed(list(body.items()))), key=k)
        eq((r2b.status, r2b.body), (r1.status, r1.body), f"{name} reordered replay")
        # different body or path => reuse
        other = dict(body); other["day"] = 6
        err(post(role, path, other, key=k), 409, "idempotency_key_reuse")
        # key scoped to caller + path: same key on another path is reuse
        err(post("ops" if role != "ops" else "feed", "/releases" if role == "ops" else path, body, key=k), 403) \
            if False else None
    # no second effect: one release only, replays of refusal return the refusal
    r = release("k", "1.0.0", 5, key="dup")
    err(r, 409, "already_released")
    r2 = release("k", "1.0.0", 5, key="dup")
    eq((r2.status, r2.body), (r.status, r.body))
    # a retry after the world moved on still returns the first answer and changes nothing
    first = post("feed", "/releases", {"package": "m", "version": "1.0.0", "day": 5}, key="m1")
    good(release("zz", "1.0.0", 40), 201)
    again = post("feed", "/releases", {"package": "m", "version": "1.0.0", "day": 5}, key="m1")
    eq((again.status, again.body), (first.status, first.body))
    good(post("feed", "/releases", {"package": "m", "version": "2.0.0", "day": 40}), 201)
    # scan replay does not revert later scan
    good(release("s", "1.0.0", 41), 201); good(release("s", "1.1.0", 41), 201)
    r1 = scan("d2", [("s", "1.0.0")], 41, key="sc1")
    good(scan("d2", [("s", "1.1.0")], 42))
    r2 = scan("d2", [("s", "1.0.0")], 41, key="sc1")
    eq((r2.status, r2.body), (r1.status, r1.body))
    eq(good(get("ops", "/deployments/d2"))["deployment"]["packages"], [{"package": "s", "version": "1.1.0"}])
    # a stale retry (day lower than highest) of an old key is not stale_time
    eq(r2.status, 200)
    # exploited / tokens
    good(advisory("E1", "s", [rng()], 5, 1, 42), 201)
    x1 = post("feed", "/advisories/E1/exploited", {"day": 43}, key="ex1")
    good(post("ops", "/plans", {"day": 50, "slots": 0}), 201)
    x2 = post("feed", "/advisories/E1/exploited", {"day": 43}, key="ex1")
    eq((x2.status, x2.body), (x1.status, x1.body))
    t1 = post("ops", "/tokens", {"role": "scanner", "token": "scan-n", "day": 50}, key="tk1")
    t2 = post("ops", "/tokens", {"role": "scanner", "token": "scan-n", "day": 50}, key="tk1")
    eq((t2.status, t2.body), (t1.status, t1.body))
    good(call("POST", "/deployments/d1/scans", "scan-n", {"day": 50, "packages": []}))


@test()
def idem_key_format_and_scope():
    reset()
    b = {"package": "k", "version": "1.0.0", "day": 0}
    good(release("k", "1.0.0", 0, key="x" * 200), 201)
    err(release("k", "1.0.1", 0, key="x" * 201), 422)
    err(release("k", "1.0.1", 0, key=""), 422)
    err(post("feed", "/releases", b, key=False, headers={"Idempotency-Key": ""}), 422)
    # same key used by two different callers does not clash
    good(post("feed", "/releases", {"package": "k", "version": "1.0.2", "day": 0}, key="shared"), 201)
    good(post("ops", "/plans", {"day": 0, "slots": 0}, key="shared"), 201)
    r = post("feed", "/releases", {"package": "k", "version": "1.0.2", "day": 0}, key="shared")
    eq(r.status, 201)
    # a caller keeps its keys across a token change
    k = "feed-key"
    r1 = release("k", "5.0.0", 0, key=k)
    good(post("ops", "/tokens", {"role": "feed", "token": "feed-new", "day": 0}))
    r2 = call("POST", "/releases", "feed-new", {"package": "k", "version": "5.0.0", "day": 0}, key=k)
    eq((r2.status, r2.body), (r1.status, r1.body), "replay under new token")
    err(call("POST", "/releases", "feed-new", {"package": "k", "version": "5.1.0", "day": 0}, key=k), 409,
        "idempotency_key_reuse")
    # an old token with a replayed key is still unauthenticated
    err(call("POST", "/releases", "feed-0", {"package": "k", "version": "5.0.0", "day": 0}, key=k), 401)
    # 401/403 on missing key: token check first
    err(call("POST", "/releases", None, b, key=False), 401)
    err(post("ops", "/releases", b, key=False), 403)
