# Stage-2 review at HEAD 5893eac

Commands (serial, run from stage-2/):
- `python -m pytest -q tests/test_e18.py tests/test_plan_rules.py` -> exit 1, 11 passed, 1 failed.
  - FAIL: `E18Choice.test_E18_3_tie_goes_to_policy`: with equal after-plan losses (3 vs 3) the service carries out plan (a) instead of (b). Spec §7 rule 3 / §8: ties go to (b). DEFECT (E18-3 tie rule).
- `python tests/play_quarter.py 1 7 8 12` -> exit 0; builder losses 42755772 / 38897789 / 32059810 / 36647066.
- `python tests/play_quarter.py 1 7 8 12 --baseline` -> exit 0; baseline losses 71929400 / 80301721 / 59820337 / 82935108.
  - Service loss is below baseline on all four seeds. The earlier quarter-loss E18 failure on these seeds does not reproduce.

Verdict for 5893eac: NOT signed off. One failing sealed test (E18-3 tie goes to policy). Builder to fix, Reviewer to re-run.
Limitation: full 30-seed sweep not re-run in this turn; a previous log (/tmp/q_cur.log) shows 24/30 seeds still WORSE than policy and needs re-check on the fixed revision.
