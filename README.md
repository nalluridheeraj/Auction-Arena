# AuctionArena

AuctionArena is a mobile-first sports auction simulator and competitive squad-building platform. The first public release targets IPL 2027. The proposed platform supports multiple sports and seasons, with independent rules for auctions, drafts, and transfers.

**Phase 0 · Architecture proposed for approval.** This repository currently contains planning documents. Implementation starts after explicit architecture approval.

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

React, TypeScript, Vite, Tailwind CSS, and Zustand for the client. FastAPI, Python, SQLAlchemy, Alembic, and PostgreSQL for the modular monolith. Redis-compatible Streams, Lua, and WebSockets support delivery and rate limiting. Docker, AWS, Cloudflare, and GitHub Actions support deployment. Pytest, Playwright, and k6 cover correctness and performance. Runtime versions and development commands will be recorded with the Phase 1 scaffold.
