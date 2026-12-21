"""Contract tests: reset, auth, order of checks, validation, days, tokens, releases, advisories."""
import copy
from lib import *  # noqa

LONG64 = "a" * 64


@test()
def health_and_reset_basics():
    eq(call("GET", "/health").status, 200)
    r = call("POST", "/_test/reset", body=BASE_RESET)
    eq(r.status, 204)
    ok(r.text == "", "reset body should be empty")
    reset()
    # day goes back to 0 after reset
    good(release("x", "1.0.0", 50), 201)
    eq(good(get("ops", "/summary"))["day"], 50)
    reset()
    eq(good(get("ops", "/summary")), {"day": 0, "open_exposures": 0, "overdue": 0,
                                       "exploited_open": 0, "risk": 0})
    good(release("x", "1.0.0", 0), 201)   # day 0 accepted again, release gone then recreated


@test()
def reset_invalid_changes_nothing():
    reset()
    libz(day=3)
    before = (get("ops", "/summary").body, all_exposures())
    bad = []
    c = copy.deepcopy(BASE_RESET); c["teams"].append({"team_id": "t1", "token": "x1"}); bad.append(c)
    c = copy.deepcopy(BASE_RESET); c["teams"].append({"team_id": "t9", "token": "tok-t1"}); bad.append(c)
    c = copy.deepcopy(BASE_RESET); c["deployments"][0]["team_id"] = "nope"; bad.append(c)
    c = copy.deepcopy(BASE_RESET); c["deployments"].append(dict(c["deployments"][0])); bad.append(c)
    for crit in (0, 6, "3", True, 2.5, None):
        c = copy.deepcopy(BASE_RESET); c["deployments"][0]["criticality"] = crit; bad.append(c)
    for w in ([], [0, 0], [7], [-1], ["1"], [True], "0", None, [1.5]):
        c = copy.deepcopy(BASE_RESET); c["deployments"][0]["windows"] = w; bad.append(c)
    for k in ("feed_token", "scanner_token", "ops_token"):
        c = copy.deepcopy(BASE_RESET); c[k] = ""; bad.append(c)
        c = copy.deepcopy(BASE_RESET); del c[k]; bad.append(c)
        c = copy.deepcopy(BASE_RESET); c[k] = 5; bad.append(c)
    c = copy.deepcopy(BASE_RESET); c["extra"] = 1; bad.append(c)
    c = copy.deepcopy(BASE_RESET); c["teams"][0]["extra"] = 1; bad.append(c)
    c = copy.deepcopy(BASE_RESET); c["deployments"][0]["extra"] = 1; bad.append(c)
    c = copy.deepcopy(BASE_RESET); del c["teams"]; bad.append(c)
    c = copy.deepcopy(BASE_RESET); c["deployments"][0]["deployment_id"] = ""; bad.append(c)
    for i, c in enumerate(bad):
        r = call("POST", "/_test/reset", body=c)
        ok(r.status == 422 and r.body["error"]["code"] == "validation_failed", f"bad reset #{i}: {r}")
    err(call("POST", "/_test/reset", raw="{nope"), 422)
    err(call("POST", "/_test/reset", raw="[]"), 422)
    after = (get("ops", "/summary").body, all_exposures())
    eq(after, before, "state after invalid resets")


@test()
def error_shape_and_malformed_bodies():
    reset()
    for raw in ("{bad", "", "[]", "null", "5", '"x"'):
        r = call("POST", "/releases", T["feed"], raw=raw)
        err(r, 422, "validation_failed")
    err(call("GET", "/deployments/zzz", T["ops"]), 404, "not_found")
    err(call("GET", "/deployments/d1"), 401, "unauthenticated")


