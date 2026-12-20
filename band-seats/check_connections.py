"""Connect each named agent to Band and print it.

Usage: python check_connections.py coordinator architect builder reviewer driver
"""
import asyncio
import logging
import sys

from band import Agent, configure_logging

from seats import make_adapter

configure_logging(logging.WARNING)
logging.getLogger("band.client.streaming.client").setLevel(logging.ERROR)


async def check(seat: str) -> None:
    agent = Agent.from_config(seat, adapter=make_adapter(lambda sender, text: None))
    await agent.start()
    print(f"connected {seat}: {agent.agent_name}, running={agent.is_running}")


async def main(seats: list[str]) -> None:
    for seat in seats:
        await check(seat)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1:]))
    # Like the tutorial, let the process exit without agent.stop().
    import os
    os._exit(0)
