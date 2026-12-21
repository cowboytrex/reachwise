# Decision: /tokens selector shape (Stage 1 §5)
Base: 95bb905. Governing: design/stage-1-contract-v1.md D1.

Body: `token` (non-empty string), `day` (int), and exactly one of:
- `role` with value `"feed"` or `"scanner"` -> answer `{"token":{"role":R,"day":D}}`
- `team_id` (existing team) -> answer `{"token":{"team_id":T,"day":D}}`

Results:
- zero selectors (no role/team_id) -> 422 validation_failed
- both selectors -> 422
- `role` other than feed/scanner (e.g. "ops", "team") -> 422
- `feed`/`scanner` as keys (boolean forms in design/stage-1-token-schema.md) -> 422
- any other extra key -> 422
- unknown team_id -> 404 not_found; token already held/had -> 409 token_taken
- token string never echoed

design/stage-1-token-schema.md boolean forms and role "team" are superseded by this decision.
