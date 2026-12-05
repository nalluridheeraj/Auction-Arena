# Product requirements

Status **Proposed** · **IPL 2027 free-tier preview** · [Decision log](ROADMAP.md#phase-0-approval)

## Goal

Let a player build a squad under a consistent budget and eligibility rules, compete for players against humans or capable bots, and recover their seat and auction state when a mobile connection drops. Start with an admitted preview cohort and capped hosted capacity at ₹0. Preserve transaction and recovery correctness as the design grows. [Free-tier workload](SCALABILITY.md#preview-workload-and-service-objectives)

## Preview modes

| Mode | Room and seat behavior | Acceptance |
| --- | --- | --- |
| Solo | One signed-in player creates a private-to-owner session and competes against nine identified bots. | Starting a solo room always creates exactly one human and nine bots. One complete run from lobby to results is playable on mobile. |
| Public multiplayer | Browse waiting public rooms within the admitted preview cohort, join a free seat, ready up, and start a full human lobby. | Full, active, or cancelled rooms reject new entrants. Competing joins for the last seat award it once. Public discovery exposes limited lobby metadata. |
| Private multiplayer | Create an unlisted lobby, invite friends with a unique room code, and start a full human lobby. | A valid code admits an eligible account to a free lobby seat. An invalid or inaccessible code returns a generic error. Private rooms never appear in public discovery. |
| Hybrid | A public or private host explicitly enables bots and can fill open seats at start after all joined humans are ready. | A mixed room can start with two to nine humans in the proposed ten-seat launch pack. Bot seats show a badge. Human seats persist through disconnects, with no automatic bot takeover. |

The host and human entrants each have one seat. The host starts only when the lobby satisfies its mode requirements. Solo starts via the same server command path. For multiplayer, the start transaction freezes participants. Rejoining uses existing membership and works without a room code. Initial ten-seat settings belong to the IPL launch pack. Other packs may use a different capacity.

## Player experience

- **Lobby.** Display room visibility, mode, rules and dataset edition, seat assignments, readiness, and an invite action where appropriate.
- **Live auction.** Show the current player, reserve, leading bid, deadline, minimum next bid, remaining budget, roster constraints, and recent bids. Keep the main bid action reachable with one hand. Show pending, accepted, outbid, rejected, and resynchronizing states with clear text. Never display a pending bid as accepted.
- **Squad building.** Compare rosters, spend, category coverage, and completion status under a shared ruleset. Show simulation outcomes separately from historical auction outcomes. Comparative scoring and the default rules preset require approval.
- **Mobile.** With a 360 CSS-pixel viewport, play from lobby to results without horizontal scrolling. Put the timer and bid controls above the keyboard and safe-area inset. Use at least 44 by 44 CSS-pixel auction controls, visible focus, keyboard navigation, reduced-motion support, and status cues that do not rely on color. Announce meaningful changes without reading every timer tick.
- **Recovery.** During a connection loss or a hosted cold start, show the last confirmed state if available, disable additional bids, and visibly show startup or reconnect progress. On recovery, replay missed events or apply a consistent snapshot before re-enabling controls. Room clocks continue during individual disconnects. A missed acknowledgement is retried with the same command ID.
- **Player cards.** Show the statistic's season, scope, and update date. Distinguish unavailable values from zero. Use text-first team and player representations while asset rights are pending.

The preview includes all four game modes, an approved player-pool edition, final squad comparisons, and resume after a service restart. Its scope excludes real-money transactions, global rankings, user uploads, chat, spectators, and playable non-auction mechanisms. Later rulesets can implement draft picks and transfers independently.

## Preview acceptance

| Gate | Pass condition |
| --- | --- |
| Product | Playwright completes all four modes from lobby to results at 360 and 390 CSS pixels. It also covers last-seat races, code privacy, lost acknowledgements, second-device resume, deadline feedback, and enabled/disabled bid controls. |
| Correctness | Across at least 10,000 generated command traces and repeated concurrent real-PostgreSQL bid/close tests, zero duplicate acquisitions, overspends, post-cutoff new bids, duplicate accepted outcomes, or sequence gaps in committed history. |
| Performance | Meet the proposed 20-socket free-tier cap, warm bidding and recovery targets, cold-start test, and quota headroom checks. [Scalability](SCALABILITY.md#preview-workload-and-service-objectives) |
| Mobile | Verify keyboard-only operation and screen-reader status feedback on the auction path. On the agreed mid-tier mobile/4G profile, target p75 LCP ≤ 2.5 s and INP ≤ 200 ms for the lobby and live room, measured in controlled tests and tracked after launch. |
| Bots | Meet the budget and roster invariants plus the comparative quality gates in [Bot engine](BOT_ENGINE.md#acceptance). |
| Verified data | Every published auction-critical field has an approved zero-cost use grant and provenance. For a branded IPL preview, reconcile the player pool and starting squads, resolve critical conflicts, and explicitly mark missing stats. Use clearly labeled fictional editions for testing until approvals are secured. [Data release gate](DATA_SOURCES.md#release-gate) |
| Security and resilience | All required access-control checks pass. Restart, reconnect and local backup restore drills satisfy [Security](SECURITY.md#release-checks) and the recovery targets in [Scalability](SCALABILITY.md#recovery). |
