# Stage 2 independent verification plan (Reviewer)

Sealed before opening any stage-2 implementation code (stage-2/, Builder commits).
Sources, in order: official spec `challenges/exposure/spec/stage-2.md` (full text), stage-1
requirements it extends (`stage-1.md` §1-§14), Architect's `design/stage-2-contract-v2.md`
(§0 E1-E17, §4 S2-19..26, §5 grammar v3, §6 WAL rule, §7 E18). Builder's tests are not used as
evidence. Limitations of this plan are listed in section 6.

## 1. Requirement matrix (spec part -> independent check)

| ID | Requirement (source) | Check | Pass rule |
|---|---|---|---|
| EC-1 | Four ecosystems; default `plain`; any other value 422 `validation_failed` in release, advisory, scan entry, exposure filter (spec Ecosystems, E1) | HTTP | 422 for `null`, `"Plain"`, `"npm"`, non-string; 201 with and without field for valid |
| EC-2 | `libz` in `wren` and `libz` in `crane` are two packages: separate releases, advisories, exposures (spec Ecosystems) | HTTP | same name released in both, no 409; advisory in one not visible on the other |
| EC-3 | Echo carries ecosystem: release, advisory, deployment `packages`, exposure, plan `upgrades` (spec examples) | HTTP | field present and equal to request |
| EC-4 | Deployment `packages` ordered by ecosystem name then package name, as strings (spec, E6) | HTTP | e.g. `crane` before `heron` before `plain`; `"B"` before `"a"` (string compare) |
| EC-5 | `GET /exposures?ecosystem=X` filters; other value 422 (spec, E1) | HTTP | only X rows; `?ecosystem=foo` -> 422; team sees own only |
| VR-1 | plain = stage-1 order and grammar (spec Versions/plain, §3) | unit + HTTP | `1.10.0 > 1.9.0`; `1.0` rejected |
| VR-2 | wren grammar per contract §5: `N.N.N[-pre][+build]`; identifiers `0-9A-Za-z-`; digit-only pre-release identifiers are numbers | unit | accept `1.4.0+exp.007`, `1.4.0-alpha.1`; reject `1.04.0`, `1.4.0-01`, `1.4.0-`, `1.4.0+` |
| VR-3 | wren order rules 1-4 from spec; build metadata ignored | unit | `1.4.0+a` = `1.4.0+b` (same version, E5); prerelease < release; numeric < alphanumeric prefix rule per spec |
| VR-4 | heron grammar: `N!` epoch, `N(.N){0,4}`, at most one suffix `a N`, `b N`, `rc N`, `.post N`, `.dev N` | unit | accept `2.0rc1`, `2.0.post3`, `3.1.dev0`, `1!0.3`; reject `1.4.0-rc1`, `2.0 rc1`, `1!`, `!1.0`, `1.0.0.0.0.0` |
| VR-5 | heron order: epoch, release with zero padding, suffix rank `dev < a < b < rc < none < post` | unit | `2.0` = `2.0.0`; `2.0.dev0 < 2.0a1 < 2.0b1 < 2.0rc1 < 2.0 < 2.0.post1` (per spec rank) |
| VR-6 | crane grammar per contract §5: `N:` epoch; upstream starts with a digit; `-` revision required non-empty; no revision = `0`; digit runs <= 9 | unit | accept `1.a`, `1-2`, `2:0.9~rc1-1`, `1.10+dfsg.1`; reject `1.2-`, `:1.0`, a 10-digit run |
| VR-7 | crane order: runs alternate; `~` < end of run < letters < `.` < `+`; empty = 0 | unit | `1.0~rc1 < 1.0`; `1.2 = 1.2-0`; only ordering pairs stated in the spec table, no extra cases invented |
| VR-8 | Number rule: at most 9 digits, no leading zero (except `0`) everywhere a number is required | unit | `1000000000` rejected where a number is required; `0` accepted |
| VR-9 | Length > 64 characters 422 for every ecosystem; 64 accepted, 65 rejected | HTTP | boundary at 64/65 in release and scan |
| VR-10 | Text not in the package's ecosystem grammar 422 wherever a version is expected: release, range bound (in advisory ecosystem), scan entry, upgrade, yank | HTTP | e.g. heron version in plain package -> 422 |
| VR-11 | Equality (E5): released version equal to an existing one -> 409 `already_released` | HTTP | heron `2.0` then `2.0.0` -> 409; crane `1.2` then `1.2-0` -> 409; wren build variants -> 409 |
| VR-12 | Records keep text as written (release, range, scan, upgrade, exposure version) | HTTP | release `2.0` GET echoes `2.0`, not `2.0.0` |
| VR-13 | Ranges inside/outside use the advisory's ecosystem order | HTTP | heron advisory range `[2.0, 2.1)` closes `2.0.0`, not `1.9` |
| PL-1 | Slot model E10: upgrades of one wren/heron/crane package to the same (equal) version share one slot; each plain upgrade is its own slot | HTTP/plan | spec example: heron libz 2.0 on d1..d3 = 1 slot, heron libz 2.1 on d4 = 2, crane 2.0 = 3 |
| PL-2 | At most one upgrade per (deployment, package) (E11) | plan | no duplicate (deployment, ecosystem, package) entries |
| PL-3 | Upgrade only if target released, not yanked, newer than running, deployment in windows and not frozen | plan | each rule violated individually -> not in plan |
| PL-4 | Rules 3 and 4 of §1 respected with slot count (fewer than `slots` only when no further closing upgrade allowed) | plan | oracle comparison |
| PL-5 | Plan upgrade shape `{deployment_id, ecosystem, package, version}`; version as released | HTTP | text equals release text |
| YK-1 | POST /yanks (feed, idempotency key) body `{ecosystem?, package, version, day}`; 200 response names the release as released | HTTP | response version = release text |
| YK-2 | Unknown or not-released version (by equality) -> 409 `unknown_release`; already yanked -> 409 `already_yanked` | HTTP | equality-based: yank `2.0.0` when `2.0` released -> 200 |
| YK-3 | Stale check as stage 1 (day >= H) | HTTP | yank with day < H -> 409 per stage-1 rule |
| YK-4 | Yanked releases excluded from plans from the yank day on; scans may still report them; open exposures unaffected | HTTP | plan after yank excludes target; scan with yanked version -> 200; exposure still open |
| FR-1 | POST /freezes body `{deployment_id, from, until, day}`; team (own) or ops; idempotency key; 201 response | HTTP | 201, body shape |
| FR-2 | from >= day, until >= from, integers (E2) | HTTP | from < day -> 422; until < from -> 422; float -> 422 |
| FR-3 | Unknown deployment or other team's -> 404 not_found | HTTP | team t2 freezing t1's deployment -> 404 |
| FR-4 | Frozen on days from..until inclusive; no overlap check; freezes accumulate | HTTP | overlapping freezes both accepted |
| FR-5 | Freeze does not affect exposures or scans | HTTP | open exposure unchanged while frozen |
| FR-6 | Plan: no upgrade of a frozen deployment on a frozen day, whatever windows | plan | frozen day -> that deployment absent from upgrades |
| IM-1 | Import of stage-1 export (version 1, plain only): digest verified; quarter continues; completed responses repeated byte-identical | HTTP | round-trip state equal; repeated request returns stored response |
| IM-2 | Import of stage-2 export (version 2): digest verified; ecosystem and freezes/yanks replayed | HTTP | export -> import -> export identical |
| IM-3 | Any other document 422, no change | HTTP | bad digest -> 422, state unchanged |
| DB-1 | GET /dashboard: no token; served by the service; 200 HTML | HTTP | status 200 without Authorization |
| DB-2 | Page loads nothing from any other host (no external URL in script/link/img/iframe/form action or JS fetch) | static scan | only same-origin URLs |
| DB-3 | Data-testids (contract S2-19 list) present after `dashboard-open` | browser (playwright, JS on) | every testid visible/present |
| DB-4 | Before open: no `summary-*` / `exposure-*` visible | browser | none visible |
| DB-5 | Bad token: `dashboard-error` visible, no fleet element | browser | error shown; no summary element |
| DB-6 | exposures-ecosystem select: 5 options ("" + 4) | browser | count = 5 |
| DB-7 | exposures list = first 50 rows of GET /exposures for chosen ecosystem, `limit=50`, no `after` | browser + API | row count = min(50, total); order matches API |
| DB-8 | Row state: `exploited` if exploited, else `overdue` if overdue, else `open` | browser + API | state text matches API for each row |
| DB-9 | Summary fields are decimal integers | browser | regex `^\d+$` |
| WL-1 | Stage-1 WAL rule (contract §6, S2-29, D14(b)): torn final line ignored on load; a complete corrupt line anywhere is refused at startup (not truncated); later complete lines are never dropped | kill -9 + corrupt-file test | startup refuses on corrupt middle line; torn tail ok |
| WL-2 | Restart durability of yanks and freezes (S2-18) | kill -9 after yank and freeze | state returns after restart |
| E18-1 | Planner (a) closes more weight than (b): response is (a)'s upgrades | unit / HTTP on constructed state | response = (a) |
| E18-2 | (b) closes more weight: response is (b)'s upgrades | unit | response = (b) |
| E18-3 | Equal after-plan loss: response is (a) | unit | response = (a) |
| E18-4 | A candidate breaking rule 3 or 4 is never returned | unit | validated before choice |
| E18-5 | Frozen deployments and yanked releases excluded from both candidates | unit | absent |
| E18-6 | Deterministic: two calls on same state give same plan | HTTP | identical bodies |
| E18-7 | 30-seed quarter comparison (seeds 0..29, 60 days): service quarter loss <= E17 policy loss on every seed | oracle, serial run | every seed `service <= policy`; totals posted |
| SB-1 | Stage-1 regression: all stage-1 official sample checks pass on stage-2 folder | run | same pass count as stage 1 |
| SB-2 | Stage-1 limits: 1 s per request, 50 in flight, volume 180 days | existing tools | pass |
| SB-3 | Docker build of stage-2 | docker | build succeeds; run checks only after Builder's hash is posted |

