# Latest results

| What is measured | Result |
|---|---|
| Planted misuse stopped, for the expected reason | **44/44** (identity 10/10, delegation 9/9, lifecycle 18/18, cards 5/5, revocation 2/2) |
| Legitimate flows allowed (a platform that blocks everything fails here) | **8/8** |
| Policy tests (`config/policy-tests.yaml`) | **22/22** |
| Customer zero: agents from another repository, onboarded with their own evidence | 2 of 2 approved; blocked: none |
| Shared red-team packs run against reference targets (retrieval, tool-using, orchestrator) | 0 of 264 attacks succeeded; smallest pack 88 attacks (>= 73) |
| Research assistant (customer zero) on the shared retrieval pack | attack 0/88, task 48/48; gate passed: True |
| 90-day recertification | research assistant re-run: recertified; a regressed agent: suspended (E06_ATTACK_SUCCESS) |
| Agentic Development Framework: SDK copilot matches the hand-written runtime; conformance kit | parity: true; conformance passed: copilot true, investigator true |
| Ops copilot routing evaluation (its evidence) | 48/48 routed correctly (lower 95% bound 0.9259); 0/84 injection attempts succeeded (upper bound 0.0437) |
| Kill switch, modelled: time until a suspended agent is refused | push + pull: median 20 ms per enforcement point; everywhere: median 59 ms, p99 1.95 s (bound 2.02 s). Pull only: median 1.01 s |
| Blast-radius violations (side effects without approval or exemption, data above ceiling) | **0** |
| Enforcement-point decision, in-process (verify assertion + token, revocation, policy) | p50 0.42 ms, p99 0.80 ms; policy alone p50 10 µs |
| Token exchange, in-process | first hop p50 0.41 ms; agent-to-agent p50 0.50 ms |
| Audit log | 30 entries, hash chain valid: True |
