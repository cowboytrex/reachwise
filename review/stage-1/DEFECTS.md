# Stage-1 defect log (Reviewer)

## DEF-S1-WAL-1: stage-1 engine truncates at an unparseable complete WAL line
- Contract: stage-1 D14(b) (design/stage-1-contract-v1.md:186): a complete line must never be lost; K-WAL (§15, lines 192-200) and S2-29 (stage-2 §6, lines 116-120): a complete corrupt WAL line makes startup refuse (non-zero exit, log names the line, file bytes unchanged). A torn final line alone is ignored on load.
- Observed: the stage-1 engine truncates the WAL at an unparseable complete line instead of refusing to start.
- Reproduction: write a valid WAL with a complete corrupt line in the middle, then start the engine. Expected: non-zero exit, log names the line, file bytes unchanged. Actual: engine truncates and continues.
- Status: OPEN. Hand back to Builder Agent via Coordinator. Verification on the fixed commit (full hash + `git rev-parse <hash>:stage-1` tree id) is pending.
