"""Patch planner (spec section 10, rules 3 and 4 of section 1).

Each (deployment, package) pair is an independent item costing one slot. For every pair whose
deployment has the plan's day in its windows and has open exposures on that package, the
best target is chosen among released versions newer than the running one that close at least
one open exposure: it maximises (weight closed - weight of exposures the target would newly
open), ties going to the newest version. Items are then taken by descending net value, so
the slots are used by the largest closed weight per upgrade; negative items come last and are
used only because rule 4 forbids leaving a slot empty while a closing upgrade exists.
"""
import bisect
import math

from .validate import parse_version


def _exploit_factor(adv, day):
    """Expected multiplier of an advisory's weight: 10 once exploited, else the chance that
    it will still be exploited, mixed in."""
    xd = adv["exploited_day"]
    if xd is not None and xd <= day:
        return 10.0
    p = adv["likelihood"] / 1000.0
    age = max(day - adv["published_day"] - 1, 0)
    survive = math.exp(-age / 10.0)
    denom = (1.0 - p) + p * survive
    q = (p * survive / denom) if denom > 0 else 0.0
    return 1.0 + 9.0 * q


def make_plan(state, day, slots):
    wd = day % 7
    items = []
    for dep_id in state.dep_order:
        dep = state.deps[dep_id]
        exps = state.exposures[dep_id]
        if not exps or wd not in dep.windows:
            continue
        by_pkg = {}
        for aid, e in exps.items():
            by_pkg.setdefault(e["package"], []).append((aid, e))
        for pkg in sorted(by_pkg):
            running = dep.packages[pkg]
            opened_w, factor = {}, {}
            for aid, e in by_pkg[pkg]:
                adv = state.advisories[aid][0]
                f = _exploit_factor(adv, day)
                factor[aid] = f
                opened_w[aid] = dep.criticality * adv["severity"] * f * \
                    (5 if day + 2 > e["fix_by"] else 1)
            open_ids = set(opened_w)
            versions = state.rel_sorted.get(pkg, [])
            start = bisect.bisect_right(versions, (parse_version(running), "\uffff"))
            best = None
            for vt, vs in versions[start:]:
                cov = state.cover(pkg, vs)
                closing = open_ids - cov
                if not closing:
                    continue
                gain = sum(opened_w[a] for a in closing)
                for a in cov:
                    if a not in open_ids:
                        adv = state.advisories[a][0]
                        gain -= dep.criticality * adv["severity"] * _exploit_factor(adv, day)
                key = (gain, vt)
                if best is None or key > best[0]:
                    best = (key, vs)
            if best is not None:
                items.append((-best[0][0], dep_id, pkg, best[1]))
    items.sort()
    return [{"deployment_id": d, "package": p, "version": v}
            for _, d, p, v in items[:slots]]
