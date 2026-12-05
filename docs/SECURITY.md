# Security and fair play

Status **Proposed** · Account-based social game · No real-money workflows

## Identity and room authorization

- Use a managed OIDC provider with Authorization Code + PKCE, redirect URI allowlisting, and state/nonce checks. Store opaque session token digests server-side. Use a host-only Secure, HttpOnly, SameSite=Lax cookie. Rotate the session on sign-in and revoke it on logout or compromise. Use CSRF protection on REST mutations.
- Authenticate on WebSocket upgrade, enforce an exact Origin allowlist and negotiated version, and check active session and membership on every state-changing command. Recheck connections at least every 30 seconds for expiry or access loss, including idle clients. An active human seat remains assigned to its account so it can reconnect without relying on an old socket or code. Source `accountId` and seat from the server session and membership. Allow command replays only for the same authorized actor and scope.
- Generate ten-character codes with a uniform cryptographic random generator over an unambiguous 32-symbol alphabet (50 bits). Normalize once, store a keyed digest under a unique constraint, and regenerate on collision. Restrict codes to lobby admission, expire them after the approved lifetime (proposed 24 h) or at room start/cancellation, and never log them. Store the private creation response encrypted solely for authorized retry of that operation. Coordinate invite digest key rotation with invalidation of outstanding codes before issuing under a replacement key to preserve uniqueness across active codes.
- Public room listing omits join codes and internal membership IDs. Other room reads, result requests, sequence resumes and socket upgrades require membership. Private rooms are unlisted. Server responses and room broadcasts omit session information and bot internals.
- Require role-based access and MFA for operational moderators and data reviewers. Audit active-room termination, data approval, account restrictions, rights withdrawals and key rotation. Operations can close access or cancel a room through audited commands. Historical bid and sale events are append-only.

## Abuse and runtime isolation

| Risk | Proposed controls |
| --- | --- |
| Credential abuse and invite guessing | Edge controls plus account and IP limits, generic failures, progressive throttling, and alerts on anomalies. Initial invite threshold is 5 failed attempts/min/account and 20/min/source IP, tuned from staging data. Fail closed for private code joins if distributed throttling and its fallback are unavailable. |
| Socket flooding and slow consumers | Bound message size (initially 8 KiB per inbound command), parse strict schemas, cap sockets per account and enforce account/room/per-connection bid limits. Use Redis Lua buckets for atomic shared limits. Cap in-flight writes and outbound queues and disconnect clients that cannot keep up. On Redis failure, apply conservative per-replica admission limits with a bounded DB pool. |
| Race, replay, and manipulation | A shared authoritative transaction and clock, receipt replay with payload comparison, monotonic room sequences, and identical rule enforcement for humans and bots. Log anomalies and suspend through a trusted moderation process. |
| Lobby abuse and collusion | Public discovery and room creation caps, explicit bot labels, stable seats, privacy-safe reporting, and reviewable match records. Avoid user-controlled rich text at launch. Treat any detection heuristics as review signals. |
| Origin bypass and data exfiltration | TLS end to end, CloudFront-to-ALB HTTPS with a rotating origin header and the CloudFront origin-facing prefix list, a private database/cache network, least-privilege security groups and scoped AWS roles. Resolve client addresses from trusted forwarding headers. Apply AWS WAF at the HTTP edge and validate and limit application frames inside FastAPI. [CloudFront ALB origin restrictions](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/restrict-access-to-load-balancer.html) |
| Supply chain and source imports | Locked dependencies, review for schema and infra changes, least-privilege GitHub Actions with AWS OIDC, pinned third-party actions, dependency and secret scanning. Store runtime credentials in an AWS secrets service. Process allowed data files offline with parser/resource bounds and no untrusted outbound requests from the import environment. |

## Privacy and operations

Minimize account data and omit authentication material, invite codes, raw player source documents, and private valuations from logs and telemetry. Limit operator access to event history, define retention and deletion before beta, and redact user-facing identity in retained results as appropriate. Keep service and backup data encrypted, and avoid using production accounts in staging. Align result and receipt retention with [Database](DATABASE.md#index-and-storage-strategy).

Alert on repeated room-code failures, unauthorized access, unusual bid rates, outbox backlog, and ledger mismatches. For suspected compromise, revoke sessions or disable joins, preserve restricted audit records, rotate affected credentials, and verify state before reopening traffic. Exercise both failover and backup recovery. [Scalability](SCALABILITY.md#recovery-and-scaling)

## Release checks

- Verify cross-account room reads and bids, code guessing with controlled limit tests, unauthorized WebSocket Origin, expired and revoked sessions, client-supplied seat rejection, and replay of both identical and conflicting payloads. Assert zero unauthorized reads or state changes across the matrix.
- Confirm public responses, proxy logs, event payloads and analytics carry no room codes, session credentials or restricted athlete fields. Verify invite codes appear only in authorized non-cacheable responses, session material travels only over TLS, and key rotation invalidates affected access paths.
- Run dependency and secret scans, review privileged roles and origin routing, and rehearse a revoked session, queue overload, owner-only room recovery, and a backup restore before public beta.
