# Low-level design

Status **Proposed** · [Database](DATABASE.md) · [API](API_SPEC.md)

## Layout and dependencies

Use `apps/web` for React features (`lobby`, `live-room`, `squad`) and `apps/backend` for FastAPI, domain modules, worker entry points, and Alembic. Add local Docker Compose and GitHub Actions during the scaffold phase. Within each backend module, use typed application services around pure policy and small repository interfaces. Keep the transaction owner at the command boundary. Transport never calls another module's ORM models directly. Start with one package per owning module and add folders when functionality warrants them.

## Command transaction

For an existing room, use one short `READ COMMITTED` transaction. Lock `rooms.id` with `SELECT … FOR UPDATE` before reading authoritative room state for a mutation. Lock ordering is room first, then subordinate writes in stable key order. Any user command, timer, bot write, or moderator action modifying room state follows this contract. Room creation and code-based joining acquire a unique account-scoped receipt key before creating or locking a room. Claim that key in the same transaction, check conflicts and repeat results, and recheck invite validity under the room lock for a new join. Room-scoped commands do not acquire account-scoped receipt locks.

1. Parse and rate-limit the request at ingress. After locking, authorize the actor within the room. Authorization or abuse-layer denials do not create a gameplay receipt. Choose an actor identifier stable across retries and devices.
2. Read the command receipt keyed by scope, actor, and command UUID. Return its committed result if the canonical payload matches. Return `IDEMPOTENCY_CONFLICT` for a different payload. Do this before time, lot, or rule validation, including after the room becomes terminal.
3. Read PostgreSQL `clock_timestamp()` once and evaluate the command on the locked state. Capture expected lot, deadline, or sequence for internal jobs. Record deterministic business rejections with their reason in the receipt, without a room event. Roll back on transient errors, return a retryable result, and reuse the ID if retried.
4. For an accepted transition, persist domain effects, increment `rooms.last_seq` once, add a room event of that sequence and its outbox row, update durable jobs as required, and persist the receipt. Keep external network calls out of this transaction. Retain participant access to receipts after room completion during the replay support window.
5. Commit, then return the result. A timeout during commit is an unknown outcome. A repeat with the same UUID checks the receipt before evaluating the command again.

## Workers and fanout

- Keep at most one `ROOM_TIMER` job and one `BOT_TICK` slot per room. Claim due rows in a short dedicated transaction with `FOR UPDATE SKIP LOCKED`. Stamp a lease expiry and unique claim token. Commit and release claim locks before starting a room command. A generation increments when the room replaces a job. Check it on application and use generation plus token for claim completion or rescheduling, so an expired worker cannot clear a replacement job.
- The timer holds the expected lot/deadline for closing, or the expected active state and lot order for opening. Use stable internal IDs from job slot, generation, and action. A too-early timer run changes only the schedule. The future command remains eligible. Lease expiry and retry recover a crashed worker. Alert on growing due lag and repeated durable-job failures. [Auction engine](AUCTION_ENGINE.md#clock-and-settlement)
- Lease pending outbox rows in short batches. Outside the claim transaction append the room-visible envelope to a bounded Redis Stream, then mark the outbox row delivered using the claim token. A relay crash can repeat the append. Old leases expire and retries back off. Exhausted retries alert and leave records available to recover. Marking a row delivered only means Redis accepted the append.
- Every gateway reads its own Stream cursor and filters by local subscriptions. Redis offsets are internal. Track a per-room delivered sequence and dispatch from the Stream for the next expected sequence. On a gap, missed notification, or restart, fetch the missing ordered range from PostgreSQL. Reconcile stream silence using batched primary head checks for locally active rooms at a proposed two-second interval. Coalesce catch-up across sockets in the same room and cap degraded read throughput.

## Client synchronization

Zustand holds normalized room state, `lastAppliedSeq`, server clock offset, and a pending command map. Keep pending command IDs and their immutable payloads in per-tab session storage for recovery after a refresh. Clear them on logout or room exit. Derive countdowns locally with periodic server-time samples and derive displayed bid eligibility from the last confirmed room state.

On connect, establish the subscription and buffer concurrent notifications, then read a consistent PostgreSQL high-water mark with snapshot or replay. Send a `sync.complete` through that boundary, process queued events above it in sequence, and check the primary again for missed newer events. On socket loss or a sequence gap, disable bid controls while recovering. A duplicate sequence is ignored. After sync, retry pending IDs subject to session and room authorization. Receipts resolve pending UI even with no new event. Handle visibility changes by refreshing server time and syncing if the connection is stale.

## Verification matrix

| Layer | Tools and cases |
| --- | --- |
| Pure domain | Pytest with deterministic clocks and seeds. Cover rule/purse boundaries, extension cap, price grid, privileges, equivalent replay, seeded bot evaluation, and two synthetic packs. |
| Integration | Real PostgreSQL and Redis-compatible fixtures. Drive concurrent bids/close, duplicate command after lost ACK, uniqueness constraints, cross-gateway fanout, outbox crash after append, out-of-order delivery, Redis wipe, worker crashes, and lease fencing. |
| Client and journey | Reducer tests for duplicates and gaps. Playwright for mobile modes, keyboard and accessibility behavior, networking, auth expiration, and reconnect across gateways. |
| Load and faults | k6 with production-like infrastructure and payloads. Apply the standard room mix and burst pattern, force failures, and compare durable state with observed acknowledgements. [Scalability](SCALABILITY.md) |
