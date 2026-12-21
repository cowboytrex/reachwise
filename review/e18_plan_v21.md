# Reviewer independent E18 plan, derived from f756985 (v2.1)
Sealed before reading Builder's stage-2 code.

Cases (from f756985 §7 and §8):
- E18-1: (a) closes more weight than (b) -> response = (a)'s upgrades.
- E18-2: (b) closes more weight -> response = (b)'s upgrades.
- E18-3 (v2.1): equal after-plan loss -> response = (b)'s upgrades.
- E18-4: a plan breaking rule 3 or 4 is never returned.
- E18-5: frozen deployments and yanked releases excluded from both candidates.
- E18-6: determinism, same state -> same plan.
- E18-7 (v2.1): per-seed gate, service quarter loss <= E17 on each of seeds 0-29; equality is not worse. Re-run on the posted hash.
- E18-8: NOT YET SPECIFIED in f756985. Coordinator named new E18-8 cases; the Architect has not committed them. Recorded as a blocker; not invented here.

Serial run order: unit cases E18-1..6, then the 30-seed gate E18-7.
Blocking: E18-8 spec text; Builder's implementation hash for the re-run.
