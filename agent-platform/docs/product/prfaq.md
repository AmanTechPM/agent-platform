# PR/FAQ: the agent platform

*A "working backwards" document: the announcement we want to be able to make when the platform is generally
available, written before it is built, followed by the questions it has to answer. The press release describes
the goal. Status: draft for stakeholder review.*

---

## Press release (internal)

**Teams can now take a governed AI agent from idea to production in days, on the framework they already use.**

*The agent platform gives every engineering team one way to build, connect, approve and operate AI agents, so
each team stops rebuilding identity, approvals and audit, and reviewers stop re-asking the same questions.*

Until now, every team building an agent solved the same problems alone:

- Whose authority does the agent act on, and how does a tool know?
- Which tools may it call, and who approves the ones that change records or move money?
- How do we stop it the moment something looks wrong?
- What evidence convinces model risk that it works?

Each team answered differently. Each review started from zero, and nobody could say how many agents existed or
what they could reach.

With the agent platform:

- **A developer runs `agentctl new`** and gets an agent that already has an identity, already calls models and
  tools through the platform's gateways, and already ships with an evaluation suite. It works with the OpenAI
  Agents SDK, LangGraph and other frameworks through adapters.
- **The registry knows every agent**: owner, risk tier, tools, which agents it may call, and the evidence it
  was approved on. Agents find each other through signed A2A cards, and only approved agents are discoverable.
- **Every action carries the full chain of authority.** "Ana, through the ops copilot, through the investigator"
  is in every token and every audit record. Writes wait for the approvals their tool requires.
- **Approval is evidence-gated.** A team submits its own evaluation results, and the platform checks they are
  for this exact version, recent, and statistically strong enough for the agent's risk tier. A control partner
  and a platform approver sign off independently.
- **The kill switch works.** Suspending an agent revokes every token delegated through it and reaches every
  gateway within seconds.

"We used to spend most of an agent's review explaining our authentication," said a fictional engineering lead.
"Now the review is about what the agent actually does."

To get started, run `agentctl new`, or read the five-minute quickstart.

---

## External FAQ (for developers)

**Do I have to change frameworks?**
No. Adapters put the platform's identity, gateways and tracing underneath the framework you use. The first
adapters, for the OpenAI Agents SDK and LangGraph (B-02), have shipped; others follow demand.

**What do I have to provide to get approved?**
A registry record (what the agent is, which tools and models it needs, which agents it calls) and evaluation
evidence from your own pipeline: task success, attack success and unapproved writes, as counts. The gate judges
confidence bounds, not point estimates: with zero successful attacks you need at least 73 attacks for tier 1.
Shared red-team packs (B-04) mean you do not write them all yourself.

**Why was my token request partly refused?**
The response lists every dropped scope and why. Typical reasons: the tool is not in your approved allowlist, or
the person you act for does not hold that grant. A delegated token never exceeds the user's grants, your
approved allowlist, the lowest data ceiling in the chain, or its parent's expiry.

**Can my agent call another team's agent?**
Yes, if both sides agree. You list it in `delegates_to`, they list you in `accepts_from`, and your token carries
the right to invoke it. The chain is limited to three agents, and an agent can never appear twice in it.

**What happens when I change my agent?**
Changing tools, models, delegation, tier or data ceiling is a new version. It needs new evidence and new
approvals. The previous version keeps serving, marked deprecated with a 30-day sunset, so your callers can move.

**How fast is it?**
In-process, an enforcement-point decision takes about half a millisecond, mostly signature checks. The policy
itself takes microseconds. Network cost depends on deployment (embedded decision point vs. remote).

## Internal FAQ (for stakeholders)

**Why build this instead of buying a cloud agent registry?**
See the [build-vs-buy memo](build-vs-buy.md). In short, we buy what is commodity and build what is specific to
the firm:

- **Buy or adopt:** identity provider, observability backend, possibly the catalogue itself.
- **Build:** a thin governance layer, consisting of evidence gates, tier rules, chain enforcement and the firm's
  approval model.
- **Federate:** pull records in from cloud registries rather than competing with them. Teams will build on more
  than one cloud.

**What does model risk get?**
Every approval is recorded and tied to the exact version and the evidence it was based on. Evidence must be
fresh at approval time and is recertified every 90 days. A blocked agent is never discoverable. The hash-chained
audit log records every decision, approval and revocation.

**What is the biggest risk to adoption?**
That the paved road is slower than going around it. That is why the North Star is a speed metric (time to a
governed agent in production) and why the first committed items are the golden path and the framework adapters.
The discovery interviews are designed to test this assumption, not to confirm it.

**What happens to agents already in production?**
They are onboarded as customer zero. The two agents from the capital-markets platform were the first: one
passed, and one was blocked by the evidence gate (its red-team set is too small for tier 1). The block was
specific and actionable, which is the point - it became backlog item B-04, and once the shared red-team packs
shipped the same agent re-ran the retrieval pack (0/88) and cleared the gate. The platform's own feedback, not
a lower bar, turned a blocked agent into a serving one.

**What does the platform not do?**
It does not judge whether an agent's answers are good. The team's evaluation does that, and the platform checks
that the evidence is strong, current and about this version. It does not replace the gateways' content
controls (tokenisation, injection screening). It decides who may do what, on whose authority, and makes that
provable.
