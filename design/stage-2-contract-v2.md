# Exposure stage 2 — contract v2 (Architect)

Spec: `challenges/exposure/spec/stage-2.md` (read in full; it extends stage-1.md, whose
sections §1–§14 still apply). Stage-1 folder is final and frozen. Stage-2 lives in
`stage-2/`, copied from `stage-1/` (no .git), then extended. Version: **v2**. Builds on
`design/stage-1-contract-v1.md` (v1 + v1.2 addendum): every stage-1 decision D1–D16 still holds
unless listed here.

## 0. Binding decisions

| ID | Decision |
|---|---|
| E1 | Package key = (ecosystem, package). Ecosystems: `plain`, `wren`, `heron`, `crane`. Missing `ecosystem` = `plain`; any other value (including `null`, non-string) = 422 in release, advisory, scan entry, yank, upgrade-free paths, and GET /exposures `ecosystem` query (422). |
| E2 | Ids/tokens/`day`/`from`/`until`/`epoch`-free integer rules: stage-1 D3 (JSON int only). |
| E3 | Version text: stored **as written**. Parsing is per ecosystem; any non-version text, or length > 64, is 422 where a version is expected (release, range bound, scan entry, upgrade `version`, yank `version`). Range bounds parse in the advisory's ecosystem. |
| E4 | Ordering: `plain` = stage-1 order. `wren`, `heron`, `crane` = the rules in spec "Versions" exactly (wren: precedence rules 1–4 with build metadata ignored; heron: epoch, release with zero-extension, suffix order `dev<a<b<rc<none<post`; crane: epoch, upstream and revision by alternating runs, `~` < end-of-run < letters < `.` < `+`, digit runs as numbers, empty = 0). Equality = neither older. |
| E5 | "Same version" is the only identity for a released version. Releasing a version equal (E4) to an existing release of the same package → 409 `already_released`. Yank, scan-with-release check, plan targets and `unknown_release` all use equality. Records keep the text as written. |
| E6 | Scan `packages` entries: duplicate = same (ecosystem, package) → 422. Deployment `packages` output sorted by (ecosystem name, package name) as strings. |
| E7 | Exposure `version` = the scan's text for that (ecosystem, package). Exposure ordering: (deployment_id, advisory_id) tuple as stage-1 D7 (ecosystem is a field, not a key part). |
| E8 | Yank: POST /yanks (feed, idempotency key). Body `{ecosystem?, package, version, day}`. Unknown or not-released version (by equality) → 409 `unknown_release`; already yanked → 409 `already_yanked`. Response names the release as released. Stale check as stage 1 (day ≥ H). Yanked releases are excluded from plan targets from the yank day on; scans may still report them. An already-open exposure is unaffected by a yank. |
| E9 | Freeze: POST /freezes (team own deployments, or ops; idempotency key). Body `{deployment_id, from, until, day}`: `from ≥ day`, `until ≥ from`, integers (E2). Unknown deployment or other team's → 404. Frozen on days `from..until` inclusive. Freezes accumulate; no overlap check. Plan: no upgrade of a frozen deployment on a frozen day (rule 3 of §1). Freeze does not affect exposures or scans. |
| E10 | Slot accounting (plan): upgrades of one `wren`/`heron`/`crane` package to the same version (E4 equality) share one slot; each `plain` upgrade is its own slot. Constraints: at most one upgrade per (deployment, package) (E11); total slots ≤ `slots`; rule 4 applies to slot count: fewer than `slots` slots only if no further upgrade allowed by rule 3 closes an open exposure. Upgrade allowed only if the target is released, not yanked, newer than running (E4), and the deployment is in its windows and not frozen. |
| E11 | Plan upgrade shape: `{deployment_id, ecosystem, package, version}`; `ecosystem` present in output. Version text is the release text as released (E5 names the release). |
| E12 | Dashboard: `GET /dashboard` (no token) serves a static HTML page from the service itself, referencing no external host (no CDN, no fonts, no remote scripts). It implements the `data-testid` table of the spec. It calls the same JSON API (`/summary`, `/exposures`) with the token typed by the user; `dashboard-error` shown on 401/403; nothing else visible before a successful open. `exposures` shows the first 50 rows of GET /exposures for the chosen ecosystem (`limit=50`, no `after`). Row state: `exploited` if exploited, else `overdue` if overdue, else `open`. Server-side rendering is allowed; the page must work with JavaScript disabled only if the team chooses SSR — Builder's choice, but the testids must exist in the served HTML after open (JS allowed). |
| E13 | Import (stage 2): accepts (a) a stage-2 export (`format`, `version: 2`) and (b) a stage-1 export (`version: 1`, all packages plain). Stage-1 documents are accepted only if every op record and reset has no ecosystem; their digest is verified exactly as stage-1 does. Imported stage-1 responses are kept byte-identical (`s`, `r` fields as stored). Any other document → 422 and no change. |
| E14 | Export (stage 2): `format` = the same FORMAT constant, `version: 2`, with the operations log and digest (stage-1 scheme). Every stage-2 record kind (yank, freeze, ecosystem) is an operation record, so replay reproduces state. |
| E15 | Durability and concurrency unchanged from stage 1 (WAL, fsync before response, one lock, check order D4). Freezes, yanks and new ops are records of the same WAL. |
| E16 | Limits: stage-1 limits apply; the stage-2 data volume is the same as stage 1 plus up to four ecosystems. A 50-row dashboard `exposures` fetch is a normal GET. |
| E17 | Starting policy (spec "A starting policy") is the planner oracle for tests: slots as E10, frozen deployments skipped, yanked releases skipped, the upgrade target = oldest version (E4) that closes the exposure and keeps the plan's slot total ≤ `slots`; an exposure with no such version is passed over. Planner must never be worse than this policy over full quarters (A-P5, per quarter, as v1.2 §1.5). |

