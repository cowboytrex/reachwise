"""In-memory domain state and the pure mutations on it (stage 1 plus stage-2 ecosystems, yanks
and freezes). Every mutation is deterministic given its validated input, so the write-ahead log
can be replayed to rebuild the exact state after a restart or an import."""
import bisect

from . import versions
from .validate import clean_ranges, in_ranges, need_version

BANDS = ((90, 7), (70, 30), (40, 90), (0, 180))


def fix_days(severity):
    for floor, days in BANDS:
        if severity >= floor:
            return days
    return 180


class Rec:
    """One released version of a package (equal versions are one record)."""
    __slots__ = ("ver", "text", "yank_day")

    def __init__(self, ver, text, yank_day=None):
        self.ver = ver
        self.text = text
        self.yank_day = yank_day

    def __lt__(self, other):
        return self.ver < other.ver


class Dep:
    __slots__ = ("deployment_id", "team_id", "criticality", "windows", "packages",
                 "last_scan_day", "freezes")

    def __init__(self, deployment_id, team_id, criticality, windows):
        self.deployment_id = deployment_id
        self.team_id = team_id
        self.criticality = criticality
        self.windows = list(windows)
        self.packages = {}          # (ecosystem, package) -> version text
        self.last_scan_day = None
        self.freezes = []           # [(from, until)]

    def frozen(self, day):
        return any(a <= day <= b for a, b in self.freezes)

    def ordered(self):
        return sorted(self.packages)

    def json(self):
        return {"deployment_id": self.deployment_id, "team_id": self.team_id,
                "criticality": self.criticality, "windows": list(self.windows),
                "packages": [{"ecosystem": e, "package": p, "version": self.packages[(e, p)]}
                             for e, p in self.ordered()],
                "last_scan_day": self.last_scan_day}


