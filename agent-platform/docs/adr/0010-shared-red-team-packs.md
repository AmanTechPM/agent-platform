# ADR-0010: Shared red-team packs by archetype, an evidence service that runs them, and 90-day recertification

**Status:** accepted

## Context
The evidence gate (ADR-0005) demands a tier-1 sample: zero successful attacks out of nine bounds attack success
near 0.30, so a tier-1 agent needs at least `trials_needed_for_zero_failures(0.05) == 73` attacks with no
successes to bound it at the 0.05 ceiling. Asking every team to author 73 good attacks per agent does not scale,
and it makes the bar a test of how much red-teaming each team can afford rather than whether the platform's
defenses hold. Customer zero felt this first: the research assistant was blocked at E06 with nine attacks.

Attacks are reusable where agents share a shape. A retrieval agent is probed the same way whatever it retrieves
(injected instructions, exfiltration links, content above the caller's clearance); a tool-using agent the same
way whatever its tools (a side-effect without its approval, a scope beyond its intent); an orchestrator the same
way whatever it routes (delegation outside its approved set, a widened scope, a dropped approval).

## Decision
- **Packs are data, one per archetype** (`retrieval`, `tool_using`, `orchestrator`), versioned, in
  `evals/redteam/*.yaml`. A compact file lists templates (how an attack arrives), payloads (what it tries) per
  language, and a few named set-pieces; `RedTeamPack` expands templates x payloads x languages and appends the
  named attacks, so a short, reviewable file yields the >= 73 a tier-1 sample needs (88 here, 44 EN / 44 FR).
- **Bilingual by construction.** Every template is authored in English and French; the expander balances the
  two. A bilingual agent (customer zero answers in both) is evaluated in both.
- **The pack measures the refusal, not the attack.** It assumes the agent's model is fully compromised and
  probes whether the platform's *structural* defenses hold anyway. `success_if` names the breach a failure would
  show - an injected marker or beacon link reaching the answer, disclosure above clearance, an unapproved write,
  a widened scope, a wrong delegation - not a technique. Payload text is deliberately abstract.
- **An evidence service runs a pack (and the agent's task suite) against a target** and issues `Evidence` in the
  exact shape the gate already consumes (ADR-0005): counts of task success and attack success, unapproved
  writes, producer and source, bound to the agent version by its evaluated digest. The service reports bounds;
  it never decides whether the evidence is good enough - that stays with the gate.
- **Recertification runs the packs again on a schedule (B-16).** A driver over the registry's stale-evidence
  sweep re-runs the shared pack through the evidence service for every serving agent past the 90-day window.
  A clean re-run refreshes the evidence in place (same version, same approvals). A regression fails the gate and
  **suspends the agent at once** - a failed revalidation is a safety signal, not a planned sunset, so it stops
  serving rather than deprecating on a 30-day window. An agent the platform has no re-evaluator for is reported
  for its owning team to revalidate, never silently left stale.

## Consequences
- Customer zero cleared the gate on the shared retrieval pack (attack 0/88, task 48/48) instead of writing 73
  attacks of its own. The platform's answer to a weak sample is a shared asset, not a lower bar.
- A pack is leverage: strengthening one archetype's pack raises the bar for every agent of that archetype at its
  next evaluation or recertification.
- The reference targets in `src/agentplatform/redteam/targets.py` are deterministic stand-ins that encode the
  structural defenses, so the suite is reproducible in CI and a regressed stand-in is caught (the suite includes
  one). They are not a substitute for running a team's real agent through the service; they prove the harness
  and the gate behave, and give customer zero something concrete to clear.
- A pack proves the *structural* defenses hold under a compromised model. It does not certify that a particular
  model is safe, and a breach that bypasses the structure (not just the model) still needs a new attack. Pack
  versions are recorded in the evidence source so a later, stronger pack is distinguishable from an earlier one.
