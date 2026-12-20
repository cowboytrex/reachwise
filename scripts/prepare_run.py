#!/usr/bin/env python3
"""Prepare factory inputs, never service code or fabricated run evidence.

Only standard-library modules are used. The official harness remains authoritative.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SEATS = ("Coordinator", "Architect", "Builder", "Reviewer")
REQUIRED_INPUTS = ("docs/participant-guide.md", "harness/requirements.txt") + tuple(
    f"challenges/exposure/spec/stage-{n}.md" for n in range(1, 5)
)


def load_config(path):
    config = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or set(config) != set(SEATS):
        raise ValueError("Configure exactly Coordinator, Architect, Builder and Reviewer")
    for seat, settings in config.items():
        if not isinstance(settings, dict) or set(settings) - {"harness", "model", "effort", "provider"}:
            raise ValueError(f"{seat}: allowed keys are harness, model, effort, provider")
        for key in ("harness", "model"):
            if key not in settings:
                raise ValueError(f"{seat}: missing {key}")
        for key, value in settings.items():
            if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n"):
                raise ValueError(f"{seat}.{key}: use a nonempty single-line value")
            if any(token in value.upper() for token in ("UNCONFIGURED", "TODO", "REPLACE", "<", ">")):
                raise ValueError(f"{seat}.{key}: replace setup placeholders with actual settings")
    return config


def dispatch(workspace):
    kickoff = workspace / "starfield-buildathon-2026"
    result = workspace / "band-work/result"
    return f"""You are the lead seat for our factory. Build all four stages, coordinating
the other seats and keeping every stage in its own complete, buildable folder.

Workspace root: {workspace}
Working folder: {kickoff}
Track: exposure
Result repository: {result}

Build each stage from its own spec, starting from the previous stage's code. Do not
open a later stage's spec until the stage before it is complete. Do not change a
stage folder once the next spec is open. Keep every seat busy within the current stage.

Specs: {kickoff}/challenges/exposure/spec/stage-1.md to stage-4.md
Folder layout: stage-1/, stage-2/, stage-3/, stage-4/ in the result repository.
Read each spec only when its stage starts and build what it asks. Each service needs
its own Dockerfile, RUN.md and source. Preserve earlier stages and original commits.

Add all configured seats before handing off. Include the complete current task and
spec in each delegated handoff. Use literal @handles and obtain direct replies.
Resolve decisions within the band; do not request or wait for human input. If blocked,
record the blocker and evidence as the stage outcome. The Reviewer records an independent
plan before implementation inspection and verifies the full committed revision.

Run independent work concurrently when useful, but run one harness check at a time.
Use the official harness from the working folder. Save each report to a new directory
under {workspace}/band-work/checks. Run final checks in isolated mode. Check the complete
current requirements beyond the shipped samples before finalizing each stage.
"""


def result_readme(config):
    rows = "\n".join(
        f"| {seat} | {config[seat]['harness'].strip()} | {config[seat]['model'].strip()} |"
        for seat in SEATS
    )
    return f"""# ReachWise result

Track: **exposure** (Starfield Dark Factory Hackathon). This repository holds the service
our four-seat BAND factory generated, the room it worked in and the factory description.

| Seat | Harness | Model |
| --- | --- | --- |
{rows}

| Path | Contents |
| --- | --- |
| [FACTORY.md](FACTORY.md) | Seats, handoffs, design choices, measured cost and failure handling |
| [mandates/](mandates/) | One standing mandate per seat |
| `room.json` | Full BAND session download, unchanged |
| `usage.json` | Tokens per model from `python -m harness usage` |
| `stage-N/` | Each completed stage's service, with its own Dockerfile and RUN.md |

Code under `stage-N/` was written by the seats in the BAND room; see `room.json` and the
Git history. Before submitting, replace the planned values in FACTORY.md with measured ones.
"""


def prepare(workspace, config_path):
    workspace = workspace.expanduser().resolve()
    config = load_config(config_path)
    kickoff = workspace / "starfield-buildathon-2026"
    missing = [p for p in REQUIRED_INPUTS if not (kickoff / p).is_file()]
    if missing:
        raise ValueError("Missing official challenge checkout files: " + ", ".join(missing))
    work = workspace / "band-work"
    if work.exists():
        raise ValueError(f"Refusing existing run directory: {work}. Choose a fresh workspace.")
    # Read all templates before writing so missing inputs cannot leave a partial run.
    factory = (ROOT / "FACTORY.md").read_text(encoding="utf-8")
    mandates = {}
    for seat in SEATS:
        template = (ROOT / "mandates" / f"{seat.lower()}.md").read_text(encoding="utf-8")
        body = template.split("\n\n", 1)[1]
        metadata = "\n".join(
            f"{key.title()}: {config[seat][key].strip()}"
            for key in ("harness", "model", "effort", "provider") if key in config[seat]
        )
        mandates[seat] = metadata + "\n\n" + body
    result = work / "result"
    (result / "mandates").mkdir(parents=True)
    (result / "stage-1").mkdir()
    (work / "checks").mkdir()
    for seat, content in mandates.items():
        (result / "mandates" / f"{seat.lower()}.md").write_text(content, encoding="utf-8")
    (result / "FACTORY.md").write_text(factory, encoding="utf-8")
    (result / "README.md").write_text(result_readme(config), encoding="utf-8")
    (work / "dispatch.txt").write_text(dispatch(workspace), encoding="utf-8")
    subprocess.run(["git", "init", "-b", "main", str(result)], check=True, capture_output=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True, help="Parent containing official challenge checkout")
    parser.add_argument("--config", type=Path, required=True, help="Actual seat harness and model settings")
    args = parser.parse_args()
    try:
        result = prepare(args.workspace, args.config)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"Preparation failed: {error}", file=sys.stderr)
        return 1
    print(f"Prepared fresh result repository: {result}")
    print(f"Dispatch text (review paths before sending once): {result.parent / 'dispatch.txt'}")
    print("No service, room export, usage report or eligibility result was generated.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
