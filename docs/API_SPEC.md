# API specification

Status **Proposed** · REST `/api/v1` · WebSocket subprotocol `auctionarena.v1`

## Common contracts

JSON uses camelCase fields, UUID identifiers, RFC 3339 UTC timestamps, and canonical decimal strings for integer money and event sequences. An amount uses the room's declared currency and minor unit scale. Clients can add supported fields only as allowed by the negotiated schema. Reject invalid messages, enforce size limits, and use additive response/event evolution within v1. Return typed REST errors as `{ "error": { "code": "...", "message": "...", "retryable": false, "requestId": "..." } }`.

A first-party, secure session cookie authenticates the browser. The server resolves account and seat from session and membership. Send a CSRF token on cookie-authenticated REST mutations and require an allowed Origin on WebSocket upgrades. Outside the API prefix, use `GET /auth/login` for the GitHub OAuth redirect, `GET /auth/callback` for code exchange, and CSRF-protected `POST /auth/logout` to revoke the session. Catalog responses identify their dataset edition and metric definitions. [Security](SECURITY.md#identity-and-room-authorization)

## REST endpoints

All paths below are relative to `/api/v1`. Room mutations require `Idempotency-Key` as a command UUID. Use the same key with the same request for retries. The server fingerprints the route action and normalized semantic inputs.

| Method and path | Request and success |
| --- | --- |
| `GET /session` | Current account and CSRF token for the signed-in client. Returns 401 if missing or expired. |
| `GET /editions` | Enabled ruleset/dataset pairs with IDs, release metadata, acquisition type, currency, and unit scale. |
| `GET /datasets/{datasetId}/athletes` | Cursor-paginated approved athlete cards and sourced statistics. |
| `GET /rooms?cursor=…` | Cursor-paginated public waiting rooms visible to the signed-in preview cohort, with safe lobby metadata and free seats. |
| `POST /rooms` | `{ visibility, mode, rulesetId, datasetId }`. Returns 201 with room ID, host seat, and the code on private-room creation. `mode` is `solo`, `multiplayer`, or `hybrid`. Solo uses `owner_only` visibility. Multiplayer and hybrid use `public` or `private`. |
| `POST /rooms/{roomId}/join` | Join an open public lobby from the authenticated account. Returns room ID and seat. |
| `POST /rooms/join-by-code` | `{ code }` joins an open private lobby. Unknown, expired, inactive, inaccessible or full private lobbies return generic 404 to accounts without prior membership. |
| `GET /rooms/{roomId}` | Authorized lobby or current room snapshot with `asOfSeq`. Non-members receive a generic 404. |
| `POST /rooms/{roomId}/ready` | `{ ready }` sets the caller's status in the lobby. |
| `POST /rooms/{roomId}/leave` | Release caller's seat in the lobby. Host exit cancels the lobby unless a future policy explicitly defines transfer. An active human seat persists through disconnect. |
| `POST /rooms/{roomId}/start` | Host starts when mode-specific conditions pass. Solo seeds nine bots. Hybrid fills remaining seats when at least two humans are ready and every joined human is ready. |
| `POST /rooms/{roomId}/cancel` | Host cancels a lobby. Active termination is a separate privileged operational action. |
| `GET /rooms/{roomId}/results` | Authorized terminal results, squad composition, budget, and completion, with ruleset and dataset identifiers. |

Use 400 for malformed envelopes, 401 for expired auth, 403 for an authenticated member lacking the operation role, 404 for unseen resources or failed invite resolution, 409 for state and idempotency conflicts, 422 for valid structures with invalid fields, 429 for rate-limit responses with retry guidance, and 503 for retryable service failures or preview capacity exhaustion. For application-controlled limits, use `PREVIEW_CAPACITY` or `TEMPORARY_UNAVAILABLE` with a retry hint. The hosting layer may return its own starting or unavailable response before the application is reachable. Use account-scoped receipts for room creation and code-based joining, and room-scoped receipts for existing room commands. Bind the stored code-join fingerprint to a keyed code digest. Preserve the private creation response for authorized replay by storing the code encrypted in its protected receipt as long as the code remains usable. Use the digest for join lookups and omit the code from authorized replays after expiry. Invite creation and join responses use `Cache-Control: no-store`.

## WebSocket

Open `/ws/v1/rooms/{roomId}` over WSS. One room per connection. Validate session, origin, subprotocol and authorized membership before the upgrade. Require a `room.resume` frame with `lastAppliedSeq` expressed as a decimal string or `null` for a fresh client.

```json
{"type":"room.resume","lastAppliedSeq":"107"}
```

If the sequence is in range and at most 250 events behind, replay from the next sequence through the sync boundary. Otherwise send a full projection using `room.snapshot` with `asOfSeq` and `state`. The snapshot includes room status, pinned edition IDs, currency and scale, participants, public budgets and rosters, active lot and deadline, plus recent room activity as defined by its versioned schema. Follow either path with `sync.complete` carrying `asOfSeq` and `serverTime`. Deliver subsequent events in strictly increasing room sequence. On an unexpected gap the client reconnects with the last applied sequence. Disallow bids while initial sync is incomplete.

```json
{"type":"bid.place","commandId":"6bbf7fe4-53e1-4d9d-a680-4fe29d89839a","lotId":"ba637955-4553-426b-9967-e019b5a55438","amountMinor":"105000000"}
```

This example uses an illustrative price and IDs. No client-supplied seat, deadline, or timestamp is used to decide a bid.

```json
{"type":"command.result","commandId":"6bbf7fe4-53e1-4d9d-a680-4fe29d89839a","status":"accepted","eventSeq":"108"}
```

A rejection uses `status: "rejected"`, a `code`, and `retryable`. Established business outcomes include `LOT_MISMATCH`, `BID_CLOSED`, `ALREADY_LEADING`, `BID_TOO_LOW`, `INVALID_INCREMENT`, `INSUFFICIENT_BUDGET`, `ROSTER_LIMIT`, `INELIGIBLE`, and `IDEMPOTENCY_CONFLICT`. A retryable `TEMPORARY_UNAVAILABLE` or `RATE_LIMITED` indicates the client can resend the same original command. After an actual business rejection a changed bid uses a new command ID. A committed result can be replayed after lot closure.

```json
{"type":"room.event","eventType":"bid.accepted","payloadVersion":1,"roomId":"6c209356-7f0b-4f7c-bf0d-35391aa61672","seq":"108","occurredAt":"2026-12-05T10:10:01.000Z","data":{"lotId":"ba637955-4553-426b-9967-e019b5a55438","leaderSeat":4,"amountMinor":"105000000","deadlineAt":"2026-12-05T10:10:09.000Z"}}
```

Version 1 room event names include `member.joined`, `member.left`, `member.ready`, `room.started`, `lot.opened`, `bid.accepted`, `lot.closed`, `room.completed`, and `room.cancelled`. A close event includes disposition and, for a sale, winner, roster addition and remaining purse. Start includes final seat assignments. An active-room cancellation includes the ID of the voided lot when applicable. Event sequences are contiguous for a room and all members see the same canonical room projection. Private receipts, invitation codes, identity internals and bot valuations do not appear in room events. A client can receive the receipt before or after the corresponding event. Snapshots and room events advance its sequence.

Use a client `ping` and server `pong` with server time every 20 seconds while visible, and use it to detect stale sockets while playing. Suspend retries after repeated startup failures and let the user retry without losing pending command identifiers. A stale or slow connection can close with 1013 and resume from its last sequence. A new session above the preview socket cap can receive a 503 response before upgrading. Expired or unauthorized sessions close with 1008. Apply bounded reconnect backoff with jitter. [Low-level design](LLD.md#client-synchronization)

## Phase 2 solo surfaces

The preview edition response includes `mode`, `rulesetId`, `datasetId`, `minRoster`, and `maxRoster`. Creating a room for an enabled solo edition provisions the signed-in host seat and nine bot seats atomically. A solo room is excluded from public discovery and code-free joins by other accounts. `GET /api/v1/solo-rooms` lists the signed-in account's own solo lobbies, active rooms, and completed results.

Solo snapshots include the lot count and position, squad limits, and any next-lot timestamp. Seats expose a bot marker and their confirmed acquisitions. A `lot.closed` event includes the confirmed acquisition on a sale and states whether more lots remain. `lot.opened` begins each subsequent lot with a new deadline. Bid commands and resume retain the Phase 1 envelope and identifiers.
