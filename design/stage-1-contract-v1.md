# Exposure stage 1 — contract v1 (Architect)

Source of truth: `/Users/Careese/reachwise-run/starfield-buildathon-2026/challenges/exposure/spec/stage-1.md`
(§ numbers below refer to it). This document fixes interpretations, module interfaces and
acceptance evidence. If it and the spec differ, the spec wins and the Architect re-issues.
Version: **v1**. Deliverable folder: `stage-1/` in the result repo (Dockerfile, RUN.md, source, tests).

## 0. Decisions that settle ambiguity (all binding)

| ID | Decision |
|---|---|
| D1 | `POST /tokens` body keys (binding, per spec §5 lines 128-129 and Coordinator ruling at line 198): `token` (non-empty string), `day` (int >= 0), `team_id` (required), and exactly one of `role` ∈ {`"feed"`,`"scanner"`,`"team"`,`"ops"`}, `feed`, or `scanner`. Missing `team_id`, zero or two selectors, or any other key → 422. Unknown team → 404; token in ever-set → 409 `token_taken`. Answer `{"token":{"team_id":T,"day":D}}` or `{"token":{"role":R,"day":D}}`; token string never echoed. *Superseded wording (removed):* earlier D1 text said `team_id` OR `role`, which conflicted with the spec. |
| D2 | Token registry: `current: token -> caller` and `ever: set(token)`. Reset tokens go into both. A new token that is in `ever` (any caller, including the same caller's own current or old token) → 409 `token_taken`. On success the caller's previous token leaves `current` (stays in `ever`), new one enters both. Callers: `feed`, `scanner`, `ops`, `team:<id>`. Ops cannot be re-tokened. |
| D3 | JSON integers: accept only JSON ints (Python `int`, not `bool`, not float, not numeric string). `5.0` → 422. Days have **no upper bound** (arithmetic is exact): never store a day/weight in a fixed-width column (SQLite INTEGER, int64). Store as JSON text or decimal TEXT. |
| D4 | Request order (spec §4), first failure wins: (1) token → 401; (2) caller role → 403; (2b) if `Idempotency-Key` is valid and a stored record for (caller, key) has the same method+path+body (JSON-equal) → return stored status+body unchanged, stop; (3) ids in path → 404; (4) body/headers: JSON object, unknown field, missing field, type/range → 422, `Idempotency-Key` missing/invalid → 422; (5) stored record for (caller, key) exists but differs in path or body → 409 `idempotency_key_reuse`; (6) `day` < highest accepted day → 409 `stale_time`; (7) state errors (404 body-referenced team, 409 already_*, unknown_release, token_taken). Responses produced at steps 3–7 and the success are stored for (caller,key); 401/403 and missing/invalid-key 422 are not stored. |
| D5 | Idempotency scope is the caller (`feed`,`scanner`,`ops`,`team:<id>`), not the token; records survive token rotation, reset (reset wipes them), restart and export/import. Key valid = exactly one header value, 1..200 chars. Endpoints needing it: POST releases, advisories, advisories/{id}/exploited, deployments/{id}/scans, deployments/{id}/changes, tokens, plans. Not `/_test/*`. |
| D6 | Highest accepted day `H` starts 0 after reset; becomes `max(H, day)` only when the response is 200/201 (and is persisted in the same transaction). Replays never move it. Every state-changing endpoint carrying `day` is checked against `H` (stale ⇒ 409, no change). |
| D7 | `GET /exposures` ordering is **tuple** order `(deployment_id, advisory_id)` by code point (Python `str` comparison, SQLite BINARY collation, never NOCASE/locale, never the joined string — `("d1","B")` < `("d1-x","A")`). `after` = `<id>/<id>`: split on the single `/`, both parts must match the id regex, else 422; need not exist; returns entries with tuple `>` it. `limit` must match `^[0-9]+$` and be 1..500 (else 422, incl. empty, signed, decimal, repeated param). Unknown query params ignored. Check order: 404 for `deployment_id` (unknown / other team's / not matching regex) before 422 for `limit`/`after`. `has_more` is true iff entries remain after the page. |
| D8 | Unknown route or wrong method → 404 `not_found` (after nothing; no auth needed). |
| D9 | Reset validation: strict shape, no extra keys, ids match id regex, ids unique per kind, **all tokens (teams, feed, scanner, ops) mutually distinct** and non-empty strings, every deployment's team listed, `criticality` int 1..5, `windows` non-empty list of distinct ints 0..6 (stored in given order, never sorted). Empty `teams`/`deployments` lists allowed. Invalid → 422 and state untouched (atomic). 204 on success; wipes releases, advisories, scans, plans, exposures, idempotency records, token history; `H`=0. Requires no auth. |
| D10 | Package order = ascending package-name string. Plan upgrades are listed in selection order (§5.4). Deployment `windows` as given. |
| D11 | Ranges: 1..10 objects, each with **both** keys `introduced` and `fixed` present (value version string or null); extra key → 422; when both non-null, `introduced` < `fixed` strictly else 422. `[null,null]` allowed. Duplicate/overlapping ranges allowed. |
| D12 | Scan body: `{day, packages:[{package,version}]}`; each item exactly those two keys; duplicate package → 422 (body step); not-released (package,version) → 409 `unknown_release` (state step, after stale). A scan with the same content still sets `last_scan_day=day`. No limit enforced on list length (volume note only). |
| D13 | Change body: `day` plus at least one of `criticality`, `windows` (neither → 422). Applies from request `day`; since `day ≥ H` the current value is simply overwritten (keep a history list `(day, criticality, windows)` for export). Never touches `fix_by`. |
| D14 | Durability: every accepted or stored-refusal request is committed to disk (transaction closed) **before** the HTTP response is written. Process may be SIGKILLed at any instant: after restart every response already sent is still true. No state outside the DB. DB path `/data/exposure.db` (created by Dockerfile; no reliance on a mounted volume). Start listening only after load completes. |
| D15 | Concurrency: one global lock (or single-threaded event loop with synchronous handlers) serialises check→apply→persist→respond; ≥50 concurrent requests, p99 < 1 s. Identical (caller,key,body) requests racing in parallel yield exactly one effect and identical responses. |
| D16 | Content type of every response is `application/json`; success bodies carry exactly the documented fields (extra fields tolerated by checkers but do not add any). 204 has empty body. |

## 1. Module layout and interfaces (each testable alone, no network, no disk unless stated)

All under `stage-1/exposure/` (package name free to rename, interface fixed). Python 3.12 recommended; stdlib `http.server`
is **not** advised (50 concurrent); use `uvicorn`+`starlette` or `aiohttp`/`ThreadingHTTPServer` with the D15 lock — Builder's call, but
validation, status codes and bodies are produced by our own code (no framework-generated 422 shapes).

### 1.1 `versions.py` (pure)
- `parse_version(text) -> tuple[int,int,int]`; raises `ValueError` for anything not `^(0|[1-9][0-9]{0,8})\.(0|[1-9]…)\.(0|[1-9]…)$` (use `fullmatch`; reject non-str, trailing newline, unicode digits — use `[0-9]` not `\d`).
- `in_range(v: tuple, rng) -> bool`; `in_ranges(v, ranges) -> bool` per §3.
- `valid_package(s)`, `valid_id(s)` with the exact §3 regexes (`fullmatch`, `$` must not admit trailing `\n`).
- Acceptance: A-V1 `1.10.0 > 1.9.0`; A-V2 rejects `01.0.0`, `1.0`, `1.0.0.0`, `1.0.0 `, `1.0.0\n`, `+1.0.0`, `1.0.-1`, 10-digit component, `""`, `null`, `1`; accepts `0.0.0`, `999999999.999999999.999999999`; A-V3 range edge cases: `introduced` inclusive, `fixed` exclusive, null ends, `[null,null]` covers all; A-V4 id/package regex edge: 64 ok, 65 not, package must start `[a-z0-9]`, uppercase package rejected, id may contain `_ . : -` and uppercase.

### 1.2 `rules.py` (pure)
- `fix_by(opened_day, severity)`: ≥90 → +7, 70..89 → +30, 40..69 → +90, <40 → +180.
- `weight(criticality, severity, exploited_day, day, fix_by) -> int` = `c*s*(10 if exploited_day is not None and exploited_day<=day else 1)*(5 if day>fix_by else 1)`.
- `day_in_windows(day, windows) -> bool` = `day % 7 in windows`.
- Acceptance: A-R1 band boundaries 0,39,40,69,70,89,90,100; A-R2 overdue strictly `day > fix_by` (not at fix_by); A-R3 exploited at `exploited_day == day` counts ×10; A-R4 huge `day` (10**30) exact.

### 1.3 `validate.py` (pure; `ValidationError(message)`; returns normalised dict)
One function per body: `reset`, `token`, `release`, `advisory`, `exploited`, `scan`, `change`, `plan`, plus `idempotency_key(header_values)`, `limit_param`, `after_param`. Common rules: body must be a JSON object; unknown field → error; every named field required unless stated; D3 integer strictness; `day` ≥ 0; `slots` 0..1000; `severity` 0..100; `likelihood` 0..1000; `criticality` 1..5; `windows` non-empty distinct 0..6; strings for ids/package/version/token must be `str`.
- Acceptance: for each body, a table-driven test with ≥1 failing case per rule (missing field, extra field, wrong type, bool-as-int, float, null, out-of-range low/high, empty list, 11 ranges, 0 ranges, duplicate package in scan, bad version in range, `introduced >= fixed`, neither criticality nor windows, token selector combos from D1).

### 1.4 `planner.py` (pure) — see §5. 
`plan(snapshot, day, slots) -> list[Upgrade]` where `snapshot` is a read-only view exposing: `open_exposures_of(deployment_id)`, deployments (criticality, windows, running packages), `released_versions(package) -> list[tuple]`, advisory(severity, ranges, exploited_day). Builder may pick the exact type; it must be constructible in tests without HTTP/DB.

### 1.5 `state.py` (in-memory engine, deterministic, no I/O)
`State` with methods that **validate state-dependent rules and mutate**, raising `ApiError(status, code, message)` and returning the success body: `reset(body)`, `give_token`, `release`, `advisory`, `flag_exploited`, `scan`, `change`, `plan`, reads `deployment(id, caller)`, `exposures(caller, deployment_id, limit, after)`, `summary()`, `advisory_get(id)`, plus `export() -> dict` and `State.from_export(dict)` (raises `ValidationError` on foreign document). Each mutating method returns `(body, changes)` where `changes` is the list of row upserts to persist (see §1.6) so persistence can be tested without HTTP.
Exposure engine rules (§1.2, §9):
- Index per package: advisories; per deployment: `running: dict[package, version]`; open exposures keyed `(deployment_id, advisory_id)`.
- Scan on day D: new running = list; for every advisory of every package in old∪new running, recompute holds; open `(opened_day=D)` if newly holding (also if previously closed → **new** exposure), close (`closed_day=D`) if no longer holding, keep `opened_day` and refresh `version` if still holding at a different version.
- Advisory publish on day D: for each deployment running that package inside a range → open with `opened_day=D`.
- Exposure record: `{deployment_id, advisory_id, package, version, opened_day, fix_by, exploited, overdue}`; `fix_by` computed once at open from the advisory severity and stored; `exploited = advisory.exploited_day is not None`; `overdue = H > fix_by` computed at read.
- Summary `{day:H, open_exposures, overdue, exploited_open, risk}`; risk = Σ weight(current criticality, severity, exploited_day, H, fix_by) over open exposures.
- History kept for export/later stages: releases(+day), advisories, scans `(deployment, day, seq, packages)`, settings history, tokens given `(day, caller, token)`, exposures incl. closed (`closed_day`), plans.

### 1.6 `store.py` (SQLite, durable)
`Store(path)`: `load() -> dict | None` (None when empty), `commit(changes)` — one transaction: row upserts + `highest_day` + idempotency record; `replace_all(snapshot)` for reset/import (atomic; invalid input must never reach it). `PRAGMA journal_mode=WAL; synchronous=FULL`. Write-through: do **not** rebuild by replaying the whole request log at start (worst case ≈54k scans would blow the 60 s start limit); load tables into memory instead. Acceptance A-S1: write N requests, SIGKILL a subprocess mid-stream, reopen: every request answered before the kill is reflected and replays with its key; A-S2: cold load at max volume (300 deployments, 600 advisories, 3000 releases, 180 days of scans) < 10 s.

### 1.7 `api.py` (HTTP layer)
Routing, auth, the D4 pipeline, idempotency lookup, JSON encode; the only layer that knows HTTP. Route/role table:

| Method path | Roles | Notes |
|---|---|---|
| GET /health | none | 200 `{"status":"ok"}` once loaded |
| POST /tokens | ops | idem |
| POST /releases | feed | idem; 201 |
| POST /advisories | feed | idem; 201 |
| POST /advisories/{id}/exploited | feed | idem; 200; path id 404 first |
| GET /advisories/{id} | ops | |
| POST /deployments/{id}/scans | scanner | idem; 200 |
| GET /deployments/{id} | team (own), ops | other team's or unknown → 404 |
| POST /deployments/{id}/changes | ops | idem; 200 |
| GET /exposures | team, ops | D7 |
| POST /plans | ops | idem; 201 |
| GET /summary | ops | |
| POST /_test/reset, GET /_test/export, POST /_test/import | none | reset 204; export 200 JSON; import 204 |

Any other known-token role on a listed route → 403 (feed reading `/summary`, team posting, scanner on `/plans`, …). Unknown or deleted token → 401 (also after rotation: old token 401). `Authorization` must be `Bearer <token>`; anything else/missing → 401.

### 1.8 `__main__`/server, `Dockerfile`, `RUN.md`
Reads `PORT` env (default 8080), binds `0.0.0.0`, DB in `/data`. Dockerfile installs dependencies at build time only (vendored in the image; no network at run). `RUN.md`: `docker build -t exposure stage-1` / `docker run --rm -p 8080:8080 -e PORT=8080 exposure` plus how to reach `/health`. Ready within 60 s (aim < 3 s).

## 2. Data models (JSON on the wire)

```
Release     {package, version, day}
Advisory    {advisory_id, package, ranges:[{introduced, fixed}], severity, likelihood, published_day, exploited_day|null}
Deployment  {deployment_id, team_id, criticality, windows, packages:[{package,version}] (name order), last_scan_day|null}
Exposure    {deployment_id, advisory_id, package, version, opened_day, fix_by, exploited, overdue}
Plan        {day, slots, upgrades:[{deployment_id, package, version}]}
Summary     {day, open_exposures, overdue, exploited_open, risk}
Page        {exposures:[Exposure], has_more}
Error       {error:{code, message}}   codes: unauthenticated 401, forbidden 403, not_found 404, validation_failed 422,
            stale_time 409, already_released 409, already_exists 409, already_exploited 409, unknown_release 409,
            already_planned 409, token_taken 409, idempotency_key_reuse 409
```
State-step precedence inside one endpoint (after stale): releases → already_released; advisories → already_exists; exploited → (advisory exists via path 404) → already_exploited; scans → unknown_release; tokens → 404 unknown team, then 409 token_taken; plans → already_planned.

## 3. Weights and summary
Exactly §11. `risk`, `weight` are exact Python ints. A change of criticality shifts summary risk immediately (change day ≥ H).

## 4. State transfer (§13)
`GET /_test/export` → `{"format":"exposure-state","version":1, ...every table incl. closed exposures, idempotency records (with stored status+body), token registry incl. `ever`, highest day, plans...}`. `POST /_test/import` validates the document completely (format marker, shapes, referential integrity) → 422 + no change on anything else (`{}`, `[]`, a reset body, truncated/edited export); 204 and atomic otherwise. Round trip acceptance: export A → reset to something else → import → export again is JSON-equal, all GETs identical, key replays identical, tokens (old rejected, new accepted) preserved. Export/import must finish within the 10 s budget at max volume.

## 5. Plan algorithm (loss is scored; the §14 policy scores 0, better plans score)

### 5.1 Hard constraints (rules 3, 4 — must hold on every plan, tested as properties)
- Only deployments with `day % 7 in windows` (current values after any change on `day`).
- Only packages the deployment runs; only released versions strictly newer than the running one.
- ≤ `slots` upgrades; ≤ 1 per (deployment, package).
- If `len(upgrades) < slots`: no (deployment, package) without an upgrade, on a windowed deployment, has a released newer version that closes at least one of that pair's open exposures (closes = version outside that advisory's ranges).
- Plan changes no running state, exposures, or `H`-independent data except recording the plan; `slots=0` → `upgrades: []`; one plan per day else 409 already_planned (after stale check).

### 5.2 Candidates
For each windowed deployment `d` and package `p` it runs at version `r` having ≥1 open exposure on `p`: candidate versions `V = {v released for p, v > r, v closes ≥1 of d's open exposures on p}`. Pairs with `V` empty are not candidates.

### 5.3 Score (cost of deferral until the deployment's next window)
`gap(d)` = smallest `k` in 1..7 with `(day+k) % 7 ∈ windows(d)`. For an exposure `e` with `base = criticality × severity × (10 if exploited_day set and ≤ day else 1)` the cost of leaving it open for `gap` more days is `cost(e) = base × (gap + 4 × n_over)` with `n_over = min(gap, max(0, day + gap − 1 − fix_by))` (days `day..day+gap−1` that are past `fix_by`; the loss counts today after the plan, so today is included).
For candidate version `v`: `closed = Σ cost(e)` over d's open exposures on `p` that `v` closes; `opened = Σ base_new × gap` over advisories on `p` that contain `v` but that d does not hold on `p` now (new exposure, not overdue within `gap ≤ 7` since fix_by offset ≥ 7; `base_new` uses exploited flag as of today); `score(v) = closed − opened`. For the pair take `v*` = max score, ties → **newest** version (newest releases are least likely to sit in ranges of later advisories). Pair score = `score(v*)`.

### 5.4 Selection
Sort candidate pairs by pair score descending, then `deployment_id` asc, then `package` asc (code-point order); take the first `slots`; emit `{deployment_id, package, version=v*}` in that order. Non-positive scores are still emitted while slots remain (rule 4 requires it). Deterministic: same state → same plan.

### 5.5 Performance
Precompute per package the cover set `cover[version] = frozenset(advisory_ids whose ranges contain it)`, rebuilt lazily when a release/advisory for that package arrives; dedupe candidate versions by cover set (keep newest). At max volume (300 deployments × 30 packages, 600 advisories, 3000 releases, all windows open) `POST /plans` must answer < 500 ms.

### 5.6 Baseline oracle (tests only)
Implement §14's policy verbatim as a **test helper** `baseline_plan(...)`. Acceptance A-P5: on 5 seeds of `world_1.make_quarter(seed, deployments=60, packages=30, advisories=120, days=60)` (official simulator in `challenges/exposure/test`), the service's total `result.loss` ≤ loss with baseline plans (run with the baseline helper standing in), and both runs pass `sim.audit`. If the improved planner is ever worse than baseline on a seed, report it; fall back to the §14 policy rather than ship a regression.

## 6. Requirement → evidence matrix

Evidence IDs: `U-*` = unit test in `stage-1/tests/unit/`, `H-*` = black-box HTTP test in `stage-1/tests/http/` (boots the real server on an ephemeral port with a temp DB), `S-*` = harness/simulator run, `K-*` = kill/restart test.

| Req | Requirement (spec) | Interface | Evidence (must exist and pass) |
|---|---|---|---|
| R1 | §1.1 scan alone changes what runs; plan changes nothing | state.scan, state.plan | H-1 plan then GET deployment: packages unchanged until scan |
| R2 | §1.2 exposure ⇔ package in range | state | U-E1 open/close matrix: introduced/fixed edges, multiple ranges, two advisories same package |
| R3 | §1.3 plan windows/packages/newer/at most slots/one per pair | planner | U-P1..P4 property tests over random states (≥200 cases): invariants of §5.1 |
| R4 | §1.4 no spare slot while a closing upgrade exists | planner | U-P5 property: if `len<slots` then no candidate remains; H-2 slots larger than candidates |
| R5 | §1.5 fix-by fixed at open | state | U-E2 change criticality & later exploited flag do not move `fix_by`; re-open gets new `opened_day`/`fix_by` |
| R6 | §2 durability, restart, SIGKILL | store | K-1 SIGKILL during load; K-2 restart returns same exposures, tokens, plan, idempotent replay; K-3 reset still wipes |
| R7 | §2 limits (50 concurrent, 1 s) | api | H-3 50 parallel mixed requests < 1 s each; H-4 max-volume seed + plan < 500 ms |
| R8 | §3 days, stale_time | api/state | H-5 stale per endpoint (7 endpoints) leaves state unchanged; H-6 equal day allowed; H-7 `H` rises only on 2xx (a 409/422 with a high day does not raise it); H-8 day=10**30 works |
| R9 | §3 versions | versions | U-V1..V4 |
| R10 | §3 names/ids/order by code point | versions/api | U-V4, H-9 ordering of ids `A10` < `A2`, `d1` < `d1-x` < `d10` |
| R11 | §4 health, error shape, 422 rules, 404 ids | api/validate | H-10 every 4xx has `{"error":{"code","message"}}`; U-VAL tables |
| R12 | §4 check order | api | H-11 matrix: bad token + bad role + bad path id + bad body + stale + state on one request → each earlier failure wins (≥8 combos) |
| R13 | §4 reset body, invalid atomic | api/validate | H-12 each invalid reset leaves prior state; H-13 reset wipes everything and `H`=0 |
| R14 | §5 auth 401/403; team 404 on others | api | H-14 role × route matrix (every cell) ; H-15 team vs other team's deployment/exposures → 404 |
| R15 | §5 tokens | state | H-16 role/team happy path, old token 401, response lacks token; 422 combos of D1; 404 unknown team; 409 reuse of current/old/reset/other caller token; idempotent retry returns first 200; key survives rotation |
| R16 | §6 releases | state | H-17 201 body, 409 already_released, package exists after release, bad version 422 |
| R17 | §7 advisories | state/validate | H-18 201 body (`published_day`, `exploited_day:null`), ranges 0/11/invalid, severity/likelihood bounds, 409 already_exists, publish before any release, publish opens exposures for already-scanned deployments (opened_day = publish day); H-19 exploited 200/409/404 and `GET /advisories/{id}` role/404 |
| R18 | §8 scans | state | H-20 replace-all, empty list, dup 422 (before unknown_release 409), unknown_release leaves state unchanged, `last_scan_day`, package order sorted by name, scan of unknown deployment 404, team token 403 |
| R19 | §8 changes | state | H-21 criticality only / windows only / both / neither 422; bad ranges; new values in GET, summary risk and next plan; `fix_by` unchanged |
| R20 | §9 exposure shape and lifecycle | state | H-22 version update while still inside; close; reopen is new (`opened_day`, `fix_by` change); H-23 `overdue` flips at `H = fix_by + 1`; `exploited` flips on flag |
| R21 | §9 GET /exposures | api | H-24 team scoping, ops all, `deployment_id` filter 404 cases, `limit` 1/500/0/501/`abc`/`1.5`/``, `after` forms, paging through 1000+ exposures without gaps/dups, `has_more` exact, tuple ordering D7 |
| R22 | §10 plans | state | H-25 201 body echo, `slots` 0/1000/-1/1001, `already_planned`, stale, plan on window days only, two plans different days |
| R23 | §11 weights, summary | state/rules | U-R1..R4, H-26 summary after exploit/overdue/change, as-of `H`; fresh reset summary all zero with `day` 0 |
| R24 | §12 idempotency | api/store | H-27 missing/empty/201-char key 422 on all 7 endpoints; H-28 same key+body replay (status and body byte-equal) for each endpoint; H-29 same key different body or path → 409; H-30 replay of a refusal; H-31 replay after later higher day (stale not applied); H-32 replay across restart (K-2); H-33 racing 20 identical requests → exactly one effect; H-34 key scoped per caller (same key by another caller is independent) |
| R25 | §13 export/import | state/api | H-35 round-trip equality (§4); H-36 foreign/garbled documents → 422 unchanged; H-37 import into an already-used service replaces |
| R26 | §2 delivery | Docker | S-1 `docker build` + run with `-e PORT`; S-2 `python -m harness run --track exposure --repo /Users/Careese/reachwise-run/band-work/result --stage 1 --mode isolated --out <new dir>`: all shipped stage-1 checks pass; S-3 simulator audits on ≥3 seeded quarters (`world_1.make_quarter(seed, ...)`, up to the largest size) with 0 `WorldError`; S-4 no outbound network used at run time |
| R27 | §14 / scoring | planner | U-P5, A-P5 (planner never worse than baseline on 5 seeds) |

## 7. Builder order of work
1. `versions`, `rules`, `validate` + unit tests (green first).
2. `state` + `planner` with unit/property tests; baseline oracle helper.
3. `store`, `api`, server, Dockerfile, RUN.md; H-* and K-* tests.
4. Run S-1..S-4; post commit id, commands, full output tail, known limitations to Reviewer.
Do not change this contract: send questions to Architect Agent; a change re-issues the version number.

## 8. Addendum v1.1 (Architect, accepted deviation)
- §5.3 deferral-gap scoring is **not required**. Builder measured it worse on simulated quarters (seed 1: 39.3M with the shipped scorer vs 45.9M with §5.3) and shipped the net closed-minus-opened score with newest-version tie-break and a 2-day pre-overdue boost (commit 3f9751e). Accepted on evidence.
- Binding for the planner stays: §5.1 hard rules, §5.4 deterministic selection by score then ids, §5.5 latency < 500 ms at max volume, A-P5 (never worse than the §14 baseline on seeded quarters).
- Open acceptance item A-S2: full-volume cold start / export / import timings (180 days x 300 deployments of scans) still to be posted by Builder and re-checked by Reviewer.

## 9. Addendum v1.2 (Architect, accepted deviations, commit follows this one)
- Layout: the service lives in `stage-1/app/` (not `stage-1/exposure/`). Accepted; the Dockerfile and RUN.md are the only entry points.
- D14 storage: an append-only write-ahead log `$DATA_DIR/wal.jsonl` (default `/data`) replaces `exposure.db`. Accepted under these binding conditions: (a) every accepted or refused request is written and fsynced (group commit allowed) before its response is sent; `FSYNC=0` must not be the default; (b) a torn final line from a SIGKILL is ignored on load, and a complete line is never lost; (c) the server does not listen before load completes; (d) reset, import and tokens are logged so replay reproduces them exactly.
- Planner: the scorer in v1.1 stands (closed minus opened score, newest-version tie-break, a 2-day pre-overdue boost from commit 3f9751e). Rules 3 and 4 and the §5.4 deterministic ordering are still binding. The A-P5 check against the §14 baseline on seeded quarters still applies.
- Still open: A-S2 (full-volume cold start, export and import timings) and K-1/K-2 (SIGKILL during load and restart) evidence from Builder, re-checked by Reviewer.
- `review/stage-1/` is the Reviewer's workspace; it is not part of `stage-1/` and is not Builder's to edit.


## 15. Addendum v1.3 (Architect): WAL corruption rule

- D14(b) is restated: a torn final line (SIGKILL mid-write) is ignored on load. A complete line that fails to parse or replay anywhere in the log must make startup refuse (non-zero exit, log names the line), or else all later complete lines must be kept. Silent truncation of later lines is forbidden.
- Acceptance K-WAL: write a valid log of ≥3 lines, corrupt the middle line (complete, newline-terminated), start: process refuses and the file bytes are unchanged; separate case torn final line only: starts, the torn line is ignored, earlier responses still true.
- Unit tests required for each module (versions, validate, rules, planner, state, store, WAL loader) with the table cases in §1.

## Coordinator ruling on §5 POST /tokens (binding, supersedes D1 selector wording where they differ)
- Prose governs over the example. Body must contain `team_id` plus exactly one of `role`, `feed` or `scanner`.
- Allowed keys: `token` (non-empty str), `day` (int >= 0), `team_id`, and exactly one of `role`/`feed`/`scanner`.
- Keys like role+feed, missing `team_id`, missing selector, or any unknown field → 422 validation_failed.
- Spec's `role` is a caller type (feed, scanner, team, ops) per the §5 table; for a token body, `team` and `ops` are the role values that are valid as `role`. `feed`/`scanner` are their own keys.
- Unknown team → 404 not_found; token in `ever` → 409 token_taken; answer never echoes the token.
