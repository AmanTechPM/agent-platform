# Build vs. buy: the agentic control plane

*Decision memo. Status: recommendation for the architecture board. Market facts are as of 18 November 2026 and
change monthly: check them again before any commercial decision. Sources are listed at the end.*

## The decision

Do we build the control plane (registry, identity, policy, lifecycle), buy a vendor's, or adopt open source?

The question is framed by three facts:

- The firm runs agents on-premises and on more than one cloud.
- Every hyperscaler now sells an agent registry and control plane.
- The firm's control requirements (approval model, evidence standards, delegation rules) are specific, and
  regulators will ask the firm, not the vendor, to explain them.

## What the market offers now

- **AWS.**
  - *Agent Registry*, part of Bedrock AgentCore, reached general availability on 31 August 2026. It has a
    governance plane (all records and the policies that apply) and a discovery plane (approved records only),
    with an approval workflow and an audit log.
  - As an independent review points out, it does not check whether an agent is accurate.
  - *AgentCore Policy* expresses tool-call authorisation in Cedar. A gateway with a policy attached blocks by
    default.
- **Microsoft.**
  - *Agent 365* became generally available in May 2026 as a registry and control plane for the enterprise agent
    fleet.
  - *Entra Agent ID* treats agents as managed identities alongside people.
  - Reports describe Agent 365 inventorying agents running on other clouds.
- **Google.** The agent registry is part of the *Gemini Enterprise Agent Platform* (the 2026 rebrand of Vertex
  AI) and accepts both A2A v1.0 and v0.3 agent cards.
- **Others.**
  - MuleSoft shipped an agent registry in January 2026.
  - Boomi announced an agent control plane in September 2026.
  - ServiceNow positions its own control tower over agents on other platforms.
- **Open source.**
  - Solo.io's *agentregistry* (contributed to the CNCF in 2026) catalogues agents, MCP servers and skills. Its
    enterprise edition adds approval workflows, access control and runtime policy.
  - *agentgateway* (Linux Foundation) handles service, model and MCP traffic.

## Options

| | A. Buy one vendor's control plane | B. Adopt open source and extend | C. Build everything | **D. Build the governance layer, adopt standards, buy the commodity, federate** |
|---|---|---|---|---|
| Fit with an on-premises, multi-cloud estate | Weak outside that vendor's cloud | Good (self-hosted) | Good | Good |
| Firm-specific controls (evidence gate, tier rules, chain enforcement, approval model) | Limited to what the product exposes | Possible, in our fork or plugins | Full | Full, in a thin layer we own |
| Evidence that the agent works | Not checked (e.g. the AWS registry, per Atlan's review) | Not built in | Ours | Ours (the evidence gate) |
| Identity | Vendor's (Entra Agent ID, IAM) | Bring your own | Ours | Corporate IdP + workload identity (buy); RFC 8693 chains (standard) |
| Policy engine | Vendor's (Cedar on AWS) | Varies | Ours | Cedar or OPA (adopt) behind one decision contract |
| Exit cost | High | Medium | Low (but we own everything) | Low: standards at every boundary |
| Time to first value | Fast in one cloud | Medium | Slow | Medium: this repository is the MVP |
| Run cost and staffing | Licence + integration | Platform team + upstream work | Largest team | Small platform team; commodity bought |
| Regulatory explainability | Depends on vendor transparency | Full source | Full | Full for the parts regulators ask about |

## Recommendation: D

**Build** only what encodes the firm's judgement:

- the evidence gate and tier thresholds;
- segregation of duties and the approval model;
- delegation-chain enforcement at issuance;
- tier inheritance and the blast-radius rules.

This is the part no vendor can sell us, and the part we must be able to explain line by line.

**Adopt open standards at every boundary**, so any component can be swapped:

- A2A v1.0 signed agent cards;
- MCP for tools;
- OAuth 2.0 Token Exchange for delegation;
- OpenTelemetry for traces;
- a decision contract shaped like Cedar and OPA.

**Buy or adopt the commodity**:

- the identity provider and workload identity;
- the observability backend;
- the policy engine (Cedar behind our contract: backlog B-08);
- possibly the catalogue storage itself.

**Federate, don't compete** (B-11). Import agents registered in AWS, Microsoft and Google registries as
governed drafts. They become discoverable and callable only after the same evidence gate and approvals. Teams
keep building where it suits them, and the firm keeps one view and one kill switch.

## What would change the recommendation

- A vendor exposing evidence gating and delegation-chain policy as configurable, auditable features, with an
  on-premises deployment. Then A or B gets cheaper than D for the parts it covers.
- Standards converging on agent identity, for example OAuth on-behalf-of for agents or WIMSE reaching RFC
  status. Then the identity part of the layer shrinks to configuration.
- The firm standardising on one cloud for all agent workloads. That is unlikely given the existing estate, but
  it would make A much more attractive.

## Sources (accessed November 2026)

- AWS Agent Registry GA, planes, approval workflow, what it does not check:
  [Atlan](https://atlan.com/know/ai-agent/aws/what-is-aws-agent-registry.md),
  [Unite.AI](https://www.unite.ai/aws-agent-registry-reaches-general-availability/)
- AgentCore Policy and Cedar:
  [AWS Security Blog](https://aws.amazon.com/blogs/security/why-policy-in-amazon-bedrock-agentcore-chose-cedar-for-securing-agentic-workflows/),
  [AWS documentation](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy.md)
- Microsoft Agent 365 GA:
  [Microsoft Security Blog](https://www.microsoft.com/en-us/security/blog/2026/05/01/microsoft-agent-365-now-generally-available-expands-capabilities-and-integrations/);
  Entra Agent ID and the registry landscape:
  [The Letter Two](https://thelettertwo.com/2026/04/09/aws-unveils-agent-registry-to-bring-order-to-enterprise-ai-sprawl/);
  cross-cloud inventory: [Algeria Tech](https://algeriatech.news/?p=26013)
- Google agent registry: [Google Cloud documentation](https://docs.cloud.google.com/agent-registry/overview)
- ServiceNow control tower: [ServiceNow](https://www.servicenow.com/workflow/ethics/governing-agentic-ai-scale.html)
- Registries across vendors, MuleSoft:
  [Atlan](https://atlan.com/know/ai-agent/how-to-govern-ai-agents-across-multiple-clouds.md);
  Boomi: [Forkast](https://forkast.news/?p=129549)
- Solo.io agentregistry and agentgateway:
  [Solo.io press release](https://solo.io/press-releases/introducing-new-agentic-open-source-project-agentevals),
  [Solo.io documentation](https://docs.solo.io/agentregistry/latest/about/about/)
