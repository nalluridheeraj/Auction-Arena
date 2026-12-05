# Scalability and operating costs

Status **Proposed** · AWS Mumbai (`ap-south-1`) · All targets require measurement

## Launch workload and service objectives

Use production-like TLS, cross-AZ traffic, event payloads, database indexes and a shaped India client profile with approximately 80 ms network RTT. Run a 15-minute ramp, a 60-minute steady load, a 60-second burst while steady, then a separate two-hour soak. Use a real browser cohort to confirm timing measured by k6 matches the user path.

| Dimension | Test or pass threshold |
| --- | --- |
| Connections and rooms | 5,000 concurrent human WebSockets across 750 active ten-seat rooms. Test all-human and mixed rooms, including solo, with 2,500 bot seats across the mix. |
| Bid traffic | 150 admitted bid commands/s combined from humans and bots, 300/s for the 60-second burst. Include legal bids, duplicate retries and business rejections. Separately generate up to 25 room progress events/s. Include a hot room at 12 admitted bids/s during an open lot. |
| Bid response | In normal steady and burst tests, client send to committed accepted or deterministic rejected receipt p95 ≤ 150 ms, p99 ≤ 350 ms. Count timeouts and unexpected server errors separately, targeting < 0.1% of admitted commands. |
| Fanout and close | PostgreSQL commit to delivery to online synced recipients p95 ≤ 250 ms and p99 ≤ 500 ms. Normal deadline to close commit p95 ≤ 300 ms. Time and record each hop, including relay lag. |
| Reconnect | 1,000 reconnects over 30 s, with jitter after network restoration. At least 99% of valid sessions sync successfully within 5 s and p95 ≤ 2 s, including replay and full snapshots. |
| Availability and integrity | Monthly target ≥ 99.9% of eligible live-room request and resume attempts complete successfully, excluding user disconnects, malformed/unauthorized or rate-limited requests. Count planned downtime against availability. Zero invalid committed transitions or acknowledged state lost in a tested single-AZ failover. |

Use client probes, request and commit timestamps, metrics for room row lock wait, DB pool queuing, outbox age, fanout lag, socket queue length, and job due delay. Record CPU, RSS, file descriptors, Redis memory/throughput and PostgreSQL I/O/WAL during the tests. Use low-cardinality labels. A room ID belongs in sampled logs or traces, not a global metric label.

## Recovery and scaling

| Failure | Expected behavior and gate |
| --- | --- |
| Gateway crash or rolling deploy | No affinity. Drain existing sockets gracefully with resume hints. Reconnect elsewhere and verify pending command receipts and snapshot/replay. |
| Redis loss or trimmed Stream | Reconcile bounded PostgreSQL head reads and recover ordered room state from durable events. Enforce admission limits during degraded fanout. Existing room deadlines continue. Verify restored fanout ≤ 60 s after Redis becomes healthy, with zero durable gameplay loss. |
| Worker restart | Persist timers and outbox work. Reclaim expired jobs, compare generation and expected state, and process overdue work idempotently. Verify workers make progress within 30 s after a worker replacement is healthy. |
| PostgreSQL single-AZ failover | Temporarily reject or retry commands while the writer is unavailable. Target acknowledged gameplay RPO 0 and service RTO ≤ 120 s from loss of the writer in a production-like exercise. Confirm eligibility checks, receive the same receipts after recovery, and reconcile overdue jobs. |
| Regional loss or operator corruption | Exercise restoration from a daily encrypted cross-region backup and local PITR as applicable. Initial region-disaster planning targets RPO ≤ 24 h and RTO ≤ 24 h. Restore in isolation and verify data before reopening traffic. |

Deploy stateless ECS/Fargate HTTP and WebSocket tasks across two AZs and separately autoscale same-image workers. Use RDS PostgreSQL Multi-AZ and a Redis-compatible ElastiCache deployment with failover. Use one bounded command pool per task with a separate worker/read budget. Set `max_tasks × max_connections_per_task` plus migrations, workers and administration below 70% of available database connections until measured. Admission controls bound per-connection write buffers, queue lengths, and snapshot work. Prefer current state replay over buffering every update for slow devices. Target a bounded two-second head reconciliation cycle and validate this extra database traffic at peak.

### Scaling triggers

- Add gateway capacity when sustaining over 70% of the validated socket or CPU limit per task for five minutes. Keep surge capacity for reconnects and a two-AZ minimum. Exercise connection draining before relying on scaling down.
- Add workers or optimize work claims when outbox age p95 exceeds 100 ms or due-job dispatch lag p95 exceeds 100 ms for five minutes with healthy storage. Preserve separate timer capacity. Check connection headroom first.
- Optimize PostgreSQL queries and transaction time when lock wait p95 exceeds 25 ms or DB CPU exceeds 70% for 15 minutes. A hot room stays serialized. Enforce bounded ingress and tune its critical section before considering a different storage model.
- Partition room streams or add stream routing if gateways spend more than 25% CPU reading events they do not deliver in repeated launch-load runs. Consider room-ID sharding only if primary write capacity stays above 70% at expected peak after tuning. Keep every room, job and ledger mutation on one writer. Multi-region writes need a separate decision.

## Monthly cost model

Illustrative USD/month planning allowances for Mumbai on-demand infrastructure, 730 hours/month, checked against the official service pricing models on December 5, 2026. Stage assumes one small gateway and worker, single-AZ PostgreSQL, a single cache node, and low traffic. Launch assumes three to six gateway tasks and two worker tasks, starting at 0.5–1 vCPU and 1–2 GiB/task, a small Multi-AZ RDS instance with 50–150 GB gp3, two cache nodes, and approximately 100–600 GB/month outbound traffic. The test decides actual instance classes and baseline task counts.

| Cost driver | Stage USD/month | Launch USD/month | Billing inputs |
| --- | ---: | ---: | --- |
| ECS Fargate | 45–100 | 120–300 | Task-hours × vCPU and RAM rates, plus additional task storage if required |
| RDS PostgreSQL | 45–110 | 180–420 | Instance-hours, Multi-AZ configuration, storage, I/O if applicable, backups |
| ElastiCache | 20–55 | 50–160 | Node-hours, replica, Redis-compatible engine choice and data transfer |
| ALB, CloudFront, AWS WAF and DNS | 25–60 | 45–130 | ALB-hours, load balancer capacity units, edge requests, WAF rules and DNS allowance |
| Network, backups and operations | 25–75 | 60–230 | Egress, inter-AZ traffic, NAT or endpoints, logs, metrics, backup copies, registry and storage |
| **Total per environment** | **160–400** | **455–1,240** | Stage is additional while it runs. |

For sensitivity, 3,000 deliveries/s averaging 0.8 KiB for two hours/day over 30 days is about 494 GiB of payload, before framing and snapshots. Model NAT and endpoint alternatives, CloudWatch ingestion and high-traffic WebSocket egress explicitly. The allowances exclude data and asset licensing, identity-provider charges, GitHub Actions overages, staff time, taxes and credits. Before provisioning, price the chosen SKUs and both traffic tiers in the AWS calculator, confirm DNS and edge charges, and set budgets at 70%, 90% and 100% of the approved ceiling. [AWS Pricing Calculator](https://calculator.aws/) · [Fargate](https://aws.amazon.com/fargate/pricing/) · [RDS PostgreSQL](https://aws.amazon.com/rds/postgresql/pricing/) · [ElastiCache](https://aws.amazon.com/elasticache/pricing/) · [ALB](https://aws.amazon.com/elasticloadbalancing/pricing/) · [AWS WAF](https://aws.amazon.com/waf/pricing/)
