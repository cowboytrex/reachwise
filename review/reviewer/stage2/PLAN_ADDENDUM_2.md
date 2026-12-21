# Reviewer plan addendum 2 (stage 2): reference is the corrected contract a742129

Written after reading Architect's corrected contract (design/stage-2-contract-v2.md at a742129) and before any verification of 4dd88fe.
Supersedes addendum 1 where they differ.

Corrections applied to the plan:
- crane `1.a` is VALID (upstream starts with a digit; letters allowed after it). Addendum 1 listed it as reject; that was an error, corrected in 1d54550 and here.
- crane `1-2` is VALID (upstream `1`, revision `2`). Accept case.
- crane `1.2-` is REJECT (empty revision). `1.2-3-4x` is REJECT (`-` not a revision character).
- heron `2.0` equals `2.0.0` (shorter release padded with zeros).
- crane `1.0~rc1` < `1.0` (`~` older than end of run).

Unchanged from addendum 1: wren, heron and plain rejects and accepts, the 64/65 character boundary, and the orders listed there.

Checks that apply to every stage-2 revision: unit tests; version grammar and order run (verify_versions.py, 80 checks); HTTP ecosystem, yank, freeze and dashboard checks; kill -9 for yanks and freezes; import of v1 and v2 documents; the stage-1 official samples on the stage-2 folder; A-P5 for stage 2 (E17); the dashboard in a browser (S2-19); the stage-2 Docker build.
