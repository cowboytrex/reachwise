"""Concurrency, scale, durability, export/import, and oracle-driven random quarters."""
import json
import random
import threading
import time
import uuid
from lib import *  # noqa
import lib
from oracle import Model, vt, VER


# ------------------------------------------------------------------ concurrency
@test()
def conc_distinct_releases():
    reset()
    items = [(f"p{i % 20}", f"1.{i}.0", i % 5) for i in range(200)]
    rs = pmap(lambda x: release(x[0], x[1], 4), items, 50)
    eq([r.status for r in rs], [201] * 200)
    eq(good(get("ops", "/summary"))["day"], 4)
    rs = pmap(lambda x: release(x[0], x[1], 4), items[:50], 50)
    eq({r.status for r in rs}, {409})


@test()
def conc_same_resource_exactly_once():
    reset()
    rs = pmap(lambda _: release("libz", "1.0.0", 0), range(30), 30)
    eq(sorted(r.status for r in rs), [201] + [409] * 29)
    ok(all(r.body["error"]["code"] == "already_released" for r in rs if r.status == 409))
    rs = pmap(lambda _: advisory("A1", "libz", [rng()], day=0), range(30), 30)
    eq(sorted(r.status for r in rs), [201] + [409] * 29)
    rs = pmap(lambda _: post("feed", "/advisories/A1/exploited", {"day": 1}), range(30), 30)
    eq(sorted(r.status for r in rs), [200] + [409] * 29)
    ok(all(r.body["error"]["code"] == "already_exploited" for r in rs if r.status == 409))
    rs = pmap(lambda _: plan(3, 1), range(30), 30)
    eq(sorted(r.status for r in rs), [201] + [409] * 29)
    ok(all(r.body["error"]["code"] == "already_planned" for r in rs if r.status == 409))
    rs = pmap(lambda _: post("ops", "/tokens", {"team_id": "t2", "token": "same-tok", "day": 3}), range(30), 30)
    eq(sorted(r.status for r in rs), [200] + [409] * 29)
    ok(all(r.body["error"]["code"] == "token_taken" for r in rs if r.status == 409))


@test()
def conc_same_idempotency_key():
    reset()
    k = "one-key"
    rs = pmap(lambda _: release("libz", "1.0.0", 0, key=k), range(30), 30)
    eq({(r.status, json.dumps(r.body, sort_keys=True)) for r in rs}.__len__(), 1, "all replies identical")
    eq(rs[0].status, 201)
    err(release("libz", "1.0.0", 0), 409, "already_released")
    rs = pmap(lambda _: plan(1, 4, key="pk"), range(30), 30)
    eq({r.status for r in rs}, {201})
    eq(len({json.dumps(r.body, sort_keys=True) for r in rs}), 1)
    # same key, 2 different bodies at once: one wins, the others are reuse
    rs = pmap(lambda i: release("libq", f"1.0.{i % 2}", 1, key="two"), range(20), 20)
    codes = sorted({r.status for r in rs})
    eq(codes, [201, 409])
    ok(all(r.body["error"]["code"] == "idempotency_key_reuse" for r in rs if r.status == 409))


@test()
def conc_scan_atomic_and_consistent():
    reset()
    for p in ("p1", "p2", "p3"):
        good(release(p, "1.0.0", 0), 201)
        good(advisory("A-" + p, p, [rng()], 50, 1, 0), 201)
    A = [("p1", "1.0.0"), ("p2", "1.0.0")]
    B = [("p3", "1.0.0")]
    rs = pmap(lambda i: scan("d1", A if i % 2 else B, 0), range(60), 50)
    eq({r.status for r in rs}, {200})
    pk = {(p["package"], p["version"]) for p in good(get("ops", "/deployments/d1"))["deployment"]["packages"]}
    ok(pk in ({*A}, {*B}), f"mixed scan result {pk}")
    ex = {e["package"] for e in all_exposures()}
    eq(ex, {p for p, _ in pk}, "exposures agree with what runs")


