# Database design

Status **Proposed** · PostgreSQL with SQLAlchemy and Alembic · [Transaction design](LLD.md#command-transaction)

## Data conventions

Use UUID opaque identifiers, UTC `timestamptz`, and `bigint` money in the ruleset currency's minor unit (INR paise for an INR pack). Transport serializes money and sequences as decimal strings. Validate amount bounds and increment arithmetic before writes. Use canonical `bigint` room sequences starting from zero, with the first event at sequence one. Avoid floating-point in money conversions, reserve calculations, and ledger checks.

| Area | Relations and keys |
| --- | --- |
| Identity | `accounts(id, status, ...)`, `account_identities(provider, subject, account_id)` with unique provider/subject (GitHub numeric user ID in the preview), and `sessions(token_digest, account_id, expires_at, revoked_at)`. Keep user contact data separate from room payloads. |
| Reference catalog | `sports`, `leagues(sport_id)`, `seasons(league_id)`, `athletes`, `athlete_source_ids(source_id, external_id, athlete_id)` uniquely keyed by source and external ID. |
| Provenance | `sources` and `source_artifacts(source_id, locator, checksum, retrieved_at, usage_status, ...)`. Published `datasets(season_id, version, manifest_checksum, ...)` link to `dataset_athletes`, `dataset_team_seeds`, `dataset_stat_values`, and field provenance including artifact IDs and transform versions. Use dataset-scoped uniqueness by athlete, dimension, team or metric window as appropriate. |
| Rules | `rulesets(id, season_id, version, mechanism, schema_version, config, checksum, publication_state)`. Unique season/version. Validate typed configurations before publishing. Freeze published content and allow separate availability metadata to disable new rooms. |
| Rooms and seats | `rooms(id, visibility, mode, status, host_account_id, ruleset_id, dataset_id, last_seq, ...)` and `room_seats(room_id, seat_no, account_id, bot_profile, ready, ...)`. Composite seat PK, exactly one controller type, and partial unique human membership per room. `room_invites` stores a keyed normalized-code digest with unique constraint, room, key version, and disable/expiry state. |
| Auction | `auction_lots(room_id, lot_id, athlete_id, position, attempt, state, reserve, leader_seat_no, leader_amount, deadline_at, hard_deadline_at, ...)` has one attempt ordinal per room/athlete and one order position per room. A partial unique index on room for state `OPEN` enforces one open lot. `bids(room_id, seq, lot_id, seat_no, amount, accepted_at)` stores accepted bids. |
| Squads and purse | `squads(room_id, seat_no, initial_budget, remaining_budget)` tracks the purse. `roster_entries(room_id, athlete_id, seat_no, origin, lot_id, acquired_for)` enforces one owner per room and athlete, including seeded players. `budget_entries(room_id, seat_no, seq, line_no, delta, reason)` audit authoritative debits. Approved room seeds include initial available purse and initial roster. Record starting ledger entries explicitly and charge retention costs only once. |
| Commands and events | `command_receipts(scope_kind, scope_id, actor_key, command_id, payload_hash, result, created_at)` with a unique key on the first four columns. `room_events(room_id, seq, type, payload_version, payload, occurred_at)` has composite PK `(room_id, seq)` and powers durable replay. A separate outbox is a future multi-gateway addition. |
| Durable work | `room_jobs(room_id, slot, generation, due_at, lease_until, claim_token, expected_state, ...)` with PK `(room_id, slot)`. Keep an inactive row or a monotonic generation counter when a slot empties, so a stale lease or command cannot collide with a reused generation. |
| Admission | Bound runtime sockets in the single process. Track active-room admission in a transactional counter or guarded room-state query so racing start commands cannot exceed the three-room cap. |
| Audit | `admin_audit` records privileged actions, actor, scope, reason, timestamp, outcome and correlation ID. Separate restricted audit read permission from app reads. |

Use composite foreign keys across scoped entities to prevent cross-room references. Ensure room-pinned rules and dataset share a season using composite FKs or a constrained release-pair key. Use DB checks for nonnegative purse, positive bid/reserve, valid enums, and required lot state fields. Use uniqueness for one sale per lot and one roster owner per room/athlete. Multi-row budgets, reserve and quota rules are checked under the room lock. Immutable approved source/dataset versions get new versions for corrections. Snapshots read materialized room rows in a single `REPEATABLE READ READ ONLY` transaction and use `last_seq` as the replay boundary.

## Index and storage strategy

Maintain indexes for public waiting rooms by discovery order, seats by account for rejoining, active jobs by due time, and the receipt timestamps used for expiration. Room event PK serves forward replay. Index bid history by room and lot. Keep roster and budget reads room-local. Review query plans and row growth under the launch workload before adding partitions, expensive secondary indexes, or read replicas.

Retain complete event histories and receipts for active rooms. Propose seven days after terminal state for outcome lookup, followed by the retained final snapshot. Keep terminal results for a proposed 30 days, subject to data and privacy approval. Track table and index growth against the Free storage ceiling and run bounded retention work while the service is active. Active-room command records survive cache resets, process restarts and deploys.

## Migrations and recovery

Run Alembic as a single deployment job with a migration lock. Use expand, backfill, deploy, and contract changes across releases with mixed-version contract tests. Use a small SQLAlchemy connection pool over TLS and configure Neon scale-to-zero. Run migrations and permitted imports from a trusted operator machine with a dedicated credential. Export encrypted logical backups before hosted testing and test restore in local PostgreSQL. After a restore, verify ledger balances, room sequences, open lots and due jobs before reopening traffic. [Recovery targets](SCALABILITY.md#recovery)
