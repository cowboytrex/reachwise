"""Run one rehearsal job through the room.

Starts the four seats and the driver in one process. The driver posts a job that
mentions the Coordinator, then waits for the Reviewer's pass. Exit 0 on pass,
exit 1 if no pass arrives within 120 seconds.
"""
import asyncio
import logging
import os
import sys
from pathlib import Path

import yaml

from band import Agent, configure_logging
from band.client.rest import ChatMessageRequest, ChatMessageRequestMentionsItem, RestClient

from seats import RULES, make_adapter

configure_logging(logging.WARNING)
logging.getLogger("band.client.streaming.client").setLevel(logging.ERROR)

JOB = "Job: add a retry limit of three to the upload step."
TIMEOUT = 120


async def main() -> int:
    cfg = yaml.safe_load(Path("agent_config.yaml").read_text())
    room_id = cfg["room"]["room_id"]
    passed = asyncio.Event()

    def driver_rule(sender: str, text: str):
        if sender == "Reviewer Agent":
            print(f"Reviewer Agent: {text}")
            passed.set()
        return None

    agents = [Agent.from_config(seat, adapter=make_adapter(rule)) for seat, rule in RULES.items()]
    agents.append(Agent.from_config("driver", adapter=make_adapter(driver_rule)))
    for agent in agents:
        await agent.start()

    rest = RestClient(api_key=cfg["driver"]["api_key"], base_url="https://app.band.ai")
    rest.agent_api_messages.create_agent_chat_message(
        room_id,
        message=ChatMessageRequest(
            content=f"@Coordinator Agent {JOB}",
            mentions=[ChatMessageRequestMentionsItem(id=cfg["coordinator"]["agent_id"], name="Coordinator Agent")],
        ),
    )
    print("job posted by Driver Agent, waiting for Reviewer Agent")
    try:
        await asyncio.wait_for(passed.wait(), TIMEOUT)
    except TimeoutError:
        print(f"no pass from Reviewer Agent within {TIMEOUT}s; check the room for the last handoff")
        return 1
    print("pass received, unit closed")
    await asyncio.sleep(5)  # let the Coordinator post its closing note
    return 0


if __name__ == "__main__":
    code = asyncio.run(main())
    sys.stdout.flush()
    os._exit(code)
