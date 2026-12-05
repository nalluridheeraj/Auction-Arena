# High-level design

Status **Proposed** · ₹0 hosted preview · Single-region modular monolith · [Approval decisions](ROADMAP.md#phase-0-approval)

## Topology

```mermaid
flowchart LR
    Client["React browser client"] -->|"HTTPS and WSS"| App["One Render Free FastAPI service and compiled SPA"]
    App -->|"TLS"| DB[("Neon Free PostgreSQL")]
    App --> GitHub["GitHub OAuth"]
    Import["Local catalog import command"] --> DB
    Import --> Archive[("Restricted local source archive")]
```

Host the compiled React SPA, HTTP API, and WebSocket routes on a single Render Free Web Service using its provided HTTPS subdomain. Use one FastAPI process per service, with bounded in-process socket fanout and a scheduler for due jobs. Store gameplay, timers, membership, and command outcomes in one Neon Free PostgreSQL project. Choose Singapore for both services where available to minimize application-to-database latency. The application serves its own origin. Use GitHub OAuth for preview sign-in and GitHub Actions standard runners for CI. Stage and test with Docker locally. [Render web services](https://render.com/docs/web-services) · [Render regions](https://render.com/docs/regions) · [Neon regions](https://neon.com/docs/introduction/regions)

| Module | Owns | Calls or consumes |
| --- | --- | --- |
| Identity | External identities, opaque sessions, account status | GitHub OAuth adapter |
| Catalog | Athletes, source records, approved dataset releases | Offline importer and provenance |
| Rules | Ruleset registry, validation, sport eligibility and valuation inputs | Published catalog and rules pack |
| Rooms | Visibility, invitation, membership, seats, lobby lifecycle | Identity, catalog, rules, acquisition startup |
| Acquisition | Command processing, mechanism state, settlement | Room and rules service interfaces, squad effects, persisted events |
| Squads | Roster membership, purse ledger, and completion checks | Rules and acquisition effects applied within the same transaction |
| Bots | Valuation, bounded reaction scheduling, decision traces | Participant-visible acquisition reads and the shared bid handler |
| Delivery | HTTP and WebSocket contracts, ordered replay, and local delivery | Approved read models, committed events, application handlers |

Module ownership is logical. A command transaction can change multiple module-owned records through their service interfaces. The room is the write consistency boundary. A browser connection holds transient delivery state in the FastAPI process. PostgreSQL owns all state needed to recover after a restart.

## Bid and recovery path

1. The gateway authenticates the socket, validates the envelope, and applies limits. The acquisition handler locks the room row, authorizes the current actor, applies the selected mechanism, then writes the state, receipt, and ordered event in one PostgreSQL transaction.
2. After commit, the service can acknowledge the sender and wake its local fanout loop. That loop reads committed events in room sequence. Acknowledgements and broadcasts can arrive in either order. Clients use sequence for state and command ID for pending outcomes.
3. On reconnect the process serves a consistent snapshot or replays missed PostgreSQL events. The scheduler recovers overdue work on startup. Both the web service and database can sleep while idle. The UI reports startup and reconnect progress and distinguishes it from a bid rejection. [Cold starts and recovery](SCALABILITY.md#recovery)
4. Bots and timer jobs use the same room boundary. Job rows survive runtime restarts, and the in-process runner stops database polling when active work ends.

## Extending acquisition

Rooms pin a ruleset, dataset, and acquisition mechanism. Shared policies cover authorization, canonical commands, roster ownership, budget units where applicable, event sequencing, and recovery. Typed mechanism handlers own their state, commands and settlement effects. Use an explicit registry and typed rule payloads for new mechanisms.

| Mechanism | Workflow and settlement boundary | Plan |
| --- | --- | --- |
| English auction | Open a lot, accept ascending bids, close at deadline, award or mark unsold. One room transaction settles the lot. | IPL preview. Other leagues may reuse it with their own pack and verified data. |
| Draft | Open a pick for the eligible team, allow a pick or time-out, advance order and apply a roster acquisition. The room boundary protects turn and ownership. | Future. Validate with a snake-draft fixture. |
| Transfer | Propose, accept or decline, check eligibility and effective windows, then exchange roster and budget effects atomically. | Future within one room or competition aggregate. Cross-competition transactions need their own design. |

BBL, WPL, football, and kabaddi expansion depends on verified rules and permitted data for each competition. The storage and command contracts allow a later local multi-process test with two gateways, a dedicated worker, and Redis Streams and Lua adapters. Sustained hosted use at 5,000 sockets would need separate validation against the ₹0 constraint. [Scaling path](SCALABILITY.md#scaling-path)
