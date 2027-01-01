# Product pack

How the agent platform is run as a product: what it is for, for whom, how success is measured, what gets built
next and why. Read in this order:

| Document | What it answers |
|---|---|
| [PR/FAQ](prfaq.md) | What we are building and why, as the announcement we want to make, and the hard questions |
| [Personas and journey](personas-and-journey.md) | Who it is for, and where their time goes from idea to production |
| [Metrics](metrics.md) | The North Star, input metrics, guardrails, and what this repository can and cannot measure |
| [PRD: control plane MVP](prd-control-plane.md) | Requirements, each traced to the code and the test that proves it |
| [Roadmap](roadmap.md) | Generated from [backlog.yaml](backlog.yaml): scored, capacity- and allocation-checked |
| [Build vs. buy](build-vs-buy.md) | Why a thin governance layer plus standards plus federation, and what would change that |
| [Tech radar](tech-radar.md) | Where each protocol and product sits (adopt, trial, assess, hold), with dated reasons |
| [Stakeholders and operating model](stakeholders-and-operating-model.md) | Who decides what, how consensus is built, support, versioning and deprecation |
| [Discovery interview guide](discovery/interview-guide.md) | How the assumptions above get tested (no interviews run yet) |

The backlog is data: `agentctl product roadmap` scores it, checks capacity, allocation per bucket, dependencies
and mandatory items, and renders the roadmap. CI fails if the roadmap is stale or a check fails.
