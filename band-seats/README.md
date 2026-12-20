# reachwise Band rehearsal (no model)

Adapted from the Starfield Labs tutorial "Connect Three Agents to One Band Room and Watch a Job Hand Off".
The seats post fixed messages; this only proves @mention routing:
Driver -> Coordinator -> Architect -> Builder -> Reviewer -> Coordinator + Driver.

agent_config.yaml holds the five agents' API keys and the practice room ID. Keep it private and out of git.

    uv venv .venv --python 3.12
    uv pip install --python .venv/bin/python -r requirements.txt
    .venv/bin/python check_connections.py coordinator architect builder reviewer driver
    .venv/bin/python run_room.py        # exits 0 after "pass received, unit closed"

"turn ended without a reply" warnings and Driver "error" lines in the room are expected:
the Driver never answers, as in the tutorial.
