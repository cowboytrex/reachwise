# Stage 1 — POST /tokens schema (schema of record, reissued)

Supersedes the earlier `role:"team"` / `feed:true` / `scanner:true` draft. Matches
design/stage-1-contract-v1.md D1 and challenges/exposure/spec/stage-1.md (line 128).

## Body
| key | type | rule |
|---|---|---|
| `token` | non-empty string | required; never echoed in the answer |
| `day` | integer | required |
| exactly one selector | see below | required |

Selectors (exactly one):
- `role` — string, value `"feed"` or `"scanner"` (the feed or scanner token).
- `team_id` — string, names a team (the team token).

Any other key, zero selectors, two or more selectors, or a `role` other than feed/scanner
(e.g. `ops`, `team`) → 422 `validation_failed`.

## Answers
- team → 200 `{"token":{"team_id":T,"day":D}}`
- role → 200 `{"token":{"role":R,"day":D}}`
- unknown team → 404 `not_found`; token already held/held before → 409 `token_taken`.

## Acceptance (Builder tests, table-driven)
- 200 for `{"role":"feed"}`, `{"role":"scanner"}`, `{"team_id":"t1"}` with valid token/day.
- 422 for: no selector; `role` and `team_id` together; `role":"ops"`; `role":"team"`;
  `feed:true` / `scanner:true` as keys; any unknown key; missing `token`; missing `day`;
  empty `token`; wrong type for `day`.
- Answer never contains the token string.
