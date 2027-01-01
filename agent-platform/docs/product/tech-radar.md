# Agentic tech radar

*Reviewed monthly by the product owner and the platform architects. A move between rings is a roadmap event
and is recorded here with its date and reason. As of 18 November 2026.*

**Rings.**
- **Adopt:** the platform's default; new work uses it.
- **Trial:** used in the platform, with a fallback.
- **Assess:** worth tracking and spiking, not building on.
- **Hold:** do not start new work on it.

## Protocols

| Item | Ring | Why, and what it means for the roadmap |
|---|---|---|
| **MCP 2026-07-28** | Adopt | The fifth spec release moves MCP to a stateless core, hardens authorisation and graduates official extensions (MCP Apps; Tasks). It carries breaking changes. Roots, Sampling and Logging are deprecated under a twelve-month lifecycle policy, hence the migration kit is mandatory this quarter (B-05). Server records here declare `protocol_version: 2026-07-28`. |
| MCP enterprise-managed authorisation extension | Trial | Declared stable alongside the release; maps onto the platform's token exchange at the tool gateway. |
| MCP progressive tool discovery | Assess | On the August 2026 roadmap, so servers can reveal tools gradually instead of loading hundreds into context. Our semantic tool routing in the capital-markets platform is a head start (B-14). |
| **A2A v1.0** (v1.0.1) | Adopt for agent cards; Trial for transport | First stable release in March 2026: signed Agent Cards, multi-tenancy, `supportedInterfaces` with JSON-RPC, gRPC and HTTP+JSON bindings. Not backward compatible with v0.3 clients, but a card can advertise both versions. The platform signs every card (JWS over RFC 8785 JCS). The project moved under the Agentic AI Foundation in August 2026. |
| A2A multi-tenancy (`tenant`) | Assess | For one deployment serving several desks (B-20). |

## Identity and authorisation

| Item | Ring | Why |
|---|---|---|
| **OAuth 2.0 Token Exchange (RFC 8693)** | Adopt | The delegation model: `sub` = the person, nested `act` = the chain. RFC 8693 treats prior actors as informational for access control, so the platform enforces the chain where tokens are issued (ADR-0002). |
| OAuth on-behalf-of for AI agents (IETF draft) | Assess | Adds `requested_actor` and `actor_token` to the authorisation request so consent names the agent. Track it; adopt if it becomes an RFC. |
| WIMSE (workload identity in multi-system environments) | Assess | Architecture draft (`draft-ietf-wimse-arch`, July 2026); relevant to agent workload identity across clouds. |
| Multi-hop delegation in standards | Watch | Standards do not yet enforce delegation chains across hops. This is the platform's reason to own chain enforcement. |
| **Cedar** | Trial (B-08) | Chosen by AWS for AgentCore Policy. Behind our decision contract it can replace the built-in checks, shadow-run first. |
| OPA / Rego | Assess | The alternative engine behind the same contract. |

## Observability

| Item | Ring | Why |
|---|---|---|
| **OpenTelemetry GenAI semantic conventions** | Trial, with pinned versions | They define agent operations (`create_agent`, `invoke_agent`, `invoke_workflow`, `plan`, `execute_tool`), MCP spans and an evaluation-result event. They moved to their own repository in June 2026 and are still marked Development, so the platform pins versions and maps fields in one place (B-13). |

## Market products (see the [build-vs-buy memo](build-vs-buy.md))

| Item | Ring | Why |
|---|---|---|
| Cloud agent registries (AWS Agent Registry, Microsoft Agent 365, Google Gemini Enterprise Agent Platform) | Assess, federate | Sources of agent records to import as governed drafts (B-11), not replacements for the firm's governance layer. |
| Solo.io agentregistry / agentgateway (CNCF / Linux Foundation) | Assess | An open-source catalogue and gateway; a candidate for the catalogue's storage and for the MCP data plane. |

## Practices

| Item | Ring | Why |
|---|---|---|
| Evidence-gated approval on confidence bounds | Adopt | Point estimates on small sets pass by luck. Wilson bounds make the sample-size question explicit (customer zero: 9 attacks are not enough for tier 1). |
| Signed agent cards as proof of integrity, not of liveness | Adopt | A signature proves who issued a card and that it was not edited. It says nothing about whether the agent is still approved, so enforcement points check live status. |
| Prompt-only guardrails for tool authorisation | Hold | Authorisation belongs at the gateway, outside the agent's code, where an injected instruction cannot reach it. |

## Sources

- MCP 2026-07-28:
  - [release](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
  - [release candidate](https://blog.modelcontextprotocol.io/posts/2026-07-28-release-candidate/)
  - [roadmap](https://blog.modelcontextprotocol.io/posts/mcp-roadmap/)
  - [HackerNoon summary](https://hackernoon.com/mcps-2026-update-makes-remote-servers-easier-to-scale)
- A2A v1.0:
  - [TestMu AI](https://www.testmuai.com/blog/a2a-protocol-v1/)
  - [Agentic AI Foundation builder's guide](https://aaif.io/blog/a2a-v1-0-a-builder-s-guide-part-2-migration-security-and-production)
  - [card integrity vs. identity](https://levelup.gitconnected.com/a2as-signed-agent-cards-prove-integrity-not-identity-2b1a017341ce)
- OAuth for agents:
  - [RFC 8693](https://www.rfc-editor.org/rfc/rfc8693)
  - [on-behalf-of draft](https://workos.com/blog/oauth-on-behalf-of-ai-agents)
  - [multi-hop delegation](https://workos.com/blog/oauth-multi-hop-delegation-ai-agents)
  - [WIMSE](https://mojoauth.com/blog/on-behalf-of-vs-service-account-choosing-an-agent-identity-model)
- [OpenTelemetry GenAI conventions (TrueFoundry)](https://www.truefoundry.com/blog/opentelemetry-genai-semantic-conventions)
- [AgentCore Policy and Cedar (AWS Security Blog)](https://aws.amazon.com/blogs/security/why-policy-in-amazon-bedrock-agentcore-chose-cedar-for-securing-agentic-workflows/)
