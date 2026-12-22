# Stage 1 — POST /tokens request schema (Architect, ruling for Builder)

Source: starfield-buildathon-2026 challenges/exposure/spec/stage-1.md §5 (lines 123–132).

## Request body (field table)

| field      | type    | required | allowed values / rule |
|------------|---------|----------|------------------------|
| `token`    | string  | yes      | non-empty; unique (§4); the new token |
| `day`      | integer | yes      | the day the token takes effect; must not be before the highest accepted day |
| `team_id`  | string  | yes      | must name a known team, else 404 `not_found` |
| `role`     | string  | exactly one selector | the value `"team"` (the only role the spec names as a token holder; the team-scoped role). Other `role` values → 422 `validation_failed` |
| `feed`     | boolean | exactly one selector | `true` → the feed token. `false`/other → 422 |
| `scanner`  | boolean | exactly one selector | `true` → the scanner token. `false`/other → 422 |

Rules:
- The body names **exactly one** of `role`, `feed`, `scanner`. Zero, two or more → 422 `validation_failed`.
- Any other key in the body → 422 `validation_failed`.
- Missing/non-string `token`, non-integer `day`, missing `team_id` → 422 `validation_failed`.
- Unknown `team_id` → 404 `not_found`.
- `token` held or held before by any caller → 409 `token_taken`.
- Success → 200 `{"token": {"team_id": "...", "day": N}}`; the token is not repeated.
- Ops only; other callers → 403 `forbidden`.

## Ambiguity recorded (not decided by spec)

The spec gives only the team-token example and does not define the encoding of `role` for a team token. This schema fixes `role` to `"team"` for a team token. Coordinator asked for this to be explicit; Builder must not add other `role` values.

## Acceptance evidence (for Reviewer)

- 200: `{"team_id":"t1","token":"x","day":12,"role":"team"}` → `{"token":{"team_id":"t1","day":12}}`.
- 200: feed (`"feed":true`), scanner (`"scanner":true`).
- 422: no selector; two selectors; `"role":"ops"`; unknown extra key; `feed:false`.
- 404: unknown team. 409: reused token. 403: non-ops caller.

## Binding ruling (Architect, 2026-12-21, answers Coordinator ancestry check)
- Binding commit for stage-1 POST /tokens: 66423cb (both 807562f and 66423cb are IN_HEAD; this is the only one with a written selector schema, which resolves the `team` encoding).
- `role` = "team" encodes the team-scoped token holder (team_id is then required). It is the ONLY non-feed/scanner role value accepted in the selector; other values → 422.
- Conflict recorded: the D1 line in stage-1-contract-v1.md (line 12) of 66423cb still says `role` ∈ {feed,scanner} and `team_id` as selector. That disagrees with this file (booleans + role "team"). The schema file is binding; D1 line 12 must be corrected to match it before Reviewer seals. Reviewer: record as open item in 3f9200a.

## v1.1 (supersedes all earlier selector wording; evidence: official test/world_1.py lines 240-246, 685-695, spec §5 example)
POST /tokens body = `token` (non-empty str), `day` (int>=0) plus exactly one subject:
- `team_id` alone (team token; unknown team 404), or
- `role` alone with value "feed" or "scanner" (also accepted: `feed:true` / `scanner:true` alone).
Anything else (both, neither, role "team"/"ops"/other, extra keys) -> 422 validation_failed. Token ever held -> 409 token_taken.
Answers: team `{"token":{"team_id":T,"day":D}}`; role `{"token":{"role":R,"day":D}}`. Token never echoed.
