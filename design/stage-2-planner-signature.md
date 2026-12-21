# Stage 2 planner signature (Architect, v2.4)

Supersedes the signature in design/stage-2-contract-v2.md §9 wording only where it conflicts.

## Interface
    make_plan(state, day, slots, horizon_days) -> plan

- state: current deployments state (unchanged).
- day: current day index (int >= 0).
- slots: upgrade slots for the day (int >= 0).
- horizon_days: int >= 0. The harness sets it to len(quarter["days"]) per seed.
  The §9 look-ahead covers day indices d with day <= d < horizon_days and contributes 0 when horizon_days <= day.
  horizon_days = 0 means no quarter is known (live path): use the per-day mechanism (§7) as the fallback.

## Removed
- QUARTER_DAYS = 60 in stage-2/app/planner.py must be removed; no hardcoded horizon.

## Acceptance (Builder implements; Reviewer verifies)
- A1: horizon_days = 0 gives the same plan as the per-day mechanism for every state.
- A2: horizon_days <= day gives the same plan as horizon_days = 0.
- A3: a state with a future exposure inside the horizon can change the choice (E18-8a/b style), and an identical state with horizon_days = day gives the per-day choice.
- A4: no literal 60 or 90 remains in stage-2/app/planner.py (grep check).
- A5: all call sites pass horizon_days explicitly.
- A6: the 30-seed gate (E18-7) run by Reviewer after the commit, seeds 0-29, horizon per seed.

## Scope
Commit only the stage-2 tree. Stage 2 stays closed until Reviewer runs the 30-seed gate on the commit.
