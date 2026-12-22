# Where the project stands

Written early Tuesday, December 22, 2026 (Toronto time).

**Submissions close today, Tuesday December 22, at 12:00 noon Toronto time.** Nothing has been submitted yet.

## The short version

- Stages 1 and 2 are built. Stages 3 and 4 are not.
- Submit from the [`submission` branch](https://github.com/cowboytrex/reachwise/tree/submission). Its code passes all the checks the organizers gave us: 8 of 8 for Stage 1 and 12 of 12 for Stage 2. The judges also run checks we can't see.
- **Don't submit this branch (`band-progress`).** It holds the agents' full history, and its newer Stage 2 fails one of the 12 Stage 2 checks.
- The agents are stopped.

## Still to do

- [ ] **Room log.** Open our room in the Band console, then choose ⋮ > Download > Download full session. Save it unchanged as `room.json` at the top of the result repo. Read it for passwords or keys first, because the repo is public. This needs the Band account that owns the room.
- [ ] **Demo video.** Record it (steps below) and upload it to YouTube.
- [ ] **Presentation.** Make it and save it as a PDF. It should cover how the factory works, what it cost, a bad result it caught, and the stage we reached.
- [ ] **Result repo.** Create a fresh public GitHub repo from the `submission` branch. Keep the full commit history (don't squash), because judges read it.
- [ ] **Cost estimate.** Check the total in [FACTORY.md](https://github.com/cowboytrex/reachwise/blob/submission/FACTORY.md) against the real bill.
- [ ] **Submit** the repo link, the presentation and the video link.

## Record the 30-second demo

The video must show the agents' Band room. You need Git and Python 3.12 or newer.

**Set up once.** Make an empty folder, open a terminal in it, and run:

```sh
git clone --branch band-progress https://github.com/cowboytrex/reachwise reachwise-demo
cp reachwise-demo/demo.py .
git -C reachwise-demo checkout 4dd88fe
git clone --depth 1 https://github.com/band-ai/starfield-buildathon-2026
python3.12 -m venv demo-venv
demo-venv/bin/pip install httpx==0.28.1
demo-venv/bin/python demo.py
```

Use commit `4dd88fe` exactly. It is the same stage code as the `submission` branch.

**See the dashboard.** Open http://localhost:8080/dashboard, paste the ops token shown in the terminal, and click **Open**.

**Record.** Start recording, then press Enter in the terminal. Nine simulated days play in about 7 seconds. Click **Refresh** on the dashboard to see the result. To record again, press Enter to stop, then run the last command again.

| Time | Show | Say |
|---|---|---|
| 0–12s | The Band room. Scroll slowly to a Builder handoff and the Reviewer's reply. **Don't post in the room.** | "This is our software factory. Four AI agents work in one Band room: one coordinates, one designs, one builds, and one reviews." |
| 12–17s | Dashboard at day 20: 1,663 open, 157 exploited | "They built this: a service that tracks security holes across a company's software." |
| 17–25s | Terminal: press Enter, the days scroll by | "Attackers start exploiting some of them. Each day, our service picks which upgrades to make first." |
| 25–30s | Dashboard, click Refresh: day 29, 778 open, 12 exploited | "Nine simulated days later, exploited holes drop from 157 to 12." |

Don't mention Stages 3 and 4, because they aren't in this version.

## Questions for the organizers

Ask in the [BAND Discord](https://discord.com/invite/5YkNXmYfjk):

1. The rules ask for agents in Band Desktop. Ours ran as Python scripts connected to a Band room. Does that count?
2. The rules ask for a `usage.json`, but the official tool only reads Claude Code and Codex logs, and we used neither. Is it okay to leave it out and report cost in FACTORY.md?

## More

- [Official rules](https://github.com/band-ai/starfield-buildathon-2026/blob/main/docs/participant-guide.md)
- [Teammate guide](https://claude.ai/artifact/DbAJ3SUMh3dfeoV1SuQGYp) (private until Careese shares it)
- `STATUS.md` in this folder is the agents' own working log, not this summary.