@test()
def auth_matrix():
    reset()
    libz()
    good(post("feed", "/advisories/A1/exploited", {"day": 1}))
    sc = {"day": 2, "packages": []}
    cases = [  # (method, path, body, allowed role set)
        ("POST", "/releases", {"package": "q", "version": "1.0.0", "day": 2}, {"feed"}),
        ("POST", "/advisories", {"advisory_id": "Z1", "package": "q", "ranges": [rng(None, None)],
                                  "severity": 1, "likelihood": 1, "day": 2}, {"feed"}),
        ("POST", "/advisories/A1/exploited", {"day": 2}, {"feed"}),
        ("POST", "/deployments/d1/scans", sc, {"scan"}),
        ("POST", "/deployments/d1/changes", {"day": 2, "criticality": 2}, {"ops"}),
        ("POST", "/plans", {"day": 2, "slots": 1}, {"ops"}),
        ("POST", "/tokens", {"role": "ops", "token": "n", "day": 2}, {"ops"}),
        ("GET", "/advisories/A1", None, {"ops"}),
        ("GET", "/summary", None, {"ops"}),
        ("GET", "/deployments/d1", None, {"ops", "t1", "t2"}),
        ("GET", "/exposures", None, {"ops", "t1", "t2"}),
    ]
    for m, p, b, allowed in cases:
        err(call(m, p, None, b), 401, "unauthenticated")
        err(call(m, p, "garbage", b), 401, "unauthenticated")
        err(call(m, p, "", b), 401)
        r = call(m, p, T["ops"] + "x", b); err(r, 401)
        r = call(m, p, None, b, headers={"Authorization": "Basic " + T["ops"]}); err(r, 401)
        r = call(m, p, None, b, headers={"Authorization": T["ops"]}); err(r, 401)
        for role in ("feed", "scan", "ops", "t1", "t2"):
            if role in allowed:
                continue
            err(call(m, p, T[role], b), 403, "forbidden")


@test()
def team_isolation():
    reset()
    libz(dep="d1")
    good(scan("d3", [("libz", "1.0.0")], 0))
    good(get("t1", "/deployments/d1"))
    err(get("t2", "/deployments/d1"), 404, "not_found")
    err(get("t1", "/deployments/d3"), 404, "not_found")
    err(get("t1", "/deployments/nope"), 404, "not_found")
    good(get("ops", "/deployments/d3"))
    err(exposures("t1", deployment_id="d3"), 404, "not_found")
    err(exposures("t1", deployment_id="nope"), 404, "not_found")
    err(exposures("ops", deployment_id="nope"), 404, "not_found")
    eq([e["deployment_id"] for e in all_exposures("t1")], ["d1"])
    eq([e["deployment_id"] for e in all_exposures("t2")], ["d3"])
    eq(sorted(e["deployment_id"] for e in all_exposures("ops")), ["d1", "d3"])
    # role check comes before path check
    err(post("t1", "/deployments/d3/scans", {"day": 0, "packages": []}), 403, "forbidden")
    err(post("t1", "/deployments/nope/changes", {"day": 0, "criticality": 2}), 403, "forbidden")


@test()
def order_of_checks():
    reset()
    good(release("libz", "1.0.0", 10), 201)
    # token before path/body
    err(call("POST", "/deployments/nope/scans", None, {"bad": 1}), 401)
    # role before path & body
    err(call("POST", "/deployments/nope/scans", T["ops"], {"bad": 1}), 403)
    err(post("scan", "/plans", {"bad": 1}), 403)
    # path before body
    err(post("scan", "/deployments/nope/scans", {"bad": 1}), 404, "not_found")
    err(post("ops", "/advisories/nope/exploited" if False else "/deployments/nope/changes", {"x": 1}), 404)
    # body before stale (day 3 < 10) and body before state
    err(post("feed", "/releases", {"package": "libz", "version": "x", "day": 3}), 422)
    err(post("scan", "/deployments/d1/scans", {"day": 3, "packages": "no"}), 422)
    err(post("scan", "/deployments/d1/scans", {"day": 3, "packages": [{"package": "libz", "version": "1.0.0"}] * 2}), 422)
    # stale before state needs
    err(release("libz", "1.0.0", 3), 409, "stale_time")           # would be already_released
    err(scan("d1", [("libz", "9.9.9")], 3), 409, "stale_time")     # would be unknown_release
    err(post("feed", "/advisories/none/exploited", {"day": 3}), 404, "not_found")  # path before stale
    # missing idempotency key is a validation failure
    err(release("libz", "2.0.0", 10, key=False), 422, "validation_failed")
    err(post("ops", "/plans", {"day": 10, "slots": 1}, key=False), 422)
    # key reuse comes after body validation and before stale
    k = "reuse-order"
    good(release("libz", "3.0.0", 12, key=k), 201)
    err(release("libz", "3.0.1", 5, key=k), 409, "idempotency_key_reuse")   # stale day but reuse wins
    err(post("feed", "/releases", {"package": "libz", "version": "bad", "day": 12}, key=k), 422)


