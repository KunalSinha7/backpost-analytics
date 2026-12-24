# Data architecture: ingest → transform → stats → API

Status: **proposed** (2026-12-20). Tracking issue: #137.

## Goals

- **Layered data.** Keep what a provider sent, separately from the cleaned data, and separately from calculated stats, so each layer can be rebuilt from the one below.
- **Incremental processing.** A new or corrected match reprocesses only that match and the players, teams and competition seasons in it, not unrelated data.
- **Fast reads.** Stats endpoints serve precomputed rows and never aggregate events per request. Cheap listing counters (`match_count`, `event_match_count`, `has_events`) stay as indexed queries on the clean tables.
- **Room to grow.** More stats (xG, team stats), more providers (other APIs, scraping), live data, and model-based metrics such as strength of opposition, without redesigning the pipeline.
- **Stay simple.** One repo, one Docker image, one Postgres database. New infrastructure is added only when a concrete need appears.

Non-goals: real-time serving today, and microservices.

## Current state

- **Fetching and parsing happen together.** StatsBomb open data is fetched and normalized in one step:
  - `POST /soccer/competitions/ingest` runs competitions and matches synchronously inside the request.
  - `POST /soccer/events/ingest` runs events, lineups (including stints) and 360 frames as a FastAPI `BackgroundTask` in the web process.
  - `GET /soccer/competitions/available` imports statsbombpy inside the route and fetches StatsBomb's competition list over the network on every Ingest page load.
- **Existing rows are never updated.** Matches and lineups already stored are skipped. Events are downloaded again for every match on every run, but rows that already exist are skipped. Either way, StatsBomb corrections to existing matches are never picked up.
- **Source payloads are kept, but only per table, and not as sent.** `competition_season`, `soccer_match`, `lineup` (`raw`) and `event` (`raw_event`) store the flattened row that statsbombpy's DataFrame produced, not the provider's JSON. `frame360` stores only parsed fields. None of this is a separate layer.
- **Player stats are computed per request.** `GET /soccer/players/{id}/stats` runs its queries against the clean tables every time. There are no per-match or team stats.

```mermaid
flowchart LR
  SB["StatsBomb open data"]
  UI["Frontend"]
  subgraph web["backend process (FastAPI)"]
    CI["POST /competitions/ingest<br/>runs inside the request"]
    EI["POST /events/ingest<br/>BackgroundTask"]
    RD["GET routes<br/>player stats computed per request"]
  end
  DB[("Postgres<br/>clean tables<br/>+ raw / raw_event jsonb columns")]
  UI --> CI & EI & RD
  CI & EI -->|fetch| SB
  CI & EI -->|"parse, insert only missing rows"| DB
  RD -->|"query + aggregate every request"| DB
```

## Target architecture

