"""Model-backed reachwise seats: Band room + LangGraph + a local Ollama model.

Usage:
    python factory_seats.py coordinator|architect|builder|reviewer --workspace /abs/path/band-work/result --room ROOM_ID

On start the seat leaves every Band room except ROOM_ID, so old rehearsal rooms can't
send it work.

Each seat loads its standing mandate from <workspace>/mandates/<seat>.md (written by
scripts/prepare_run.py), talks to the other seats through the Band room with
@mentions, and can read, write, run commands and commit inside the workspace only.
Every commit is authored as the seat, so the history shows which seat wrote what.

Environment:
    MODEL_PROVIDER   ollama (default, free, local) or anthropic (paid, needs ANTHROPIC_API_KEY).
    ANTHROPIC_MODEL  Claude model id (default: claude-sonnet-5-5). Stronger: claude-opus-5-5; cheaper: claude-haiku-5-5.
    ANTHROPIC_EFFORT low|medium|high|xhigh|max (default: high).
    OLLAMA_MODEL     Ollama model tag (default: gpt-oss:20b). It must support tool calls.
    OLLAMA_NUM_CTX   Context window in tokens (default: 65536).
    OLLAMA_BASE_URL  Ollama server (default: http://localhost:11434).
"""
import argparse
import asyncio
import functools
import logging
import os
import subprocess
from pathlib import Path

from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver

from band import Agent, configure_logging
from band.adapters import LangGraphAdapter
from band.adapters.langgraph import LangGraphAdapterConfig
from band.client.rest import RestClient
import yaml

configure_logging(logging.WARNING)
logging.getLogger("band.client.streaming.client").setLevel(logging.ERROR)

SEATS = {
    "coordinator": "Coordinator Agent",
    "architect": "Architect Agent",
    "builder": "Builder Agent",
    "reviewer": "Reviewer Agent",
}
MAX_OUTPUT = 12_000
COMMAND_TIMEOUT = 600


