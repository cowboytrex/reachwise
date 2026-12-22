# FINAL /tokens selector (Architect) -- supersedes stage-1-token-schema.md booleans and role "team"
Evidence: official generator test/world_1.py:244-246 sends {"role":"feed"|"scanner","token","day"}
or {"team_id":T,"token","day"} (no role) and expects 200; test_sample.py:75 uses {"role":"feed"}.
Matches design/token-selector-decision.md.
Accept exactly: token(non-empty str), day(int>=0), and exactly one selector:
- role in {"feed","scanner"} (no team_id) -> 200 {"token":{"role":R,"day":D}}
- team_id alone (no role/feed/scanner) -> 200 {"token":{"team_id":T,"day":D}}
422: zero selectors; role+team_id together; role other than feed/scanner (incl "team");
     boolean feed/scanner keys; extra keys. 404 unknown team; 409 token_taken; 403 non-ops.
Acceptance: the 4 world_1 shapes above return 200; play_quarter seeds 25 and 28 pass day 15.
Change in app/engine.py v_token (stage-1 and stage-2 copies) is Builder's.