Diagrams are [Mermaid](https://mermaid.js.org/): GitHub renders them, and you edit them as text in this file (preview at [mermaid.live](https://mermaid.live)).

### Layers

```mermaid
flowchart LR
  subgraph Providers
    SB["StatsBomb open data"]
    OAPI["Other APIs"]
    SCR["Scrapers"]
    LIVE["Live feeds (later)"]
  end
  RAW[("Raw layer<br/>raw_payload + content_hash")]
  CLEAN[("Clean layer<br/>soccer_match, event, lineup,<br/>lineup_position, ...")]
  CALC[("Calculated layer<br/>*_match_stats, *_season_stats,<br/>*_career_stats")]
  SRV["API (read-only)"]
  SB & OAPI & SCR & LIVE -->|ingestion| RAW
  RAW -->|transform| CLEAN
  CLEAN -->|stats| CALC
  CALC -->|"precomputed stats"| SRV
  CLEAN -->|"match context, events"| SRV
```

| Layer | Contents | Written by | Rebuilt from |
|---|---|---|---|
| Raw | Payloads exactly as each provider sent them: `source_id`, `kind`, `external_id`, `payload`, `content_hash`, `fetched_at`, `status` (provisional/final) | `ingestion` | the provider |
| Clean | Canonical normalized model (today's tables) | `transform` | raw |
| Calculated | Precomputed stats, keyed by what they describe (player × match, player × competition season, team × match, …) | `stats` | clean |

**Raw format and grain.**

- **Format.** `payload` is the provider's JSON, not a DataFrame row. For StatsBomb that means statsbombpy's dict format, or the files themselves.
- **Grain.** There is one row per match for each of matches, events, lineups and 360 frames, so that a change can be traced to a single match. The per-season matches file is split into one row per match. The competitions list is one row per competition season.
- **Key and retention.** `raw_payload` is unique on `(source_id, kind, external_id)` and upserted: it holds the latest payload, not a history. A `final` payload replaces a `provisional` one (#135).
- **Hash.** `content_hash` is the sha256 of canonical JSON (sorted keys, no whitespace), so the same data always hashes the same.
- **Match discovery.** Ingestion finds a competition season's matches from its own `matches` raw rows, never from the clean `soccer_match` table, so it doesn't depend on transform having run.
- **When to refetch.** A match's events, lineups and frames are fetched when the match is new, or when its `last_updated` / `last_updated_360` changed. Event corrections live in the events file, so a changed `last_updated` must trigger refetching them before the transform job is enqueued. Ingestion writes all of a match's changed raw rows and enqueues one `transform(match)` in a single transaction.
- **Competition seasons.** `soccer_match.competition_season_id` is NOT NULL, so `transform(match)` get-or-creates its competition season from the latest `competitions` raw row, like any shared entity. There's no ordering dependency on a separate competitions transform. A changed `competitions` row enqueues `transform(competition_season)` to update the catalog fields.
- **Ingest page catalog.** After P2, `GET /soccer/competitions/available` reads the `competitions` raw rows that ingestion syncs, instead of calling StatsBomb from the API process.

### Work queue and change propagation

A Postgres `job` table is the only coordination between stages. Nothing calls across modules directly.

1. **Ingest** writes raw rows. When a payload's hash is new or has changed, it enqueues a **transform job for that match** in the same transaction as the raw write.
2. **Transform** rebuilds that match's clean rows in one transaction (see [Transform unit of work](#transform-unit-of-work)), and enqueues a **stats job for that match** in that same transaction.
3. **Stats** rebuilds that match's per-match rows, works out which players, teams and competition seasons were affected, and rebuilds only their season and career rows.

Writing a row and enqueueing the job that follows it always commit together. Otherwise a crash between the two leaves a changed payload whose hash already matches, and that match is never reprocessed. The rule applies to every hop: ingestion → `transform`, `transform` → `stats`, `stats` → `rollup`, and `rollup` → `rollup_career`. This is the main reason the queue lives in Postgres.

```mermaid
sequenceDiagram
  autonumber
  participant P as Provider
  participant I as ingestion
  participant Q as job queue
  participant T as transform
  participant S as stats
  I->>P: fetch matches / events / lineups
  I->>I: compare content_hash with stored raw_payload
  alt payload new or changed
    I->>Q: write raw_payload + enqueue transform(match_id), one transaction
  else unchanged
    I->>I: skip
  end
  Q->>T: transform(match_id)
  T->>T: lock the match, read its latest raw rows
  T->>Q: replace match-owned rows + enqueue stats(match_id), one transaction
  Q->>S: stats(match_id)
  S->>S: affected = entities in old stats rows ∪ entities in new clean rows
  S->>S: rebuild per-match rows, delete rows for entities no longer in the match
  S->>Q: enqueue rollup(entity, competition season) for each affected entity
  Q->>S: rollup jobs (one at a time per entity + season)
  S->>S: re-sum season rows from per-match rows
  S->>Q: enqueue rollup_career(entity)
  Q->>S: rollup_career jobs (one at a time per entity)
  S->>S: re-sum career rows from season rows
```

What a single match reprocesses:

```mermaid
flowchart TD
  M["New or corrected match<br/>e.g. Real Madrid vs Barcelona"] --> PM["player_match_stats<br/>~30 players in the match"]
  M --> TM["team_match_stats<br/>2 teams"]
  PM -->|"rollup job"| PS["player_competition_season_stats<br/>those players, 1 competition season"]
  PS -->|"rollup_career job"| PC["player_career_stats<br/>those players"]
  TM -->|"rollup job"| TS["team_competition_season_stats<br/>2 teams, 1 competition season"]
  TS -->|"rollup_career job"| TC["team_career_stats<br/>2 teams"]
  X["Every other player, team and competition season<br/>not touched"]:::untouched
  classDef untouched stroke-dasharray: 5 5
```

Rules that keep this correct:

- **Every job is safe to re-run.** Running a job twice produces the same rows. Retries also depend on the [job lifecycle](#job-lifecycle) and on the [concurrency](#concurrency) rules.
- **Jobs read current state, not a snapshot.** A transform reads the latest raw rows for its match, and a rollup re-sums whatever per-match rows exist when it runs. That is what makes it safe to collapse duplicate jobs.
- **Higher-level stats are sums of the level below.** Season rows sum per-match rows, and career rows sum season rows. Neither is ever computed independently of the rows it summarizes.
- **The affected set includes removals.** A correction can take a player out of a match. The stats job therefore uses the entities in the match's existing stats rows as well as those in the new clean rows, deletes per-match rows for entities that are no longer in the match, and rolls up both sets. A match deleted at the source, or moved to another competition season, is handled the same way. When a rollup finds no per-match rows left for its `(entity, competition season)`, it deletes the season row, and `rollup_career` deletes a career row with no season rows left, so incremental results match a full rebuild.
- **A full rebuild must match the incremental path.** A full rebuild runs the same per-match transform and stats code for every match, then the rollups. It is not a separate implementation, for example in DuckDB. The test compares tables ignoring the surrogate ids of shared entities and of `soccer_match`, and compares float columns (such as xG) with a tolerance.
- **Shared-entity attributes are deterministic.** Fields that several matches can set, such as `player.nickname` or `nationality`, take the value from the most recently fetched payload, not whichever match was processed first: an update applies only if the payload's `fetched_at` is newer than the entity's stored `attrs_fetched_at`. #134 extends this to per-field precedence between providers.

Postgres materialized views don't fit, because `REFRESH MATERIALIZED VIEW` recomputes the whole view.

### Transform unit of work

The clean layer has two kinds of rows, and a match transform treats them differently.

| Kind | Tables | What a transform does |
|---|---|---|
| The match itself | `soccer_match` | Upserts it on `(source_id, external_id)`, which P3 adds to the table (today it only has `statsbomb_id`). The row and its id are never replaced, so `/match/{id}` URLs and `*_match_stats` foreign keys stay valid |
| Shared entities | `player`, `team`, `team_alias`, `position`, `referee`, `stadium`, `manager`, `competition`, `season`, `competition_season`, `competition_stage` | Get-or-create with `INSERT … ON CONFLICT DO NOTHING`, then `SELECT`, so two workers creating the same new player don't collide. Never deleted by a match transform |
| Match-owned rows | `event`, `event_relation`, `match_formation`, `match_formation_slot`, `shot_freeze_frame`, `frame360`, `lineup`, `lineup_position` | Deleted and re-inserted inside the transaction. Most of these foreign keys are RESTRICT today, so the delete runs in FK order or the migration switches them to `ON DELETE CASCADE` |

**Ids stay stable.** Match-owned rows get deterministic ids: `uuid5` from the source and the row's natural key built from provider ids, never from our own uuids (for example, the event's external id, or the StatsBomb match id + StatsBomb player id for a lineup). Rows without their own provider id (`lineup_position`, `match_formation_slot`, `shot_freeze_frame`) add their index in the source array to the key, because a player can have several stints in the same position in one match. A rebuild into an empty database then produces the same ids. Reprocessing a match recreates the same ids, so event links and frontend keys survive a correction, and "transforming twice gives identical rows" can be checked literally. P3 switches existing rows to these ids once, during the cutover.

### Concurrency

The design assumes several workers. The job queue is [procrastinate](https://procrastinate.readthedocs.io/) (#127), and every job sets two keys from its entity, for example `ingest_events:statsbomb:43:3`. Three rules stop jobs from running into each other:

- **Duplicate jobs collapse.** The key is the job's `queueing_lock`: procrastinate allows one waiting (`todo`) job per key, so enqueueing a job that's already waiting returns that job instead of adding one.
- **One running job per key.** The same key is the job's `lock`: procrastinate won't start a job while another with the same lock is running, so a job enqueued while its twin runs waits for it. `transform(match)` and `stats(match)` both use the match as their key. Without this, two delete-and-insert transactions on the same match would collide on unique keys or interleave.
  - *Accepted deviation:* the lock is held by job status, not by a database transaction. A worker that lost its database connection but keeps running can still be writing when its job is reclaimed (see [Job lifecycle](#job-lifecycle)), and the retry then runs alongside it. Ingest tolerates this because it skips rows it already has. The per-match transforms in P3 delete and re-insert, so they also take `pg_advisory_xact_lock` on the match inside their transaction, as the [transform unit of work](#transform-unit-of-work) requires. Ingestion takes the same lock while it writes the raw row (`core/locks.py`).
- **One rollup per key at a time.** Season rows are rebuilt by a `rollup(entity, competition season)` job, not inside the match's stats job, so two matches for the same team can't each compute a sum that misses the other's uncommitted match row. Career rows get their own `rollup_career(entity)` job, enqueued (deduplicated) by each season rollup and locked on the entity alone. Otherwise two rollups for the same player in different competition seasons, say a league match and a cup match, would hold different locks and overwrite the career row. A job that needs several keys locks them in sorted order to avoid deadlocks.

Tested by running, at once: two stats jobs for matches of the same team (season row equals the sum of its match rows); two rollups for one player in different competition seasons (career row equals the sum of season rows); and two copies of `stats(match)` for the same match.

### Job lifecycle

procrastinate stores jobs in its own `procrastinate_*` tables, created by its Alembic branch (`alembic upgrade heads`).

- **Claim:** a worker claims a job with `FOR UPDATE SKIP LOCKED` and sets it to `doing`. The job then runs in its own transactions.
- **Heartbeat and reclaim:** workers record a heartbeat. The `retry_stalled_jobs` periodic task (procrastinate's documented recipe) puts the `doing` jobs of a worker whose heartbeat is stale, for example because it crashed, back in the queue. It runs every 10 minutes, with a higher priority than ingest jobs.
- **Retries:** `RetryStrategy` with exponential backoff, only for transient errors (StatsBomb fetch, network, database connection). After 5 retries, or on any other error, the job ends `failed`.
- **Errors:** procrastinate only logs a failed attempt's exception. A task middleware stores each one in `job_error` (attempt, `<type>: <message>` summary, traceback), and the job-status endpoints show the latest summary. *Accepted deviation:* the middleware wraps sync tasks only, so errors of async tasks (just `retry_stalled_jobs`) are only logged.
- **Retention:** the `remove_old_jobs` periodic task (procrastinate's builtin) deletes succeeded jobs after 30 days, with their `job_error` rows. Failed, cancelled and aborted jobs are kept.
- **Size:** after P2, every job is one match or one entity, so a retry repeats a small piece of work, not a whole competition.
- **Monitoring:** `GET /soccer/jobs/stats` returns job counts per status (queue depth, failed jobs) and the age of the oldest waiting job. Without these, a stuck pipeline looks like stale data with no error.

### Modules and processes (modular monolith)

```
backend/app/
  core/        DB session, settings, shared models, job queue
  ingestion/   one adapter per source → raw layer, enqueue work
  transform/   raw → clean (canonical model, source adapters)
  stats/       clean → calculated tables
  api/         read-only routes + create-job / job-status
```

```mermaid
flowchart LR
  UI["Frontend"] -->|"reads, create job, job status"| APIP["api process<br/>FastAPI"]
  APIP -->|"read calculated + clean; enqueue jobs"| DB[("Postgres<br/>raw, clean, calculated, job")]
  W["worker process<br/>ingestion, transform, stats"] -->|"claim jobs, write layers"| DB
  W -->|fetch| PROV["Providers"]
  LRX["live-receiver (later)"] -.->|"provisional payloads"| DB
  subgraph modules["Allowed imports: every module depends only on core"]
    direction TB
    api --> core
    ingestion --> core
    transform --> core
    stats --> core
  end
```

- **How modules communicate:** only through the database. Boundaries are enforced with pytestarch, which already checks routes → services → repositories.
- **Import rule:** every module imports only `core`, and none imports another module. Table models, including the clean and calculated tables the API reads, live in `core`. The API's read queries live in `api`.
- **One image, several processes:**
  - `api`: FastAPI. It serves reads and enqueues jobs, and never runs pipeline work itself.
  - `worker`: claims and runs ingestion, transform, stats and rollup jobs (see [Job lifecycle](#job-lifecycle)). It can be restarted safely. In dev it runs under `docker compose watch` with the backend's sync rules, and restarts on a change because it has no `--reload`.
  - `live-receiver`: added later for streaming sources.
- **Why not microservices:** one developer, one database, and every stage shares the same tables. Split something into its own service only when it needs to scale independently, needs a different runtime, or gets a separate owner.

## Sources beyond StatsBomb open data

| Source type | Fit | What changes |
|---|---|---|
| Other APIs | Same batch shape | Poll with "changed since" cursors; rate limits, API keys, retries |
| Scraping | Same shape, more fragile | Store raw HTML or the parsed result with a parser version, so you can re-parse without re-scraping; check each site's terms |
| Live feeds | Needs a long-running receiver | Write `provisional` payloads; the worker reprocesses the live match every few seconds (stable ids keep event ids fixed, but replacing ~3k rows each time may call for upserting by external id instead); season and career rows update when the match is final; corrections arrive as `final`; the API pushes updates (SSE or WebSocket) |

**Identity is the hard part.** Each provider gives players and teams different ids, so a second provider needs:

- canonical entities plus a per-provider id mapping;
- matching rules, with manual review of uncertain matches;
- per-field rules for which provider wins when they disagree;
- coordinate normalization (StatsBomb's 120×80 grid versus 0–100 percentages elsewhere), done in each source adapter.

## Technology choices

| Tool | Decision | When to revisit |
|---|---|---|
| Postgres | Holds every layer and the job queue | — |
| Plain Python + SQL transforms | Start here | When there are about a dozen calculated tables, or dependencies between them get hard to follow |
| dbt (`dbt-postgres`) | Later: incremental SQL models, dependency tracking, tests | As above |
| Dagster | Later: scheduling, retries, per-match partitions, lineage | When scheduled ingest or a second source arrives. It emits OpenLineage (#38). Put it in its own uv workspace package |
| DuckDB | Not for serving the API, and not for full rebuilds (those rerun the normal pipeline code) | Use for ML feature sets and full model recomputes; it reads Postgres directly |
| Message broker (Kafka etc.) | Not needed | Only with many concurrent live matches or several independent consumers; until then the Postgres queue is enough |

**Why DuckDB isn't the serving layer:** once stats are precomputed, each API read is an indexed lookup of a few rows, which Postgres answers in milliseconds. DuckDB's strength is scanning and aggregating large tables. Serving from it would also mean keeping a second database in sync, rebuilding or swapping its file after every ingest, and living with a single writer at a time.

## Model-based metrics

Stats like xG, totals and per-90 are additive and stay incremental. Strength-of-opposition adjustments aren't: one new result changes a team's rating, and that ripples into the adjusted numbers for everyone that team has played. Model outputs therefore:

- are recomputed in full on a schedule, for example with DuckDB reading Postgres;
- are written with a `model_version`;
- are served with the version that produced them.

## Plan

Each phase depends on the one before it. The frontend issues can start as soon as the API they need exists. Thick lines join issues that ship together. Dashed arrows are soft dependencies or lead to later, unscheduled work.

```mermaid
flowchart LR
  P0["#127 P0: job queue + worker"] --> P1["#128 P1: modules"] --> P2["#129 P2: raw layer"] --> P3["#130 P3: transforms"] --> P4["#131 P4: calculated layer"]
  P4 ===|"ship together"| S125["#125 player match stats"]
  P4 ===|"ship together"| S126["#126 player season/career"]
  S125 --> S126
  P4 --> S132["#132 team stats"]
  S125 & S126 & S132 --> S133["#133 xG"]
  S125 & S126 --> F121["#121 player pages"]
  F124 -.->|"links to /match/{id}"| F121
  F124["#124 match pages (can start now)"]
  P3 -.-> L134["#134 multi-source identity (later)"]
  P4 -.-> L135["#135 live ingestion (later)"]
  S133 -.-> L136["#136 opposition-adjusted (later)"]
```

| Phase | Issue | Summary |
|---|---|---|
| P0 | #127 | Postgres job queue and a `worker` process; ingest endpoints enqueue jobs and expose their status |
| P1 | #128 | Split into `core` / `ingestion` / `transform` / `stats` / `api` modules with pytestarch boundaries |
| P2 | #129 | Raw layer: `raw_payload` with content hashes; changed payloads enqueue their match |
| P3 | #130 | Per-match transforms from raw to the clean layer; source adapter interface |
| P4 | #131 | Calculated layer: change propagation and rollup framework, shipped together with #125 and #126 so it's tested against real match, season and career tables |
| Stats | #125 | Player stats and events for a single match (`player_match_stats`) |
| Stats | #126 | Player season stats (sums of match rows) and career stats (sums of season rows) |
| Stats | #132 | Team match, season and career stats |
| Stats | #133 | xG for players and teams |
| Frontend | #124 | Match pages (`/match/{id}` overview, events, visualize). Uses existing endpoints; can start now |
| Frontend | #121 | Player pages (`/player/{id}`, `/player/{id}/match/{match_id}`). Needs #125 and #126 |
| Later | #134 | Multi-source identity |
| Later | #135 | Live data ingestion |
| Later | #136 | Opposition-adjusted metrics with versioned model outputs |

### Architecture after each phase

Each diagram shows the system once that phase is done. Parts with a thick orange border are new or changed in that phase. Parts the phase doesn't touch are left out. Start from the [current state](#current-state) diagram.

**After P0 (#127): job queue and worker.** Ingest moves out of the web process. The API only creates jobs and reports their status. Fetching and parsing still happen together, and stats are still computed per request.

```mermaid
flowchart LR
  SB["StatsBomb open data"]
  UI["Frontend"]
  subgraph api["api process (FastAPI)"]
    JB["POST ingest → 202 + job id<br/>GET /jobs, /jobs/{id}"]:::changed
    RD["GET routes<br/>player stats computed per request"]
  end
  subgraph worker["worker process (same image)"]
    WI["ingestion job<br/>fetch + parse + insert missing rows"]:::changed
  end
  DB[("Postgres<br/>clean tables + raw columns<br/>+ job table")]:::changed
  UI -->|"start ingest, poll status"| JB
  UI --> RD
  JB -->|enqueue| DB
  WI -->|"claim job (SKIP LOCKED)"| DB
  WI -->|fetch| SB
  WI -->|write clean rows| DB
  RD --> DB
  classDef changed stroke:#d97706,stroke-width:3px
```

**After P1 (#128): modules.** Only the code moves; runtime behaviour is unchanged. One exception to the import rule is documented and temporary: `GET /competitions/available` keeps calling StatsBomb from the API until P2 gives it a synced catalog to read. Service and repository code that serves API routes (user, the `list_*` reads, player stats queries) goes to `api`. Repository code the pipeline writes through goes with its module, and table models go to `core`. The ingest code goes to `ingestion`. `transform` and `stats` start out empty, and the code that fills them moves in during P3 and P4.

```mermaid
flowchart LR
  subgraph before["Today: backend/app"]
    OR["api/routes/*"]
    OS["services/* ingest methods"]
    OSR["services/* reads:<br/>user, list_*, get_season_stats"]
    ORP["models/*"]
    ORR["repositories/* read queries<br/>(list_*, player season_*)"]
    ORW["repositories/* ingest writes"]
    OC["core/ (config, db, security)"]
  end
  subgraph after["After P1: modules"]
    API["api<br/>routes, read queries,<br/>player stats (until P4)"]:::changed
    ING["ingestion<br/>fetch + parse (parse moves in P3)"]:::changed
    TR["transform<br/>(empty until P3)"]:::changed
    ST["stats<br/>(empty until P4)"]:::changed
    CORE["core<br/>db, settings, models, job queue"]:::changed
  end
  OR --> API
  OS --> ING
  OSR --> API
  ORP --> CORE
  ORR --> API
  ORW --> ING
  OC --> CORE
  API & ING & TR & ST -->|"only allowed import"| CORE
  classDef changed stroke:#d97706,stroke-width:3px
```

**After P2 (#129): raw layer.** Ingestion stores each payload as the provider's JSON, one row per match, with a content hash. It enqueues a transform job, in the same transaction, only for matches whose payload changed. Until P3 is done, it also keeps parsing directly into the clean tables, so nothing downstream breaks. Transform jobs are handled by a no-op that marks them done, so the queue doesn't fill up with jobs nothing can run.

```mermaid
flowchart LR
  SB["StatsBomb open data"]
  subgraph worker["worker process"]
    ING["ingestion job<br/>fetch, hash, store"]:::changed
    PARSE["parse + insert missing rows<br/>(still in ingestion until P3)"]
  end
  RAW[("raw_payload<br/>payload + content_hash")]:::changed
  CLEAN[("clean tables<br/>+ raw columns (kept until P3)")]
  Q[("job table")]
  ING -->|fetch| SB
  ING -->|"write if hash new / changed"| RAW
  ING -->|"changed → enqueue transform(match)<br/>same transaction"| Q
  NOOP["transform handler: no-op until P3"]:::changed
  Q --> NOOP
  ING --> PARSE --> CLEAN
  classDef changed stroke:#d97706,stroke-width:3px
```

*As built (#129):*
- `raw_payload.payload` is statsbombpy's dict output (`public.frames` for 360 frames). Events and lineups rows store the `last_updated` they were fetched under in `source_version`, and frames rows store `last_updated_360`. A kind is refetched when its row is missing or its `source_version` differs from the match's current value. So `matches` rows can be written by any job: "Ingest All" writes them for every season, and the per-season events ingest fetches the rest.
- A missing lineups or frames file skips that kind for the match and is retried on the next run, as the parsing path does. Missing events fail the job.
- Raw fetches bypass statsbombpy's 10-minute HTTP cache, so Refresh and change detection see StatsBomb's current files.
- P2 only: while the dual write lasts, a season's matches files and the events of new or changed matches are downloaded twice, once for `raw_payload` and once by the parsing path. P3 removes the second download.
- The worker command in `compose.yml` defers `sync_catalog` with `procrastinate defer --ignore-already-enqueued` before starting the worker. The task also runs daily at 04:00 UTC and from the Ingest page's Refresh button (`POST /soccer/competitions/available/refresh`).
- A `provisional` payload never replaces a `final` one.

**After P3 (#130): per-match transforms.** Parsing moves from ingestion into `transform` jobs. Each one reads `raw_payload` and replaces one match's match-owned rows, so corrections take effect (see [Transform unit of work](#transform-unit-of-work)). Stats are still computed per request, and `stats` jobs go to a no-op handler until P4.

Cutover, in order:

1. Fetch everything again into `raw_payload`. The existing `raw` columns hold flattened rows, so they can't be converted.
2. Transform every match. This also moves match-owned rows to the stable `uuid5` ids.
3. Produce a diff report of row counts against the tables as they were before the cutover, and review it. Counts can legitimately change where StatsBomb corrected data, so this is a review, not an equality check.
4. Only then drop the `raw` / `raw_event` columns (done: see *As built (step 4)* below), in a separate, later migration. Before that, the derivation queries that read those columns in SQL must be rewritten against `raw_payload` or the parsed clean rows: `EventRepository.link_assist_events_for_match`, `EventRelationRepository`, `MatchFormationRepository`, `ShotFreezeFrameRepository` and `LineupPositionService`. The formation and freeze-frame queries also join on `player.statsbomb_id`, which has to go through the source mapping instead.

*As built (#130):*
- **Adapter.** `SourceAdapter` (`transform/canonical.py`) has two methods: `match(payloads by kind)` and `competition_season(payload)`. StatsBomb's (`transform/statsbomb.py`) is the only one.
- **Ids.** Match-owned rows and new `soccer_match` and shared rows get `uuid5` ids. Existing `soccer_match` and shared rows keep the ids they had.
- **`transform(competition_season)` only updates.** It never creates a competition season, so syncing the catalog doesn't fill the competitions page with editions that have no matches. A match's transform creates its competition season, from the match payload if the catalog has no row for it.
- **Which payload sets attributes.** Teams, officials, stadiums and stages take them from the match payload, and players from the lineups. Mentions in events only create missing rows. `attrs_fetched_at` is on every shared entity except `team_alias`. A newer payload never replaces a known value with a missing one, and an older one may fill a gap: StatsBomb leaves a player's nickname out of some lineups. Where payloads contradict each other the newest wins, even if it's wrong: one men's match lists "Juventus W" as a male team. #134's per-field precedence is the place to fix that.
- **Managers.** Where a team lists several, `home_manager_id` / `away_manager_id` point at the first one. Ingestion used to create a combined manager ("id1, id2") for them; step 4's migration deletes those rows. `home_manager_name` still lists every name.
- **A missing raw row means "not fetched".** A match with no `events`, `lineups` or `frames` row keeps its clean rows of that kind; only the kinds that have a raw row are replaced. A payload that is present but empty clears them. Relations, formations and shot freeze frames go with the events, and stints with the lineups. `frame360.event_id` is `ON DELETE SET NULL`, so frames survive an events replace, and every transform links a match's unlinked frames to its events by `event_statsbomb_id`. The order of ingests and transforms after a deploy therefore doesn't matter.
- **Stints** need the match's last event, for a player still on at the final whistle. It comes from the events payload, or from the clean events when that wasn't fetched. A match with no events at all gets its stints from the transform that follows its events ingest. If the lineups aren't fetched but the events change, the kept open-ended stints keep their old end.
- **Entity locks** (`core/locks.py`). Ingestion takes a match's or competition season's advisory lock before writing its raw row, and commits per row, so a transaction holds one entity's lock and there's no lock order to get wrong. The transform takes the same lock before reading. Otherwise an ingest's enqueue could collapse into a waiting transform that starts before the ingest commits and reads the old row, and the unchanged hash would never enqueue it again. A match's transform also takes its competition season's lock, shared, after its own.
- **Gap-filling depends on processing order.** `attrs_fetched_at` is one timestamp per row, not per field. When the newest payload lacks a value and several older ones have different values, the first of them to be transformed wins. Per-field timestamps belong to #134.
- **Accepted deviations:** existing `soccer_match` and shared-entity ids are kept rather than moved to `uuid5`; only a team's first manager is linked; `transform(competition_season)` only updates; and "Juventus W" stays `male` until #134.
- **Deploying the migrations.** Stop the worker first. Validating the foreign keys and building the indexes lock `event`, `frame360` and the other match-owned tables, and a running transform would block them or wait for them.
- **Cutover commands** are in `CLAUDE.md`: `transform_all` re-transforms everything (step 2) and `app.transform.row_counts` prints the diff report (step 3). The "rows without a uuid5 id" lines (events, lineups, frames) must be 0 in it: anything else is a match whose raw row of that kind is missing, or a step 2 that hasn't finished. Step 1 is the events ingest of each competition season that has events.
- **Speed.** A transform takes about a second. Deleting a match's events depends on the partial indexes on `event.key_pass_event_id` and `event.assisted_shot_event_id`: without them, each deleted event scans the whole table for links to it.

*As built (step 4):*
- **Dropped:** `event.raw_event`, and `raw` on `lineup`, `soccer_match` and `competition_season`, in migration `e2f3a4b5c6d7`. Nothing had read or written them since #130.
- **Combined managers.** The same migration deletes the managers whose `external_id` has a comma (statsbombpy's joined "id1, id2"), unless a match still points at one. Real StatsBomb manager ids are integers.
- **Derivation queries.** None was left to rewrite: #130's transforms build assist links, relations, formations and freeze frames in `transform/services/match.py` from the parsed payload, and `EventRepository.link_assist_events_for_match`, `EventRelationRepository`, `MatchFormationRepository`, `ShotFreezeFrameRepository` and `LineupPositionService` no longer exist. Players are resolved by `(source_id, external_id)`, not by joining on `player.statsbomb_id`.
- **Not reversible.** The downgrade adds the columns back empty, and doesn't restore the managers.
- **Deploying.** Stop the worker (`docker compose stop worker`), then `alembic upgrade heads`. Dropping a column takes an `ACCESS EXCLUSIVE` lock on `event`: quick, but a running transform would block it or wait for it. The migration sets `lock_timeout = '10s'`, so if something still holds the table it fails instead of stalling API reads; rerun it once the table is free.

```mermaid
flowchart LR
  SB["StatsBomb open data"]
  subgraph worker["worker process"]
    ING["ingestion job<br/>fetch, hash, store"]
    TR["transform(match) job<br/>source adapter → canonical model"]:::changed
  end
  RAW[("raw_payload")]
  CLEAN[("clean tables<br/>stable ids; raw columns dropped after cutover")]:::changed
  Q[("job table")]
  API["api process<br/>player stats computed per request"]
  NOOP2["stats handler: no-op until P4"]:::changed
  Q --> NOOP2
  ING -->|fetch| SB
  ING --> RAW
  ING -->|"enqueue transform(match)"| Q
  Q --> TR
  RAW --> TR
  TR -->|"replace match-owned rows<br/>+ enqueue stats(match), one transaction"| CLEAN
  TR --> Q
  CLEAN --> API
  classDef changed stroke:#d97706,stroke-width:3px
```

**After P4 (#131): calculated layer.** `stats` and `rollup` jobs fill the calculated tables. P4 ships together with #125 (`player_match_stats`) and #126 (season and career tables), so match, season and career propagation are all tested against real tables, and the player stats endpoint reads from them instead of aggregating on each request. That is the [target architecture](#target-architecture) for StatsBomb. #132 and #133 then add tables to this layer without changing its shape.

```mermaid
flowchart LR
  SB["StatsBomb open data"]
  subgraph worker["worker process"]
    ING["ingestion job"]
    TR["transform(match) job"]
    ST["stats(match) job<br/>per-match rows for old ∪ new entities"]:::changed
    RU["rollup(entity, season) and<br/>rollup_career(entity) jobs"]:::changed
  end
  RAW[("raw_payload")]
  CLEAN[("clean tables")]
  CALC[("calculated tables<br/>*_match_stats, *_season_stats,<br/>*_career_stats")]:::changed
  Q[("job table")]
  API["api process<br/>player stats from calculated tables"]:::changed
  ING -->|fetch| SB
  ING --> RAW
  ING -->|"enqueue transform"| Q
  Q --> TR
  RAW --> TR --> CLEAN
  TR -->|"enqueue stats"| Q
  Q --> ST
  CLEAN --> ST --> CALC
  ST -->|"enqueue rollups"| Q
  Q --> RU --> CALC
  CALC -->|"precomputed stats"| API
  CLEAN -->|"match context, events"| API
  classDef changed stroke:#d97706,stroke-width:3px
```

*As built (#131):*
- **Tables** (`core/models/player_stats.py`): `player_match_stats` (player × match: competition season, team, `started`, jersey number, `appeared`, `minutes_played`), `player_competition_season_stats` and `player_career_stats` (`appearances`, `minutes_played`), each with an event-count child table keyed by its parent's key + `type_name`. Children cascade with their parent row. Every other foreign key (player, match, team, competition season) is RESTRICT, so a deletion can't drop per-match rows behind the rollups' back.
- **Per-match rows** come from the clean lineup, so unused substitutes get one (0 minutes, `appeared` false), and their events, bench cards included, are counted. Penalty shootout events (period 5) aren't counted, at any level, as they aren't in minutes or goals; the event lists of `/players/{id}/matches/{match_id}` still return them. Minutes are the union of the stints, cut at the match's last event outside a penalty shootout (period 5, whose clock runs on past extra time; the transform resolves open-ended stints the same way). They're stored unrounded; the API rounds to 2 decimals. **Events by players who aren't in the lineup aren't counted anywhere**, where the old per-request query counted them.
- **Jobs** (`stats/tasks.py`): `stats(match_id)`, `rollup(entity, entity_id, competition_season_id)` and `rollup_career(entity, entity_id)`, each keyed (`queueing_lock` and `lock`) and advisory-locked on `stats:match:<id>`, `rollup:<entity>:<id>:<competition season>` and `rollup_career:<entity>:<id>`. `entity` is `player` or, since #132, `team`: one `EntityStats` implementation each (`stats/services/stats.py`).
- **Lock order:** the match (the transform's lock), then rollup keys in sorted order, then career keys. A job holds the next job's key *shared* while it writes and enqueues, and that job takes it exclusive before reading. Otherwise an enqueue could collapse into a waiting rollup that starts before the writer commits and sums without its rows (the same race `core/locks.py` describes for ingest and transform). Shared, so stats jobs of one team, or season rollups of one player, don't wait for each other. A stats job holds one shared advisory lock per affected player and competition season (about 30 for a match, more if it moved season), within Postgres's default `max_locks_per_transaction` (64 per connection, pooled across the server); a future entity kind adds its own.
- **Rollups delete and re-insert** their row and its counts from a `SUM … GROUP BY` of the level below, so a key with nothing left below it has no row.
- **A match missing from the clean layer** is a no-op: RESTRICT means it can't have stats rows.
- **Full rebuild:** `stats_all` enqueues `stats` for every clean match, and the rollups follow as in the incremental path. It also enqueues a rollup for every existing season and career row, so rows with nothing left below them are deleted.
- **Deploying:** after the migration, run `stats_all` (`CLAUDE.md`). Until its jobs drain, `/players/{id}/stats` returns empty `seasons` and a null `career`, and `/players/{id}/matches` is empty and `/players/{id}/matches/{match_id}` returns 404 ("Stats for this match are not built yet").
- **API:** `GET /soccer/players/{id}/stats` returns `seasons` (one row per competition season, newest first by the season name's start year, then end year) and `career` (null until the player's career rollup has run), with each event type's `total`, `per_90` and `per_match`; the `season_id` parameter is gone. `GET /soccer/players/{id}/matches` is the match index and `GET /soccer/players/{id}/matches/{match_id}` one match: match context, stints and events from the clean layer, minutes and counts from `player_match_stats`. It returns a distinct 404 until the match's stats job has run.

*As built (#132):*
- **Tables** (`core/models/team_stats.py`): `team_match_stats` (team × match: competition season, opponent, `is_home`, `goals_for`, `goals_against`, `result` W/D/L), `team_competition_season_stats` and `team_career_stats` (`matches_played`, `wins`, `draws`, `losses`, `goals_for`, `goals_against`), each with an event-count child table keyed `(team_id, match_id, type_name)`, `(team_id, competition_season_id, type_name)` and `(team_id, type_name)`. Foreign keys as for players: children cascade, everything else RESTRICT.
- **Per-match rows** come from the clean `soccer_match`: two rows, one per side. Goals are the match score, which StatsBomb records without penalty shootout goals (checked on dev), so a shootout-decided match is a draw. A match without a score (both scores null) gets null goals and result: it counts towards `matches_played` but adds no goals, and no win, draw or loss. Event counts are by the acting team, the event's `team_id`, including events of players who aren't in a lineup (which player counts leave out). So "Own Goal Against" counts own goals the team scored (into its own net), and "Dribbled Past" the times its players were beaten; administrative events such as Half Start, Half End and Starting XI appear in the counts too. Penalty shootout events (period 5) aren't counted, as for players; event lists still return them. A match whose source gives the same team on both sides gets one row (`ON CONFLICT DO NOTHING`) instead of failing the stats job.
- **Affected set:** the teams in the match's stored rows ∪ its home and away teams, so a corrected team or a moved match rolls up both sides. Same jobs and keys as players, with `entity` `team` (`TeamStatsRepository`, registered in `StatsService`); `stats_all` covers teams, orphan season and career rows included.
- **Locks:** a stats job now also holds the shared rollup keys of the match's two teams (four if the match moved season): about 32 for a match instead of about 30.
- **Deploying:** after the migration, run `stats_all` (`CLAUDE.md`). Until its jobs drain, `/teams/{id}/stats` returns empty `seasons` and a null `career`, `/teams/{id}/matches` is empty and `/teams/{id}/matches/{match_id}` returns 404 ("Stats for this match are not built yet").
- **API:** the match indexes of players and teams take `skip` ≥ 0 and `limit` 1–200 (422 otherwise). `GET /soccer/teams/{id}/stats` returns `seasons` (newest first, the same order as players, from the shared `api/repositories/ordering.py`) and `career` (null until built), with the totals above, goals for and against per match, and each event type's `total` and `per_match`. `GET /soccer/teams/{id}/matches` is the match index (optional `competition_season_id`) and `GET /soccer/teams/{id}/matches/{match_id}` one match: context, goals, result and counts by type. Its 404s are distinct: unknown team, unknown match, team not in the match, stats not built yet.

*As built (#133):*
- **Columns** (no new tables): `xg` on `player_match_stats`, `player_competition_season_stats` and `player_career_stats`; `xg_for` and `xg_against` on the three team tables. Floats, NOT NULL, default 0, stored unrounded.
- **Per-match xG** is the sum of `event.shot_statsbomb_xg` (set on shots only) without penalty shootout kicks (period 5), computed in the same `INSERT` as the match rows. A player's is over their own shots; as with counts, only lineup players have a row. A team's `xg_for` is over the shots of the acting team (`event.team_id`), players outside the lineups included, and `xg_against` over the opponent's, so one side's `xg_against` equals the other's `xg_for`. No shots: 0. Rollups sum them like the other totals.
- **Deploying:** after the migration, run `stats_all` (`CLAUDE.md`). Until its jobs drain, existing rows report 0 xG.
- **API:** player season and career totals add `xg`, `xg_per_90` (xG × 90 / minutes) and `xg_per_match` (xG ÷ appearances); team totals add `xg_for`, `xg_against`, `xg_for_per_match` and `xg_against_per_match` (÷ matches played). Rates are 0 when the divisor is. The player and team match summaries (index and one match) add `xg`, and `xg_for` and `xg_against`. All rounded to 2 decimals.

Related, but separate from this plan: #122 (to be closed by #124), #123 (the E2E suite runs on every `compose watch`), #52 (soccer E2E coverage), #38 (OpenLineage).
