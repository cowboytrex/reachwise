# Kill-during-load check (run 1) — INVALID HARNESS RUN, verdict not established

- Tool: tools/kill_during_load.py (SIGKILL the server mid-load, then compare acknowledged writes after restart)
- Server: stage-1 app, PORT=8091, DATA_DIR=/tmp/rv-data
- Output: acknowledged before kill 7260; healthy after 60.00s; replay 0 identical / 7260 differ; last_scan_day 0 ok / 20 mismatched; VERDICT FAIL
- Diagnosis: the harness never restarts the server. It SIGKILLs it and waits only for /health, which never returns, so every replay call failed as a connection error. The FAIL is a harness artifact, not an established durability defect.
- After manually restarting the server on the same DATA_DIR: /health 200; wal.jsonl holds 7301 records (>= 7260 acknowledged); d01 reads last_scan_day 0 consistently.
- Limitation: the harness keeps acknowledged writes only in memory, so the exact 7260-request replay cannot be re-run from the WAL. Durability verdict is therefore NOT signed off; needs a harness that restarts the server and persists the acknowledged list.
