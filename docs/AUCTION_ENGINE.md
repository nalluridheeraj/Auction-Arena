# Auction engine

Status **Proposed** · Mechanism **ascending English auction** · [API contract](API_SPEC.md)

## State and configuration

A room moves `LOBBY → ACTIVE → COMPLETE`. A host can cancel in the lobby. A moderator can terminate an active room through an audited command, leaving previously settled results intact and voiding the current unsettled lot. Room terminal states are `COMPLETE` and `CANCELLED`. An active room runs at most one open lot. Lots move `QUEUED → OPEN → SOLD | UNSOLD | VOID`. A resale attempt opens a distinct lot for the same player only when the versioned rules allow it and the player remains unowned. The room completes after its lot order and permitted retries are exhausted. Results include roster completion and any shortfall.

A pinned ruleset declares its mechanism, team count, starting budgets and squads or their dataset references, currency and unit scale, price alignment and step policy, eligibility and quota policies, roster size limits, minimum-spend reserve policy, lot order, and timer/extension policy. Validate the entire pack and initial room state before start. The IPL 2027 pack supplies cricket roles and the sport-specific cap/eligibility policies through the Rules module. The core has no knowledge of IPL categories, franchise names, or numeric defaults.

## Authoritative bid

The serialized command runner and transaction order are defined in [Low-level design](LLD.md#command-transaction). Apply these rules at the post-lock PostgreSQL `clock_timestamp()` sample:

1. The room is active, the actor controls a participating seat, the command names the current open lot, and database time is strictly before its deadline. A current leader may not raise its own bid.
2. With no leader, the first bid must meet the listed reserve. Later bids must meet the next legal price under the current lead's increment band. The applicable policy checks price grid alignment and whether jump bids are allowed, and the engine derives the advertised next legal bid from that policy.
3. Compute affordability from settled spend and the proposed amount. Enforce maximum roster size, category or eligibility limits, and configured reserve for the remaining minimum roster. Use checked integer arithmetic. Reject if the seat cannot hold the proposed acquisition under the pinned policies.
4. Update the leader, amount, and any deadline extension. Write the bid, receipt, room sequence, and event atomically. A lead is a provisional commitment on the only open lot. Purse and owned roster change at award.

Validity is judged using the committed state visible under the room lock and the sampled database time. If equal minimum bids race, one can win that price and the later command is rejected at that price. Higher legal amounts may still succeed. A command that reaches the gateway early but waits past the deadline is late. Clients may use clock offset for display, but their timestamps do not affect validity. Application delays and temporary service interruptions never move deadlines automatically.

## Clock and settlement

- Store an absolute `deadline_at` and optional maximum `hard_deadline_at`. If enabled, extend the deadline on a valid bid in the configured window using `max(oldDeadline, min(hardDeadline, dbNow + extension))`. Require a finite cap and update the durable room timer in the bid transaction.
- The close job carries expected lot ID and deadline. It locks the same room, rechecks both, and may close at `dbNow >= deadline`. An obsolete job has no effect. An early worker reschedules for the same deadline. Multiple workers cannot settle the same lot twice.
- Closing with no leader produces `UNSOLD`. Otherwise the transaction debits the winning purse, inserts the roster entry, marks the lot `SOLD`, and creates the event. A failed consistency assertion rolls back the full transaction, alerts operations, and stops progression until reviewed. No moderator can manually rewrite a bid or sold lot.
- Only after closure may a later scheduled command open the next lot. Derive the new deadline from the actual committed open transition's database time sample. The gap between lots and any permitted unsold retry round come from the pack. When the free web service is asleep or the database is unavailable, pending jobs stay in PostgreSQL. An overdue close runs when service recovers. A new lot opened on recovery receives a full timer.
- Validate configured roster reserve independently of player supply. A reserve protects funds for future slots. Validate player supply separately when reviewing the launch pack and show explicit roster shortfalls.

## Rules portability checks

Test two synthetic auction packs with different capacities, price grids, quotas, opening budgets, and clock policies through the same core. Cover exact-cutoff bids, increments on band boundaries, duplicate commands after lot close, close vs. extension, caps, unsold retry and one owner per player. Post-launch, prove draft turns and transfer settlement through their own handlers, using the existing room and squad boundaries. [High-level design](HLD.md#extending-acquisition)
