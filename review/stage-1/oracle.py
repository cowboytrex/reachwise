"""Independent model of exposure stage 1 (spec sections 1-11 and the 14 policy).
Written from the spec only. Used by verify.py as an oracle for differential checks."""
import re

VER = re.compile(r"^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$")


def vt(v):
    return tuple(int(x) for x in v.split("."))


def inside(v, ranges):
    x = vt(v)
    for r in ranges:
        lo, hi = r["introduced"], r["fixed"]
        if (lo is None or x >= vt(lo)) and (hi is None or x < vt(hi)):
            return True
    return False


def fix_days(sev):
    return 7 if sev >= 90 else 30 if sev >= 70 else 90 if sev >= 40 else 180


class Model:
    def __init__(self, reset):
        self.deps = {d["deployment_id"]: {"team": d["team_id"], "crit": d["criticality"],
                                          "win": set(d["windows"]), "pk": {}, "last": None}
                     for d in reset["deployments"]}
        self.rel = {}          # package -> set(version)
        self.adv = {}          # id -> dict
        self.exp = {}          # (dep, adv) -> {"opened":, "fix_by":}
        self.day = 0
        self.plans = set()

    # ---- events -------------------------------------------------------
    def release(self, pkg, ver, day):
        self.rel.setdefault(pkg, set()).add(ver)
        self.day = max(self.day, day)

    def advisory(self, aid, pkg, ranges, sev, lik, day):
        self.adv[aid] = {"package": pkg, "ranges": ranges, "sev": sev, "lik": lik,
                         "pub": day, "xday": None}
        self.day = max(self.day, day)
        self.refresh(self.deps, day)

    def exploit(self, aid, day):
        self.adv[aid]["xday"] = day
        self.day = max(self.day, day)

    def scan(self, dep, pkgs, day):
        d = self.deps[dep]
        d["pk"] = dict(pkgs)
        d["last"] = day
        self.day = max(self.day, day)
        self.refresh([dep], day)

    def change(self, dep, day, crit=None, win=None):
        d = self.deps[dep]
        if crit is not None:
            d["crit"] = crit
        if win is not None:
            d["win"] = set(win)
        self.day = max(self.day, day)

    def refresh(self, deps, day):
        for dep in deps:
            pk = self.deps[dep]["pk"]
            for aid, a in self.adv.items():
                holds = a["package"] in pk and inside(pk[a["package"]], a["ranges"])
                key = (dep, aid)
                if holds and key not in self.exp:
                    self.exp[key] = {"opened": day, "fix_by": day + fix_days(a["sev"])}
                elif not holds and key in self.exp:
                    del self.exp[key]

    # ---- views --------------------------------------------------------
    def weight(self, dep, aid, d, crit=None, fix_by=None):
        a = self.adv[aid]
        c = self.deps[dep]["crit"] if crit is None else crit
        fb = self.exp[(dep, aid)]["fix_by"] if fix_by is None else fix_by
        w = c * a["sev"]
        if a["xday"] is not None and a["xday"] <= d:
            w *= 10
        if d > fb:
            w *= 5
        return w

    def exposures(self, team=None, dep=None):
        out = []
        for (dp, aid) in sorted(self.exp):
            if team and self.deps[dp]["team"] != team:
                continue
            if dep and dp != dep:
                continue
            e, a = self.exp[(dp, aid)], self.adv[aid]
            out.append({"deployment_id": dp, "advisory_id": aid, "package": a["package"],
                        "version": self.deps[dp]["pk"][a["package"]],
                        "opened_day": e["opened"], "fix_by": e["fix_by"],
                        "exploited": a["xday"] is not None, "overdue": self.day > e["fix_by"]})
        return out

    def summary(self):
        ex = self.exposures()
        return {"day": self.day, "open_exposures": len(ex),
                "overdue": sum(1 for e in ex if e["overdue"]),
                "exploited_open": sum(1 for e in ex if e["exploited"]),
                "risk": sum(self.weight(e["deployment_id"], e["advisory_id"], self.day)
                            for e in ex)}

    # ---- plans --------------------------------------------------------
    def newer(self, dep, pkg):
        cur = self.deps[dep]["pk"][pkg]
        return sorted((v for v in self.rel.get(pkg, ()) if vt(v) > vt(cur)), key=vt)

    def policy(self, day, slots):
        cand = []
        for (dp, aid) in self.exp:
            if day % 7 not in self.deps[dp]["win"]:
                continue
            a = self.adv[aid]
            ok = [v for v in self.newer(dp, a["package"]) if not inside(v, a["ranges"])]
            if ok:
                cand.append((-self.weight(dp, aid, day), dp, aid, ok[0]))
        cand.sort()
        plan = {}
        for _, dp, aid, v in cand:
            if len(plan) >= slots:
                break
            k = (dp, self.adv[aid]["package"])
            if k not in plan:
                plan[k] = v
        return plan

    def plan(self, day):
        # a 201 plan response raises the highest accepted day (stage-1 spec, Versions section)
        self.day = max(self.day, day)

    def problems(self, plan_upgrades, day, slots):
        """Rule 3 and 4 violations of a service plan (list of upgrades dicts)."""
        bad, used = [], {}
        if len(plan_upgrades) > slots:
            bad.append("more upgrades than slots")
        for u in plan_upgrades:
            dp, pkg, v = u["deployment_id"], u["package"], u["version"]
            k = (dp, pkg)
            if k in used:
                bad.append(f"two upgrades for {k}")
            used[k] = v
            if dp not in self.deps:
                bad.append(f"unknown deployment {dp}")
                continue
            if day % 7 not in self.deps[dp]["win"]:
                bad.append(f"{dp} not in window on day {day}")
            if pkg not in self.deps[dp]["pk"]:
                bad.append(f"{dp} does not run {pkg}")
                continue
            if v not in self.rel.get(pkg, ()):
                bad.append(f"{pkg} {v} not released")
            elif vt(v) <= vt(self.deps[dp]["pk"][pkg]):
                bad.append(f"{pkg} {v} not newer than running")
        if len(plan_upgrades) < slots:
            for (dp, aid) in self.exp:
                a = self.adv[aid]
                if day % 7 not in self.deps[dp]["win"] or (dp, a["package"]) in used:
                    continue
                if any(not inside(v, a["ranges"]) for v in self.newer(dp, a["package"])):
                    bad.append(f"rule 4: {dp}/{aid} closable but plan has {len(plan_upgrades)}<{slots}")
        return bad

    def after_loss(self, upgrades, day):
        """Weight of every exposure that holds once the plan is carried out on `day`.
        upgrades: dict (dep,pkg)->version."""
        total = 0
        for dp, d in self.deps.items():
            pk = dict(d["pk"])
            for (u, p), v in upgrades.items():
                if u == dp:
                    pk[p] = v
            for aid, a in self.adv.items():
                if a["package"] in pk and inside(pk[a["package"]], a["ranges"]):
                    if (dp, aid) in self.exp:
                        total += self.weight(dp, aid, day)
                    else:
                        total += self.weight(dp, aid, day, fix_by=day + fix_days(a["sev"]))
        return total
