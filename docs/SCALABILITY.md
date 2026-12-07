# Scalability and deployment

## Preview scope

The preview uses one application process, PostgreSQL for authoritative state, WebSockets for live delivery, and a bounded in-process auction runner. Admission is limited to three active rooms and 20 concurrent sockets. Do not run multiple independent auction runners against the same database until distributed ownership and event fanout are implemented.

## AWS topology

The prepared deployment uses one Amazon Linux 2023 t3.micro in us-east-1, Standard CPU credits, 16 GiB encrypted gp3 storage and one public IPv4. Ingress allows only TCP 80 and 443. Docker runs PostgreSQL on a private network with verified TLS, one FastAPI process and Caddy for public HTTPS/WebSockets. Database credentials are generated on the instance. No existing hosting credentials or room state are copied. Use an immutable Git revision. See [bootstrap and operating instructions](../infra/aws/README.md).

A free sslip.io hostname follows the public IP. It depends on that DNS service and must be updated after an IP-changing stop/start. The database persists on the encrypted root disk, so instance replacement needs a verified backup and restore. This is a single-host preview with no high-availability guarantee.

## Cost boundary

The budget is zero out-of-pocket charges. Use only an eligible AWS Free plan and never upgrade it to a paid plan. AWS Free-plan access is time/credit limited. Verify eligibility and usage privately before resource creation. Do not publish account balances, account identifiers, payment information, expiry dates or verification status. Public service prices, architecture and deployment instructions may be documented. Avoid NAT gateways, load balancers, paid DNS, additional instances and other unnecessary resources. Keep a permanent-free fallback available.

## Acceptance and recovery

Before reporting a deployment live, verify a trusted HTTPS response from `/ready`, guest-only configuration, both auction catalogs, and two independent guest sessions joining one private room. Exercise live bidding and reconnection. These checks do not establish physical multi-device testing or production capacity. Keep one worker per database. Back up before destructive maintenance. Stop admitting new rooms before quota exhaustion and preserve committed receipts and events.

Warm objectives remain bid acknowledgement p95 <= 300 ms and p99 <= 750 ms, committed delivery p95 <= 350 ms, and reconnect within five seconds after readiness. Measure the actual remote client RTT and distinguish cold starts from warm results. Run sustained load and failure drills locally. No production-scale claim follows from preview smoke tests.

## Scaling path

Measure PostgreSQL lock time, socket memory, event throughput, payload size and job lag first. Add distributed worker ownership and durable cross-instance fanout before horizontal scaling. Redis Streams and compatible shared limits can support that later topology while PostgreSQL remains authoritative. Larger hosted capacity requires a separately approved cost decision.

## Release validation

Six hosted tests passed against a new disposable local PostgreSQL instance for this change. They cover guest sessions, verified database TLS, immutable snapshot validation, the 202-player fresh-squad auction and a Mini Auction room with verified retained squads and purses. Public checks remain required after launch.
