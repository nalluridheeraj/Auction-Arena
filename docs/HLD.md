# High-level design

Status **Proposed** · Single-region modular monolith · [Approval decisions](ROADMAP.md#phase-0-approval)

## Topology

```mermaid
flowchart LR
    Client["React browser client"] --> Edge["CloudFront + AWS WAF / public origin"]
    Edge --> Static["Private S3 / SPA assets"]
    Edge --> ALB["AWS Application Load Balancer"]
    ALB --> API["FastAPI HTTP + WebSocket replicas"]
    API --> DB[("PostgreSQL primary + Multi-AZ standby")]
    API --> Redis[("Redis-compatible Streams and Lua limits")]
    Worker["Worker replicas, same backend image"] --> DB
    Worker --> Redis
    Import["Offline catalog import command"] --> DB
    Import --> Archive[("Restricted source artifact store")]
```

Use Cloudflare for DNS and CloudFront with AWS WAF as the single HTTP edge. CloudFront serves hashed SPA assets from private S3 with origin access control. The /api, /auth, and /ws behaviors forward authorized traffic to the ALB with caching disabled. Retain previous assets during rolling deployments, forward the required WebSocket headers and session cookie, and verify origin restrictions in Phase 1. An HTTP/WS process and a worker process run the same backend image with separate runtime settings. Redis accelerates rate limits and committed event fanout. User data, gameplay, timers, and publication work survive its loss in PostgreSQL. [Cloudflare DNS](https://developers.cloudflare.com/dns/proxy-status/) · [CloudFront WebSockets](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/distribution-working-with.websockets.html) · [S3 origin access](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-restricting-access-to-s3.html)

| Module | Owns | Calls or consumes |
| --- | --- | --- |
| Identity | External identities, opaque sessions, account status | OIDC provider |
| Catalog | Athletes, source records, approved dataset releases | Offline importer and provenance |
| Rules | Ruleset registry, validation, sport eligibility and valuation inputs | Published catalog and rules pack |
| Rooms | Visibility, invitation, membership, seats, lobby lifecycle | Identity, catalog, rules, acquisition startup |
| Acquisition | Command processing, mechanism state, settlement | Room and rules service interfaces, squad effects, persisted events |
| Squads | Roster membership, purse ledger, and completion checks | Rules and acquisition effects applied within the same transaction |
| Bots | Valuation, bounded reaction scheduling, decision traces | Participant-visible acquisition reads and the shared bid handler |
| Delivery | HTTP and WebSocket contracts, ordered replay, cache and outbox relay infrastructure | Approved read models, committed events, application handlers |

Module ownership is logical. A command transaction can change multiple module-owned records through their service interfaces. The room is the write consistency boundary. All API replicas accept commands and rejoin traffic without session affinity. Socket connections hold transient delivery state on the connected replica.

## Bid and recovery path

1. The gateway authenticates the socket, validates the command envelope, and applies limits. The acquisition handler locks the room row, authorizes the current actor, applies a typed mechanism and rules, and writes the state, receipt, ordered event, and pending publication in one PostgreSQL transaction.
2. After commit the gateway can acknowledge the sender. The relay publishes committed, room-visible events to Redis Streams. Acknowledgements and broadcasts can arrive in either order. Clients and gateways use room sequence for state and command ID for pending results.
3. A fresh gateway loads a snapshot or replays missing events from PostgreSQL. Redis loss can delay fanout while gateways recover through bounded reads from the primary. Redis eviction, failover, and relay duplication cannot change gameplay.
4. Workers execute durable timers and bot jobs using the same room boundary. No web process owns an auction clock.

## Extending acquisition

Rooms pin a ruleset, dataset, and acquisition mechanism. Shared policies cover identity, authorization, canonical commands, roster ownership, budget units where applicable, event sequencing, and recovery. Typed mechanism handlers own their own state, commands, and settlement effects. Use an explicit registry and validated rule payloads before adding another mechanism. Avoid a configurable scripting language or network service boundary for launch.

| Mechanism | Workflow and settlement boundary | Plan |
| --- | --- | --- |
| English auction | Open a lot, accept ascending bids, close at deadline, award or mark unsold. One room transaction settles the lot. | IPL launch. Other leagues may reuse it with their own pack and verified data. |
| Draft | Open a pick for the eligible team, allow a pick or time-out, advance order and apply a roster acquisition. The same room boundary protects turn and ownership. | Future. Validate with a snake-draft fixture before claiming draft compatibility. |
| Transfer | Propose, accept or decline, apply eligibility and effective-window checks, then exchange linked roster and budget effects atomically. | Future within one room or competition aggregate. Cross-competition transactions need their own design. |

BBL, WPL, football, and kabaddi expansion depends on each competition's verified acquisition rules and licensed data. A different league should not require forking the room, transport, or squad modules. Keep event and command contracts independent of Redis. Extract deployments or split storage only after a measured bottleneck and a plan to preserve the room transaction boundary. [Scalability](SCALABILITY.md#scaling-triggers)
