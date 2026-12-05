# Repository instructions

## Phase gate

The [roadmap](docs/ROADMAP.md) defines the current scope. During Phase 0, changes are limited to architecture and planning documents. Start application code, dependencies, schema migrations, CI workflows, and infrastructure after the architecture owner explicitly approves Phase 0. Record decision changes in the roadmap and update the affected documents together.

## Architecture invariants

- The hosted preview budget is ₹0. Use permanent Free plans without adding a payment method, paid resource, paid data or asset license, or paid CI runner. Use Docker for additional environments and capacity tests. Document quota and deployment changes in [Scalability](docs/SCALABILITY.md).

- Keep domain logic in the owning module. Modules share one backend and one PostgreSQL primary at launch. Call the owning module's service interface for writes. Keep HTTP, WebSocket, SQLAlchemy, and Redis clients outside pure rule policies.
- PostgreSQL is authoritative for room state, commands, money, rosters, and events. All authoritative room writes serialize on the room row and commit state and event records together. Publish only committed events. Send an accepted bid acknowledgement only after commit.
- Treat every state-changing command as retryable. Preserve the command identifier across retries, compare canonical payloads, and return the committed outcome for authorized replays.
- Use integer money units, UTC timestamps, and a per-room event sequence. Use database time for cutoff decisions. Apply the same rules and validator to human and bot bids.
- Pin immutable ruleset and dataset versions per room. Keep sport and season constants in versioned configuration or named policy implementations outside the acquisition mechanics. [Auction engine](docs/AUCTION_ENGINE.md)
- Label fixtures and simulations clearly. Require field-level provenance and publishing rights for production data. Keep credentials, personal information, restricted source artifacts, and raw production exports out of the repository. [Data sources](docs/DATA_SOURCES.md)

## Verification after approval

Use Pytest with real PostgreSQL for transaction and concurrency tests, integration tests for durable replay and local WebSocket delivery, Playwright for mobile and reconnect journeys, and k6 for the mixed workload. Preserve old contract behavior during rolling deploys. Exercise Redis-compatible fanout only if that adapter is implemented. Run CI checks relevant to changed modules and record unverified gates on the review. [Low-level design](docs/LLD.md) · [Scalability](docs/SCALABILITY.md)
