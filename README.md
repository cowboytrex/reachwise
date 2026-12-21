# ReachWise result

Track: **exposure** (Starfield Dark Factory Hackathon). This repository holds the service
our four-seat BAND factory generated, the room it worked in and the factory description.

| Seat | Harness | Model |
| --- | --- | --- |
| Coordinator | band-sdk 9.1.0 LangGraph adapter | anthropic claude-sonnet-5-5 |
| Architect | band-sdk 9.1.0 LangGraph adapter | anthropic claude-sonnet-5-5 |
| Builder | band-sdk 9.1.0 LangGraph adapter | anthropic claude-sonnet-5-5 |
| Reviewer | band-sdk 9.1.0 LangGraph adapter | anthropic claude-sonnet-5-5 |

| Path | Contents |
| --- | --- |
| [FACTORY.md](FACTORY.md) | Seats, handoffs, design choices, measured cost and failure handling |
| [mandates/](mandates/) | One standing mandate per seat |
| `room.json` | Full BAND session download, unchanged |
| `usage.json` | Tokens per model from `python -m harness usage` |
| `stage-N/` | Each completed stage's service, with its own Dockerfile and RUN.md |

Code under `stage-N/` was written by the seats in the BAND room; see `room.json` and the
Git history. Before submitting, replace the planned values in FACTORY.md with measured ones.