@test()
def stale_time_rules():
    reset()
    good(release("a", "1.0.0", 10), 201)
    err(release("a", "1.0.1", 9), 409, "stale_time")
    # refused stale request changed nothing: a later valid one is accepted
    good(release("a", "1.0.1", 10), 201)                           # equal day fine
    eq(good(get("ops", "/summary"))["day"], 10)
    # refusals never raise the highest day
    err(release("a", "1.0.1", 50), 409, "already_released")
    err(post("feed", "/releases", {"package": "a", "version": "zz", "day": 60}), 422)
    err(scan("d1", [("a", "7.7.7")], 70), 409, "unknown_release")
    eq(good(get("ops", "/summary"))["day"], 10)
    good(release("a", "1.0.2", 11), 201)
    # every state-changing endpoint is stale-protected
    good(post("ops", "/plans", {"day": 20, "slots": 1}), 201)
    err(release("a", "1.0.3", 19), 409, "stale_time")
    err(advisory("S1", "a", [rng()], 1, 1, 19), 409, "stale_time")
    err(scan("d1", [], 19), 409, "stale_time")
    err(post("ops", "/deployments/d1/changes", {"day": 19, "criticality": 4}), 409, "stale_time")
    err(post("feed", "/advisories/none/exploited", {"day": 19}), 404)
    err(plan(19, 1), 409, "stale_time")
    err(post("ops", "/tokens", {"role": "feed", "token": "zz", "day": 19}), 409, "stale_time")
    good(post("ops", "/tokens", {"role": "feed", "token": "zz", "day": 20}))
    eq(good(get("ops", "/deployments/d1"))["deployment"]["criticality"], 3, "stale change applied?")
    # plan: day below highest, even with existing plan, is stale not already_planned
    err(plan(20, 1), 409, "stale_time") if False else None


@test()
def stale_time_plan_vs_already_planned():
    reset()
    good(plan(5, 1), 201)
    err(plan(5, 1), 409, "already_planned")
    good(plan(8, 1), 201)
    err(plan(5, 2), 409, "stale_time")      # 5 < 8 and 5 has a plan: stale first
    err(plan(8, 2), 409, "already_planned")


@test()
def version_grammar():
    reset()
    goodv = ["0.0.0", "1.2.3", "1.10.0", "999999999.999999999.999999999", "10.20.30"]
    badv = ["1.2", "1", "1.2.3.4", "01.2.3", "1.02.3", "1.2.03", "v1.2.3", "1.2.3-rc1", "1.2.3+b",
            "1.2.-3", "1000000000.0.0", "0.1000000000.0", "0.0.1000000000", "", " 1.2.3", "1.2.3 ",
            "1..3", ".1.2", "1.2.", "a.b.c", "1.2.3\n", "+1.2.3", "1.2.3e1", "１.２.３", 123, None, True, [], {}]
    for v in goodv:
        good(post("feed", "/releases", {"package": "v", "version": v, "day": 0}), 201)
    for v in badv:
        err(post("feed", "/releases", {"package": "v", "version": v, "day": 0}), 422, "validation_failed")
    # versions in other places
    err(advisory("V1", "v", [rng("1.2", None)]), 422)
    err(advisory("V1", "v", [rng(None, "01.0.0")]), 422)
    err(scan("d1", [("v", "1.2")], 0), 422)