class State:
    def __init__(self, reset):
        self.reset = reset
        self.tokens = {}            # token -> caller ("feed", "scanner", "ops", "team:<id>")
        self.current = {}           # caller -> its current token
        self.ever = set()           # every token ever held
        self.team_ids = set()
        self.deps = {}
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
        self.releases = {}          # (eco, package) -> sorted [Rec]
        self.advisories = {}        # id -> (adv dict, parsed ranges)
        self.adv_by_pkg = {}        # (eco, package) -> [advisory id]
        self.cover_cache = {}       # (eco, package) -> {version text -> frozenset(ids)}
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

    # ---- releases ---------------------------------------------------------------------

    def find_release(self, eco, pkg, ver):
        """The Rec of the release equal to `ver` (same version), or None."""
        lst = self.releases.get((eco, pkg))
        if not lst:
            return None
        i = bisect.bisect_left(lst, Rec(ver, None))
        if i < len(lst) and not (ver < lst[i].ver):
            return lst[i]
        return None

    def apply_release(self, b):
        eco = b.get("ecosystem", "plain")
        pkg = b["package"]
        text, ver = need_version(b["version"], eco)
        lst = self.releases.setdefault((eco, pkg), [])
        bisect.insort(lst, Rec(ver, text))

    def has_release(self, eco, pkg, text):
        ver = versions.make(eco, text)
        return ver is not None and self.find_release(eco, pkg, ver) is not None

    def apply_yank(self, b):
        eco = b.get("ecosystem", "plain")
        ver = versions.make(eco, b["version"])
        rec = self.find_release(eco, b["package"], ver)
        rec.yank_day = b["day"]
        return rec

    def targets_after(self, eco, pkg, running_ver):
        """Released, not yanked versions strictly newer than `running_ver` (oldest first)."""
        lst = self.releases.get((eco, pkg), [])
        i = bisect.bisect_right(lst, Rec(running_ver, None))
        return [r for r in lst[i:] if r.yank_day is None]

    # ---- advisories -------------------------------------------------------------------

    def apply_advisory(self, b):
        eco = b.get("ecosystem", "plain")
        pkg = b["package"]
        ranges, parsed = clean_ranges(eco, b["ranges"])
        adv = {"advisory_id": b["advisory_id"], "ecosystem": eco, "package": pkg,
               "ranges": ranges, "severity": b["severity"], "likelihood": b["likelihood"],
               "published_day": b["day"], "exploited_day": None}
        self.advisories[adv["advisory_id"]] = (adv, parsed)
        self.adv_by_pkg.setdefault((eco, pkg), []).append(adv["advisory_id"])
        self.cover_cache.pop((eco, pkg), None)
        day = b["day"]
        for dep_id in self.dep_order:
            dep = self.deps[dep_id]
            ver = dep.packages.get((eco, pkg))
            if ver is not None and in_ranges(versions.make(eco, ver), parsed):
                self.exposures[dep_id][adv["advisory_id"]] = {
                    "ecosystem": eco, "package": pkg, "version": ver, "opened_day": day,
                    "fix_by": day + fix_days(adv["severity"])}
        return adv

    def apply_exploited(self, advisory_id, day):
        adv = self.advisories[advisory_id][0]
        adv["exploited_day"] = day
        return adv

    def cover(self, eco, pkg, text):
        """Ids of the advisories of (eco, pkg) whose ranges contain version text `text`."""
        cache = self.cover_cache.setdefault((eco, pkg), {})
        got = cache.get(text)
        if got is None:
            ver = versions.make(eco, text)
            got = frozenset(a for a in self.adv_by_pkg.get((eco, pkg), ())
                            if in_ranges(ver, self.advisories[a][1]))
            cache[text] = got
        return got

    # ---- deployments ------------------------------------------------------------------

    def apply_scan(self, dep_id, day, packages):
        """`packages`: {(eco, pkg): text}."""
        dep = self.deps[dep_id]
        dep.packages = {k: packages[k] for k in sorted(packages)}
        dep.last_scan_day = day
        holding = {}
        for (eco, pkg), text in dep.packages.items():
            for aid in self.cover(eco, pkg, text):
                holding[aid] = (eco, pkg, text)
        cur = self.exposures[dep_id]
        for aid in [a for a in cur if a not in holding]:
            del cur[aid]
        for aid, (eco, pkg, text) in holding.items():
            e = cur.get(aid)
            if e is not None:
                e["version"] = text
            else:
                cur[aid] = {"ecosystem": eco, "package": pkg, "version": text,
                            "opened_day": day,
                            "fix_by": day + fix_days(self.advisories[aid][0]["severity"])}
        return dep

    def apply_change(self, dep_id, b):
        dep = self.deps[dep_id]
        if "criticality" in b:
            dep.criticality = b["criticality"]
        if "windows" in b:
            dep.windows = list(b["windows"])
        return dep

    def apply_freeze(self, b):
        dep = self.deps[b["deployment_id"]]
        dep.freezes.append((b["from"], b["until"]))
        return dep

    def apply_token(self, b):
        if "feed" in b:
            caller = "feed"
        elif "scanner" in b:
            caller = "scanner"
        else:
            caller = "team:" + b["team_id"]
        self._give(caller, b["token"])

    # ---- reading ----------------------------------------------------------------------

    def exposure_json(self, dep_id, aid, e):
        adv = self.advisories[aid][0]
        return {"deployment_id": dep_id, "advisory_id": aid, "ecosystem": e["ecosystem"],
                "package": e["package"], "version": e["version"],
                "opened_day": e["opened_day"], "fix_by": e["fix_by"],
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

    # ---- replay of one logged operation -----------------------------------------------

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
                self.apply_scan(rec["i"], b["day"],
                                {(x.get("ecosystem", "plain"), x["package"]): x["version"]
                                 for x in b["packages"]})
            elif n == "change":
                self.apply_change(rec["i"], b)
            elif n == "yank":
                self.apply_yank(b)
            elif n == "freeze":
                self.apply_freeze(b)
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
