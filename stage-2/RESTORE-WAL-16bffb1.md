# Stage-2 WAL restore record

Coordinator order: restore 16bffb1's stage-2 WAL behavior by a new commit (no history rewrite).

- stage-2/app/engine.py and stage-2/tests/test_stage2.py at this commit are byte-identical to 16bffb1 (git diff 16bffb1 HEAD -- those two files is empty).
- Complete corrupt WAL line: startup refuses (non-zero exit, log names the line, file bytes unchanged).
- Torn final line alone: ignored.
- Commands: `python -m pytest -q tests/test_stage2.py` -> 18 passed (exit 0); `-k "wal or corrupt or torn"` -> 2 passed.
- Stage-1 WAL fix (209a046) regression: `python3 -m pytest -q` in stage-1 -> 32 passed (exit 0).
- Limitation: the planner/E18 files in stage-2 differ from 16bffb1 (they carry later work), so this commit does not revert them.
