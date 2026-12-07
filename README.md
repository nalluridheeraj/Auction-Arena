# AuctionArena

AuctionArena is a mobile-first sports auction simulator and competitive squad-building platform. The first hosted preview targets IPL 2027 on a hard ₹0 monthly budget. The proposed platform supports multiple sports and seasons, with independent rules for auctions, drafts, and transfers.

**Phase 0 · Architecture approved on December 5, 2026.** The approved plan has a hard ₹0 monthly budget. [Approved baseline and remaining decisions](docs/ROADMAP.md#phase-0-approval)

## Review the proposal

Start with the [product requirements](docs/PRD.md), [system architecture](docs/HLD.md), and [approval decisions](docs/ROADMAP.md#phase-0-approval). The [data readiness plan](docs/DATA_SOURCES.md) records the IPL 2027 publications available on December 5, 2026 and the outstanding checks for public release.

| Document | What it covers |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Contributor instructions, phase gate, and design invariants |
| [Product requirements](docs/PRD.md) | Modes, mobile experience, scope, and launch criteria |
| [High-level design](docs/HLD.md) | Module boundaries, deployment, and expansion |
| [Low-level design](docs/LLD.md) | Transactions, workers, client state, and tests |
| [Database](docs/DATABASE.md) | Entities, constraints, indexing, and recovery |
| [Auction engine](docs/AUCTION_ENGINE.md) | Lifecycle, rules, bid ordering, and settlement |
| [Bot engine](docs/BOT_ENGINE.md) | Valuation, scheduling, fairness, and evaluation |
| [API specification](docs/API_SPEC.md) | Proposed HTTP and WebSocket contracts |
| [Scalability](docs/SCALABILITY.md) | Workload, SLOs, failure tests, and cloud budget |
| [Data sources](docs/DATA_SOURCES.md) | Provenance, licensing, verification, and publishing |
| [Roadmap](docs/ROADMAP.md) | Phase gates, decisions, and risk ownership |
| [Security](docs/SECURITY.md) | Identity, room access, abuse prevention, and incident response |

## Proposed stack

React, TypeScript, Vite, Tailwind CSS, and Zustand for the client. FastAPI, Python, SQLAlchemy, Alembic, and PostgreSQL for the modular monolith. WebSockets and committed PostgreSQL events support the single-instance preview. Redis Streams and Lua are reserved for future multi-instance adapters. Docker and GitHub Actions support local verification and CI. Pytest, Playwright, and k6 cover correctness and performance. The hosted preview uses one Render Free web service, Neon Free PostgreSQL, and GitHub OAuth on the provider URL. No payment method or paid add-on is required for the planned preview. [Free-tier limits](docs/SCALABILITY.md#accounts-and-cost-controls)

## Phase 1 foundation

The local practice room runs one fictional auction lot with up to two signed-in bidders. Create a lobby, join from a second browser profile, open the lot, and bid. PostgreSQL serializes bids against the current price and deadline. A reconnect resumes from the last confirmed event, and the timer settles the lot once.

### Run locally

From the repository root:

```sh
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000) and choose **Play as Amber**. Create a practice room. Open the same address in a private window, choose **Play as Indigo**, and join the room before Amber opens the lot. Use `docker compose down` to stop the services. The database persists in the Compose volume.

Local development uses Node 24, Python 3.11, and PostgreSQL 18. With an existing local PostgreSQL database, run `npm ci` and `npm run build` from `apps/web`. From `apps/backend`, install `requirements.txt`, set `ARENA_DATABASE_URL` with the `postgresql+psycopg://` scheme, set `ARENA_LOCAL_LOGIN=1`, and run:

```sh
python -m alembic upgrade head
python -m uvicorn arena.main:create_app --factory --loop arena.config:selector_loop_factory --host 127.0.0.1 --port 8000 --ws-max-size 8192 --no-access-log
```

For Vite hot reload, set the backend's `ARENA_ORIGIN` to `http://localhost:5173` and run `npm run dev` from `apps/web`. The Vite server proxies the API, OAuth routes, and WebSockets to port 8000.

### Verify

From `apps/backend`, install `requirements-test.txt`, set `ARENA_TEST_DATABASE_URL` to a disposable loopback PostgreSQL database, and run `python -m pytest -q`. Tests use temporary schemas and run the Alembic migrations for each case. From `apps/web`, run `npm ci` and `npm run build` to check the TypeScript client. GitHub Actions uses standard public-repository runners.

### Hosted preview

The Render Blueprint in `render.yaml` defines one **Free** Docker service in Singapore with automatic deploys off. Use a Render Hobby workspace with no payment method and a dedicated Neon Free database. Render supplies the service origin through `RENDER_EXTERNAL_URL`. Set the environment variables listed in `render.yaml` in the Render dashboard. For manual setup from the public Git repository, match the Blueprint settings and turn off automatic deploys. Keep credentials out of the repository and chat.

Use the direct Neon connection string with the `postgresql+psycopg://` scheme and `sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt` for the Debian-based image. The startup command verifies the database configuration, rejects IPL research data, and applies the schema before the `/ready` health check can pass. Register the GitHub OAuth callback against the exact assigned Render URL. Add only the numeric GitHub IDs for the host and invited testers to the cohort.

For the external smoke test, open the preview in two independent browser sessions. In cohort mode, use distinct allowlisted accounts. In guest mode, each browser receives its own session automatically. Create a **Practice room**, share its room link, join it on the second device, place a bid, and reload the second device to confirm the same room state. The hosted test uses fictional players. IPL imports stay local until publication clearance.

### Cricsheet fresh-squad auction

The public guest preview includes the **₹120 crore Fresh-Squad Auction**. Each of the ten franchises starts with zero players and can build an 18–25 player roster with up to eight overseas slots. Play solo, host a public room, or share a private room code.

The 202-player pool consists of the distinct Cricsheet identities recorded in the match squads for 74 IPL 2026 matches. AuctionArena derives overall and recent T20 statistics, scouting roles, and match-based eligibility. Unverified eligibility uses an overseas slot. Base prices and bidding clocks are simulation settings. The pool reflects match appearances. The full official shortlist and the 2027 Mini Auction remain local research editions.

Data from [Cricsheet match archives](https://cricsheet.org/matches/) and the [Cricsheet Register](https://cricsheet.org/register/), licensed under [Open Data Commons Attribution 1.0](https://opendatacommons.org/licenses/by/1-0/). AuctionArena filters and transforms the original records. From `apps/backend`, regenerate the published bundle with `python -m scripts.build_cricsheet_fresh IPL_JSON_ZIP MALE_JSON_ZIP NAMES_CSV arena/cricsheet_fresh.json.gz` using the source snapshots identified by the manifest's hashes.

### Hosted preview gate

The GitHub OAuth adapter uses a fixed configured origin, S256 PKCE, one-time state, and an allowlist of GitHub numeric user IDs. Every hosted preview requires an HTTPS origin and a TLS-verified PostgreSQL URL. Cohort mode uses `ARENA_GITHUB_CLIENT_ID`, `ARENA_GITHUB_CLIENT_SECRET`, and a comma-separated `ARENA_GITHUB_IDS` allowlist. Set `ARENA_GUEST_ACCESS=1` to open the fictional preview without an account sign-in. Guest mode disables the local and GitHub sign-in routes and issues browser-scoped sessions. Session cookies and room membership still protect bids, and private invitations still require the room code or invite link. Register the callback at the configured origin plus `/auth/callback`, use `/health` for liveness, and run migrations from a trusted operator session. Validate the provider quotas, live OAuth loop, and same-origin WSS before hosting. The localhost-only practice sign-in is opt-in. [₹0 hosting plan](docs/SCALABILITY.md#accounts-and-cost-controls)

The four-mode launch criteria, broader competition rules, and approved IPL edition remain roadmap gates. [Roadmap](docs/ROADMAP.md)
## Phase 2 solo auctions

Sign in and choose **Classic solo** or **Sprint solo**, then select **Start solo auction**. Both editions use the same bid, clock, and settlement logic. Nine identified bots compete in each room using versioned value, roster-coverage, and balanced profiles. The two editions use fictional player names and ratings.

| Edition | Lots | Squad target | Squad maximum | Per-role maximum |
| --- | ---: | ---: | ---: | ---: |
| Classic solo | 26 | 2 | 3 | 2 |
| Sprint solo | 14 | 1 | 2 | 1 |

Your purse must retain enough credits for remaining required squad spots. The next lot opens automatically after a two-second break. Use **Your solo auctions** in the lobby to resume a room or view results. Auctions keep progressing when you disconnect, and reconnect restores confirmed bids and signed players. The one-lot multiplayer practice room is still available.

Run `docker compose up --build` to apply the new migrations and load both editions. The backend tests exercise complete games in PostgreSQL and benchmark the synthetic Classic pool with seeded and mirrored bot matchups.

## IPL 2027 local auction

Import the dated IPL 2027 research snapshot into your separate local PostgreSQL database after running migrations. From `apps/backend`, with `ARENA_DATABASE_URL` pointing at loopback, run:

```sh
python -m arena.ipl2027 /path/to/ipl_2027_preauction.json
```

Repeat imports of the same snapshot reuse the edition. Each room pins its edition so changes to the data never alter a game in progress. Keep the research export outside the repository and any hosted database pending the publication checks in [Data sources](docs/DATA_SOURCES.md).

In the lobby, choose **IPL 2027**, scout the shortlist, and select any of the ten franchises. The other nine are run by bots. The December 6, 2026 snapshot has 184 retained players and 282 shortlisted players. Recent form uses up to 50 covered appearances from [Cricsheet](https://cricsheet.org/) under [ODC-By](https://opendatacommons.org/licenses/by/1-0/). Missing form is shown explicitly.

Starting squads and purses come from the [official IPL pre-auction figures](https://www.iplt20.com/auction/2027). The auction enforces 18–25 players with a maximum of eight overseas players, and the full winning bid comes out of the purse. There is no right-to-match round. The ₹18 cr overseas player fee cap is tracked separately from the winning bid. The [reported order](https://www.cricbuzz.com/cricket-news/141156/wiaan-mulder-michael-bracewell-and-32-indians-added-to-ipl-2027-auction-list-cricbuzzcom) uses the first 87 players before accelerated nominations and a final recall. Clock lengths, automatic extensions, fixed bid increments and bot nomination counts are simulation settings shown in the app. The setup uses the existing free local services.

### December 6, 2026 data recheck

The November 25 advisory and the December 6 auction overview agree on all ten starting purses and squad counts. Their combined remaining purse is ₹295.60 cr, with 66 open places including 25 overseas places. Mumbai Indians have ₹30.25 cr in both sources. The earlier retention notice showed ₹32.60 cr.

The official shortlist and retention salary PDFs were fetched again and matched the copies used for the research export. All 282 candidates and 184 retained or traded players match the extracted official records, including base prices, nationality and sets where listed, and retention salaries. The imported edition matched the verified research export. [IPL auction overview](https://www.iplt20.com/auction/2027) · [November 25 advisory](https://www.iplt20.com/news/article/1-220-players-feature-on-auction-register-for-tata-ipl-2027-player-auction) · [Auction shortlist](https://www.iplt20.com/news/article/tata-ipl-2027-player-auction-list-announced) · [Retentions](https://www.iplt20.com/news/article/tata-ipl-2027-player-retentions-announced)

The included Cricsheet archive covers matches through December 4. Of 466 player profiles, 202 have 50 covered matches, 169 have partial coverage and 95 have no sufficiently reliable sample. This snapshot predates the December 16 auction.

### Squad profiles and scoring

The local scoring edition imports the same shortlist and purses as a new immutable edition. From `apps/backend`, supply the dated snapshot, its Cricsheet-derived SQLite match index, and the verified player profile references:

```sh
python -m arena.ipl2027 /path/to/ipl_2027_preauction.json --match-index /path/to/t20_index.sqlite --profiles /path/to/cricketdata_player_meta.csv --squad-profiles /path/to/ipl2026_squads.csv --reviewed-profiles /path/to/reviewed_styles.json
```

The optional reviewed profiles file maps official retention record IDs to `role`, `hand`, `bowling`, and `source`. Keep the source files local. The importer checks the covered match counts against the dated snapshot and never estimates a playing style from match figures. The shortlist supplies candidate roles and styles. Retentions use identity-matched player profiles or manually checked franchise and league profiles. Unverified attributes and missing T20 records are called out in the app. [Official shortlist](https://www.iplt20.com/news/article/tata-ipl-2027-player-auction-list-announced) · [Cricketdata profile reference](https://pkg.robjhyndman.com/cricketdata/reference/player_meta.html) · [Cricsheet coverage](https://cricsheet.org/downloads/)

**Team strength** is a deterministic index from 0 to 100, independent of prices and team names. Each discipline uses two metrics with small-sample shrinkage. Batting uses runs per innings and strike rate. Bowling uses wickets per 24 legal balls and economy. The model gives recent form up to half the weight, tapering it with fewer deliveries or an older last appearance. Overall uses all records covered by the archive. Both windows include the matches in the recent sample, so recent performances receive extra weight. Competition strength and future availability are outside the model.

The XI search fills six batting and five bowling assignments with at most four overseas players and prioritizes a verified keeper. The two disciplines each contribute 45% of team strength. The best four unused players by their stronger discipline contribute the final 10%. Missing evidence earns zero points, and the rankings show XI and squad coverage. A roster within IPL limits that can field 11 players including a verified keeper qualifies. Among qualifying teams, the highest displayed strength wins and equal scores share the win. Final scores are written with the auction's closing event. Existing rooms retain their original edition.

## Private IPL 2027 multiplayer

Sign in, select a franchise, and choose **Create private room** on the IPL edition. Share the eight-character room code with people using the same AuctionArena instance. They sign in, choose **Join with a room code**, and claim an open franchise. The host starts the auction and bots manage every remaining team. The code stops admitting new players once the auction starts. Members can reopen the room from **Your private auctions** and keep their franchise and bids. For local testing, use separate browser profiles and **Play as a guest** to create distinct local identities.

Private rooms use the same squad explorer, real-time bid validation, and strength rankings as solo play. At each nomination break, guests can save or revise their picks until the host continues. The next round includes the host's picks, saved guest picks, and eligible bot picks.

One PostgreSQL database and a single FastAPI instance support this mode. It uses the preview's existing caps of 20 connected sockets and three running auction rooms. No paid service is required. The imported research edition runs on loopback. Sharing across devices outside that instance requires an authorized HTTPS deployment with publishing rights for its player data and GitHub sign-in for the players.

## IPL Auction · Fresh squads

Choose **IPL Auction** to start a fresh rebuild with the ten IPL franchises. Every franchise opens with **₹120 crore and zero players**. The **IPL 2027 Mini Auction** remains a separate edition with its published retentions and starting purses. Both support solo and private games, live squad views, reconnection, and final Strength % rankings.

The fresh pool combines all 577 rows in the final 2025 mega-auction PDF, all 369 rows in the final IPL 2026 auction PDF, and the published 2026 squads including replacements. Identity review leaves **771 distinct players**. Both source entries for Tejasvi Singh Dahiya map to one player. Distinct players with the same name keep separate records. The match archive's 204 IPL 2026 player identities all map to the pool. Recent and overall T20 figures use covered matches through June 1, 2026. [Final mega-auction list](https://www.iplt20.com/cms/files/jot2qw8s50z1/6E2lO7kLr5D84oVOWK5ObY/528abc7f4c308e5454e22988a2081107/IPL_2025_Auction_List_Nov_19.pdf) · [Final 2026 auction list](https://www.iplt20.com/cms/files/jot2qw8s50z1/6I7aEzrceYYpeUVi2qZm3/ce1814c9d6d5b2a8e112f45202804884/TATA-IPL-2026-Auction-List-8.12.25.pdf) · [2026 squads and replacements](https://www.ipl.com/series/indian-premier-league-2026-129908/squad)

The most recent auction-list reserve is used where available. Players with no published reserve in either list open at the simulation minimum of ₹30 lakh. The configured opening round presents 144 players across roles. Every other player can be nominated from the full pool, and anyone unsold can be recalled. There are no retentions, RTM, or overseas fee caps in this fresh format. Squad and overseas limits still apply.

To load the compiled research manifest into a local database, set `ARENA_DATABASE_URL` to loopback and run from `apps/backend`:

```sh
python -m arena.ipl_fresh /path/to/ipl_fresh_manifest.json
```

Keep the manifest outside GitHub and hosted environments pending IPL data publication clearance. The edition uses the existing ₹0 local services.

## Public IPL lobbies

Select an IPL edition and a franchise, then choose **Create public room**. Signed-in players on the same instance can find the lobby under **Public IPL auctions** and claim an available franchise. The host starts the auction and bots keep all remaining teams. Open rooms disappear from discovery once full or started. Members can reopen active auctions or view final results from **Your public auctions**. Private rooms continue to require an invite code for new members.

Public and private IPL rooms share the existing single-instance socket and active-room limits. The local IPL data publication gate still applies.

## Local multiplayer readiness drill

Run from `apps/backend` with the Python requirements installed and `ARENA_TEST_DATABASE_URL` pointing to a disposable PostgreSQL database on loopback.

```sh
python pilot_check.py
```

The drill boots its own server on loopback port 8021 and uses a temporary PostgreSQL schema with fictional players. It exercises public and private joins, solo and hybrid bot rooms, 20 simultaneous sockets, and three concurrent auctions. It applies a steady five commands per second and a ten-per-second burst. It also restarts the preview after dropping a bid acknowledgement, replays the original command, and checks that overdue lots close and purses reconcile. The drill reports warm acknowledgement, delivery and close latency separately from cold process startup and reconnect time.

The default run takes about three minutes. For the sustained local target, use `python pilot_check.py --steady-seconds 1800 --burst-seconds 60`. This drill uses the installed Python and PostgreSQL stack. Hosted cold-start, geographic latency and provider quotas need separate verification.
