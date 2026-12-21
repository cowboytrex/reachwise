"""Patch planner (stage-1 spec section 10, rules 3 and 4 of section 1, stage-2 slot model).

Each (deployment, package) pair is an independent item. For every pair whose deployment has the
plan's day in its windows, is not frozen on that day, and has open exposures on that package,
the best target is chosen among released, not yanked versions newer than the running one that
close at least one open exposure: it maximises (weight closed - weight of exposures the target
would newly open), ties going to the newest version. Items are then taken by descending net
value. An upgrade to a wren, heron or crane version takes one slot shared by every upgrade of
that package to that same version; a plain upgrade takes its own slot. Each (deployment,
package) pair takes at most one upgrade. Negative items come last and are used only because
rule 4 forbids leaving a slot empty while a closing upgrade exists.
"""
import math

from . import versions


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
        if not exps or wd not in dep.windows or dep.frozen(day):
            continue
        by_pair = {}
        for aid, e in exps.items():
            by_pair.setdefault((e["ecosystem"], e["package"]), []).append((aid, e))
        for eco, pkg in sorted(by_pair):
            running = dep.packages[(eco, pkg)]
            run_ver = versions.make(eco, running)
            opened_w = {}
            for aid, e in by_pair[(eco, pkg)]:
                adv = state.advisories[aid][0]
                f = _exploit_factor(adv, day)
                opened_w[aid] = dep.criticality * adv["severity"] * f * \
                    (5 if day + 2 > e["fix_by"] else 1)
            open_ids = set(opened_w)
            best = None
            for idx, rec in enumerate(state.targets_after(eco, pkg, run_ver)):
                cov = state.cover(eco, pkg, rec.text)
                closing = open_ids - cov
                if not closing:
                    continue
                gain = sum(opened_w[a] for a in closing)
                for a in cov:
                    if a not in open_ids:
                        adv = state.advisories[a][0]
                        gain -= dep.criticality * adv["severity"] * _exploit_factor(adv, day)
                key = (gain, idx)
                if best is None or key > best[0]:
                    best = (key, rec)
            if best is not None:
                items.append((-best[0][0], dep_id, eco, pkg, best[1].text))
    items.sort()
    out, used_pair, used_release, count = [], set(), set(), 0
    for _, dep_id, eco, pkg, text in items:
        if (dep_id, eco, pkg) in used_pair:
            continue
        release = (eco, pkg, text)
        cost = 0 if (eco != "plain" and release in used_release) else 1
        if count + cost > slots:
            continue
        used_pair.add((dep_id, eco, pkg))
        used_release.add(release)
        count += cost
        out.append({"deployment_id": dep_id, "ecosystem": eco, "package": pkg,
                    "version": text})
    return out