@test()
def conc_stale_race():
    reset()
    days = list(range(1, 41)); random.Random(3).shuffle(days)
    rs = pmap(lambda d: (d, release(f"r{d}", "1.0.0", d)), days, 40)
    accepted = [d for d, r in rs if r.status == 201]
    for d, r in rs:
        ok(r.status in (201, 409), f"{d} {r}")
        if r.status == 409:
            eq(r.body["error"]["code"], "stale_time")
    eq(good(get("ops", "/summary"))["day"], max(accepted))
    ok(40 in accepted or max(accepted) >= 1)
    err(release("late", "1.0.0", max(accepted) - 1), 409, "stale_time")
    # every stale one is below the final maximum, and all accepted releases exist exactly once
    for d in accepted:
        err(release(f"r{d}", "1.0.0", 40), 409, "already_released")


@test()
def conc_reads_during_writes_fast():
    reset()
    libz()
    stop = threading.Event()
    bad = []

    def writer(w):
        i = 0
        while not stop.is_set():
            i += 1
            r = release(f"w{w}", f"1.{i}.0", 0)
            if r.status != 201:
                bad.append(r)

    ts = [threading.Thread(target=writer, args=(w,)) for w in range(4)]
    [t.start() for t in ts]
    rs = pmap(lambda i: get("ops", ["/exposures", "/summary", "/deployments/d1", "/advisories/A1"][i % 4]), range(120), 40)
    stop.set(); [t.join() for t in ts]
    ok(not bad, f"writer failures {bad[:2]}")
    ok(all(r.status == 200 for r in rs), "read failed")
    ok(max(r.ms for r in rs) < 1000, f"slow read {max(r.ms for r in rs):.0f}ms")


# ------------------------------------------------------------------ scale
@test()
def scale_full_volume():
    rnd = random.Random(11)
    teams = [{"team_id": f"t{i:02d}", "token": f"tt{i:02d}"} for i in range(20)]
    deps = [{"deployment_id": f"dep{i:03d}", "team_id": teams[i % 20]["team_id"], "criticality": rnd.randint(1, 5),
             "windows": sorted(rnd.sample(range(7), rnd.randint(1, 7)))} for i in range(300)]
    cfg = {"teams": teams, "deployments": deps, "feed_token": "F", "scanner_token": "S", "ops_token": "O"}
    t = time.time(); reset(cfg)
    print(f"      reset {time.time()-t:.2f}s")
    m = Model(cfg)
    pk = [f"pkg{i:03d}" for i in range(100)]
    rel = [(p, f"1.{j}.0") for p in pk for j in range(30)]
    rs = pmap(lambda x: release(x[0], x[1], 0), rel, 50)
    eq({r.status for r in rs}, {201})
    for p, v in rel:
        m.release(p, v, 0)
    advs = []
    for i in range(600):
        p = rnd.choice(pk); a = rnd.randint(0, 28); b = a + rnd.randint(1, 10)
        ranges = [rng(f"1.{a}.0", f"1.{b}.0")] + ([rng(f"1.{a+12}.0", None)] if i % 3 == 0 else [])
        advs.append((f"ADV{i:04d}", p, ranges, rnd.choice([10, 45, 75, 95]), 100))
    rs = pmap(lambda a: advisory(a[0], a[1], a[2], a[3], a[4], 0), advs, 50)
    eq({r.status for r in rs}, {201})
    for a in advs:
        m.advisory(a[0], a[1], a[2], a[3], a[4], 0)
    scans = {d["deployment_id"]: [(p, f"1.{rnd.randint(0, 29)}.0") for p in rnd.sample(pk, 30)] for d in deps}
    rs = pmap(lambda kv: scan(kv[0], kv[1], 0), list(scans.items()), 50)
    eq({r.status for r in rs}, {200})
    for d, pkgs in scans.items():
        m.scan(d, pkgs, 0)
    got = all_exposures(limit=500)
    want = m.exposures()
    print(f"      open exposures {len(want)}")
    eq(len(got), len(want), "exposure count")
    eq([{k: e[k] for k in want[0]} for e in got] if want else [], want)
    eq(good(get("ops", "/summary")), m.summary())
    # concurrency under load: 50 parallel reads
    rs = pmap(lambda i: get("ops", ["/exposures?limit=500", "/summary", "/deployments/dep001"][i % 3]), range(150), 50)
    ok(all(r.status == 200 for r in rs)); print(f"      max read {max(r.ms for r in rs):.0f}ms")
    ok(max(r.ms for r in rs) < 1000, "read >= 1s under load")
    t = time.time(); r = plan(7, 1000); ms = (time.time() - t) * 1000
    ups = good(r, 201)["plan"]["upgrades"]
    print(f"      plan {len(ups)} upgrades in {ms:.0f}ms")
    ok(ms < 1000, f"plan took {ms:.0f}ms")
    bad = m.problems(ups, 7, 1000)
    m.day = 7
    ok(not bad, f"plan rules: {bad[:3]}")
    pol = m.after_loss(m.policy(7, 1000), 7)
    svc = m.after_loss({(u["deployment_id"], u["package"]): u["version"] for u in ups}, 7)
    print(f"      after-plan loss service {svc} vs policy {pol}")
    ok(svc <= pol, f"plan worse than policy: {svc} > {pol}")
    t = time.time(); r = call("GET", "/_test/export", timeout=30); print(f"      export {time.time()-t:.2f}s")
    eq(r.status, 200)
    t = time.time(); r2 = call("POST", "/_test/import", raw=r.text, timeout=30)
    print(f"      import {time.time()-t:.2f}s"); eq(r2.status, 204)
    eq(good(get("ops", "/summary")), m.summary())


