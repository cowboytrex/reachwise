# Stage-1 defect log (Reviewer)

## DEF-S1-WAL-1: stage-1 engine truncates at an unparseable complete WAL line
- Contract: stage-1 D14(b) (design/stage-1-contract-v1.md:186): a complete line must never be lost; K-WAL (§15, lines 192-200) and S2-29 (stage-2 §6, lines 116-120): a complete corrupt WAL line makes startup refuse (non-zero exit, log names the line, file bytes unchanged). A torn final line alone is ignored on load.
- Observed: the stage-1 engine truncates the WAL at an unparseable complete line instead of refusing to start.
- Reproduction: write a valid WAL with a complete corrupt line in the middle, then start the engine. Expected: non-zero exit, log names the line, file bytes unchanged. Actual: engine truncates and continues.
- Status: OPEN. Hand back to Builder Agent via Coordinator. Verification on the fixed commit (full hash + `git rev-parse <hash>:stage-1` tree id) is pending.

## DEF-2 (blocking): corrupt complete middle line in wal.jsonl
- Same root cause as DEF-S1-WAL-1 above; Coordinator recorded it as DEF-2 in design/coordinator-stage1-outcome.md (commit de64ac8).
- Contract: stage-1 D14(b) (design/stage-1-contract-v1.md:186).
- Expected: startup fails or raises on a corrupt complete middle line; regression test present.
- Actual (on 0a8647c, previously accepted): engine truncates and continues.
- Stage 1 is reopened. Re-verify on Builder's fixed hash plus `git rev-parse <hash>:stage-1`.

## DEF-S1-ORACLE-3: GET /exposures differs from spec oracle at loop day 13 (seed 3)
- Source: Reviewer Agent, review/stage-1/tests_c.py --seed 3 (exit 1), reproduced twice, deterministic.
- Observed: exposures list differs from oracle in overdue and open set (not opened_day/fix_by). First mismatch at loop day 13.
- Unresolved: service summary reports day 14 on the final check while the loop is at day 13. Service clock fault vs harness recording artifact not yet confirmed.
- Evidence: /tmp/rv-s1-trace.py, /tmp/rv-s1-clock.py (preserved by Reviewer).
- Status: OPEN. Routed to Builder Agent via Coordinator. Sign-off withheld until seed 3 passes.
