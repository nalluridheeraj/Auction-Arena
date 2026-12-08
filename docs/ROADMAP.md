# Roadmap and decisions

Status **Phase 0 architecture approved** · **₹0 monthly budget** · Owners are roles to assign for implementation.

## Phase 0 approval

The project owner approved the free-tier architecture baseline on December 5, 2026. The baseline covers the modular monolith, PostgreSQL command authority, versioned rules and data, and the admission-capped preview. All hosted accounts must remain on permanent Free plans with no payment method or add-ons. The preview admission caps and performance figures are targets to verify. IPL edition rules, no-cost data rights, privacy, and launch readiness retain their own decisions and gates.

| Decision | Proposed position | Resolve by |
| --- | --- | --- |
| Command authority and fairness | PostgreSQL room lock, durable receipts, and DB cutoff sampled after lock. During disruption, the clock still advances and due commands recover when the service is healthy. | Phase 0, engineering and product |
| Preview capacity and runtime | One Singapore Render Free service and one Neon Free project, GitHub sign-in, same-origin app on the provider URL, with a proposed cap of 20 sockets and three active rooms. Test additional environments on local Docker. Accept cold starts, quota pauses and the absence of a hosted availability guarantee. | Approve in Phase 0. Confirm account signup and quotas before hosting. |
| IPL preset and competition | Prioritize a verified 2027 auction scenario with starting squads and remaining purses. Choose which official mechanics must be supported and label simulation rules. Choose an explainable roster comparison method and whether to publish scores. | Phase 0 scope. Verify data and rules before Phase 2. |
| Data and branding rights | Assign a data steward and permissions reviewer. Use only sources, stats, and assets that can be used legally for zero cost. Test with fictional data until the IPL edition qualifies. | Assign before Phase 1. Require sign-off for a branded preview. |
| Identity and privacy | GitHub OAuth for the hosted cohort, with app-managed sessions. Approve age/access policy, data deletion, lobby expiry and entitlement support. | Before external preview |
| Long-term capacity and new sports | Keep the 5,000-socket design goal and future mechanisms visible. Locally test multi-gateway fanout and room locking before making new hosted scale claims. Choose sports and mechanisms based on rights, verified rules and demand. | Later architecture review within the user's funding constraint |

## Delivery sequence

| Phase | Deliverables | Exit evidence |
| --- | --- | --- |
| 0 · Architecture | Review the architecture and adopt the hard ₹0 budget. | Architecture approval recorded on December 5, 2026. |
| 1 · Foundation | Scaffold UI, backend, local Docker, public-repo CI, GitHub OAuth adapter, migrations and room module. Prove commit-to-WebSocket using synthetic data. | Clean checkout runs locally. Concurrency, lost acknowledgements, and replay pass on real PostgreSQL. Verify account quotas and same-origin WSS before hosting. |
| 2 · Playable solo | Deliver versioned rules and datasets, auction lifecycle, mobile auction UI and squad results, with one human plus nine bots. | Complete a seeded game, meet the bot benchmark, and pass core concurrency gates on two synthetic rulesets. |
| 3 · Multiplayer preview | Deliver public discovery within the cohort, private lobbies, hybrid fill, cross-device resume and access controls. | All four mode journeys pass. Restart, cold start, quotas and reconnect are exercised at pilot size. |
| 4 · IPL edition | Publish approved rights and verified data in a capped preview if all conditions pass. | [Product gates](PRD.md#preview-acceptance), [data gates](DATA_SOURCES.md#release-gate) and [free-tier operating limits](SCALABILITY.md#accounts-and-cost-controls) meet owners' sign-off. |
| 5 · Expansion | Add approved seasons and sports, and validate draft/transfer interfaces and multi-gateway operation locally. | Each new mechanism meets lifecycle and settlement tests. Hosting remains subject to a fresh quota and capacity review. |

### Multiplayer implementation status

Both local IPL formats support solo, private and public franchise rooms. Public discovery shows open lobbies to signed-in users on the same instance. Private discovery uses an invite code. Hybrid bot fill, guest nominations and same-account resume share the existing auction engine. The [30-minute local pilot](SCALABILITY.md#sustained-local-pilot) verified both admission caps, sustained bidding, the burst, reconnects and restart recovery at pilot size. Hosted cross-device validation, provider idle wake and quotas, and the IPL data publication gate remain open.

## Risk register

| Risk | Early signal | Mitigation and owner |
| --- | --- | --- |
| Provider sleep or restart interrupts an auction | Long first usable response or socket disconnects after deploy. | Persist jobs and state, show startup explicitly, replay after reconnect, and operate a capped preview. **Platform** |
| Free quota is exhausted or terms change | Month-to-date egress, storage, compute or build usage approaches operating thresholds. | Use no-billing accounts, inspect usage, throttle at 70%, stop admission by 85%, and fall back to local sessions. **Platform** |
| One busy room spikes lock waits | Hot-room acknowledgement p99 exceeds 750 ms in the warm preview. | Keep transactions short, bound admissions and inspect contention locally. **Backend** |
| Worker lag closes lots late | Deadline-to-close p95 exceeds the warm target under bot load. | Measure job lag and bound bot work. Give closing timers priority in the process. **Backend** |
| Deadline fairness breaks on mobile or during an outage | Late bids despite an apparent open timer or recovery into closed lots. | Use server time, test weak connections, document disruption behavior, and confirm configured extension limits. **Product and backend** |
| Unavailable, conflicting or restricted IPL data | Missing approvals, unreconciled fields, or no no-cost license. | Hold the IPL edition and keep labeled fictional fixtures for testing. **Data steward** |
| Bots distort gameplay or leave squads incomplete | Benchmark or mirrored fairness tests fail. | Version profiles, use confidence-adjusted inputs and fixed comparisons. **Game design** |
| Future mechanisms require core branching | A new sport needs an auction-only workaround. | Keep typed mechanism handlers and generic squad effects. Prove interfaces with synthetic draft and transfer scenarios. **Architecture** |