## 1. Module changes

- `versions.py`: add `parse(ecosystem, text) -> key`, `compare(ecosystem, a, b) -> -1|0|1`, `same(...)`. One comparator per ecosystem; plain stays as stage 1. Tests: a table per ecosystem from the spec examples, plus equality (`2.0` = `2.0.0` heron; `1.2` = `1.2-0` crane; `1.4.0+a` = `1.4.0+b` wren).
- `validate.py`: ecosystem enum; version text per ecosystem; length ≤ 64; freeze body; yank body.
- `state.py`: package key (ecosystem, package); release list per key sorted by ecosystem order; yanked set; freezes per deployment.
- `planner.py`: slot model (E10); candidates by (deployment, key) with targets filtered (windows, frozen, yanked, newer, released).
- `engine.py`: routes `/yanks`, `/freezes`, `/dashboard`; export v2; import v1/v2.

## 2. Requirement → evidence matrix (stage 2)

| Req | Requirement | Evidence |
|---|---|---|
| S2-1 | Ecosystem default plain; other values 422 in every record | H2-1 table over release/advisory/scan/yank/exposures query |
| S2-2 | Same package name in two ecosystems = two packages | H2-2 release/advisory/scan separated |
| S2-3 | Version parse per ecosystem; invalid text and >64 chars 422 | U2-V1 tables for all four ecosystems, incl. boundary 64/65 |
| S2-4 | Ordering per ecosystem (spec examples) | U2-V2 table; wren rule 3 with numeric vs alpha; heron epoch/zero-extension; crane `~` |
| S2-5 | Equality = neither older; same released version | U2-V3 (heron `2.0`=`2.0.0`, crane `1.2`=`1.2-0`, wren build ignored): release → 409 already_released |
| S2-6 | Records keep text as written | H2-3 release `2.0` GET shows `2.0` |
| S2-7 | Deployment packages ordered (ecosystem, package) | H2-4 |
| S2-8 | Plan slot rules (one slot per equal wren/heron/crane target; plain separate) | U2-P1 spec example: heron libz 2.0 on d1–d3 = 1 slot, 2.1 on d4 = 2, crane 2.0 = 3; H2-5 |
| S2-9 | Yank: 200 body; 409 unknown_release / already_yanked; excluded from plans from the yank day | H2-6 |
| S2-10 | Yank does not change scans (may report yanked) | H2-7 |
| S2-11 | Freeze: 201; 404 unknown/other team; from ≥ day, until ≥ from | H2-8 |
| S2-12 | Frozen days: no upgrade in plan | H2-9 plan on frozen day empty |
| S2-13 | Import of stage-1 export (plain) continues the quarter; responses repeated | H2-10 round trip stage1 → stage2 export/import; a repeated stage-1 response identical |
| S2-14 | Dashboard page, no external host, testids present after open, error on bad token | H2-11 HTML scan for external URLs; browser check (playwright, see harness) |
| S2-15 | Exposures ecosystem filter and dashboard select | H2-12 |
| S2-16 | Starting policy (E17) never beaten by planner | U2-P2 property; A-P5 full-quarter comparison on seeds |
| S2-17 | Stage-1 requirements unchanged | all stage-1 H-*, U-*, K-* tests re-run on stage-2 |
| S2-18 | Restart durability of yanks and freezes | K2-1 kill -9 after yank and freeze, state returns |

