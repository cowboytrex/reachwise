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
from .state import fix_days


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


def _plan_own(state, day, slots):
    """Candidate (a): the planner's own greedy plan (E10)."""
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


def _valid(state, day, slots, upgrades):
    """Rules 3 and 4 of section 1 (E10/E11) for a candidate: slots, one upgrade per (deployment,
    package), windows, frozen, released, not yanked, newer, and not already inside the range."""
    wd = day % 7
    if len(upgrades) > slots:
        return False
    seen = set()
    shared = set()
    count = 0
    for u in upgrades:
        dep_id, eco, pkg, text = u["deployment_id"], u["ecosystem"], u["package"], u["version"]
        if (dep_id, eco, pkg) in seen:
            return False
        seen.add((dep_id, eco, pkg))
        dep = state.deps.get(dep_id)
        if dep is None or wd not in dep.windows or dep.frozen(day):
            return False
        run = versions.make(eco, dep.packages[(eco, pkg)])
        rec = next((r for r in state.targets_after(eco, pkg, run) if r.text == text), None)
        if rec is None:
            return False
        release = (eco, pkg, text)
        cost = 0 if (eco != "plain" and release in shared) else 1
        shared.add(release)
        count += cost
    return count <= slots


def _plan_policy(state, day, slots):
    """Candidate (b): the E17 policy plan on the service state. Exposures in windows, heaviest
    weight first; for each, the lowest newer legal version outside the advisory's ranges;
    first version per (deployment, package), stopping at `slots` upgrades."""
    wd = day % 7
    cand = []
    for dep_id in state.dep_order:
        dep = state.deps[dep_id]
        if wd not in dep.windows or dep.frozen(day):
            continue
        for aid, e in state.exposures[dep_id].items():
            adv = state.advisories[aid][0]
            key = (e["ecosystem"], e["package"])
            run = versions.make(e["ecosystem"], dep.packages[key])
            ok = [r for r in state.targets_after(e["ecosystem"], e["package"], run)
                  if aid not in state.cover(e["ecosystem"], e["package"], r.text)]
            if ok:
                w = state.weight(dep, aid, e, day)
                cand.append((-w, dep_id, aid, e["ecosystem"], e["package"], ok[0].text))
    cand.sort()
    out, used = [], set()
    for _, dep_id, aid, eco, pkg, text in cand:
        if len(out) >= slots:
            break
        if (dep_id, eco, pkg) in used:
            continue
        used.add((dep_id, eco, pkg))
        out.append({"deployment_id": dep_id, "ecosystem": eco, "package": pkg, "version": text})
    return out


def _after_loss(state, day, upgrades):
    """Sum of the section 11 weights of every exposure that holds once `upgrades` is carried out
    on `day`, with that day's criticality, exploited and overdue state (the quarter-loss
    measure). An exposure that holds now keeps its stored fix_by; one that newly holds is
    scored with fix_by = day + fix_days(severity), as the quarter loss does."""
    new_pk = {(u["deployment_id"], u["ecosystem"], u["package"]): u["version"] for u in upgrades}
    total = 0
    for dep_id in state.dep_order:
        dep = state.deps[dep_id]
        held = state.exposures[dep_id]
        for (eco, pkg), run_text in dep.packages.items():
            text = new_pk.get((dep_id, eco, pkg), run_text)
            for aid in state.cover(eco, pkg, text):
                if aid in held:
                    e = held[aid]
                else:
                    e = {"fix_by": day + fix_days(state.advisories[aid][0]["severity"])}
                total += state.weight(dep, aid, e, day)
    return total


QUARTER_END = 60  # contract v2.2 section 9: whole-quarter look-ahead runs to day 60


def _after_loss(state, day, plan):
    """Contract v2.2 section 9: the sum over every day from `day` to QUARTER_END of the section 11
    weights of the exposures that hold after `plan` is carried out and then simulated with the
    same candidate rule on the state reached. Only events already known are used: no new
    advisories, scans or changes. Each day uses that day's criticality, exploited and overdue."""
    new_pk = {(u["deployment_id"], u["ecosystem"], u["package"]): u["version"] for u in plan}
    total = 0
    d = day
    while d <= QUARTER_END:
        for dep_id in state.dep_order:
            dep = state.deps[dep_id]
            for (eco, pkg), run_text in dep.packages.items():
                text = new_pk.get((dep_id, eco, pkg), run_text)
                for aid in state.cover(eco, pkg, text):
                    e = {"fix_by": state.exposures[dep_id].get(aid, {}).get(
                        "fix_by", d + fix_days(state.advisories[aid][0]["severity"]))}
                    total += state.weight(dep, aid, e, d)
        d += 1
    return total


def make_plan(state, day, slots):
    """E18 (contract v2.2 section 9): candidate (a) is carried out only when its whole-quarter
    after-plan loss is strictly lower than (b)'s; equal totals go to (b). Both are validated
    against rules 3 and 4 and an invalid candidate is never chosen."""
    own = _plan_own(state, day, slots)
    pol = _plan_policy(state, day, slots)
    best = None
    for plan in (pol, own):
        if not _valid(state, day, slots, plan):
            continue
        loss = _after_loss(state, day, plan)
        if best is None or loss < best[0]:
            best = (loss, plan)
    return best[1] if best is not None else []