def make_tools(workspace: Path, seat: str) -> list:
    name = SEATS[seat]

    challenge = (workspace.parent.parent / "starfield-buildathon-2026").resolve()
    readable = [workspace, challenge]

    def inside(path: str, roots=(workspace,)) -> Path:
        p = (workspace / os.path.expanduser(path)).resolve()
        for root in roots:
            if p == root or root in p.parents:
                return p
        where = " or ".join(str(r) for r in roots)
        raise ValueError(f"{path} is outside {where}")

    def safe(fn):
        @functools.wraps(fn)
        def wrapper(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as e:  # report tool failures to the model instead of crashing the turn
                return f"error: {type(e).__name__}: {e}"
        return wrapper

    # Every git command a seat runs, through git_commit or a raw `git commit` in run_command,
    # is authored and committed as the seat, never as the person whose machine runs it.
    seat_env = {**os.environ, "GIT_AUTHOR_NAME": name, "GIT_COMMITTER_NAME": name,
                "GIT_AUTHOR_EMAIL": f"{seat}@reachwise.local", "GIT_COMMITTER_EMAIL": f"{seat}@reachwise.local"}

    def clip(text: str) -> str:
        return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + f"\n... [{len(text) - MAX_OUTPUT} chars cut]"

    @tool
    @safe
    def list_files(path: str = ".") -> str:
        """List files under a folder (relative to the result repo, or an absolute path in the
        official challenge checkout), skipping .git."""
        root = inside(path, readable)
        found = [str(p) for p in sorted(root.rglob("*"))
                 if p.is_file() and ".git" not in p.parts]
        return clip("\n".join(found) or "(no files)")

    @tool
    @safe
    def read_file(path: str) -> str:
        """Read a text file: relative to the result repo, or an absolute path in the official
        challenge checkout (e.g. its challenges/exposure/spec/stage-1.md)."""
        return clip(inside(path, readable).read_text(encoding="utf-8"))

    @tool
    @safe
    def write_file(path: str, content: str) -> str:
        """Create or overwrite a text file in the workspace (relative path)."""
        p = inside(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"wrote {path} ({len(content)} chars)"

    @tool
    @safe
    def run_command(command: str) -> str:
        """Run a shell command in the workspace root, e.g. tests or a build. Returns exit code and output."""
        r = subprocess.run(command, shell=True, cwd=workspace, capture_output=True,
                           text=True, timeout=COMMAND_TIMEOUT, env=seat_env)
        return clip(f"exit {r.returncode}\n{r.stdout}{r.stderr}")

    @tool
    @safe
    def git_commit(message: str) -> str:
        """Stage all changes in the workspace and commit them as this seat. Returns the commit id."""
        env = seat_env
        subprocess.run(["git", "add", "-A"], cwd=workspace, check=True, env=env)
        r = subprocess.run(["git", "commit", "-m", message], cwd=workspace, capture_output=True, text=True, env=env)
        if r.returncode != 0:
            return clip(r.stdout + r.stderr)
        rev = subprocess.run(["git", "rev-parse", "HEAD"], cwd=workspace, capture_output=True, text=True, env=env)
        return f"committed {rev.stdout.strip()}"

    return [list_files, read_file, write_file, run_command, git_commit]


def model_label() -> str:
    if os.environ.get("MODEL_PROVIDER", "ollama") == "anthropic":
        return "anthropic " + os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    return "ollama " + os.environ.get("OLLAMA_MODEL", "gpt-oss:20b")


def make_llm():
    provider = os.environ.get("MODEL_PROVIDER", "ollama")
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic  # needs ANTHROPIC_API_KEY
        return ChatAnthropic(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5"),
            max_tokens=16000,
            output_config={"effort": os.environ.get("ANTHROPIC_EFFORT", "high")},
        )
    if provider != "ollama":
        raise SystemExit(f"Unknown MODEL_PROVIDER {provider!r}; use ollama or anthropic.")
    return ChatOllama(
        model=os.environ.get("OLLAMA_MODEL", "gpt-oss:20b"),
        num_ctx=int(os.environ.get("OLLAMA_NUM_CTX", "65536")),
        base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
    )


def leave_other_rooms(seat: str, room_id: str) -> None:
    """Remove this seat from every Band room except room_id, so it only works in the submitted room."""
    cfg = yaml.safe_load(Path("agent_config.yaml").read_text())[seat]
    rest = RestClient(api_key=cfg["api_key"], base_url="https://app.band.ai")
    rooms = [r.id for r in rest.agent_api_chats.list_agent_chats(page_size=100).data]
    if room_id not in rooms:
        raise SystemExit(f"{SEATS[seat]} is not in room {room_id}. Add it to the room first.")
    for other in rooms:
        if other != room_id:
            rest.agent_api_participants.remove_agent_chat_participant(other, cfg["agent_id"])
            print(f"{SEATS[seat]} left old room {other}")


def make_adapter(seat: str, workspace: Path) -> LangGraphAdapter:
    mandate = (workspace / "mandates" / f"{seat}.md").read_text(encoding="utf-8")
    others = ", ".join(n for s, n in SEATS.items() if s != seat)
    custom = (
        f"You are {SEATS[seat]}, one seat in a four-seat software factory. Your standing mandate:\n\n"
        f"{mandate}\n\n"
        f"The other seats are {others}. Hand work to a seat by mentioning it by name in "
        "band_send_message; a seat you do not mention never sees your message.\n"
        f"The shared result repository is {workspace}. Use the file, command and git tools "
        "to work in it; paths are relative to it. Commit your own work with git_commit.\n"
        f"The official challenge (specs, sample checks) is read-only at {workspace.parent.parent / 'starfield-buildathon-2026'}; "
        "read the current stage spec from there with read_file before designing, building or reviewing.\n"
        "Keep room messages short: name files, commit ids and test output instead of pasting code.\n\n"
        "Working rules:\n"
        "- Do the work with your tools BEFORE you hand off. A handoff message only reports work "
        "that is already done: name the files you wrote and the commit id git_commit returned.\n"
        "- Never claim tests pass unless you ran them with run_command in this turn; quote the "
        "exit code and the last lines of output.\n"
        "- Never copy wording from earlier messages in the room. Write about the current task only.\n"
        "- You only get a turn when someone mentions you. If you end your turn without handing off, "
        "nobody will wake you again and the whole factory stops. So when you are given work, do ALL of "
        "it in this same turn (read the spec, write the files, run the tests, commit), then end the turn "
        "by mentioning the seat that acts next. Never reply 'preparing to start' or 'will do'.\n"
        "- Send at most one handoff per message you receive. Do not resend a handoff you already sent. "
        "Call band_no_reply only for a message that is purely informational and asks nothing of you.\n"
        "- Mention seats by their exact names: Coordinator Agent, Architect Agent, Builder Agent, Reviewer Agent.\n"
        "- Report only real facts: if a tool failed, say so and what you will try."
    )
    llm = make_llm()
    return LangGraphAdapter(
        LangGraphAdapterConfig(custom_section=custom, recursion_limit=200),
        llm=llm,
        checkpointer=InMemorySaver(),
        additional_tools=make_tools(workspace, seat),
    )


async def main(seat: str, workspace: Path, room_id: str) -> None:
    leave_other_rooms(seat, room_id)
    async with Agent.from_config(seat, adapter=make_adapter(seat, workspace)) as agent:
        print(f"{SEATS[seat]} running on {model_label()}, room {room_id}, workspace {workspace}")
        await agent.run_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("seat", choices=SEATS)
    ap.add_argument("--workspace", required=True, help="absolute path to band-work/result")
    ap.add_argument("--room", required=True, help="Band room id of this run; the seat leaves every other room")
    args = ap.parse_args()
    ws = Path(args.workspace).resolve()
    if not (ws / "mandates" / f"{args.seat}.md").exists():
        raise SystemExit(f"No mandate at {ws}/mandates/{args.seat}.md. Run scripts/prepare_run.py first.")
    asyncio.run(main(args.seat, ws, args.room))
