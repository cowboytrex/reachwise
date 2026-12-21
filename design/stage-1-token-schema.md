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
