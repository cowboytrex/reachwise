# Stage 2 independent test plan (sealed before reading any stage-2 implementation)

Source: official spec `challenges/exposure/spec/stage-2.md` (read in full, 10,527 bytes), plus the
stage-1 requirements it extends. No stage-2 code has been opened when this plan is committed.

Basis: stage-1 checks in review/reviewer/tools/ (blackbox_check.py, kill_during_load.py,
volume_check.py, planner_check.py, oracle.py) remain regression checks: default ecosystem must
behave exactly as stage 1.

## Matrix (spec section -> planned check)
| Req | Planned checks |
|---|---|
| Ecosystems: four names, default plain, other value 422 on release, advisory, scan entry, exposure filter | E-1..E-4 |
| Same package name in two ecosystems = two packages (releases, advisories, exposures separate) | E-5 |
| Record echoes carry ecosystem (release, advisory, deployment packages, exposure, plan upgrades) | E-6 |
| Deployment packages ordered by ecosystem, then package (string compare) | E-7 |
| GET /exposures?ecosystem=X filters; other value 422 | E-8 |
| plain: as stage 1 (MAJOR.MINOR.PATCH) | V-1 |
| wren grammar and order rules 1-4 (pre-release identifiers, numeric vs alphanumeric, prefix rule, build ignored) | V-2..V-4 |
| heron grammar (epoch, release 1-5 numbers, one suffix), order (epoch, release with zero padding, suffix ranking dev<a<b<rc<none<post, numbers) | V-5..V-7 |
| crane grammar (epoch, upstream starts with digit, revision default 0), order with run-splitting, ~ < end < letters < . < + | V-8..V-10 |
| Number rules: at most 9 digits, no leading zero | V-11 |
| Length > 64 characters and text not of the ecosystem: 422 wherever a version is expected (release, range, scan, upgrade, yank, freeze n/a) | V-12 |
| Sameness: differently written but same-order versions are the same version (e.g. heron 1.0 and 1.0.0; crane 1.2 and 1.2-0) in release-already-released 409, yank, "same released version" | V-13 |
| Records keep the text as written (release, range, scan, upgrade, exposure version) | V-14 |
| Ranges in the advisory's ecosystem; inside/outside use that ecosystem's order | V-15 |
| Plans: slots counted per (ecosystem, package, version) shared by all deployments; plain upgrades each take a slot | P-1..P-4 |
| Rules 3 and 4 counting slots, at most one upgrade per deployment and package | P-5, P-6 |
| Yanked releases excluded from plans; scans may still report them | Y-1, Y-2 |
| POST /yanks: 200 body, 409 unknown_release, 409 already_yanked, idempotency, ecosystem optional, version as released | Y-3..Y-6 |
| POST /freezes: 201 body, from >= day, until >= from, 404 unknown/other team, team or ops callers, idempotency | F-1..F-5 |
| Frozen days: no upgrade of the frozen deployment in plans (whatever windows) | F-6 |
| POST /_test/import accepts a stage-1 export: packages in plain; quarter continues; completed responses repeated exactly | I-1, I-2 |
| GET /dashboard: no token, served by service, no external host (page loads nothing from other hosts), data-testids present | D-1..D-5 |
| dashboard-token, dashboard-open, dashboard-refresh, dashboard-error (wrong token shows no fleet data), summary fields as decimal integers, exposures-ecosystem select (5 options: empty + 4), exposures list = first 50 in order, row testids, package/version/due/state text | D-6..D-12 (browser-level via headless check if available; otherwise HTML structure and API cross-check) |
| Summary/exposure elements not visible before successful open | D-13 |
| §14 starting policy with ecosystems and slot-sharing; quarter loss never worse than the policy; unclosable exposures passed over | Q-1..Q-3 (oracle-based, as stage 1) |
| Stage-1 regressions and limits: 1 s per request, 50 in flight, kill -9 durability, volume 180 days | R-1..R-4 (existing stage-1 tools) |

## Known ambiguities the plan will record, not decide
- Heron suffix rank: spec ranks .dev < a < b < rc < none < .post; the plan tests as written.
- Crane revision with leading zeros and runs of digits up to 9: tested as numbers.
- Dashboard "loads nothing from any other host": checked by reading served HTML for external
  URLs (script, link, img, iframe, form action).

## Oracle
oracle.py (stage 1) will be extended for ecosystems in review/reviewer/stage2/ with an independent
version comparator for wren, heron, crane written from the spec text only.

## Process note
This plan is committed under review/reviewer/stage2/ before any stage-2 implementation is opened.