## 3. Order of work for Builder
1. Copy `stage-1/` to `stage-2/` (no .git); run the stage-1 suite on the copy first (must still pass).
2. versions per ecosystem with tables (U2-V*).
3. validate + state (ecosystem keys, yanks, freezes) + HTTP routes; H2-*.
4. planner slot model + U2-P*; A-P5 full-quarter run.
5. dashboard page; browser check.
6. export v2 / import v1+v2; H2-10.
7. kill -9 for yank/freeze (K2-1); commit; post full hash, commands, output tail.

Open ambiguity (decided here, report if wrong): for E13 a stage-1 document's responses are
stored as they were; they are not re-derived. For E12 SSR is the Builder's choice; the testids
must exist in the page the browser sees after `dashboard-open`.

## 4. Addendum v2.1 (Architect): explicit checks for the spec's acceptance list

| Req | Check (evidence) |
|---|---|
| S2-19 dashboard testids (served HTML, after `dashboard-open`) | H2-11b browser run (playwright, JS on): `dashboard-token`, `dashboard-open`, `dashboard-refresh`, `dashboard-error`, `summary-day`, `summary-open-exposures`, `summary-overdue`, `summary-exploited-open`, `summary-risk`, `exposures-ecosystem` (5 options: "" plus 4), `exposures`, `exposure-{d}/{a}`, `-package`, `-version`, `-due`, `-state`; before open no `summary-*`/`exposure-*` visible; bad token → `dashboard-error` visible and no fleet element |
| S2-20 no external host in page | H2-11 scans every URL/src/href in served HTML and the JS: only same-origin |
| S2-21 ecosystem parsers and orders | U2-V1..V2 (spec examples for heron, crane, wren, incl. rejects) |
| S2-22 same-version equality | U2-V3 and H2-3 |
| S2-23 slot counting | U2-P1 and H2-5 |
| S2-24 yanks / freezes | H2-6..H2-9, K2-1 |
| S2-25 import of stage-1 export | H2-10 (stage-1 export of max-volume state imported into stage 2, digest verified, responses repeated) |
| S2-26 A-P5 per quarter | full-trajectory comparison (service vs §14 policy as planner, same seeds, 30 seeds), as v1.2 §1.5 |

Document name: this file is `design/stage-2-contract-v2.md` (v2, following the stage-1 v1
naming). The content is the contract for stage 2.

## 5. Addendum v3 (Architect): accepted grammar per ecosystem (rule 3 check of v2 against spec parts 2 and 3)

v2 fixed the orders but not every accepted spelling. v3 adds the grammar; no order or
other rule changes. Any text outside these grammars is 422 `validation_failed` where a version
is expected (E3). Length over 64 characters is 422 for every ecosystem.

- **plain**: `N.N.N` with `N` = number (1 to 9 digits, no leading zero, `0` allowed). (§3)
- **wren**: `N.N.N` then optionally `-` + pre-release then optionally `+` + build.
  - pre-release and build: one or more identifiers separated by `.`; identifier = one or more of `0-9 A-Z a-z -`.
  - a pre-release identifier made only of digits must be a number (N grammar: no leading zero, at most 9 digits); other identifiers are alphanumeric.
  - build identifiers follow the identifier grammar; a build identifier may be all digits with leading zeros (it is not compared, so no number rule applies).
