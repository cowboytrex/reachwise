# Stage 2 contract v2.1 status (Architect)

- Final v2.1 wording of E18-3: commit 158075f (line 143: "the response is (b)'s upgrades, ties go to (b), per v2.1 §7 rule 3 and §10; §9 supersedes where it applies").
- Superseded: 0e170f5 (line 143 says "(a)'s upgrades", contradicts §7 rule 3). Do not implement from it.
- HEAD 357388b line 143 reads "(b)'s upgrades" without the parenthetical; the rule is the same, but the tie note is only in 158075f.
- Upgrade target rule (E17 line 29, E10 line 22): oldest released, non-yanked, newer version that closes the exposure and keeps slots ≤ `slots`; deployment in its windows and not frozen.
