"""In-process latency of the control plane's hot paths (one CPU, no network): what each decision costs.

Assertions are minted before timing starts, so the numbers are the platform's work - verifying signatures,
checking revocation, evaluating policy - not the agent's.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from agentplatform.controlplane.cards import verify_card
from agentplatform.controlplane.policy import DecisionRequest
from agentplatform.core.stats import percentile
from agentplatform.examples.world import COPILOT, INVESTIGATOR, INVESTIGATOR_SCOPES, build_world

COPILOT_SCOPES = ["agents:trade-exception-investigator/invoke", "models:internal"]


def _time(fn: Callable[[int], Any], n: int) -> dict[str, float]:
    samples = []
    for i in range(n):
        start = time.perf_counter()
        fn(i)
        samples.append((time.perf_counter() - start) * 1000)
    return {
        "n": n,
        "p50": round(percentile(samples, 50), 4),
        "p95": round(percentile(samples, 95), 4),
        "p99": round(percentile(samples, 99), 4),
    }


def run(scale: float = 1.0) -> dict[str, Any]:
    w = build_world()
    n_small, n_large = max(50, int(300 * scale)), max(200, int(2000 * scale))
    users = [w.user_token("user:ana.ops") for _ in range(n_small)]
    actor = [w.assertion(COPILOT) for _ in range(n_small)]
    out: dict[str, Any] = {}
    out["exchange_first_hop_ms"] = _time(
        lambda i: w.cp.tokens.exchange(subject_token=users[i], actor_token=actor[i], scope=COPILOT_SCOPES), n_small
    )
    parent = w.first_hop("user:ana.ops", COPILOT, COPILOT_SCOPES)
    hop_actor = [w.assertion(INVESTIGATOR) for _ in range(n_small)]
    out["exchange_hop_ms"] = _time(
        lambda i: w.cp.tokens.exchange(
            subject_token=parent.access_token, actor_token=hop_actor[i], scope=list(INVESTIGATOR_SCOPES)
        ),
        n_small,
    )
    inv = w.hop(parent, INVESTIGATOR, INVESTIGATOR_SCOPES)
    calls = [w.assertion(INVESTIGATOR, "tool") for _ in range(n_large)]
    out["pep_authorize_ms"] = _time(
        lambda i: w.tool_gw.call(inv.access_token, calls[i], "trade-store", "get_trade", "confidential"), n_large
    )
    req = DecisionRequest(
        "tool.call", inv.principal, INVESTIGATOR, {"server": "trade-store", "tool": "get_trade"}, "confidential"
    )
    out["pdp_decide_ms"] = _time(lambda i: w.tool_gw.pdp.decide(req), n_large)
    card, jwks = w.cp.registry.card(COPILOT), w.cp.jwks()
    out["card_verify_ms"] = _time(lambda i: verify_card(card or {}, jwks), n_small)
    out["discovery_search_ms"] = _time(lambda i: w.cp.registry.discover("settlement"), n_small)
    return out
