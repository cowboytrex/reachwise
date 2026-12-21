# Reviewer: E18-8 sealed plan, derived from v2.2 (d43dfcc, §9)

Derived before inspecting any implementation. Source: design/stage-2-contract-v2.md §9 only.

Cases:
- E18-8a: (a) has higher current-day after-plan loss, lower quarter total → response = (a)'s upgrades.
- E18-8b: (a) has lower current-day loss, higher quarter total → response = (b)'s upgrades.
- E18-8c: equal quarter totals → response = (b)'s upgrades.
- E18-8d: each day's choice equals a fresh call on that day's state (determinism across the quarter).

Also re-run (on the new hash): E18-7 per-seed gate, seeds 0-29, equal = not worse, with seeds 25 and 28 reported; and E18-4..6 from the v2.1 text carried by v2.2 (E18-3 tie rule now defers to the quarter total, equal → (b)).

Pass criteria: all four E18-8 cases pass, E18-7 holds on all 30 seeds, E18-4..6 pass.