@test()
def name_id_grammar():
    reset()
    goodp = ["a", "0", "a-b", "0a", "a" * 64, "9-9-9", "libz"]
    badp = ["", "-a", "A", "aB", "a_b", "a.b", "a" * 65, "a b", "é", "a/b", 5, None, "a\n"]
    for p in goodp:
        good(release(p, "1.0.0", 0), 201)
    for p in badp:
        err(release(p, "1.0.0", 0), 422, "validation_failed")
    goodi = ["a", "A1", "A_1.2:3-4", "x" * 64, "0", "-", "."]
    badi = ["", "x" * 65, "a b", "a/b", "a#", "é", 5, None, "a\n"]
    for i, a in enumerate(goodi):
        good(advisory(a, "libz", [rng()], day=0), 201)
    for a in badi:
        err(advisory(a, "libz", [rng()], day=0), 422, "validation_failed")


@test()
def body_validation_days_and_types():
    reset()
    for day in (-1, "1", 1.5, True, None, [], {}):
        err(post("feed", "/releases", {"package": "a", "version": "1.0.0", "day": day}), 422)
    err(post("feed", "/releases", {"package": "a", "version": "1.0.0"}), 422)          # missing day
    err(post("feed", "/releases", {"version": "1.0.0", "day": 0}), 422)
    err(post("feed", "/releases", {"package": "a", "day": 0}), 422)
    err(post("feed", "/releases", {"package": "a", "version": "1.0.0", "day": 0, "x": 1}), 422)
    good(post("feed", "/releases", {"package": "a", "version": "1.0.0", "day": 0}), 201)
    # scans / changes / plans / exploited extra and missing fields
    err(post("scan", "/deployments/d1/scans", {"day": 0}), 422)
    err(post("scan", "/deployments/d1/scans", {"packages": []}), 422)
    err(post("scan", "/deployments/d1/scans", {"day": 0, "packages": [], "x": 1}), 422)
    err(post("scan", "/deployments/d1/scans", {"day": 0, "packages": [{"package": "a"}]}), 422)
    err(post("scan", "/deployments/d1/scans", {"day": 0, "packages": [{"package": "a", "version": "1.0.0", "x": 1}]}), 422)
    err(post("scan", "/deployments/d1/scans", {"day": 0, "packages": [None]}), 422)
    err(post("scan", "/deployments/d1/scans", {"day": 0, "packages": None}), 422)
    err(post("ops", "/plans", {"day": 0}), 422)
    err(post("ops", "/plans", {"slots": 1}), 422)
    for s in (-1, 1001, "1", 1.5, True, None):
        err(post("ops", "/plans", {"day": 0, "slots": s}), 422)
    err(post("ops", "/plans", {"day": 0, "slots": 1, "x": 1}), 422)
    err(post("ops", "/deployments/d1/changes", {"day": 0}), 422)
    err(post("ops", "/deployments/d1/changes", {"criticality": 2}), 422)
    err(post("ops", "/deployments/d1/changes", {"day": 0, "criticality": 2, "x": 1}), 422)
    err(post("ops", "/deployments/d1/changes", {"day": 0, "criticality": 2, "team_id": "t1"}), 422)
    for c in (0, 6, "2", 2.5, True, None):
        err(post("ops", "/deployments/d1/changes", {"day": 0, "criticality": c}), 422)
    for w in ([], [0, 0], [7], [-1], "0", None, ["0"], [True]):
        err(post("ops", "/deployments/d1/changes", {"day": 0, "windows": w}), 422)
    err(post("feed", "/advisories/none/exploited", {}), 404)
    good(advisory("A1", "a", [rng()]), 201)
    err(post("feed", "/advisories/A1/exploited", {}), 422)
    err(post("feed", "/advisories/A1/exploited", {"day": 1, "x": 1}), 422)
    err(post("feed", "/advisories/A1/exploited", {"day": -1}), 422)
    eq(good(get("ops", "/advisories/A1"))["advisory"]["exploited_day"], None)


