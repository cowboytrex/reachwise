# ReachWise factory

## What actually ran (submitted run)

The design below is the plan the band was given. This section reports what happened.

- **How the seats ran.** All four seats (Coordinator Agent, Architect Agent, Builder Agent, Reviewer Agent) ran as Python scripts on one Mac, using the band-sdk 9.1.0 LangGraph adapter, not Band Desktop. Each script joined the one Band room and worked in this repository through file, command and git tools.
- **Models.** Claude Sonnet 5.5 at high effort from the dispatch (23:00 Toronto time, Dec 20) to 23:20, then Claude Haiku 5.5 at medium effort, to cut cost.
- **Dispatch.** One message to the Coordinator naming all four stage specs. No other human message was posted in the room.
- **Result.** `stage-1/` and `stage-2/`. Stage 1 passed the official isolated check at 00:14 Dec 21 (Toronto time), and Stage 2 at 00:25. This repository is the band's history up to commit 4dd88fe (00:21 Dec 21). On the shipped checks it passes the Stage 1 and Stage 2 suites. Stages 3 and 4 were not reached.
- **Cost (approximate, from account balance readings).** About $27 on Sonnet in the first 16 minutes. About $115 on Haiku in the next 80 minutes, because every model call resent the seat's whole history, including long test logs. A history cap was then added (last 30 messages, old tool output cut to 3 KB, prompt caching, per-turn call limits), which cut the spend sharply. The total for the whole run was roughly $150 to $160. Usage came from the Anthropic API, not Claude Code, so `harness usage` has no sessions to count.
- **What failed and how it was handled.** Unbounded context burned credit until the cap went in. Two network drops on the host Mac (02:58 and 05:37 Dec 21) stopped the seat processes, and they were restarted. The seats once checked out an older commit in the shared repository and kept working there, so later work sits on a side line. The Reviewer kept reopening Stage 2 details, and Stage 2 was never formally frozen in the room.
- **Human involvement outside the room.** Starting and restarting the seat processes, changing the model and the context cap, and topping up credit. Nobody edited stage code or posted in the room after the dispatch.


## Seats and setup

Use four distinct BAND identities named **Coordinator**, **Architect**, **Builder**, and **Reviewer**, grouped in a **ReachWise** team. Mandate filenames match these four names. Copy `config/seats.example.json` to `.local/seats.json` and set each seat's harness, exact model ID and optional effort there, following [README](README.md). The preparation tool emits configured mandates starting with `Harness:` and `Model:`; the source mandates are deliberately marked `UNCONFIGURED`.

All four seats need access to the same absolute result path and current specification. Prepare tool permissions before dispatch. Empty saved/shared memory and inspect global instructions and loaded skills: they count as mandates and must be generic and included in the submitted mandates. Test messaging and permissions in a separate practice room. A seat unable to proceed reports a blocker through the Coordinator; it must not wait for a human during the submitted run.

| Seat | Owns | Produces | Does not do |
| --- | --- | --- | --- |
| Coordinator | Work allocation, room membership, integration and stage closure | Complete delegated tasks, revision ledger, final stage report | Implement or approve its own work |
| Architect | Current requirements, interfaces, acceptance criteria | Versioned contract and requirement-to-check matrix | Implement service code |
| Builder | Implementation and developer checks | Committed changes, full revision and verification output | Sign off its own work |
| Reviewer | Independent plan and verification | Plan committed before implementation inspection; verdict tied to revision | Fix implementation or rely only on Builder tests |

Four seats separate design from implementation and review. The tradeoff is additional handoff latency and model spend; measure those costs before claiming this configuration is better than a three-seat factory. One Builder avoids concurrent edits to shared source; Architect and Reviewer can work independently on current requirements. Run Docker harness checks serially to avoid resource contention.

## Handoff and recovery protocol

1. Coordinator adds every configured seat before routing work and uses literal `@handles`. Retry an absent-seat delivery after adding the missing seat. Confirm direct replies in both directions.
2. Architect reads only the current stage requirements and issues interfaces, acceptance criteria and a coverage matrix. Coordinator forwards the **complete task and current spec** to each recipient, split into numbered messages if necessary. A message ID or “read the room” is insufficient.
3. Reviewer writes and commits an independent plan from those requirements before inspecting implementation. Record the plan revision in the room. This is an audit trail, not a claim of tamper-proof isolation.
4. Builder implements and posts the full committed revision, changed files, commands, output and remaining limitations. The Reviewer checks that exact revision independently, including requirements absent from shipped samples.
5. On a real defect, Reviewer posts an ID, reproduction, expected/actual result and evidence. Coordinator routes it back; Builder commits a fix and re-hands it off; Reviewer verifies again. Keep failures and fixes. Never manufacture a rejection for the demo.
6. Coordinator closes only after a revision-specific verdict, required checks and evidence. Finalize the current folder before opening the next spec; copy forward and extend the next folder without changing earlier ones. If blocked, report the blocker as the outcome.

Agents may iterate internally; humans may not hint, approve, debug or redispatch a stage in the submitted run. Preparation experiments are separate. Preserve original agent commits without squashing, amending or rebasing. Do not fabricate room messages or manually implement stage code.

## Evidence to fill after the run

| Item | Current value | Required evidence |
| --- | --- | --- |
| Seat harness/model/effort/provider | Not selected | Actual configured mandates and roster |
| Practice results and design changes | Not measured | Separate practice log and rationale |
| Highest completed stage | None | Immutable stage folders and isolated harness reports |
| Delivery time | Not measured | First and last seat-message timestamps from full room export |
| Tokens and spend per model | Not measured | Official `harness usage`; provider costs and pricing date |
| Non-Claude/Codex usage | Not measured | Provider tokens/time/spend; hardware for local models |
| Independent review | Not performed | Plan revision, verdict revision and room handoffs |
| Defect recovery | Not observed | Actual rejection → fix → recheck, or honest first-pass acceptance |
| Reused tools | Preparation scripts and mandates in this checkout | Disclose these inputs and any other reused libraries/tools |

Export the complete BAND session at the end, preserve it as `room.json`, generate `usage.json` with the official harness, and run official layout and isolated service checks on a fresh clone. Follow the [official participant guide](https://github.com/band-ai/starfield-buildathon-2026/blob/main/docs/participant-guide.md). These preparation files and local unit tests do not establish that the four judging gates passed.
