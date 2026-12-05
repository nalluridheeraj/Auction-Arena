# Security and fair play

Status **Proposed** · Account-based free-tier preview · No real-money workflows

## Identity and room authorization

- Use GitHub OAuth Authorization Code with S256 PKCE, a fixed callback, and single-use state. Use the provider's numeric user ID as the stable subject and request no repository scopes. Discard the GitHub access token after looking up identity. Store opaque app session token digests server-side, use a host-only Secure, HttpOnly, SameSite=Lax cookie, rotate it on sign-in, and revoke it on logout or compromise. Use CSRF protection on REST mutations. [GitHub OAuth web flow](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps)
- Authenticate on WebSocket upgrade, enforce an exact Origin allowlist and negotiated version, and check active session and membership on every state-changing command. Recheck connections at least every 30 seconds for expiry or access loss, including idle clients. An active human seat remains assigned to its account so it can reconnect without relying on an old socket or code. Source `accountId` and seat from the server session and membership. Allow command replays only for the same authorized actor and scope.
- Generate ten-character codes with a uniform cryptographic random generator over an unambiguous 32-symbol alphabet (50 bits). Normalize once, store a keyed digest under a unique constraint, and regenerate on collision. Restrict codes to lobby admission, expire them after the approved lifetime (proposed 24 h) or at room start/cancellation, and never log them. Store the private creation response encrypted solely for authorized retry of that operation. Coordinate invite digest key rotation with invalidation of outstanding codes before issuing under a replacement key to preserve uniqueness across active codes.
- Gate room listing to the admitted preview cohort. The public lobby response exposes only safe room metadata and available seats. Other room reads, result requests, sequence resumes and socket upgrades require membership. Private rooms are unlisted. Server responses and room broadcasts omit session information and bot internals.
- Require role-based access and MFA for operational moderators and data reviewers. Audit active-room termination, data approval, account restrictions, rights withdrawals and key rotation. Operations can close access or cancel a room through audited commands. Historical bid and sale events are append-only.

## Abuse and runtime isolation

| Risk | Proposed controls |
| --- | --- |
| Credential abuse and invite guessing | Use per-account limits, generic failures, progressive throttling, and alerts on anomalies. Persist private code-guess limits with a small bounded PostgreSQL table after cheap ingress limits. Begin with five failed attempts/min/account and apply a source-address limit once trusted proxy address resolution is verified. Suspend invite attempts if the database limit cannot be enforced. |
| Socket flooding and slow consumers | Bound message size (initially 8 KiB per inbound command), parse strict schemas, cap sockets per account and enforce account/room/per-connection bid limits. Use bounded in-process rate limits and a small DB pool on the single preview instance. Cap in-flight writes and outbound queues and disconnect clients that cannot keep up. Limit the number of tracked IPs and accounts. |
| Race, replay, and manipulation | A shared authoritative transaction and clock, receipt replay with payload comparison, monotonic room sequences, and identical rule enforcement for humans and bots. Log anomalies and suspend through a trusted moderation process. |
| Lobby abuse and collusion | Public discovery and room creation caps, explicit bot labels, stable seats, privacy-safe reporting, and reviewable match records. Avoid user-controlled rich text at launch. Treat any detection heuristics as review signals. |
| Origin bypass and data exfiltration | Use the provider HTTPS/WSS address and verify PostgreSQL TLS between services. Keep database credentials server-side and use separate least-privilege roles for runtime writes, migrations and imports. Validate Host, browser Origin and frames inside FastAPI. Trust forwarding headers only from the verified hosting proxy. |
| Supply chain and source imports | Locked dependencies, review for schema and infra changes, least-privilege GitHub Actions with pinned third-party actions, dependency and secret scanning. Store runtime credentials in Render secret environment values. Process allowed data files offline with parser/resource bounds and no untrusted outbound requests from the import environment. |

## Privacy and operations

Minimize account data and omit authentication material, invite codes, raw player source documents, and private valuations from logs and telemetry. Limit operator access to event history, approve retention and deletion rules before external preview, and redact user-facing identity in retained results as appropriate. Keep backups encrypted and test with local fixture accounts. Align result and receipt retention with [Database](DATABASE.md#index-and-storage-strategy).

Use restricted service logs and provider usage views for repeated room-code failures, unauthorized access, unusual bid rates, queued-job lag and ledger mismatches. For suspected compromise, revoke sessions or disable joins, preserve restricted audit records, rotate affected credentials, and verify state before reopening traffic. Exercise app restart, cold starts and backup recovery. [Scalability](SCALABILITY.md#recovery)

## Release checks

- Verify cross-account room reads and bids, code guessing with controlled limit tests, unauthorized WebSocket Origin, expired and revoked sessions, client-supplied seat rejection, and replay of both identical and conflicting payloads. Assert zero unauthorized reads or state changes across the matrix.
- Confirm public responses, proxy logs, event payloads and analytics carry no room codes, session credentials or restricted athlete fields. Verify invite codes appear only in authorized non-cacheable responses, session material travels only over TLS, and key rotation invalidates affected access paths.
- Run dependency and secret scans, review privileged roles and origin routing, and rehearse a revoked session, queue overload, owner-only room recovery, quota throttling, and a backup restore before external preview.
