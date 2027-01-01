# Discovery interviews: guide and synthesis template

*Status: **no interviews have been run yet.** This is the plan and the instrument. Results go in a new
`findings.md` with names removed. Until then, every reach, confidence and assumption in the backlog is the
product owner's estimate.*

## Goals

1. Find out where the time goes between "we want an agent" and "it is in production", stage by stage.
2. Learn which frameworks, model providers and tool protocols teams actually use.
3. Hear what control partners need to see in order to approve faster without lowering the bar.
4. Test the riskiest assumptions in the backlog (below), and be ready to drop items they do not support.

## Who to talk to (5 to 8 conversations, 30 minutes each)

| Who | How many | Why |
|---|---|---|
| Engineers who have shipped an agent | 2-3 | Real friction, not imagined friction |
| Engineers who started one and stopped | 1-2 | Why they stopped is the most valuable answer |
| A control partner or model-risk reviewer | 1-2 | What evidence they trust; what slows them down |
| A platform or SRE engineer | 1 | Operating agents: incidents, revocation, cost |

## Script (developers)

1. Tell me about the last agent you built. What does it do, and who uses it?
2. Walk me through how it got to production. Where did you wait, and for whom?
3. How does it know whose authority it acts on? How does a tool it calls know?
4. Which tools can it change things with? Who approves those changes, and how?
5. If it started misbehaving at 3 a.m., what would you do? How long would that take?
6. How did you show it worked? What did the reviewer ask for that you did not have?
7. Which framework did you use, and why that one? What would make you switch?
8. Have you ever found out someone else built the same agent?
9. What is the one thing you would change about how agents get built here?

## Script (control partners)

1. Walk me through the last agent review you did. What took the longest?
2. What evidence do you trust? What evidence do you not trust, and why?
3. How do you know what an agent can reach, including through other agents?
4. When did you last need to stop an agent quickly? What happened?
5. What would let you approve twice as many agents without lowering the bar?

## Assumptions to test

These come from the backlog (each item's `assumption` field):

- B-01: most of the time to production is review back-and-forth that a scaffold with evidence built in removes.
- B-02: two frameworks cover most teams.
- B-04: red-team sets are reusable across agents of the same kind.
- B-09: most support load is developers decoding denials.
- B-10: teams build duplicates because they cannot find existing agents.
- B-11: teams will keep building on cloud agent platforms.
- B-14: tool-selection accuracy is already a problem for large agents.

## Synthesis template (one per interview)

| Field | Notes |
|---|---|
| Role / team type (no names) | |
| Agent(s) discussed | |
| Time to production, and the longest wait | |
| Friction points, in their words | |
| Workarounds they built | |
| Assumptions supported / contradicted (by id) | |
| Surprises | |
| Quote worth keeping (anonymised) | |

After all interviews:

- Re-score the backlog (reach, confidence), run `agentctl product roadmap`, and record what moved and why.
- If an item's assumption was contradicted, drop it or rewrite it; do not keep it on momentum.
