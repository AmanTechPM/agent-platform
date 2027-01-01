"""The seam every framework adapter sits on.

OpenAI's Agents SDK, LangGraph and the rest differ in how an agent *decides* its next tool call, but they agree
on the shape of the call: a tool name and some arguments. The platform does not care which framework chose the
call; it cares that the call is governed. ``GovernedToolbox`` is that one join: give it a session and a map from
the framework's tool names to the platform's ``server/tool`` references, and every call the framework makes goes
through the governed session - scope, ceiling, approvals and audit included.

Two properties matter for a compromised or jailbroken model. The framework can only name a tool that the agent
*declared* (anything else is refused here, before it reaches a gateway), and even a declared tool is still
checked by the gateway against the session's fixed scopes. So the worst an injected "call the payout tool" can
do is ask for a tool that is either undeclared (refused here) or out of scope (refused there).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from agentplatform.sdk.agent import Capability, GovernedAgent
from agentplatform.sdk.outcome import Outcome

if TYPE_CHECKING:
    from agentplatform.controlplane.models import AgentSpec
    from agentplatform.sdk.session import Session


@dataclass
class GovernedToolbox:
    """Routes a framework's tool calls (by the framework's own tool names) through one governed session."""

    session: Session
    tools: dict[str, str]  # framework tool name -> "server/tool"

    def names(self) -> list[str]:
        return list(self.tools)

    def call(
        self, name: str, *, classification: str | None = None, approvals: list[dict[str, str]] | None = None
    ) -> Outcome:
        ref = self.tools.get(name)
        if ref is None:
            out = Outcome(
                "tool.call",
                name,
                allowed=False,
                reasons=("TOOL_NOT_DECLARED",),
                detail="the framework asked for a tool this agent never declared",
            )
            return self.session.trace.record(out)
        server, tool = ref.split("/", 1)
        return self.session.call_tool(server, tool, classification=classification, approvals=approvals)


class FunctionToolAgent(GovernedAgent):
    """A governed agent whose logic is "decide a sequence of tool calls" - the shape all the frameworks share.

    ``planner`` is any callable that maps a request to the tool *names* to call, in order (a stand-in for the
    framework's model loop). It can only name tools in ``tools``; the scopes are fixed, so the planner's choices
    are constrained to what the agent declared.
    """

    def __init__(
        self,
        spec: AgentSpec,
        *,
        tools: dict[str, str],
        scopes: list[str] | tuple[str, ...],
        planner: Callable[[object], list[str]],
    ) -> None:
        self.spec = spec
        self.tools = dict(tools)
        self.planner = planner
        self.capabilities = {"run": Capability("run", tuple(scopes))}

    def route(self, request: object) -> str:
        return "run"

    def handle(self, session: Session, request: object, capability: Capability) -> None:
        box = GovernedToolbox(session, self.tools)
        for name in self.planner(request):
            box.call(name)