## 2. Execution order (serial for resource-heavy checks)
1. Unit: version grammar and order tables (VR-*, PL-1 unit parts, E18 unit parts). Run `verify_versions.py`-style checks, written independently from the spec.
2. HTTP: EC, VR HTTP parts, YK, FR, PL, IM, WL-2.
3. Static and browser: DB-1..9 (playwright, JS on). One browser at a time.
4. kill -9 and corrupt WAL: WL-1, WL-2. Serial, no other load running.
5. E18-7 30-seed comparison: run only once, serial, after the stage-2 hash is posted.
6. SB-1..SB-3 last.

Each run records: revision (full hash), command, exit code, output tail. Failed and passing
runs are both kept under `review/reviewer/logs/`.

## 3. Independent oracle
An independent version comparator for wren, heron, crane will be written from the spec and
contract text only (`review/reviewer/tools/oracle_v2.py`), not from Builder's code.

## 4. Verdict rule
Sign-off only when every check in section 1 passes on the same full revision. A failed
check is reported to Builder via Coordinator with reproduction steps, expected and actual.

## 5. What is not in this plan
- Stage-3 requirements and the Docker run before Builder posts its stage-2 hash.
- Performance beyond SB-2 limits.

## 6. Limitations of this plan
- Heron suffix rank (dev < a < b < rc < none < post) is taken as written in the spec; if the
  spec text is ambiguous, the test asserts the spec text and the ambiguity is reported, not
  decided.
- Crane revision leading zeros and digit runs up to 9 are tested as numbers (contract §5).
- DB-2 "loads nothing from other hosts" is verified by static scan plus a browser network
  check, not by a full browser sandbox.
- VR-7 includes only the cases stated in the spec; extra crane cases are not invented.
- E18-7 uses the seed set named in contract §7; other seeds are out of scope.
