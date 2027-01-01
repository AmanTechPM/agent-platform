"""How long until a suspended agent is refused everywhere? A model of push-with-pull revocation.

Measuring this in-process would only time a function call, so instead the design is modelled with explicit
assumptions (``config/platform.yaml`` -> ``revocation.model``): pushed events arrive after a lognormal delay or
are lost with some probability; every enforcement point also pulls missed events every ``pull_interval``
seconds at a random phase. For each simulated suspension, an enforcement point refuses from the earlier of its
push delivery and its next pull.

Two views matter for the service level: per enforcement point (typical experience) and fleet-wide (the time
until *every* point refuses - what a kill switch promises). With a dozen points, a small loss rate means some
point usually waits for its pull, so the pull interval sets the fleet-wide tail. That is a product decision
with a cost (pull traffic), which is why it is a setting.
"""

from __future__ import annotations

import math
import random
from typing import Any

from agentplatform.core.config import Settings
from agentplatform.core.stats import percentile


def _summary(values: list[float]) -> dict[str, float]:
    return {f"p{q}": round(percentile(values, q), 4) for q in (50, 95, 99)} | {"max": round(max(values), 4)}


def simulate(settings: Settings) -> dict[str, Any]:
    m = settings.revocation_model
    rng = random.Random(m["seed"])
    pull = settings.pull_interval
    points, suspensions = int(m["enforcement_points"]), int(m["suspensions"])
    mu, sigma = math.log(m["delivery_median_ms"] / 1000), float(m["delivery_sigma"])
    drop, rtt = float(m["drop_rate"]), m["pull_rtt_ms"] / 1000
    per_point = {"push_pull": [], "pull_only": []}
    fleet = {"push_pull": [], "pull_only": []}
    waited_for_pull = 0
    for _ in range(suspensions):
        worst_pp = worst_po = 0.0
        any_pull = False
        for _ in range(points):
            pull_at = rng.uniform(0, pull) + rtt
            if rng.random() < drop:
                t = pull_at
                any_pull = True
            else:
                push = rng.lognormvariate(mu, sigma)
                t = min(push, pull_at)
                any_pull = any_pull or pull_at < push
            per_point["push_pull"].append(t)
            per_point["pull_only"].append(pull_at)
            worst_pp, worst_po = max(worst_pp, t), max(worst_po, pull_at)
        fleet["push_pull"].append(worst_pp)
        fleet["pull_only"].append(worst_po)
        waited_for_pull += int(any_pull)
    return {
        "assumptions": {**m, "pull_interval_seconds": pull},
        "push_pull": {"per_point_s": _summary(per_point["push_pull"]), "fleet_s": _summary(fleet["push_pull"])},
        "pull_only": {"per_point_s": _summary(per_point["pull_only"]), "fleet_s": _summary(fleet["pull_only"])},
        "fleet_waited_for_a_pull": round(waited_for_pull / suspensions, 4),
        "bound_s": round(pull + rtt, 4),
    }
