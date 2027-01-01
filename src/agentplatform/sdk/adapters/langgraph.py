"""Adapter for LangGraph.

LangGraph builds an agent as a graph of nodes, each a callable that takes the run state and returns it updated.
Tool use is a node. This adapter gives you that node, governed: it reads the pending tool call from the state,
runs it through a :class:`GovernedToolbox`, and records the outcome back on the state, so a graph routes its
tool calls through the platform without changing its shape:

    box = GovernedToolbox(session, {"lookup_convention": "refdata/get_settlement_convention"})
    graph.add_node("tools", governed_tool_node(box))

The ``langgraph`` package is not imported here (the interesting part, the model deciding the next node, needs a
model); the ``run`` helper drives the node from an explicit list of steps so the adapter is testable offline. The
state is a plain dict: ``state["calls"]`` is the queue of ``{"tool": name, "approvals": [...]}`` the graph wants,
and the node appends each :class:`Outcome` to ``state["outcomes"]``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agentplatform.sdk.adapters.function_agent import GovernedToolbox
    from agentplatform.sdk.trace import Trace

State = dict[str, Any]


def governed_tool_node(box: GovernedToolbox) -> Callable[[State], State]:
    """A LangGraph node: pops the next tool call off ``state['calls']`` and runs it through the session."""

    def node(state: State) -> State:
        calls = state.get("calls", [])
        outcomes = state.setdefault("outcomes", [])
        if not calls:
            return state
        call = calls.pop(0)
        outcomes.append(
            box.call(call["tool"], classification=call.get("classification"), approvals=call.get("approvals"))
        )
        return state

    return node


def run(box: GovernedToolbox, calls: list[dict[str, Any]]) -> Trace:
    """Drive the governed node over a list of tool calls (a stand-in for the graph's routing to the tool node)."""
    node = governed_tool_node(box)
    state: State = {"calls": list(calls), "outcomes": []}
    while state["calls"]:
        node(state)
    return box.session.trace