@test()
def release_behaviour():
    reset()
    b = good(release("libz", "1.2.0", 0), 201)
    eq(b, {"release": {"package": "libz", "version": "1.2.0", "day": 0}})
    err(release("libz", "1.2.0", 0), 409, "already_released")
    err(release("libz", "1.2.0", 5), 409, "already_released")
    good(release("libq", "1.2.0", 0), 201)
    good(release("libz", "1.10.0", 0), 201)
    # a version with the same value is only one text form (no leading zeros) so no alias possible
    good(release("libz", "0.0.0", 0), 201)


@test()
def advisory_validation_and_shape():
    reset()
    r = good(advisory("A1", "libz", [rng("1.0.0", "1.2.0")], 75, 120, 3), 201)
    eq(r, {"advisory": {"advisory_id": "A1", "package": "libz", "ranges": [rng("1.0.0", "1.2.0")],
                        "severity": 75, "likelihood": 120, "published_day": 3, "exploited_day": None}})
    eq(good(get("ops", "/advisories/A1")), r)
    err(advisory("A1", "libz", [rng()], day=4), 409, "already_exists")
    err(advisory("A1", "other", [rng("1.0.0", "2.0.0")], day=4), 409, "already_exists")
    err(get("ops", "/advisories/nope"), 404, "not_found")
    # ranges
    good(advisory("R10", "p", [rng("1.0.%d" % i, "1.0.%d" % (i + 1)) for i in range(10)], day=4), 201)
    err(advisory("R11", "p", [rng("1.0.%d" % i, "1.0.%d" % (i + 1)) for i in range(11)], day=4), 422)
    err(advisory("R0", "p", [], day=4), 422)
    err(advisory("R0", "p", "x", day=4), 422)
    err(advisory("RE", "p", [rng("1.0.0", "1.0.0")], day=4), 422)       # introduced not older
    err(advisory("RE", "p", [rng("2.0.0", "1.0.0")], day=4), 422)
    err(advisory("RE", "p", [{"introduced": None, "fixed": None, "x": 1}], day=4), 422)
    err(advisory("RE", "p", [5], day=4), 422)
    good(advisory("RN", "p", [rng(None, None)], day=4), 201)
    good(advisory("RN2", "p", [rng(None, "1.0.0")], day=4), 201)
    good(advisory("RN3", "p", [rng("1.0.0", None)], day=4), 201)
    for s in (-1, 101, "5", 1.5, True, None):
        err(advisory("SV", "p", [rng()], s, 1, 4), 422)
    for l in (-1, 1001, "5", 1.5, True, None):
        err(advisory("LK", "p", [rng()], 1, l, 4), 422)
    good(advisory("SB0", "p", [rng()], 0, 0, 4), 201)
    good(advisory("SB1", "p", [rng()], 100, 1000, 4), 201)
    err(post("feed", "/advisories", {"advisory_id": "Q", "package": "p", "ranges": [rng()], "severity": 1, "day": 4}), 422)
    err(post("feed", "/advisories", {"advisory_id": "Q", "package": "p", "ranges": [rng()], "severity": 1,
                                      "likelihood": 1, "day": 4, "extra": 1}), 422)
    # package need not have a release
    good(advisory("NR", "never-released", [rng()], day=4), 201)


@test()
def exploited_behaviour():
    reset()
    good(advisory("A1", "libz", [rng("1.0.0", "1.2.0")], day=1), 201)
    b = good(post("feed", "/advisories/A1/exploited", {"day": 9}))
    eq(b["advisory"]["exploited_day"], 9)
    eq(b["advisory"]["advisory_id"], "A1")
    err(post("feed", "/advisories/A1/exploited", {"day": 10}), 409, "already_exploited")
    eq(good(get("ops", "/advisories/A1"))["advisory"]["exploited_day"], 9)
    err(post("feed", "/advisories/Nope/exploited", {"day": 10}), 404, "not_found")


