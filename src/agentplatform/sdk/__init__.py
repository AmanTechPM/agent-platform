"""The Agentic Development Framework: the golden path for building a governed agent.

A developer imports from here and never touches token exchange, assertions, gateway audiences or reason-code
plumbing:

    from agentplatform.sdk import PlatformClient, GovernedAgent, Capability

    client = PlatformClient(cp)
    trace = MyAgent().run(client, user="user:ana.ops", request=...)

The pieces: :class:`PlatformClient` wires the gateways and starts sessions; :class:`Session` makes each governed
call one line; :class:`GovernedAgent` and :class:`Capability` give the fixed-scope route-then-act shape; every
call lands in a :class:`Trace`. :func:`certify` runs the conformance kit any agent must pass before it ships.
"""

from agentplatform.sdk.agent import Capability, GovernedAgent
from agentplatform.sdk.client import PlatformClient, StartDenied
from agentplatform.sdk.conformance import ConformanceReport, certify
from agentplatform.sdk.outcome import Outcome
from agentplatform.sdk.session import Delegation, Session
from agentplatform.sdk.trace import Trace

__all__ = [
    "Capability",
    "ConformanceReport",
    "Delegation",
    "GovernedAgent",
    "Outcome",
    "PlatformClient",
    "Session",
    "StartDenied",
    "Trace",
    "certify",
]