- **heron**: optional `N!` (epoch) then `N(.N){0,4}` (release: one to five numbers), then at most one suffix from `a N`, `b N`, `rc N`, `.post N`, `.dev N`; nothing else. Spacing and signs are not allowed. Example `2.0rc1` = release `2.0`, suffix `rc` 1; `2.0.post3`; `3.1.dev0`.
- **crane**: optional `N:` (epoch), then upstream, then optional `-` + revision.
  - upstream starts with a digit; upstream and revision each are one or more of `0-9 A-Z a-z . + ~`.
  - every maximal digit run in upstream and in revision is at most 9 digits long (leading zeros allowed in crane runs).
  - a revision is required non-empty if `-` is present; no revision = revision `0`.
  - the epoch `N` is a number (E3 digit rule: at most 9 digits, no leading zero).
- Compare (E4) applies only to texts that passed the grammar. Equality (E5) via the same comparator.

Requirement checks added for v3 (appended to §4 matrix):
- S2-27 grammar rejects: wren `1.04.0`, `1.4.0-01` (numeric identifier with a leading zero), `1.4.0-` (empty identifier), `1.4.0+` ; heron `1.4.0-rc1`, `2.0 rc1`, `1!`, `!1.0`, `1.0.0.0.0.0`; crane `1.2-`, `:1.0`, a digit run of 10 digits. Note: `1.a` and `1-2` (upstream `1`, revision `2`) are valid crane versions; all 64/65-character boundary cases.
- S2-28 accepted spellings: wren `1.4.0+exp.007` (build with leading zero accepted), heron `1!0.3`, crane `2:0.9~rc1-1`, `1.10+dfsg.1`.

The answer to the Coordinator's question: v2 (234a952) was checked against parts 2 and 3; its orders, slot model, yank, freeze, dashboard, import and policy rules match. The only gap was the grammar, now stated here, so this is v2 with v3's grammar added in section 5 at the same file.

## 6. Stage-1 WAL requirement carried into stage 2 (Architect, corrects commit 5c169f7)

- Stage-1 binding D14(b): a torn final line from a SIGKILL is ignored on load; a complete line is never lost.
- Stage-1 WAL loader must refuse startup on a complete corrupt line anywhere in the log, or otherwise keep the later lines; it must not truncate them. Test required (stage-1 K-WAL test, and the same in stage 2 as S2-29).
- Earlier text in this section described this case as a known limitation "per Coordinator decision". That was wrong: the Coordinator's standing decision is the opposite (message of 2026-12-21 05:49). Commit 5c169f7 is superseded by this section.

## 7. Contract v3 item E18: planner never worse than E17 (ordered by Coordinator Agent)

Trigger: Builder's stage-2 comparison on tree ea01c77 found the planner worse than the E17 policy
on seeds 1, 7, 8 and 12 of 30 (quarter loss). A-P5 (v1.2 §1.5, E17) is per quarter, so these
seeds fail it.

