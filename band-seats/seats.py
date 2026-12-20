"""Rehearsal seats for the reachwise factory, adapted from the Starfield Labs tutorial
"Connect Three Agents to One Band Room and Watch a Job Hand Off".

Usage: python seats.py coordinator|architect|builder|reviewer

The seats run no model. Each one reads who mentioned it and posts a fixed handoff,
following the reachwise mandates' routing:

    Driver -> Coordinator -> Architect -> Builder -> Reviewer -> Coordinator + Driver

A seat that is not mentioned is never woken up. That routing is what this tests.
"""
import asyncio
import json
import logging
import sys
from collections.abc import Callable

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

from band import Agent, configure_logging
from band.adapters import LangGraphAdapter
from band.runtime.formatters import strip_leading_mentions

configure_logging(logging.WARNING)
logging.getLogger("band.client.streaming.client").setLevel(logging.ERROR)


def newest_message(graph_input: str) -> tuple[str, str]:
    """Return (sender display name, content) of the newest message in the adapter's input."""
    lines = [line for line in graph_input.splitlines() if line.startswith("{")]
    if not lines:
        return "Unknown", graph_input
    message = json.loads(lines[-1])
    return message["sender_name"], message["content"]


# A rule takes (sender display name, message text) and returns (content, mention names)
# or None to stay quiet.
Rule = Callable[[str, str], tuple[str, list[str]] | None]


def coordinator(sender: str, text: str):
    if sender == "Driver Agent":
        return (f"Unit 1 opened: {text.rstrip('.')}. Architect Agent, write the interface "
                "and acceptance criteria for unit 1.", ["Architect Agent"])
    if sender == "Reviewer Agent":
        return "Unit 1 closed after Reviewer sign-off. Driver Agent, handoff log: Driver > Coordinator > Architect > Builder > Reviewer.", ["Driver Agent"]
    return None


def architect(sender: str, text: str):
    if sender == "Coordinator Agent":
        return ("Spec for unit 1 ready: one interface, three acceptance criteria. "
                "Builder Agent, implement it to this spec.", ["Builder Agent"])
    return None


def builder(sender: str, text: str):
    if sender == "Architect Agent":
        return ("Unit 1 built to the Architect's spec, tests written. "
                "Reviewer Agent, please verify against the spec.", ["Reviewer Agent"])
    return None


def reviewer(sender: str, text: str):
    if sender == "Builder Agent":
        return ("Pass: sealed test plan ran against unit 1, all cases pass. Signed off.",
                ["Coordinator Agent", "Driver Agent"])
    return None


RULES: dict[str, Rule] = {
    "coordinator": coordinator,
    "architect": architect,
    "builder": builder,
    "reviewer": reviewer,
}


def make_adapter(rule: Rule) -> LangGraphAdapter:
    def graph_factory(band_tools):
        send_message = next(t for t in band_tools if t.name == "band_send_message")

        async def reply(state: MessagesState):
            if not state["messages"]:
                return {"messages": []}
            sender, content = newest_message(str(state["messages"][-1].content))
            text = strip_leading_mentions(content).strip()
            answer = rule(sender, text)
            if answer:
                body, mention_names = answer
                await send_message.ainvoke({"content": body, "mentions": mention_names})
            return {"messages": []}

        graph = StateGraph(MessagesState)
        graph.add_node("reply", reply)
        graph.add_edge(START, "reply")
        graph.add_edge("reply", END)
        return graph.compile(checkpointer=InMemorySaver())

    return LangGraphAdapter(graph_factory=graph_factory)


async def main(seat: str) -> None:
    async with Agent.from_config(seat, adapter=make_adapter(RULES[seat])) as agent:
        await agent.run_forever()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in RULES:
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1]))
