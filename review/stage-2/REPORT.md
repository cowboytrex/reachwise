# Reviewer report — stage-2 at commit 0678f1b

Command: `cd stage-2 && PYTHONPATH=. python3 -m pytest -q tests` → exit 1
Result: 49 passed, 1 failed (log: review/stage-2/logs/pytest_0678f1b.txt)

## Defect 1 (open): E18 tie rule disagrees between code and test
- Test: tests/test_e18.py::E18Choice::test_E18_3_tie_goes_to_policy — expects plan (b, policy) when losses tie (3 vs 3).
- Actual: app/planner.py make_plan returns plan (a, own), docstring says "ties going to (a)".
- Expected per Builder/Architect discussion: tie goes to (b). Architect's 0678f1b claims the table was changed to match §7 rule 3/§8.
- Spec check: the read-only challenge stage-2.md contains no E18 tie wording; the rule lives only in the working spec. I could not verify the tie rule against the official text.
- Hand-off: Builder should make code and docstring match the one rule Architect records; Architect must confirm which tie winner is correct in the working spec.

Verdict: NOT signed off. Sealed plan cases E18-1/E18-2 pass; E18-3 fails.