# ------------------------------------------------------------------ scenario + snapshots
def scenario():
    reset()
    REC = []

    def rec(label, path, body, expect=None):
        key = uuid.uuid4().hex
        r = call("POST", path, T[label], body, key=key)
        if expect:
            eq(r.status, expect, f"{path} {r}")
        REC.append((label, path, body, key, r.status, r.body))
        return r

    for p, v in (("libz", "1.0.0"), ("libz", "1.1.0"), ("libz", "1.2.0"), ("libq", "1.0.0"), ("libq", "2.0.0")):
        rec("feed", "/releases", {"package": p, "version": v, "day": 0}, 201)
    rec("feed", "/advisories", {"advisory_id": "A1", "package": "libz", "ranges": [rng("1.0.0", "1.2.0")],
                                 "severity": 75, "likelihood": 120, "day": 0}, 201)
    rec("feed", "/advisories", {"advisory_id": "A2", "package": "libq", "ranges": [rng(None, "2.0.0")],
                                 "severity": 95, "likelihood": 10, "day": 0}, 201)
    rec("scan", "/deployments/d1/scans", {"day": 0, "packages": [{"package": "libz", "version": "1.0.0"},
                                                                  {"package": "libq", "version": "1.0.0"}]}, 200)
    rec("scan", "/deployments/d3/scans", {"day": 0, "packages": [{"package": "libz", "version": "1.1.0"}]}, 200)
    rec("feed", "/advisories/A1/exploited", {"day": 1}, 200)
    rec("ops", "/deployments/d1/changes", {"day": 2, "criticality": 5, "windows": [1, 3]}, 200)
    rec("ops", "/tokens", {"role": "feed", "token": "feed-new", "day": 2}, 200); T["feed"] = "feed-new"
    rec("ops", "/tokens", {"team_id": "t1", "token": "t1-new", "day": 2}, 200); T["t1"] = "t1-new"
    rec("ops", "/plans", {"day": 3, "slots": 5}, 201)
    rec("scan", "/deployments/d1/scans", {"day": 3, "packages": [{"package": "libz", "version": "1.2.0"},
                                                                  {"package": "libq", "version": "1.0.0"}]}, 200)
    rec("feed", "/releases", {"package": "libz", "version": "1.0.0", "day": 3}, 409)       # recorded refusal
    rec("scan", "/deployments/d1/scans", {"day": 3, "packages": [{"package": "libz", "version": "9.9.9"}]}, 409)
    return REC


