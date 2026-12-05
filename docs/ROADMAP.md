# Roadmap and decisions

Status **Phase 0 proposed for approval** · Owners are roles to assign before implementation.

## Phase 0 approval

Approve the modular monolith boundary, PostgreSQL command authority, rules/dataset versioning, multiplayer behavior, and target operating envelope. The review can accept or amend the recommendations below. Phase 1 requires explicit architecture approval. Provider selection and public launch approvals have separate gates.

| Decision | Proposed position | Resolve by |
| --- | --- | --- |
| Command authority and fairness | PostgreSQL room lock, durable receipts, DB cutoff sampled after lock, no automatic deadline extensions for disruptions. Redis Streams for delivery and Lua for bounded limits. | Phase 0, engineering and product |
| Launch preset and fidelity | Prioritize an IPL 2027 auction scenario with starting squads and remaining purses from a verified edition. Simulated clock and any unsupported official mechanics are explicitly labeled. Decide which official mechanics are required and whether an additional full reset mode is wanted. | Set scope in Phase 0 and validate policy and inputs before Phase 2 |
| Competitive evaluation and lobby behavior | Show explainable roster and budget comparisons. Decide on score formula, if any, and competition labels. Start with host-led lobbies, minimum two humans for hybrid, and retained human seats through disconnects. Confirm lobby expiry, code lifetime, and postgame visibility. | Phase 0 product |
| Data and branding rights | Assign a data steward and permissions reviewer. Approve permitted sources and assets and a route for licensing. Decide whether to launch a verified pre-auction simulation before historical results are published. Hold the branded release where rights or required inputs remain blocked. | Assign owners in Phase 0 and sign off before Phase 4 |
| Identity and privacy | Select managed OIDC, approve age/access policy, privacy and deletion workflow, and result/receipt retention. Decide which support actors can investigate matches. | Before Phase 1 identity integration and before beta |
| Region, capacity, and budget | Begin in Mumbai with Multi-AZ production, 5,000 concurrent sockets and the defined load envelope. Approve an initial monthly infrastructure ceiling and a priced staging plan after sizing. | Approve architecture in Phase 0 and confirm pricing before staging and public launch |
| Next sport and mechanism | Choose based on verified rules, data rights and demand. Use a synthetic draft or transfer proof to validate boundaries before committing to a public release. | Phase 5 planning |

## Delivery sequence

| Phase | Deliverables | Exit evidence |
| --- | --- | --- |
| 0 · Architecture | Review this documentation, decide architecture and data gates, assign owners. | Written approval and decisions recorded. |
| 1 · Foundation | Scaffold web/backend, local Docker, CI, identity boundary, migrations, catalog and room service. Build a thin bid-to-commit-to-WebSocket slice with synthetic data through two gateways. | A clean checkout boots and runs migrations. Concurrency, lost acknowledgements, and replay pass on real PostgreSQL and Redis. Staging validates origin routing and reconnect. |
| 2 · Playable solo | Deliver versioned rules and datasets, auction lifecycle, mobile auction UI and squad results, with one human plus nine bots. | Complete a seeded solo game, meet the bot quality benchmark, and pass pure-policy and concurrency gates. Prove a second synthetic ruleset. |
| 3 · Multiplayer beta | Deliver public and private lobbies, hybrid fill, cross-device resume, authorization, guardrails, and operational workflows. | All four mode journeys pass. Recovery drills cover queue overload, Redis reset, worker loss and reconnect. The test dataset is clearly labeled. |
| 4 · IPL public launch | Publish the approved edition and rights records. Complete regional sizing, accessibility, security, load, failover and backup checks. | All [PRD gates](PRD.md#launch-acceptance) and [data release conditions](DATA_SOURCES.md#release-gate) pass with owners' sign-off and an approved cloud estimate. |
| 5 · Expansion | Add approved seasons and sports, followed by candidates for drafts and transfers. | Each new mechanism has lifecycle, rule, idempotency, settlement and recovery tests. Each new sport has a release-ready data pack. |

## Risk register

| Risk | Early signal | Mitigation and owner |
| --- | --- | --- |
| One busy room spikes lock waits or amplifies retry traffic | Lock wait p95 > 25 ms or hot-room p99 receipts exceed target. | Keep room transaction short, cap admissions and check contention in Phase 1. Tune or resize before expanding state paths. **Backend** |
| Redis, relay or socket churn hides accepted bids | Outbox p95 > 100 ms, sync gaps or reconnect timeout growth. | Durable events and receipts, gap replay, slower bounded fallback, drain/load drills. **Platform** |
| Worker lag closes lots late or overwhelms bid capacity | Timer lag, jobs expiring, bot jobs growing. | Durable fenced timers, measure live-close lag, isolate timer capacity from bot CPU work. **Backend** |
| Deadline fairness breaks on mobile or during an outage | Frequent late bids despite apparent time remaining or recovery into closed lots. | Expose server time, model weak connections, record cutoff and UI behavior, confirm disruption policy and extension limits. **Product and backend** |
| Unavailable, conflicting or restricted IPL data | Missing approval, unreconciled purse/eligibility, or license blocks. | Keep verified and synthetic editions separate, require approval and hold public release where the gate fails. **Data steward** |
| Bots distort gameplay or leave squads incomplete | Benchmark or mirrored fairness tests fail, or sparse source data makes valuations unstable. | Version profiles, use robust fallbacks and validate against fixed comparators. **Game design** |
| Public-room abuse, cost spikes, or noisy traffic | Invite denial spikes, abnormal socket growth or forecast near budget. | Limit admissions and queues, enforce room access, cap logs, and alert against forecast. **Security and platform** |
| Future mechanisms create branching in auction code | New sport needs an auction-only state hack. | Keep typed mechanism handlers and generic squad effects, prove interfaces with synthetic draft/transfer cases before expansion. **Architecture** |
