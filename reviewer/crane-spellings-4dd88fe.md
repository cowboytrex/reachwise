# Reviewer: crane `1.a` and `1-2` check (tree 4dd88fe, stage-2/app/versions.py)

Method: `git archive 4dd88fe stage-2` into /tmp, then the real `app.versions` parser/compare.
Spec: challenges/exposure/spec/stage-2.md "### crane".

Accepted spellings (spec grammar): `1.a` -> (0,'1.a','0'); `1-2` -> (0,'1','2'). Both PASS.

Other cases: `2:0.9~rc1-1`, `1.10+dfsg.1`, `1.2-3`, `1` accepted (PASS); `a`, `1-`, `1:`, `-1`, `1-2-3` rejected (PASS).
Observation: `1.2.` is accepted. The spec grammar allows any mix of 0-9A-Za-z.+~ after the first digit, so this is consistent with the spec; not a defect.

Ordering: `1.a` > `1.0` and `1.a` > `1` (letter is newer than end-of-run), `1-2` > `1-1`, `1-2` < `1.0`. All match the spec's run-comparison rule.

Verdict on crane `1.a` and `1-2`: ACCEPTED in 4dd88fe. Note: repo HEAD is bd5440e; 4dd88fe's versions.py was checked directly.