def snapshot():
    s = {}
    for k, path, role in (("summary", "/summary", "ops"), ("d1", "/deployments/d1", "ops"),
                          ("d2", "/deployments/d2", "ops"), ("d3", "/deployments/d3", "ops"),
                          ("A1", "/advisories/A1", "ops"), ("A2", "/advisories/A2", "ops"),
                          ("ex", "/exposures", "ops"), ("ex_t1", "/exposures", "t1"),
                          ("d1_t1", "/deployments/d1", "t1")):
        r = get(role, path); ok(r.status == 200, f"snapshot {path} {r}")
        s[k] = r.body
    ok(len(s["ex"]["exposures"]) >= 2, "scenario should have exposures")
    return s


def verify_snapshot(REC, snap, saved_T):
    T.clear(); T.update(saved_T)
    for k, path, role in (("summary", "/summary", "ops"), ("d1", "/deployments/d1", "ops"),
                          ("d2", "/deployments/d2", "ops"), ("d3", "/deployments/d3", "ops"),
                          ("A1", "/advisories/A1", "ops"), ("A2", "/advisories/A2", "ops"),
                          ("ex", "/exposures", "ops"), ("ex_t1", "/exposures", "t1"),
                          ("d1_t1", "/deployments/d1", "t1")):
        r = get(role, path)
        eq(r.body, snap[k], f"{path} as {role} after restore/restart")
    for label, path, body, key, status, resp in REC:
        r = call("POST", path, T[label], body, key=key)
        eq((r.status, r.body), (status, resp), f"replay {path}")
    # tokens: replaced ones are dead for good, new ones live
    err(call("GET", "/exposures", "tok-t1"), 401)
    err(call("POST", "/releases", "feed-0", {"package": "z", "version": "1.0.0", "day": 9}), 401)
    good(call("GET", "/exposures", "t1-new"))
    err(post("ops", "/tokens", {"team_id": "t2", "token": "tok-t1", "day": 3}), 409, "token_taken")
    err(post("ops", "/tokens", {"team_id": "t2", "token": "feed-0", "day": 3}), 409, "token_taken")
    # day and one-plan-per-day survived
    eq(good(get("ops", "/summary"))["day"], 3)
    err(release("zz", "1.0.0", 2), 409, "stale_time")
    err(plan(3, 1), 409, "already_planned")
    good(release("libz", "3.0.0", 3), 201)
    good(release("libz", "3.0.0", 3) if False else plan(4, 1), 201)


# ------------------------------------------------------------------ export / import
@test()
def export_import_roundtrip():
    REC = scenario(); snap = snapshot(); saved = dict(T)
    ex = call("GET", "/_test/export", timeout=30)
    eq(ex.status, 200)
    ok(isinstance(ex.body, (dict, list)), "export is JSON")
    # wreck the state with a different world, then import
    other = {"teams": [{"team_id": "tx", "token": "tx-tok"}], "deployments": [], "feed_token": "F2",
             "scanner_token": "S2", "ops_token": "O2"}
    reset(other); good(release("junk", "1.0.0", 77), 201)
    r = call("POST", "/_test/import", raw=ex.text, timeout=30)
    eq(r.status, 204); ok(r.text == "", "import body should be empty")
    verify_snapshot(REC, snap, saved)


