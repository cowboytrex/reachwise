# ReachWise result

Track: **exposure** (Starfield Dark Factory Hackathon). This repository holds the service
our four-seat BAND factory generated, the room it worked in and the factory description.

| Seat | Harness | Model |
| --- | --- | --- |
| Coordinator Agent | band-sdk 9.1.0 LangGraph adapter (Python script) | claude-sonnet-5-5, then claude-haiku-5-5 |
| Architect Agent | band-sdk 9.1.0 LangGraph adapter (Python script) | claude-sonnet-5-5, then claude-haiku-5-5 |
| Builder Agent | band-sdk 9.1.0 LangGraph adapter (Python script) | claude-sonnet-5-5, then claude-haiku-5-5 |
| Reviewer Agent | band-sdk 9.1.0 LangGraph adapter (Python script) | claude-sonnet-5-5, then claude-haiku-5-5 |

| Path | Contents |
| --- | --- |
| [FACTORY.md](FACTORY.md) | Seats, handoffs, design choices, measured cost and failure handling |
| [mandates/](mandates/) | One standing mandate per seat |
| `room.json` | Full BAND session download, unchanged |
| `stage-N/` | Each completed stage's service, with its own Dockerfile and RUN.md |

Code under `stage-N/` was written by the seats in the BAND room; see `room.json` and the
Git history. Stages completed: 1 and 2. FACTORY.md reports how the run actually went, including cost.
