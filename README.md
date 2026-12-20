# ReachWise

A reusable four-seat software factory for the [Dark Factory Hackathon](https://starfieldlabs.ai/ai-hackathons/dark-factory-hackathon). Our intended output is **Exposure**, the event's specified backend for software exposure and daily patch planning.

**Status: preparation only. No graded stage, autonomous BAND run, or measured score exists yet.** This checkout contains factory inputs and tooling; the submitted service must be generated in a fresh result repository by seats collaborating in BAND Desktop.

Requirements: BAND Desktop, model access, Docker, Git and Python 3.12+. The [official participant guide](https://github.com/band-ai/starfield-buildathon-2026/blob/main/docs/participant-guide.md) defines the event contract and submission requirements.

| Path | Purpose |
| --- | --- |
| [FACTORY.md](FACTORY.md) | Ownership, handoffs, independence, setup and evidence to report |
| [mandates/](mandates/) | Generic standing instructions; configure actual harness/model before use |
| [config/seats.example.json](config/seats.example.json) | Four seat identities and model configuration template |
| [scripts/prepare_run.py](scripts/prepare_run.py) | Prepare a fresh local result repository and dispatch text without writing service code |
| [experiments/legacy/](experiments/legacy/) | Original schema, fake repos and OSV helper; not the event contract |
| `stage-1/` … `stage-4/` | Original empty placeholders; no implemented stages |

Prepare factory inputs from this checkout:

```sh
mkdir -p .local/workspace
git clone https://github.com/band-ai/starfield-buildathon-2026.git .local/workspace/starfield-buildathon-2026
cp -n config/seats.example.json .local/seats.json
```

Skip the clone if the official checkout already exists. Configure each role's actual harness, model and optional effort/provider in `.local/seats.json`, then run:

```sh
python3 scripts/prepare_run.py --workspace .local/workspace --config .local/seats.json
```

The tool refuses placeholders and existing run directories. It creates `.local/workspace/band-work/result/` with configured mandates, a copy of FACTORY.md and a starter README.md, plus a checks directory and dispatch text. Configure four BAND seats with those mandates and the printed absolute result path. Rehearse separately using the official toy task; use a fresh room, result repository and empty saved memory for the submitted run. Dispatch the generated task once to the Coordinator. Leave stage implementation to the seats.

After the run, publish the generated result repository with completed stage folders, the full BAND session export, official usage report and project/factory documentation. Follow the official guide for isolated harness checks, packaging and evidence. This checkout is preparation tooling, not the generated service.

Validate the preparation tool:

```sh
python3 -m unittest discover -s tests -v
```

The authoritative requirements are the participant guide and stage specs in the official repository. This tool does not certify eligibility; use the official harness and preserve the real room export and agent Git history. ReachWise is the factory project name, not a substitute task or API contract.
