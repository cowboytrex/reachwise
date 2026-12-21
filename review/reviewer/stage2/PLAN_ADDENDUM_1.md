# Reviewer plan addendum 1 (stage 2), written after reading Architect's grammar section (design/stage-2-contract-v2.md §5, commit 0c13665)

Written before any stage-2 implementation was opened. The base plan is REVIEW_PLAN_STAGE2.md (commit c7aa2be).
I checked each grammar point in §5 against the spec text (stage-2.md, "Versions" and "Ecosystems").
All points agree with the spec. I add the following reject and accept cases to my plan:

Reject (422 where a version is expected):
- wren: `1.04.0`, `1.4.0-01` (numeric pre-release identifier with leading zero), `1.4.0-` (empty identifier), `1.4.0+`, `1.4.0-rc..1`
- heron: `1.4.0-rc1` (suffix with hyphen), `2.0 rc1` (space), `1!` (epoch without release), `!1.0` (empty epoch), `1.0.0.0.0.0` (six release numbers), `2.0rc` (suffix without number), `2.0.post` (suffix without number)
- crane: `1.2-` (empty revision), `:1.0` (empty epoch), a digit run of 10 digits in upstream and in revision (`1.1234567890`, `1.2-1234567890`), `01:1.0` (epoch with leading zero)
- all ecosystems: a version of 65 characters, and a 64-character version that is otherwise valid is accepted

Accept (as written, kept as written in records):
- wren: `1.4.0+exp.007` (build identifier with leading zeros), `1.4.0-rc.2+exp.7`
- heron: `1!0.3`, `2.0rc1`, `2.0.post3`, `3.1.dev0`
- crane: `2:0.9~rc1-1`, `1.10+dfsg.1`, `1.2` (revision 0), `1.02-3` (leading zero in a digit run), `1.a` and `0.1` (upstream starts with a digit: valid per spec)

Equality (same version, E5): crane `1.2` and `1.2-0`; heron `1.0` and `1.0.0`; wren `1.4.0+a` and `1.4.0+b` (build ignored).

Order checks, from spec text (not from the contract): heron `1.0a1` < `1.0` < `1.0.post1`; heron `1.0.dev1` < `1.0a1`; crane `1.0~rc1` < `1.0`; crane `1.0.1` < `1.0+dfsg` (upstream non-digit runs: `.` is older than `+`, so the run `+dfsg` is newer than `.`; the spec rule decides).

Correction (Reviewer, after running verify_versions.py against 1840320): `1.a` is NOT a reject. Spec: the upstream starts with a digit and may contain letters; `1.a` is valid. Contract v2.1 §5 lists `1.a` as a reject, which conflicts with the spec. Architect to correct §5. The implementation accepts `1.a`, which matches the spec.
