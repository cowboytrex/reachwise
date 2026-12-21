"""In-memory domain state and the pure mutations on it.

Every mutation here is deterministic given its (already validated) input, so the write-ahead
log can be replayed to rebuild the exact state after a restart or an import.
"""
import bisect

from .validate import clean_ranges, in_ranges, parse_version

BANDS = ((90, 7), (70, 30), (40, 90), (0, 180))


def fix_days(severity):
    for floor, days in BANDS:
        if severity >= floor:
            return days
    return 180


class Dep:
    __slots__ = ("deployment_id", "team_id", "criticality", "windows", "packages",
                 "last_scan_day")

    def __init__(self, deployment_id, team_id, criticality, windows):
        self.deployment_id = deployment_id
        self.team_id = team_id
        self.criticality = criticality
        self.windows = list(windows)
        self.packages = {}          # package -> version text, kept in package order
        self.last_scan_day = None

    def json(self):
        return {"deployment_id": self.deployment_id, "team_id": self.team_id,
                "criticality": self.criticality, "windows": list(self.windows),
                "packages": [{"package": p, "version": v} for p, v in self.packages.items()],
                "last_scan_day": self.last_scan_day}


class State:
    def __init__(self, reset):
        self.reset = reset
        self.tokens = {}            # token -> caller ("feed", "scanner", "ops", "team:<id>")
        self.current = {}           # caller -> its current token
        self.ever = set()           # every token ever held
        self.team_ids = set()
        self.deps = {}
        self.dep_order = []
        for t in reset["teams"]:
            self.team_ids.add(t["team_id"])
            self._give("team:" + t["team_id"], t["token"])
        self._give("feed", reset["feed_token"])
        self._give("scanner", reset["scanner_token"])
        self._give("ops", reset["ops_token"])
        for d in reset["deployments"]:
            self.deps[d["deployment_id"]] = Dep(d["deployment_id"], d["team_id"],
                                                d["criticality"], d["windows"])
        self.dep_order = sorted(self.deps)
        self.exposures = {d: {} for d in self.deps}   # dep -> advisory -> exposure
        self.releases = {}          # package -> set of version text
        self.rel_sorted = {}        # package -> sorted [(tuple, text)]
        self.advisories = {}
        self.adv_by_pkg = {}
        self.cover_cache = {}       # package -> {version text -> frozenset(advisory ids)}
        self.plans = {}
        self.highest = 0
        self.idem = {}              # (caller, key) -> (path, canonical body, status, response)
        self.ops = []               # completed operation records, for export

    # ---- tokens -------------------------------------------------------------------

    def _give(self, caller, token):
        old = self.current.get(caller)
        if old is not None:
            self.tokens.pop(old, None)
        self.tokens[token] = caller
        self.current[caller] = token
        self.ever.add(token)

    # ---- releases / advisories ------------------------------------------------------

    def apply_release(self, b):
        pkg, ver = b["package"], b["version"]
        self.releases.setdefault(pkg, set()).add(ver)
        bisect.insort(self.rel_sorted.setdefault(pkg, []), (parse_version(ver), ver))

    def has_release(self, pkg, ver):
        return ver in self.releases.get(pkg, ())

    def apply_advisory(self, b):
        ranges, parsed = clean_ranges(b["ranges"])
        adv = {"advisory_id": b["advisory_id"], "package": b["package"], "ranges": ranges,
               "severity": b["severity"], "likelihood": b["likelihood"],
               "published_day": b["day"], "exploited_day": None}
        self.advisories[adv["advisory_id"]] = (adv, parsed)
        self.adv_by_pkg.setdefault(adv["package"], []).append(adv["advisory_id"])
        self.cover_cache.pop(adv["package"], None)
        day = b["day"]
        for dep_id in self.dep_order:
            dep = self.deps[dep_id]
            ver = dep.packages.get(adv["package"])
            if ver is not None and in_ranges(parse_version(ver), parsed):
                self.exposures[dep_id][adv["advisory_id"]] = {
                    "package": adv["package"], "version": ver, "opened_day": day,
                    "fix_by": day + fix_days(adv["severity"])}
        return adv

    def apply_exploited(self, advisory_id, day):
        adv = self.advisories[advisory_id][0]
        adv["exploited_day"] = day
        return adv

    def cover(self, pkg, ver):
        """Ids of the advisories of `pkg` whose ranges contain version text `ver`."""
        cache = self.cover_cache.setdefault(pkg, {})
        got = cache.get(ver)
        if got is None:
            vt = parse_version(ver)
            got = frozenset(a for a in self.adv_by_pkg.get(pkg, ())
                            if in_ranges(vt, self.advisories[a][1]))
            cache[ver] = got
        return got

    # ---- deployments ----------------------------------------------------------------

    def apply_scan(self, dep_id, day, packages):
        dep = self.deps[dep_id]
        dep.packages = {p: packages[p] for p in sorted(packages)}
        dep.last_scan_day = day
        holding = {}
        for pkg, ver in dep.packages.items():
            for aid in self.cover(pkg, ver):
                holding[aid] = (pkg, ver)
        cur = self.exposures[dep_id]
        for aid in [a for a in cur if a not in holding]:
            del cur[aid]
        for aid, (pkg, ver) in holding.items():
            e = cur.get(aid)
            if e is not None:
                e["version"] = ver
            else:
                cur[aid] = {"package": pkg, "version": ver, "opened_day": day,
                            "fix_by": day + fix_days(self.advisories[aid][0]["severity"])}
        return dep

    def apply_change(self, dep_id, b):
        dep = self.deps[dep_id]
        if "criticality" in b:
            dep.criticality = b["criticality"]
        if "windows" in b:
            dep.windows = list(b["windows"])
        return dep

    def apply_token(self, b):
        caller = b["role"] if "role" in b else "team:" + b["team_id"]
        self._give(caller, b["token"])

    # ---- reading --------------------------------------------------------------------

    def exposure_json(self, dep_id, aid, e):
        adv = self.advisories[aid][0]
        return {"deployment_id": dep_id, "advisory_id": aid, "package": e["package"],
                "version": e["version"], "opened_day": e["opened_day"], "fix_by": e["fix_by"],
                "exploited": adv["exploited_day"] is not None,
                "overdue": self.highest > e["fix_by"]}

    def weight(self, dep, aid, e, day):
        adv = self.advisories[aid][0]
        w = dep.criticality * adv["severity"]
        if adv["exploited_day"] is not None and adv["exploited_day"] <= day:
            w *= 10
        if day > e["fix_by"]:
            w *= 5
        return w

    def summary(self):
        day = self.highest
        n = overdue = exploited = risk = 0
        for dep_id in self.dep_order:
            dep = self.deps[dep_id]
            for aid, e in self.exposures[dep_id].items():
                n += 1
                if day > e["fix_by"]:
                    overdue += 1
                if self.advisories[aid][0]["exploited_day"] is not None:
                    exploited += 1
                risk += self.weight(dep, aid, e, day)
        return {"day": day, "open_exposures": n, "overdue": overdue,
                "exploited_open": exploited, "risk": risk}

    # ---- replay of one logged operation ---------------------------------------------

    def replay(self, rec):
        """Apply a logged operation. Refusals only fill the idempotency table."""
        status = rec["s"]
        if rec["c"] is not None and rec["k"] is not None:
            canon = "raw:" + rec["raw"] if "raw" in rec else canonical(rec["b"])
            self.idem[(rec["c"], rec["k"])] = (rec["p"], canon, status, rec["r"])
        if status in (200, 201):
            n, b = rec["n"], rec["b"]
            if n == "release":
                self.apply_release(b)
            elif n == "advisory":
                self.apply_advisory(b)
            elif n == "exploited":
                self.apply_exploited(rec["i"], b["day"])
            elif n == "scan":
                self.apply_scan(rec["i"], b["day"], {x["package"]: x["version"]
                                                     for x in b["packages"]})
            elif n == "change":
                self.apply_change(rec["i"], b)
            elif n == "token":
                self.apply_token(b)
            elif n == "plan":
                self.plans[b["day"]] = rec["r"]["plan"]
            else:
                raise ValueError("unknown operation")
            if b["day"] > self.highest:
                self.highest = b["day"]
        self.ops.append(rec)


def canonical(obj):
    import json
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))
