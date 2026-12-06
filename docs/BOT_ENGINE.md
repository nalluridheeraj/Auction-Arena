# Bot engine

Status **Proposed** · Versioned, deterministic heuristics · [Auction rules](AUCTION_ENGINE.md)

## Goals and fair inputs

Solo fills nine bot seats. A hybrid start fills only empty seats after the joined humans ready up. Bots have the same budget, roster constraints, deadline and increment rules as humans. They receive a participant view of the active lot, price history, visible squads, purses, rules and approved statistics. They never see a human's queued bid, unacknowledged command, session, or private interest in an athlete. Expose bot seats in the interface. Keep valuation settings and the seed server-side until the approved postgame disclosure policy applies.

## Valuation and action

1. Derive a baseline using normalized, season-scoped performance features and sample sizes supplied by the sport policy. Missing metrics lower confidence and move the estimate toward a role baseline. Unsupported or disputed values remain absent.
2. Adjust by a bot profile's role coverage, scarcity, projected roster value, opportunity cost, budget pace and weighted preference. Profiles use different transparent tuning coefficients, e.g. a role-focused bot saves purse for a missing category while a value profile prefers a lower premium relative to alternatives.
3. Cap willingness to pay at the affordable price from shared constraints and the versioned valuation. Derive the next legal price from the same policy as the client. Pass if it exceeds the cap, violates quotas, comes from the current leader, or would crowd out reserved funds.
4. Draw reaction delay and tie order from the server-owned room seed, profile version, lot, seat, and observed state sequence. The worker waits through the durable job. With no schedulable candidate it waits for fresh room state. Start runs with a tuned, bounded reaction window and a deadline guard so bots cannot routinely snipe near cutoff. The proposed first tuning range is 400–1,800 ms, with a 250 ms guard.
5. Submit `PlaceBid` as a stable bot actor with an internal idempotency key. The engine rechecks sequence, leader, amount, rules, eligibility, purse, and deadline before applying it. Discard stale decisions and replan from the newer state. Worker outages do not grant bots extra time or any bid advantage.

## Scheduling and reproducibility

Use one `BOT_TICK` slot per active room. On lot open or a new lead, update a durable generation to request a plan using that room sequence. The bot worker reads the committed participant projection and scores eligible bot seats outside the room write transaction. It schedules the earliest candidate's attempt for an absolute due time, measured from the triggering state change. Discard attempts that missed their safe reaction window. Update the job only for its matching claim and generation. When due, the selected bot attempts the shared command with expected lot/sequence and generation. A new lead supersedes prior plans, and any duplicated attempt reuses its stable command ID. Budget ordinary bid evaluation and close work separately so bot CPU pressure cannot delay timers.

Keep a versioned seed, profile IDs, ruleset and dataset checksums, and structured reason codes for tuning. Given the same versions, seed, and observed event/state and timing trace, a replay should produce the same candidate decisions and reaction targets. Production arrival times can produce different outcomes. Sample logs without private user data. Track pass reasons, planning lag, retries, spend and role coverage by profile and by pack version. No model service is required on the bidding path.

## Acceptance

- Across 1,000 seeded full simulation runs, bot-generated commands cause zero budget, quota, deadline or ownership violations. Runs include sparse data, low purses and all roles filled.
- For a balanced synthetic pool with feasible squad completion and fixed seeds, at least 95% of bot squads meet the configured minimum roster. In mirrored matches with swapped seat order, at least two tuned profiles improve median per-seat normalized test-squad score by at least 10% over a seeded random legal bidder. Fix the evaluation score formula and fixture before tuning to avoid measuring against a moving target. This benchmark does not require player-facing rankings.
- Identical fixture replays produce identical candidate decisions in all runs. Force stale jobs and a worker restart to verify neither duplicates a bid nor submits a superseded plan.
- On the warm preview profile, measure bot planning CPU time and due-to-dispatch lag. Target p95 ≤ 10 ms for room evaluation and p95 ≤ 100 ms for dispatch lag while the process and database are healthy. Bid latency and close correctness must still meet [the shared preview gates](SCALABILITY.md#preview-workload-and-service-objectives).

## Phase 2 implementation

The hosted-preview design uses one durable next-action timestamp on the open lot. The timer runner locks the room, checks the current deadline and job eligibility, and evaluates at most nine candidates for that lot. This keeps settlement and bot actions serialized with human bids. The future multi-worker design can move expensive valuation outside the room lock if measurements justify it.

Classic and Sprint both pin fictional dataset versions and individual roster policies. Three profile versions use valuation and role coverage to decide willingness to pay, with supported bids checked by the same eligibility and affordability policy as human bids. A server-only seed and room sequence set reaction times and ties. The minimum-roster reserve uses the edition’s reserve floor. The browser reports an incomplete squad when the target is missed.

### Independent bidding plans

New solo rooms use the v2 bot profiles. Each lot gives a small group of teams a private appointment based on roster need, price, player fit, and the room seed. The same teams can pass different lots, and a lot may draw a single bidder or no bids. A team that takes the lead can make only a limited number of counters after being displaced. Unchanged bidders keep their original appointment when possible, and can drop out when the new price passes their ceiling. High-interest bots occasionally jump one increment within the same rules as human bids.

The open lot stores the private plans and the earliest next appointment in PostgreSQL. The runner rechecks the lot, deadline, and shared bid rules under the room lock. This makes staggered bids and passes recoverable after restart. The original v1 behavior stays pinned to rooms created with those profiles, so a deployment cannot change their opponents mid-game.

The v2 tests cover quiet, single-bidder, and contested lots, timing variation, counter limits, and squad completion across seeded full simulations. The v1 valuation benchmark is kept for the rooms that use those profiles.
