# Stage 1 real run on your Mac (free, local model)

The four seats run a local Ollama model, read their mandates, talk in a Band room, and
write and commit code in the result repository. Nobody but the seats writes stage code.

## 1. One-time setup
    brew install ollama          # or the installer from ollama.com
    ollama serve                 # leave running in its own terminal
    ollama pull gpt-oss:20b        # ~9 GB; fits a 24 GB Mac with room for a 32k context
    cd reachwise-band
    uv venv .venv --python 3.12
    uv pip install --python .venv/bin/python -r requirements.txt

## 2. Make a fresh result repository (from your reachwise checkout)
In config/seats.json (copy of seats.example.json) set every seat to
    {"harness": "band-sdk 9.1.0 LangGraph adapter", "model": "ollama gpt-oss:20b"}
then
    python3 scripts/prepare_run.py --workspace ~/reachwise-run --config config/seats.json
That prints the result repo (~/reachwise-run/band-work/result) and dispatch.txt.

## 3. Start the four seats, one terminal each
    W=$HOME/reachwise-run/band-work/result
    .venv/bin/python factory_seats.py coordinator --workspace $W
    .venv/bin/python factory_seats.py architect   --workspace $W
    .venv/bin/python factory_seats.py builder     --workspace $W
    .venv/bin/python factory_seats.py reviewer    --workspace $W

## 4. Fresh room, one dispatch
In app.band.ai click New room, add Coordinator, Architect, Builder and Reviewer Agent
(not the Driver). Paste dispatch.txt once, starting with @Coordinator Agent.
Then don't post again until the Coordinator reports; a nudge counts as steering.

Rehearse first on a toy task in a separate room. A different model: set OLLAMA_MODEL
(it must support tool calls, e.g. gpt-oss:20b). Bigger context: OLLAMA_NUM_CTX.
