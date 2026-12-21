# Stage 1 independent review plan (sealed before reading any implementation)

Source: official spec `challenges/exposure/spec/stage-1.md` (all 14 sections), read in full.
Executable form: `review/stage-1/verify.py` (stdlib only, black-box HTTP). Every test below
is a function in that file; names are given in brackets.

Run: `python3 review/stage-1/verify.py --base http://127.0.0.1:PORT [--restart-cmd CMD] [--only SUBSTR] [--scale]`
`--restart-cmd` must kill -9 and restart the container, e.g.
`docker kill -s KILL c1 && docker start c1`. Without it the durability tests are SKIPPED
(reported, not passed). HARD failures give exit 1; SOFT items (spec-ambiguous or "plan better
than policy" quality) print WARN.

## Interpretation fixed for ambiguous text (matches sample usage in test_sample.py)
POST /tokens body = {"token","day"} plus EXACTLY ONE of `role` ("feed"|"scanner") or `team_id`.
Both, neither, other role value, extra keys -> 422. Unknown team -> 404. The response never
contains the token string.

## Matrix (requirement -> test)
| Req | Tests |
|---|---|
| §2 limits: latency <1 s, 50 concurrent, data volume | [scale], [concurrent_*], global latency watchdog |
| §2 kill -9 durability, replays after restart | [durability_kill9], [durability_inflight_acked] |
| §3 days: stale_time, rises only on 200/201, equal day ok | [stale_*], [day_not_raised_by_refusal] |
| §3 versions: grammar, 9 digits, leading zero, numeric compare | [version_grammar], [version_order] |
| §3 ranges: inclusive/exclusive bounds, nulls, introduced<fixed | [range_semantics], [advisory_validation] |
| §3 names/ids regex + string ordering | [name_id_grammar], [ordering_strings] |
| §4 error shape, 422 on malformed/extra/type, unknown path id 404 | [error_shape], [body_validation_*] |
| §4 check order token>role>path>body>key reuse>stale>state | [order_*] |
| §4 reset: 204, invalid 422 and unchanged, day back to 0 | [reset_*] |
| §5 roles matrix, 401/403, team other's deployment 404 | [auth_matrix], [team_isolation] |
| §5 tokens: shape, 404, 409 token_taken (held or ever held), old token dead | [tokens_*] |
| §6 releases | [release_*] |
| §7 advisories, exploited, GET | [advisory_*], [exploited_*] |
| §8 scans: replace, empty, dup 422, unknown_release 409 atomic, packages order, last_scan_day | [scan_*] |
| §8 changes: validation, effect on record/weights/plans, fix_by fixed | [change_*] |
| §9 exposures: open via scan or publication, close, reopen = new, same-exposure keeps opened_day, fix_by buckets, overdue boundary, exploited, listing order, pagination, filters, 404/422 | [exposure_*] |
| §10 plans: validation, one per day, windows, rule 3, rule 4, plan changes nothing | [plan_*] |
| §11 weights/summary | [summary_*] |
| §12 idempotency key: required/200 chars, replay incl. refusals, reuse 409, scope per caller across token change, before stale, concurrent same key | [idem_*] |
| §13 export/import round trip, import of junk 422 unchanged | [export_import_*] |
| §14 policy: never worse, rule 3/4 validity, exposures+summary vs independent oracle over random quarters | [oracle_random_*], [plan_quality_*] |

## Oracle
verify.py contains an independent model of §1-§11 (exposure engine, weights, §14 policy,
plan validator for rules 3 and 4, after-plan loss). Random quarters (seeded) drive the live
service and compare /exposures (paged) and /summary every day. Per-day after-plan loss of the
service plan is compared with the §14 policy on the same state: a worse day is WARN
(whole-quarter score is the real measure), rule 3/4 breaches are HARD.

## Known limitations
Spec leaves open: key order of upgrades in a plan; whether a missing `introduced`/`fixed`
key in a range equals null (not tested hard); behaviour on unlisted routes/methods;
role "ops" for /tokens (tested soft).

## Addendum: WAL recovery (per Architect ruling under D14(b))
- WAL-1: Mid-log corrupt (complete but invalid) line -> startup must refuse; WAL file bytes unchanged (sha256 before == after).
- WAL-2: Torn final line (incomplete trailing record) -> may be dropped; startup succeeds; records before it preserved.
- WAL-3: Corrupt line followed by valid lines -> startup must refuse (not truncate the valid tail).
Verification is pending Builder's stage-1 WAL fix; not run yet.
