# Scalability and free-tier operating limits

Status **Proposed** · **₹0 per month** · Single hosted preview · Provider terms checked December 5, 2026

## Accounts and cost controls

| Service | Preview use | Published limits and expected cost |
| --- | --- | --- |
| Render Hobby + Free Web Service | One Singapore service for the SPA, API, WebSockets and in-process job runner. Use the included `onrender.com` address. | ₹0 with no payment method. One instance, 750 free instance-hours per workspace/month, and 5 GB included outbound bandwidth on Hobby. The service sleeps after 15 minutes without incoming traffic and commonly takes about one minute to start. Workspace bandwidth also counts WebSocket responses and service-initiated traffic. Confirm the included build quota in the workspace. [Free service limits](https://render.com/docs/free) · [Hobby bandwidth](https://render.com/blog/better-pricing-for-fast-growing-teams) · [Bandwidth accounting](https://render.com/docs/outbound-bandwidth) |
| Neon Free | One Singapore PostgreSQL project with scale-to-zero. Use PostgreSQL only. | ₹0 without a credit card. 100 CU-hours/month, 1 GB PostgreSQL storage, and 5 GB/month public transfer per project. Idle compute suspends after five minutes. Exhausted compute or transfer can suspend access until the next billing period, and storage exhaustion can block growth. [Neon Free plan](https://neon.com/docs/introduction/plans) |
| GitHub Free | Repository, standard GitHub-hosted CI runners for the public repo, and an OAuth App for sign-in. | ₹0 for this configuration. Keep CI artifacts small and temporary, and use the provider usage page to confirm applicable quotas. [Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage) · [OAuth Apps](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps) |
| Local Docker and storage | Integration and load tests, `pg_dump` restore drills, and permitted data imports. | ₹0 in new provider charges. Use existing hardware and encrypted storage. |

The preview runs in Singapore on a Render Hobby workspace with no card on file and a dedicated Neon Free project. The manually configured Render service has automatic deploys off. Its direct PostgreSQL connection uses the Debian CA bundle with `sslmode=verify-full`. The hosted startup uses the existing migration lock to install the 202-player Cricsheet edition idempotently after schema migration. New rooms pin its content-addressed dataset. Hosted services use the packaged manifest and make no request to a separate data API during play.

Use permanent Free plans. Before hosting, verify account tiers and quota behavior in each dashboard. Leave payment methods and automatic upgrades off, use provider URLs, and decline add-ons, paid data feeds, paid builds and trial-only services. If signup or verification requires enabling billing, defer hosting and run locally. With no payment method, Render documents suspension after included bandwidth is exhausted and a pause on new builds after included build minutes are exhausted. [Render billing FAQ](https://render.com/docs/faq#all-of-my-services-run-on-free-instances-can-i-still-be-billed)

Review metered usage after each test window and weekly during the preview. When any metered allowance reaches 70% usage, reduce admission and skip nonessential builds. At 85%, stop new rooms and sign-ups, drain active rooms while sufficient quota remains, and pause hosted access if usage is still climbing. For the 1 GB database cap, plan archiving and expiration well before 0.85 GB. Cap pilot catalog size, queries, log volume, socket buffers and user sessions. Preserve active receipts and export a permitted recovery backup while access is available. At 0.25 CU, 70 CU-hours is about 280 hours of running compute. Measure actual usage, including idle tails and any autoscaling. Stop polling when rooms and authenticated subscriptions are idle. Provider usage meters and delayed reporting make the no-billing account configuration the hard spend guard.

## Preview workload and service objectives

Initial admission cap **20 concurrent WebSockets and three active rooms**. Room discovery is available to the admitted cohort or, if `ARENA_GUEST_ACCESS=1`, to visitors with an automatically issued guest session. A single instance issues at most 30 new guest sessions per minute. Private room membership and the existing live-room and WebSocket caps still apply. Run a 30-minute warm test at 5 admitted bids/s with 10/s for a 60-second burst. Include all four modes across scenarios, paired ten-human rooms, mixed human and bot seats, duplicate retries and a close/extension race. Run hosted smoke and small cohort tests inside provider usage limits. Use Docker for repeatable sustained, fault, and multi-gateway testing.

| Gate | Proposed pass condition |
| --- | --- |
| Warm bid acknowledgement | Client send to committed acceptance or deterministic rejection p95 ≤ 300 ms and p99 ≤ 750 ms with an India-based test client. Record measured RTT and unexpected failures. |
| Warm delivery and close | Commit to delivery to synced online clients p95 ≤ 350 ms. Deadline to close commit p95 ≤ 500 ms with a healthy runner. |
| Warm reconnect | Simulate 20 simultaneous reconnects with jitter. Once the API and database are healthy, all 20 resume within 5 s with replay or a snapshot. |
| Correctness | Zero invalid transitions, duplicate awards, overspends, or lost committed bids in application restart drills. Test lost acknowledgements and overdue job recovery on real PostgreSQL. |
| Hosted quotas | Both providers remain below 70% of metered ceilings during initial preview measurement before opening wider enrollment. A complete hosted test includes an idle wake. Record startup time separately and show a starting/reconnecting state. |

The workload is a test target. A single service can cold-start, restart or pause on quota, so the preview has no uptime or commercial support commitment. For scale context, 3,000 outbound event deliveries/s at 0.8 KiB each for two hours/day would send about 494 GiB/month in event payload alone, before assets and snapshots. This exceeds Render Hobby's 5 GB allowance.

### Local pilot results

On December 7, 2026, the local drill ran three concurrent rooms and 20 WebSockets using fictional players and an isolated PostgreSQL schema. It admitted 600 commands over two minutes at five per second and another 600 over one minute at ten per second. All 1,200 commands received a result. There were 1,159 accepted bids and 41 expected rejections for stale price or insufficient purse. The server refused a 21st socket and a fourth running auction.

| Measurement | Local result |
| --- | ---: |
| Bid acknowledgement · p95 / p99 | 63 / 94 ms |
| Event timestamp to client receipt · p95 | 27.56 ms across 10,530 deliveries |
| Deadline to lot close · p95 | 61.21 ms across 11 closes |
| Restart to database readiness | 3.05 s |
| All 20 clients resumed after readiness | 437 ms |

The restart drill replayed a dropped acknowledgement with its original command ID, recovered an overdue lot, reconciled purses and found no duplicate lot-close events. Reproduce it with `python pilot_check.py` from `apps/backend`. The [run instructions](../README.md#local-multiplayer-readiness-drill) include the 30-minute variant. The figures cover a single local instance. Hosted cold starts, remote latency and provider quotas remain open.

### Sustained local pilot

On December 7, 2026, the same isolated drill sustained 20 sockets and three active rooms for 30 minutes at five bid commands per second, followed by a one-minute burst at ten per second. All 9,600 commands received an acknowledgement. Of these, 7,261 were accepted and 2,339 received expected price, purse or roster-limit rejections. The server refused a 21st socket and a fourth active auction.

| Measurement | 30-minute run plus burst |
| --- | ---: |
| Bid acknowledgement · p95 / p99 | 63 / 94 ms across 9,600 commands |
| Event timestamp to client receipt · p95 / p99 | 31.86 / 59.21 ms across 68,726 deliveries |
| Deadline to lot close · p95 / p99 | 58.73 / 107.20 ms across 180 closes |
| Restart to database readiness | 2.94 s |
| All 20 clients resumed after readiness | 469 ms |

The restart recovered an overdue lot, returned the original receipt for a retransmitted command and reconciled all purses without duplicate settlement events. The run used fictional players and loopback networking. It establishes the local pilot baseline. Cross-device HTTPS validation, hosted latency, provider idle wake and quota measurements remain open.

## Recovery

| Failure | Expected behavior and gate |
| --- | --- |
| App restart or idle sleep | Reopen the same origin. Show the last confirmed state while waiting. Fetch a snapshot or event replay after reconnect, resend unresolved command IDs, and reconcile overdue timers. Record both warm reconnect and actual time to first healthy response on cold start. |
| PostgreSQL suspension or timeout | Disable bids until access returns. Retry unresolved commands using their original IDs and avoid open-ended retry loops. When access returns, verify receipts and apply overdue jobs once. Time already elapsed remains elapsed. |
| Monthly quota exhaustion | Use local mode during provider suspension. Keep the service on its Free plan and reopen hosted access after the quota resets or usage is reduced. Inform the preview cohort through its normal support channel. |
| Data loss or operator error | Before external testing, make an encrypted logical backup and prove restore on local PostgreSQL. Repeat backups after material config or catalog changes and on active pilot days while quota allows. Record restore time and backup age. Full provider failover and regional recovery are outside the preview acceptance test. |

## Scaling path

Keep the durable command and room-event contracts. First measure socket memory, PostgreSQL lock time, head-query volume, frame bytes and job lag. Reduce payloads and query count or lower admission when a preview limit is reached. Reproduce higher loads locally with multiple gateways and a dedicated worker. Add Redis Streams for cross-instance fanout and Lua for shared limits in that future topology while keeping PostgreSQL authoritative. Treat 5,000 concurrent hosted sockets as a long-term design target that requires a new capacity and cost decision within the user's funding constraint.
