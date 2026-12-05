# AuctionArena

AuctionArena is a mobile-first sports auction simulator and competitive squad-building platform. The first hosted preview targets IPL 2027 on a hard ₹0 monthly budget. The proposed platform supports multiple sports and seasons, with independent rules for auctions, drafts, and transfers.

**Phase 0 · Architecture approved on December 5, 2026.** The approved plan has a hard ₹0 monthly budget. This pull request contains the planning documents. [Approved baseline and remaining decisions](docs/ROADMAP.md#phase-0-approval)

## Review the proposal

Start with the [product requirements](docs/PRD.md), [system architecture](docs/HLD.md), and [approval decisions](docs/ROADMAP.md#phase-0-approval). The [data readiness plan](docs/DATA_SOURCES.md) records the IPL 2027 publications available on December 5, 2026 and the outstanding checks for public release.

| Document | What it covers |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Contributor instructions, phase gate, and design invariants |
| [Product requirements](docs/PRD.md) | Modes, mobile experience, scope, and launch criteria |
| [High-level design](docs/HLD.md) | Module boundaries, deployment, and expansion |
| [Low-level design](docs/LLD.md) | Transactions, workers, client state, and tests |
| [Database](docs/DATABASE.md) | Entities, constraints, indexing, and recovery |
| [Auction engine](docs/AUCTION_ENGINE.md) | Lifecycle, rules, bid ordering, and settlement |
| [Bot engine](docs/BOT_ENGINE.md) | Valuation, scheduling, fairness, and evaluation |
| [API specification](docs/API_SPEC.md) | Proposed HTTP and WebSocket contracts |
| [Scalability](docs/SCALABILITY.md) | Workload, SLOs, failure tests, and cloud budget |
| [Data sources](docs/DATA_SOURCES.md) | Provenance, licensing, verification, and publishing |
| [Roadmap](docs/ROADMAP.md) | Phase gates, decisions, and risk ownership |
| [Security](docs/SECURITY.md) | Identity, room access, abuse prevention, and incident response |

## Proposed stack

React, TypeScript, Vite, Tailwind CSS, and Zustand for the client. FastAPI, Python, SQLAlchemy, Alembic, and PostgreSQL for the modular monolith. WebSockets and committed PostgreSQL events support the single-instance preview. Redis Streams and Lua are reserved for future multi-instance adapters. Docker and GitHub Actions support local verification and CI. Pytest, Playwright, and k6 cover correctness and performance. The hosted preview uses one Render Free web service, Neon Free PostgreSQL, and GitHub OAuth on the provider URL. No payment method or paid add-on is required for the planned preview. [Free-tier limits](docs/SCALABILITY.md#accounts-and-cost-controls) Runtime versions and development commands will be recorded with the Phase 1 scaffold.
