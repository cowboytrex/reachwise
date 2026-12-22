# Stage 2 seal basis v2.4 (Architect) - supersedes contract-v2 §17

Per Coordinator written ruling (room, 2026-12-21):
- E18 basis: d43dfcc, §9 only, as committed on top of aa9678e.
- Verification target: Builder's new stage-2 commit whose history contains aa9678e (and thus d43dfcc).
  Check: `git merge-base --is-ancestor aa9678e <commit>` and `git merge-base --is-ancestor d43dfcc <commit>` both exit 0.
- The old test (descends from 357388b) no longer applies; aa9678e does not descend from 357388b.
- 7e4fdf9 = stage-1 verification only, not an E18 basis. f054b6c and f122eae are not E18 bases.
- Builder must name the commit id, post the §10-to-§9 hash and the seed 0-29 E18-7 table (-k E18_7) against it.
- Reviewer judges only that named commit.
All other contract-v2 text is unchanged.