@test()
def export_import_junk_is_422_and_harmless():
    REC = scenario(); snap = snapshot(); saved = dict(T)
    ex = call("GET", "/_test/export", timeout=30); eq(ex.status, 200)
    junk = ["{}", "[]", "null", '"x"', "5", "{bad", "", '{"foo": 1}', ex.text[: len(ex.text) // 2],
            json.dumps({"teams": [], "deployments": []})]
    for j in junk:
        r = call("POST", "/_test/import", raw=j)
        ok(r.status == 422 and r.body["error"]["code"] == "validation_failed", f"import {j[:40]!r}: {r}")
    # altering the exported document so it is no longer one the service produced
    if isinstance(ex.body, dict):
        for k in list(ex.body):
            d = dict(ex.body); del d[k]
            r = call("POST", "/_test/import", body=d)
            ok(r.status == 422, f"export missing top-level key {k!r} accepted: {r}")
    verify_snapshot(REC, snap, saved)


@test("soft")
def export_is_stable_after_import():
    scenario()
    a = call("GET", "/_test/export", timeout=30)
    eq(call("POST", "/_test/import", raw=a.text, timeout=30).status, 204)
    b = call("GET", "/_test/export", timeout=30)
    eq(b.body, a.body, "re-export differs")


@test()
def export_import_empty_state():
    reset()
    a = call("GET", "/_test/export"); eq(a.status, 200)
    reset({"teams": [{"team_id": "z", "token": "zt"}], "deployments": [], "feed_token": "a", "scanner_token": "b", "ops_token": "c"})
    eq(call("POST", "/_test/import", raw=a.text).status, 204)
    T.clear(); T.update(feed="feed-0", scan="scan-0", ops="ops-0", t1="tok-t1", t2="tok-t2")
    good(get("ops", "/deployments/d1"))
    eq(good(get("ops", "/summary"))["day"], 0)


# ------------------------------------------------------------------ durability
@test()
def durability_kill9():
    if not lib.RESTART_CMD:
        raise Skip("no --restart-cmd")
    REC = scenario(); snap = snapshot(); saved = dict(T)
    restart()
    verify_snapshot(REC, snap, saved)
    restart()          # twice, including state written after the first restart
    T.clear(); T.update(saved)
    good(get("ops", "/summary"))


@test()
def durability_inflight_acked():
    if not lib.RESTART_CMD:
        raise Skip("no --restart-cmd")
    reset()
    acked, lock, stop = [], threading.Lock(), threading.Event()

    def writer(w):
        i = 0
        while not stop.is_set():
            i += 1
            key = uuid.uuid4().hex
            time.sleep(0.01)
            body = {"package": f"w{w}", "version": f"1.{i}.0", "day": 0}
            try:
                r = call("POST", "/releases", T["feed"], body, key=key, timeout=3)
            except Exception:
                return
            if r.status == 201:
                with lock:
                    acked.append((body, key, r.body))

    ts = [threading.Thread(target=writer, args=(w,)) for w in range(8)]
    [t.start() for t in ts]
    time.sleep(1.5)
    restart()
    stop.set(); [t.join() for t in ts]
    print(f"      acked before kill: {len(acked)}")
    ok(len(acked) > 0, "no acked writes; test not meaningful")
    saved = dict(T)
    bad = []
    for body, key, resp in acked:
        r = call("POST", "/releases", T["feed"], body, key=key)
        if (r.status, r.body) != (201, resp):
            bad.append(("replay", body, r))
        r = release(body["package"], body["version"], 0)
        if r.status != 409:
            bad.append(("new key", body, r))
        if len(bad) > 3:
            break
    ok(not bad, f"acknowledged writes lost/changed: {bad[:3]}")


# ------------------------------------------------------------------ oracle random quarters
PK = ["pa", "pb", "pc", "pd"]
VS = ["0.9.0", "1.0.0", "1.1.0", "1.2.0", "1.9.0", "1.10.0", "2.0.0", "2.0.1"]
STATS = {"svc": 0, "pol": 0, "worse": 0, "days": 0}
KEYS = ("deployment_id", "advisory_id", "package", "version", "opened_day", "fix_by", "exploited", "overdue")


def compare(m, rnd):
    got = all_exposures(limit=rnd.choice([1, 3, 500]))
    eq([{k: e[k] for k in KEYS} for e in got], m.exposures(), "exposures vs oracle")
    t = all_exposures("t1", limit=rnd.choice([2, 500]))
    eq([{k: e[k] for k in KEYS} for e in t], m.exposures(team="t1"), "team t1 exposures vs oracle")
    eq(good(get("ops", "/summary")), m.summary(), "summary vs oracle")
    dep = rnd.choice(sorted(m.deps))
    d = good(get("ops", "/deployments/" + dep))["deployment"]
    md = m.deps[dep]
    eq((d["criticality"], sorted(d["windows"]), d["last_scan_day"]), (md["crit"], sorted(md["win"]), md["last"]))
    eq(d["packages"], [{"package": p, "version": v} for p, v in sorted(md["pk"].items())], "packages")


def rand_ranges(rnd):
    out = []
    for _ in range(rnd.randint(1, 3)):
        i, f = rnd.choice([None] + VS), rnd.choice([None] + VS)
        if i is not None and f is not None and vt(i) >= vt(f):
            f = None
        out.append(rng(i, f))
    return out


def sim(seed, days=25, ndeps=6):
    rnd = random.Random(seed)
    cfg = {"teams": [{"team_id": "t1", "token": "tok-t1"}, {"team_id": "t2", "token": "tok-t2"}],
           "deployments": [{"deployment_id": f"d{i}", "team_id": "t1" if i % 2 else "t2",
                            "criticality": rnd.randint(1, 5),
                            "windows": sorted(rnd.sample(range(7), rnd.randint(1, 4)))} for i in range(ndeps)],
           "feed_token": "feed-0", "scanner_token": "scan-0", "ops_token": "ops-0"}
    reset(cfg); m = Model(cfg); n = 0
    for day in range(days):
        for _ in range(rnd.randint(0, 3)):
            p, v = rnd.choice(PK), rnd.choice(VS)
            if v in m.rel.get(p, ()):
                err(release(p, v, day), 409, "already_released"); continue
            good(release(p, v, day), 201); m.release(p, v, day)
        if rnd.random() < 0.6:
            n += 1; rg = rand_ranges(rnd); sev = rnd.choice([0, 10, 39, 40, 69, 70, 89, 90, 100]); p = rnd.choice(PK)
            good(advisory(f"A{n}", p, rg, sev, 5, day), 201); m.advisory(f"A{n}", p, rg, sev, 5, day)
        un = [a for a, v in m.adv.items() if v["xday"] is None]
        if un and rnd.random() < 0.3:
            a = rnd.choice(sorted(un)); good(post("feed", f"/advisories/{a}/exploited", {"day": day})); m.exploit(a, day)
        if rnd.random() < 0.3:
            dep = rnd.choice(sorted(m.deps)); body = {"day": day}; crit = win = None
            if rnd.random() < 0.6:
                crit = body["criticality"] = rnd.randint(1, 5)
            if crit is None or rnd.random() < 0.5:
                win = body["windows"] = sorted(rnd.sample(range(7), rnd.randint(1, 5)))
            good(post("ops", f"/deployments/{dep}/changes", body)); m.change(dep, day, crit, win)
        for dep in sorted(m.deps):
            if rnd.random() < 0.3:
                pk = [(p, rnd.choice(sorted(m.rel[p]))) for p in sorted(m.rel) if rnd.random() < 0.6]
                good(scan(dep, pk, day)); m.scan(dep, pk, day)
        compare(m, rnd)
        slots = rnd.choice([0, 1, 2, 3, 5, 10])
        p = good(plan(day, slots), 201)["plan"]
        m.plan(day)
        eq((p["day"], p["slots"]), (day, slots))
        bad = m.problems(p["upgrades"], day, slots)
        ok(not bad, f"seed {seed} day {day}: {bad[:3]}")
        ups = {(u["deployment_id"], u["package"]): u["version"] for u in p["upgrades"]}
        svc, pol = m.after_loss(ups, day), m.after_loss(m.policy(day, slots), day)
        STATS["svc"] += svc; STATS["pol"] += pol; STATS["days"] += 1
        if svc > pol:
            STATS["worse"] += 1
        compare(m, rnd)           # a plan changes nothing
        for dep in sorted({d for d, _ in ups}):
            pk = dict(m.deps[dep]["pk"]); pk.update({p_: v for (d, p_), v in ups.items() if d == dep})
            good(scan(dep, sorted(pk.items()), day)); m.scan(dep, sorted(pk.items()), day)
        compare(m, rnd)


def _mk(seed):
    def fn():
        sim(seed)
    fn.__name__ = f"oracle_random_seed_{seed}"
    TESTS.append((fn.__name__, "hard", fn))


for _s in (1, 2, 3, 4, 5, 6):
    _mk(_s)


@test("soft")
def oracle_quality_vs_policy():
    if not STATS["days"]:
        raise Skip("oracle runs did not execute")
    print(f"      after-plan loss over {STATS['days']} days: service {STATS['svc']} policy {STATS['pol']} "
          f"days worse than policy {STATS['worse']}")
    ok(STATS["svc"] <= STATS["pol"] and STATS["worse"] == 0,
       f"service plans worse than the §14 policy on {STATS['worse']} days (total {STATS['svc']} vs {STATS['pol']})")