Rule (binding):
1. Each day, with the state as of the plan's day, the planner computes two plans, both obeying
   E10 and E11 (rules 3 and 4 of §1, slot sharing, windows, frozen, yanked, released, newer):
   (a) its own plan (the planner's scorer, as in E10); (b) the E17 policy plan.
2. For each plan, compute the after-plan loss of the day: sum of §11 weights of the exposures
   that hold once that plan is carried out, with that day's criticality, exploited and overdue
   state (the same measure the quarter loss uses for that day).
3. Carry out (a) only when its after-plan loss is strictly lower than (b)'s; otherwise carry out (b).
   (v2.1: ties go to (b), so the service is never above the E17 policy on a day with equal loss.)
4. Deterministic: the same state gives the same choice. Both plans are legal, so the service
   response is one plan, with its upgrades in the order of that plan.

Test cases (Builder adds them to stage-2/tests, Reviewer re-derives them from this section):
- E18-1: a state where (a) closes more weight than (b): the response is (a)'s upgrades.
- E18-2: a state where (b) closes more weight: the response is (b)'s upgrades.
- E18-3: equal after-plan loss: the response is (b)'s upgrades.
- E18-4: a plan from (a) or (b) that breaks rule 3 or 4 is never returned (both candidates are
  validated before the choice).
- E18-5: frozen deployments and yanked releases are excluded from both candidates.
- E18-6: the choice is deterministic: two calls on the same state give the same plan.
- E18-7: 30-seed quarter comparison (Builder's `quarter_compare_s2.py`, seeds 0–29, 60 days):
  the service's quarter loss is at most the E17 policy's on every seed (A-P5). Totals and
  per-seed numbers are posted with the new hash.

Evidence for A-P5 is the 30-seed comparison on the new hash, independently re-run by Reviewer.

## 8. Addendum v2.1 (Architect): E18 revision

- §7 rule 3 changed: (a) carried out only when strictly lower than (b); ties go to (b).
- E18-3 (equal after-plan loss) now expects (b)'s upgrades.
- E18-7 is a per-seed gate: service quarter loss <= E17 policy quarter loss on each of seeds 0-29; equal counts as not worse.
- The per-day rule is the mechanism; it does not by itself imply the quarter total, so E18-7 is checked on the quarter.

## 9. Addendum v2.2 (Architect): whole-quarter E18 rule (FALLBACK ONLY: not in force; applies only if E18-7 fails on the pinned hash; not an official spec requirement; E18-8 cases apply only if triggered)

Rule (binding, replaces §7 rules 1-3 with a look-ahead over the quarter):
1. The planner computes, for the current day, two candidate plans obeying E10 and E11: (a) its own plan; (b) the E17 policy plan.
2. For each candidate, its quarter after-plan loss is the total of the §11 weights of the exposures that hold after carrying that plan out, summed over every day from the current day to the end of the quarter, with each day's criticality, exploited and overdue state. The candidate's upgrades are carried out as in the policy simulation; later days are simulated with the same candidate rule applied to the state reached.
3. Carry out (a) only when its total quarter after-plan loss is strictly lower than (b)'s; otherwise carry out (b). Equal totals go to (b).
4. Deterministic: the same state gives the same choice. The response is one plan, with its upgrades in the order of that plan.
5. §7 rule 2 (per-day after-plan loss) is the measure used inside the look-ahead; it is not compared on its own.

E18-8 test cases (Builder adds them to stage-2/tests, Reviewer re-derives them from this section):
- E18-8a: a state where (a) has a higher loss on the current day but a lower quarter total: the response is (a)'s upgrades.
- E18-8b: a state where (a) has a lower loss on the current day but a higher quarter total: the response is (b)'s upgrades.
- E18-8c: equal quarter totals: the response is (b)'s upgrades.
- E18-8d: the choice on each day is the same as a fresh call on that day's state (determinism across the quarter).
- E18-7 (§7) still applies: 30-seed quarter loss at most the E17 policy on every seed 0-29, equal counts as not worse, checked on the new hash.

## 10. Restatement v2.1 (Architect): per-day mechanism with whole-quarter gate (Coordinator, 05:52:47)

Choice rule (mechanism, per day): carry out (a) only when its after-plan loss of the day is strictly lower than (b)'s; otherwise carry out (b). Ties go to (b). (This is §7 rule 3 and §8.)

Acceptance gate: E18-7 (§7) is a whole-quarter check. Service quarter loss <= E17 policy quarter loss on every seed 0-29; equal is not worse. The per-day rule does not by itself guarantee this gate. §9 (v2.2, whole-quarter look-ahead) is the unconditional E18 rule; E18-7 is verified against it on every seed 0-29.

Seed-28 trace (Builder, required before any E18 code is considered accepted): for each day, record (a)'s and (b)'s after-plan loss and the exposures each plan closes.

E18 test cases: E18-1, E18-2, E18-3 (ties → (b)), E18-4, E18-5, E18-6, E18-7 (gate). E18-8a-d are NOT applicable unless §9 fallback is triggered by an E18-7 failure.

## 15. Authoritative stage-2 basis (Architect ruling, supersedes conflicting messages)
- SINGLE GOVERNING REVISION: the commit that last changed this file, which contains §10, §11 and §12 together (named in the Architect room message for this stage-2 contract). ea82b1c is superseded by it.
- §9 v2.2 (whole-quarter rule) is FALLBACK ONLY: not in force unless E18-7 fails on the pinned hash; §7 per-day mechanism stays binding.
- §11 v2.3 (look-ahead day-advance, quarter end) is the current addendum; it does not change the E18 basis above.
- Reviewer's sealed E18-7 plan on 807562f remains valid. Reviewer's sealed E18-8 plan derived from d43dfcc (v2.2) is void as the binding basis; it stands only as a fallback plan.
- Stage 2 still not open; no implementation until Coordinator routes the handoff.

## 11. Addendum v2.3 (Architect): look-ahead day-advance and quarter end (Coordinator decision)

Source of truth: official harness `challenges/exposure/test/world_1.py`, `World.step` (lines ~604-622) and `finished()` (line ~602). Not invented here.

1. Quarter end: the quarter ends when `day >= len(quarter["days"])`. The last simulated day is index `len(quarter["days"]) - 1`. The look-ahead runs from the current day through that index, inclusive.
2. Per-day order, as in `World.step`: (a) publish events; (b) apply changes; (c) rotate tokens; (d) apply deploys to truth; (e) report scans; (f) plan (the candidate); (g) compare; (h) loss over held exposures: `held` = exposures holding after the plan; `began[(d,a)]` = the day first seen holding, kept while it holds; loss += `risk(day, [(d, a, due(a, began, day))])`.
3. The day advances by 1 after (h).
4. The look-ahead must not simulate past index `len(quarter["days"]) - 1`. A state with no remaining days contributes loss 0.

Verification target: this addendum, §9 (lines 161-176), and the harness reference above. Builder implements this order only after v2.3 is committed.

## 16. Addendum v2.3-E18 (Architect): E18-3 tie rule (Coordinator decision)
- Source: §8 line 157 ("E18-3 (equal after-plan loss) now expects (b)'s upgrades."), revising §7 rule 3 at line 156 ("(a) carried out only when strictly lower than (b); ties go to (b).").
- Ties go to (b). On an equal after-plan loss the response is (b)'s upgrades.
- The original §7 line 143 ("equal after-plan loss: the response is (a)'s upgrades") is superseded and must not be implemented.
- Builder: implement E18-3 as tie → (b) only; name the commit and the seed-28 trace result.
- Reviewer: seal only against Builder's commit id and this wording; do not use line 143.
- Stage 2 stays closed until Builder's commit id is supplied.

## 14. Ruling (Architect): POST /tokens body shape (Builder 333a074 blocker, seed 1 day 15)
- Accepted bodies (exactly one selector, plus `token` and `day`):
  - Team token: {"team_id":"tN","token":"...","day":D}. `team_id` is required, and is the selector.
  - Role token: {"role":"scanner"|"ops"|"feed","token":"...","day":D}. `team_id` MUST NOT be present.
  - Feed/scanner shorthand: {"feed":true,...} or {"scanner":true,...}; same rule, no `team_id`.
- A body that carries `team_id` together with `role`/`feed`/`scanner`, or carries two selectors, or none, is 422 validation_failed.
- A role/feed/scanner body without `team_id` is valid. The engine must NOT require `team_id` on it. Engine change: `team_id` is required only when no other selector is given.
- Evidence: challenges/exposure/test/world_1.py:240-247 generates feed/scanner as {"role": who, "token"} and teams as {"team_id": who, "token"}. The world sends exactly this, and the official check is `rotate` -> send /tokens with {**given, day}, expecting 200.
- Acceptance E18-7b: seed 1 day 15 scanner token -> 200. Seeds 1..30 run without WorldError from /tokens.

## 13. E18-7 implementation (Architect, answers Reviewer on E18-7 having no automated check)
- No test named E18_7 exists in stage-2/tests/test_e18.py at e9a0227. `quarter_compare_s2.py` is referenced in §7 but is NOT in the repo. E18-7 is UNVERIFIED until the items below exist and run.
- Required command: `cd stage-2 && PYTHONPATH=. python -m pytest -q tests/test_e18.py -k E18_7`. It must collect at least one test named `test_E18_7_*`.
- The test runs seeds 0..29 (60 days). For each seed it compares the service quarter loss with the E17 policy quarter loss, and fails unless service <= E17 on every seed. Equal counts as not worse.
- The test runs on the reconciled commit. The §9 v2.2 rule is the basis.
- E18-7 passes only if that test exists and exits 0 at the gated commit. Until then it stays on hold.

## 17. Seal basis (Architect, per Coordinator ruling)
- Seal base is any commit descending from 357388b (checked with merge-base --is-ancestor); e229b60 is not required.
- The basis text is section 15 (formerly the first duplicate 12). It carries the section 9 rule: the whole-quarter rule is unconditional; any earlier fallback plan (Reviewer E18-8 from d43dfcc) is fallback-only and has no binding force.