@test()
def tokens_behaviour():
    reset()
    r = post("ops", "/tokens", {"team_id": "t1", "token": "n-t1", "day": 12})
    eq(good(r), {"token": {"team_id": "t1", "day": 12}})
    ok("n-t1" not in r.text, "answer repeats the token")
    err(get("t1", "/deployments/d1") if False else call("GET", "/deployments/d1", "tok-t1"), 401)
    good(call("GET", "/deployments/d1", "n-t1"))
    err(call("GET", "/exposures", "tok-t1"), 401)
    # taken: held now, held before, other roles
    for tk in ("n-t1", "tok-t1", "tok-t2", "feed-0", "scan-0", "ops-0"):
        err(post("ops", "/tokens", {"team_id": "t2", "token": tk, "day": 12}), 409, "token_taken")
        err(post("ops", "/tokens", {"role": "feed", "token": tk, "day": 12}), 409, "token_taken")
    good(post("ops", "/tokens", {"role": "feed", "token": "feed-1", "day": 12}))
    err(call("POST", "/releases", "feed-0", {"package": "a", "version": "1.0.0", "day": 12}), 401)
    good(call("POST", "/releases", "feed-1", {"package": "a", "version": "1.0.0", "day": 12}), 201)
    err(post("ops", "/tokens", {"role": "scanner", "token": "feed-0", "day": 12}), 409, "token_taken")
    good(post("ops", "/tokens", {"role": "scanner", "token": "scan-1", "day": 13}))
    good(call("POST", "/deployments/d1/scans", "scan-1", {"day": 13, "packages": []}))
    err(call("POST", "/deployments/d1/scans", "scan-0", {"day": 13, "packages": []}), 401)
    # same caller changing token twice; first replaced token stays taken
    good(post("ops", "/tokens", {"role": "scanner", "token": "scan-2", "day": 13}))
    err(post("ops", "/tokens", {"role": "scanner", "token": "scan-0", "day": 13}), 409, "token_taken")
    err(post("ops", "/tokens", {"role": "scanner", "token": "scan-1", "day": 13}), 409, "token_taken")
    err(post("ops", "/tokens", {"role": "scanner", "token": "scan-2", "day": 13}), 409, "token_taken")
    # validation
    for body in ({"token": "q", "day": 13},
                 {"role": "feed", "team_id": "t1", "token": "q", "day": 13},
                 {"role": "team", "token": "q", "day": 13},
                 {"role": "feed", "token": "q", "day": 13, "x": 1},
                 {"team_id": "t1", "token": "", "day": 13},
                 {"team_id": "t1", "token": 5, "day": 13},
                 {"team_id": "t1", "day": 13},
                 {"team_id": "t1", "token": "q"},
                 {"team_id": 5, "token": "q", "day": 13},
                 {"role": 5, "token": "q", "day": 13},
                 {"role": "feed", "token": "q", "day": -1},
                 {"feed": True, "scanner": True, "token": "q", "day": 13}):
        err(post("ops", "/tokens", body), 422, "validation_failed")
    err(post("ops", "/tokens", {"team_id": "nope", "token": "q", "day": 13}), 404, "not_found")
    # the refused ones did not rotate anything
    good(call("GET", "/deployments/d3", T["ops"]))
    good(call("GET", "/deployments/d1", "n-t1"))
    eq(good(get("ops", "/summary"))["day"], 13)


@test("soft")
def tokens_role_ops_refused():
    reset()
    r = post("ops", "/tokens", {"role": "ops", "token": "q-ops", "day": 0})
    ok(r.status == 422, f"role ops should be refused 422, got {r}")
