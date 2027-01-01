"""The developer's entry point to a running platform.

``PlatformClient`` wires one enforcement point of each kind to the control plane and starts sessions. In
production the three gateways are separate processes the control plane distributes policy and revocations to;
here they are three objects, which is all a developer's code needs to see. A developer writes:

    client = PlatformClient(cp)
    session = client.start("agent:ops-copilot", user="user:ana.ops", scopes=[...])
    session.call_tool("refdata", "get_settlement_convention")

and never touches a JWT, an audience or the token endpoint.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from agentplatform.controlplane.sts import ExchangeError
from agentplatform.sdk.session import Session

if TYPE_CHECKING:
    from agentplatform.controlplane.platform import ControlPlane
    from agentplatform.sdk.trace import Trace


class StartDenied(Exception):
    """A session could not be started because the first token exchange was refused."""

    def __init__(self, code: str, description: str = "") -> None:
        super().__init__(f"{code}: {description}" if description else code)
        self.code = code
        self.description = description or code


class PlatformClient:
    def __init__(self, cp: ControlPlane, *, push: bool = True) -> None:
        self.cp = cp
        self.model_gw = cp.gateway("model", "model-gateway", push=push)  # type: ignore[assignment]
        self.tool_gw = cp.gateway("tool", "tool-gateway", push=push)  # type: ignore[assignment]
        self.agent_gw = cp.gateway("agent", "agent-gateway", push=push)  # type: ignore[assignment]

    def _ceiling(self, agent_id: str) -> str:
        record = self.cp.registry.serving(agent_id)
        return record.spec.data_ceiling if record is not None else "internal"

    def start(
        self,
        agent_id: str,
        *,
        user: str,
        scopes: list[str] | tuple[str, ...],
        ttl: int = 3600,
        classification: str | None = None,
        trace: Trace | None = None,
    ) -> Session:
        """Start a session for ``agent_id`` acting for ``user``. Raises ``StartDenied`` if the exchange is refused."""
        try:
            token = self.cp.tokens.exchange(
                subject_token=self.cp.idp.issue(user, ttl=ttl),
                actor_token=self.cp.workloads.assertion(agent_id, self.cp.settings.issuer),
                scope=list(scopes),
            )
        except ExchangeError as exc:
            raise StartDenied(exc.code, exc.description) from exc
        return Session(
            self.cp,
            agent_id,
            token,
            model_gw=self.model_gw,
            tool_gw=self.tool_gw,
            agent_gw=self.agent_gw,
            default_classification=classification or self._ceiling(agent_id),
            trace=trace,
        )
