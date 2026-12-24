# Data architecture: ingest → transform → stats → API

How soccer data moves from providers to the API: what each layer holds, how a change propagates, and the rules that keep it correct. It describes the system as built for StatsBomb open data. Tracking issue: #137. The original proposal and the phase-by-phase migration are in this file's git history.

## Goals

- **Layered data.** Keep what a provider sent, separately from the cleaned data, and separately from calculated stats, so each layer can be rebuilt from the one below.
- **Incremental processing.** A new or corrected match reprocesses only that match and the players, teams and competition seasons in it, not unrelated data.
- **Fast reads.** Stats endpoints serve precomputed rows and never aggregate events per request. Cheap listing counters (`match_count`, `event_match_count`, `has_events`) stay as indexed queries on the clean tables.
- **Room to grow.** More stats, more providers (other APIs, scraping), live data, and model-based metrics such as strength of opposition, without redesigning the pipeline.
- **Stay simple.** One repo, one Docker image, one Postgres database. New infrastructure is added only when a concrete need appears.

Non-goals: real-time serving, and microservices.

## Overview

The layers are raw → clean → calculated. They are connected only by procrastinate jobs in Postgres.

Diagrams are [Mermaid](https://mermaid.js.org/): GitHub renders them, and you edit them as text in this file (preview at [mermaid.live](https://mermaid.live)).

```mermaid
flowchart LR
  SB["StatsBomb open data"]
  UI["Frontend<br/>/match/{id}, /player/{id},<br/>Ingest page"]
  subgraph api["api process (FastAPI)"]
    RD["GET routes<br/>reads calculated + clean tables"]
    JB["POST ingest, refresh → 202 + job<br/>GET /jobs/{id}, /jobs/stats"]
  end
  subgraph worker["worker process (same image)"]
    ING["ingestion<br/>sync_catalog, ingest_competitions,<br/>ingest_events"]
    TR["transform(match / competition_season)"]
    ST["stats(match) → rollup → rollup_career"]
    PER["periodic: sync_catalog daily 04:00,<br/>retry_stalled_jobs, remove_old_jobs"]
  end
  RAW[("raw_payload<br/>provider JSON + content_hash")]
  CLEAN[("clean tables<br/>uuid5 ids for match-owned rows")]
  CALC[("player_* / team_*<br/>match, season, career stats + xG")]
  Q[("procrastinate_jobs<br/>+ job_error")]
  UI --> RD & JB
  JB -->|enqueue| Q
  Q --> ING & TR & ST
  PER --> Q
  ING -->|fetch| SB
  ING -->|"changed hash → raw row + enqueue transform"| RAW
  RAW --> TR -->|"replace match rows + enqueue stats"| CLEAN
  CLEAN --> ST -->|"per-match rows, then sums"| CALC
  CALC -->|"precomputed stats"| RD
  CLEAN -->|"match context, events, lineups"| RD
```

- **Ingestion** (`backend/app/ingestion/`) only fetches. It writes a `raw_payload` row when a payload's content hash changes, and in the same transaction enqueues the `transform` job for that match or competition season.
- **Triggers.** Only `sync_catalog` runs on a schedule: it fetches the competition list behind the Ingest page. Ingest All (`ingest_competitions`) and the per-season events, lineups and 360 ingest (`ingest_events`) run only from the Ingest page. #151 schedules them.
- **Transform** (`backend/app/transform/`) rebuilds one match's clean rows from its latest raw rows in one transaction, through the StatsBomb source adapter, with stable `uuid5` ids.
- **Stats** (`backend/app/stats/`) rebuilds a match's `player_match_stats` and `team_match_stats` rows, xG included. It then rolls the affected players' and teams' season and career rows up from them.
- **API** (`backend/app/api/`) never aggregates events per request. Player and team stats endpoints read the calculated tables, and match pages read the clean tables.
- **Frontend:**
  - match pages: `/match/{id}`, with overview, events and visualize tabs;
  - player pages: `/player/{id}` and `/player/{id}/match/{match_id}`.
  Team stats have endpoints but no pages yet.
- **Rebuilds:** `transform_all` and `stats_all` rerun the same per-match code for every match. The commands are in `CLAUDE.md`.

## Layers

| Layer | Contents | Written by | Rebuilt from |
|---|---|---|---|
| Raw | `raw_payload`: payloads as each provider sent them, with `source_id`, `kind`, `external_id`, `payload`, `content_hash`, `source_version`, `fetched_at` and `status` (provisional/final) | `ingestion` | the provider |
| Clean | Canonical normalized model: `soccer_match`, `event`, `lineup`, `lineup_position`, `frame360`, shared entities, … | `transform` | raw |
| Calculated | Precomputed stats, keyed by what they describe (player × match, player × competition season, team × match, …) | `stats` | clean |

### Raw layer

- **Format.** `payload` is the provider's JSON, not a DataFrame row. For StatsBomb it is statsbombpy's dict output (`public.frames` for 360 frames).
- **Grain.** There is one row per match for each of matches, events, lineups and 360 frames, so a change can be traced to a single match. The per-season matches file is split into one row per match. The competitions list is one row per competition season.
- **Key and retention.** `raw_payload` is unique on `(source_id, kind, external_id)` and upserted: it holds the latest payload, not a history. A `final` payload replaces a `provisional` one, and a `provisional` payload never replaces a `final` one (#135).
- **Hash.** `content_hash` is the sha256 of canonical JSON (sorted keys, no whitespace), so the same data always hashes the same.
- **Match discovery.** Ingestion finds a competition season's matches from its own `matches` raw rows, never from the clean `soccer_match` table, so it doesn't depend on transform having run. Any job can write the `matches` rows: Ingest All writes them for every season, and the per-season events ingest fetches the rest.
- **When to refetch.** Events and lineups rows store the match's `last_updated` they were fetched under in `source_version`, and frames rows store `last_updated_360`. A kind is refetched when its row is missing or its `source_version` differs from the match's current value. Event corrections live in the events file, so a changed `last_updated` refetches it before the transform job is enqueued. Ingestion writes all of a match's changed raw rows and enqueues one `transform(match)` in a single transaction.
- **Missing files.** A missing lineups or frames file skips that kind for the match, and the next run retries it. Missing events fail the job.
- **Fresh reads.** Raw fetches bypass statsbombpy's 10-minute HTTP cache, so Refresh and change detection see StatsBomb's current files.
- **Competition seasons.** `soccer_match.competition_season_id` is NOT NULL, so `transform(match)` get-or-creates its competition season from the latest `competitions` raw row, like any shared entity, or from the match payload if the catalog has no row for it. There's no ordering dependency on a separate competitions transform. A changed `competitions` row enqueues `transform(competition_season)`. That job only updates the catalog fields: it never creates a competition season, so syncing the catalog doesn't fill the competitions page with editions that have no matches.
- **Ingest page catalog.** `GET /soccer/competitions/available` reads the `competitions` raw rows that `sync_catalog` stores, and never calls StatsBomb from the API process. `sync_catalog` runs when a worker starts: the worker command in `compose.yml` defers it with `procrastinate defer --ignore-already-enqueued`. It also runs daily at 04:00 UTC, and from the Ingest page's Refresh button (`POST /soccer/competitions/available/refresh`).

### Clean layer

The clean layer has three kinds of rows, and a match transform treats each kind differently.

| Kind | Tables | What a transform does |
|---|---|---|
| The match itself | `soccer_match` | Upserts it on `(source_id, external_id)`. The row and its id are never replaced, so `/match/{id}` URLs and `*_match_stats` foreign keys stay valid |
| Shared entities | `player`, `team`, `team_alias`, `position`, `referee`, `stadium`, `manager`, `competition`, `season`, `competition_season`, `competition_stage` | Get-or-create with `INSERT … ON CONFLICT DO NOTHING`, then `SELECT`, so two workers creating the same new player don't collide. Never deleted by a match transform |
| Match-owned rows | `event`, `event_relation`, `match_formation`, `match_formation_slot`, `shot_freeze_frame`, `frame360`, `lineup`, `lineup_position` | Deleted and re-inserted inside the transaction |

**Ids stay stable.**
- **Match-owned rows** get deterministic ids: `uuid5` from the source and the row's natural key built from provider ids, never from our own uuids. For example, the key is the event's external id, or the StatsBomb match id plus the StatsBomb player id for a lineup.
- **Rows without their own provider id** (`lineup_position`, `match_formation_slot`, `shot_freeze_frame`) add their index in the source array to the key, because a player can have several stints in the same position in one match.
- **What this buys:**
  - Reprocessing a match recreates the same ids, so event links and frontend keys survive a correction.
  - "Transforming twice gives identical rows" can be checked literally.
  - A rebuild into an empty database produces the same ids.
- **`soccer_match` and shared entities** get `uuid5` ids when they are new. Rows created before the transforms existed keep their original random ids.

**The source adapter.** `SourceAdapter` (`transform/canonical.py`) has two methods, `match(payloads by kind)` and `competition_season(payload)`. StatsBomb's adapter (`transform/statsbomb.py`) is the only one. The derived rows come from the parsed payload in `transform/services/match.py`: assist links, relations, formations and shot freeze frames. Players are resolved by `(source_id, external_id)`.

**A missing raw row means "not fetched".**
- **Only fetched kinds are replaced.** A match with no `events`, `lineups` or `frames` raw row keeps its clean rows of that kind; only the kinds that have a raw row are replaced. A payload that is present but empty clears them.
- **What travels with what.** Relations, formations and shot freeze frames go with the events, and stints with the lineups.
- **Frames survive an events replace.** `frame360.event_id` is `ON DELETE SET NULL`, and every transform links a match's unlinked frames to its events by `event_statsbomb_id`.
- So the order of ingests and transforms doesn't matter.

**Stints** need the match's last event, for a player still on at the final whistle.
- The last event comes from the events payload, or from the clean events when the events weren't fetched.
- A match with no events at all gets its stints from the transform that follows its events ingest.
- If the lineups aren't fetched but the events change, the kept open-ended stints keep their old end.

**Shared-entity attributes.** Several matches can set the same field, such as `player.nickname` or `nationality`.
- **Newest payload wins**, not whichever match was processed first: an update applies only if the payload's `fetched_at` is newer than the entity's stored `attrs_fetched_at`. Every shared entity except `team_alias` has `attrs_fetched_at`.
- **Which payload sets them.** Teams, officials, stadiums and stages take their attributes from the match payload, and players from the lineups. Mentions in events only create missing rows.
- **Gaps.** A newer payload never replaces a known value with a missing one, and an older one may fill a gap. StatsBomb leaves a player's nickname out of some lineups, for example. `attrs_fetched_at` is one timestamp per row, not per field. So when the newest payload lacks a value and several older ones disagree, the first of them to be transformed wins.
- **Contradictions.** Where payloads contradict each other the newest wins, even if it's wrong: one men's match lists "Juventus W" as a male team.
- Per-field timestamps and per-field precedence between providers belong to #134.

**Managers.** Where a team lists several managers, `home_manager_id` / `away_manager_id` point at the first one, and `home_manager_name` / `away_manager_name` list every name.

**Speed.** A transform takes about a second. Deleting a match's events depends on the partial indexes on `event.key_pass_event_id` and `event.assisted_shot_event_id`: without them, each deleted event scans the whole table for links to it.

**Checking a rebuild.** `app.transform.row_counts` prints row counts and diffs them against an earlier run (`CLAUDE.md`). Its "rows without a uuid5 id" lines (events, lineups, frames) must be 0. Any other value means a match whose raw row of that kind is missing, or a `transform_all` that hasn't finished.

### Calculated layer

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

**Player tables** (`core/models/player_stats.py`):
- **Grain.**
  - `player_match_stats` is player × match: competition season, team, `started`, jersey number, `appeared`, `minutes_played`, `xg`.
  - `player_competition_season_stats` and `player_career_stats` hold `appearances`, `minutes_played` and `xg`.
  - Each table has an event-count child table, keyed by its parent's key plus `type_name`.
- **Foreign keys.** Children cascade with their parent row. Every other foreign key (player, match, team, competition season) is RESTRICT, so a deletion can't drop per-match rows behind the rollups' back.
- **Rows from the lineup.** Per-match rows come from the clean lineup. So unused substitutes get a row (0 minutes, `appeared` false), and their events, bench cards included, are counted.
- **Not counted.** Events by players who aren't in a lineup aren't counted for players, but are for their team.
- **Minutes** are the union of the player's stints, cut at the match's last event outside a penalty shootout. The transform resolves open-ended stints the same way. Minutes are stored unrounded, and the API rounds them to 2 decimals.
- **xG** is the sum of `event.shot_statsbomb_xg` over the player's own shots.

**Team tables** (`core/models/team_stats.py`):
- **Grain.**
  - `team_match_stats` is team × match: competition season, opponent, `is_home`, `goals_for`, `goals_against`, `result` (W/D/L), `xg_for`, `xg_against`.
  - `team_competition_season_stats` and `team_career_stats` hold `matches_played`, `wins`, `draws`, `losses`, `goals_for`, `goals_against`, `xg_for` and `xg_against`.
  - Each table has an event-count child table, keyed `(team_id, match_id, type_name)`, `(team_id, competition_season_id, type_name)` and `(team_id, type_name)`. Foreign keys work as for players.
- **Two rows per match**, one per side, from the clean `soccer_match`.
- **Goals** are the match score. StatsBomb records it without penalty shootout goals (checked on dev), so a match decided by a shootout is a draw.
- **A match without a score** (both scores null) gets null goals and result. It counts towards `matches_played` but adds no goals, and no win, draw or loss.
- **Event counts** are by the acting team (the event's `team_id`), and include events of players who aren't in a lineup. So:
  - "Own Goal Against" counts own goals the team scored into its own net;
  - "Dribbled Past" counts the times its players were beaten;
  - administrative events such as Half Start, Half End and Starting XI appear too.
- **xG.** `xg_for` sums the acting team's shots and `xg_against` the opponent's, so one side's `xg_against` equals the other's `xg_for`.
- **Same team on both sides.** A match whose source gives the same team on both sides gets one row (`ON CONFLICT DO NOTHING`) instead of failing the stats job.

**Shared rules:**
- **Penalty shootouts.** Shootout events (period 5) aren't counted at any level, xG included, because they aren't in minutes or goals. The event lists still return them.
- **Unrounded storage.** xG columns are floats, NOT NULL, default 0, and stored unrounded. A player with no shots, or a team with none, has 0.
- **Rollups delete and re-insert** their row and its counts from a `SUM … GROUP BY` of the level below. A key with nothing left below it therefore has no row.

### API

- **Player stats.**
  - `GET /soccer/players/{id}/stats` returns `seasons` and `career`. `seasons` has one row per competition season, newest first by the season name's start year, then end year. `career` is null until the player's career rollup has run.
  - Totals include each event type's `total`, `per_90` and `per_match`, plus `xg`, `xg_per_90` (xG × 90 / minutes) and `xg_per_match` (xG ÷ appearances).
- **Player matches.**
  - `GET /soccer/players/{id}/matches` is the match index, with an optional `competition_season_id`. Each row includes `xg`.
  - `GET /soccer/players/{id}/matches/{match_id}` is one match: match context, stints and events from the clean layer, plus minutes, counts and xG from `player_match_stats`. It returns a distinct 404 ("Stats for this match are not built yet") until the match's stats job has run.
  - `GET /soccer/players/{id}` returns the player with `match_count`.
- **Team stats.**
  - `GET /soccer/teams/{id}/stats` returns `seasons` and `career`, with the totals above. Seasons are in the same order as for players, from the shared `api/repositories/ordering.py`. It adds goals for and against per match, each event type's `total` and `per_match`, and `xg_for`, `xg_against`, `xg_for_per_match` and `xg_against_per_match`.
  - `GET /soccer/teams/{id}/matches` is the match index, with an optional `competition_season_id`. Each row includes `xg_for` and `xg_against`.
  - `GET /soccer/teams/{id}/matches/{match_id}` is one match: context, goals, result, xG and counts by type. Its 404s are distinct: unknown team, unknown match, team not in the match, stats not built yet.
- **Rounding and rates.** Rates are 0 when their divisor is 0. Values are rounded to 2 decimals, and rates are computed from the unrounded values.
- **Paging.** The player and team match indexes take `skip` ≥ 0 and `limit` 1–200, and return 422 otherwise.
- **Matches.** `GET /soccer/matches/{id}` returns one match with its competition and season names. `GET /soccer/events` takes `skip` ≥ 0 and `limit` 1–10000.
- **While a rebuild runs.** Until `stats_all`'s jobs drain, the stats endpoints return empty `seasons` and a null `career`, the match indexes are empty, and the one-match endpoints return 404.

## Work queue and change propagation

The Postgres job queue (procrastinate's `procrastinate_jobs`) is the only coordination between stages. Nothing calls across modules directly.

1. **Ingest** writes raw rows. When a payload's hash is new or has changed, it enqueues a **transform job for that match** in the same transaction as the raw write.
2. **Transform** rebuilds that match's clean rows in one transaction (see [Clean layer](#clean-layer)), and enqueues a **stats job for that match** in that same transaction.
3. **Stats** rebuilds that match's per-match rows and works out which players, teams and competition seasons were affected. It then enqueues rollups that rebuild only their season and career rows.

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

**Jobs** (`stats/tasks.py`): `stats(match_id)`, `rollup(entity, entity_id, competition_season_id)` and `rollup_career(entity, entity_id)`. `entity` is `player` or `team`, with one `EntityStats` implementation each, registered in `stats/services/stats.py`. A future entity kind adds its own implementation.

Rules that keep this correct:

- **Every job is safe to re-run.** Running a job twice produces the same rows. Retries also depend on the [job lifecycle](#job-lifecycle) and on the [concurrency](#concurrency) rules.
- **Jobs read current state, not a snapshot.** A transform reads the latest raw rows for its match, and a rollup re-sums whatever per-match rows exist when it runs. That is what makes it safe to collapse duplicate jobs.
- **Higher-level stats are sums of the level below.** Season rows sum per-match rows, and career rows sum season rows. Neither is ever computed independently of the rows it summarizes.
- **The affected set includes removals.** A correction can take a player out of a match. So the stats job takes the entities in the match's existing stats rows, plus those in the new clean rows (for teams, the match's home and away teams). It deletes per-match rows for entities no longer in the match, and rolls up both sets.
  - A match deleted at the source, or moved to another competition season, is handled the same way.
  - When a rollup finds no per-match rows left for its `(entity, competition season)`, it deletes the season row. `rollup_career` likewise deletes a career row with no season rows left. So incremental results match a full rebuild.
  - A stats job for a match missing from the clean layer is a no-op: RESTRICT means such a match can't have stats rows.
- **A full rebuild must match the incremental path.**
  - A full rebuild runs the same per-match transform and stats code for every match, then the rollups. It is not a separate implementation, for example in DuckDB.
  - `stats_all` enqueues `stats` for every clean match. It also enqueues a rollup for every existing season and career row, players' and teams', so rows with nothing left below them are deleted.
  - The test compares tables ignoring the surrogate ids of shared entities and of `soccer_match`, and compares float columns (such as xG) with a tolerance.

Postgres materialized views don't fit, because `REFRESH MATERIALIZED VIEW` recomputes the whole view.

## Concurrency

The design assumes several workers. The job queue is [procrastinate](https://procrastinate.readthedocs.io/), and every job sets two keys from its entity, for example `ingest_events:statsbomb:43:3`. Three rules stop jobs from running into each other:

- **Duplicate jobs collapse.** The key is the job's `queueing_lock`: procrastinate allows one waiting (`todo`) job per key, so enqueueing a job that's already waiting returns that job instead of adding one.
- **One running job per key.** The same key is the job's `lock`: procrastinate won't start a job while another with the same lock is running, so a job enqueued while its twin runs waits for it. `transform(match)` and `stats(match)` both use the match as their key. Without this, two delete-and-insert transactions on the same match would collide on unique keys or interleave.
  - *Accepted deviation:* the lock is held by job status, not by a database transaction. A worker that lost its database connection but keeps running can still be writing when its job is reclaimed (see [Job lifecycle](#job-lifecycle)), and the retry then runs alongside it.
  - Ingest tolerates this because it skips rows it already has.
  - Transforms delete and re-insert, so they also take `pg_advisory_xact_lock` on the match inside their transaction.
- **One rollup per key at a time.**
  - **Why rollups are separate jobs.** Season rows are rebuilt by a `rollup(entity, competition season)` job, not inside the match's stats job. Otherwise two matches for the same team could each compute a sum that misses the other's uncommitted match row.
  - **Career rows** get their own `rollup_career(entity)` job, locked on the entity alone. Each season rollup enqueues it, deduplicated. Otherwise two rollups for the same player in different competition seasons, say a league match and a cup match, would hold different locks and overwrite the career row.
  - **Several keys** are locked in sorted order, to avoid deadlocks.

**Advisory locks** (`core/locks.py`):
- **Ingest and transform.** Ingestion takes a match's or competition season's lock before writing its raw row, and commits per row, so a transaction holds one entity's lock. The transform takes the same lock before reading, and also takes its competition season's lock, shared, after its own.
  - Without this, an ingest's enqueue could collapse into a waiting transform that starts before the ingest commits. That transform would read the old row, and the unchanged hash would never enqueue it again.
- **Stats jobs** take the match's advisory lock (the transform's), then the `rollup:<entity>:<id>:<competition season>` keys, then the `rollup_career:<entity>:<id>` keys. Their procrastinate keys are `stats:match:<id>` and the same rollup keys.
  - **Order:** the match (the transform's lock), then rollup keys in sorted order, then career keys.
  - **Shared, then exclusive.** A job holds the next job's key *shared* while it writes and enqueues, and that job takes it exclusive before reading. Otherwise the same collapse could start a rollup that sums without the writer's rows. Shared, so stats jobs of one team, or season rollups of one player, don't wait for each other.
  - **Lock count.** A stats job holds about 32 locks: one shared lock per affected player and team rollup key (more if the match moved season). That's within Postgres's default `max_locks_per_transaction` (64 per connection, pooled across the server).

Tested by running, at once:
- two stats jobs for matches of the same team (the season row equals the sum of its match rows);
- two rollups for one player in different competition seasons (the career row equals the sum of season rows);
- two copies of `stats(match)` for the same match.

## Job lifecycle

procrastinate stores jobs in its own `procrastinate_*` tables, created by its Alembic branch (`alembic upgrade heads`).

- **Claim:** a worker claims a job with `FOR UPDATE SKIP LOCKED` and sets it to `doing`. The job then runs in its own transactions.
- **Heartbeat and reclaim:** workers record a heartbeat. The `retry_stalled_jobs` periodic task (procrastinate's documented recipe) puts the `doing` jobs of a worker whose heartbeat is stale, for example because it crashed, back in the queue. It runs every 10 minutes, with a higher priority than ingest jobs.
- **Retries:** `RetryStrategy` with exponential backoff, only for transient errors (StatsBomb fetch, network, database connection). After 5 retries, or on any other error, the job ends `failed`.
- **Errors:** procrastinate only logs a failed attempt's exception. A task middleware stores each one in `job_error` (attempt, `<type>: <message>` summary, traceback), and the job-status endpoints show the latest summary. *Accepted deviation:* the middleware wraps sync tasks only, so errors of async tasks (`retry_stalled_jobs` and `remove_old_jobs`) are only logged.
- **Retention:** the `remove_old_jobs` periodic task (procrastinate's builtin) deletes succeeded jobs after 30 days, with their `job_error` rows. Failed, cancelled and aborted jobs are kept.
- **Size:** transform, stats and rollup jobs each cover one match or one entity, so a retry repeats a small piece of work. `ingest_events` covers one competition season, and `ingest_competitions` the whole catalog.
- **Monitoring:** `GET /soccer/jobs/stats` returns job counts per status (queue depth, failed jobs) and the age of the oldest waiting job. Without these, a stuck pipeline looks like stale data with no error.

## Modules and processes (modular monolith)

```
backend/app/
  core/        DB session, settings, table models, job queue, advisory locks
  ingestion/   fetch from providers → raw layer, enqueue work
  transform/   raw → clean (canonical model, source adapters)
  stats/       clean → calculated tables
  api/         read-only routes + create-job / job-status
```

```mermaid
flowchart LR
  UI["Frontend"] -->|"reads, create job, job status"| APIP["api process<br/>FastAPI"]
  APIP -->|"read calculated + clean; enqueue jobs"| DB[("Postgres<br/>raw, clean, calculated, jobs")]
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

- **How modules communicate:** only through the database. pytestarch enforces the boundaries (`tests/test_architecture.py`), along with routes → services → repositories inside a module.
- **Import rule:** every module imports only `core`, and none imports another module. Table models live in `core`, including the clean and calculated tables the API reads. The API's read queries live in `api`.
- **One image, several processes:**
  - `api`: FastAPI. It serves reads and enqueues jobs, and never runs pipeline work itself.
  - `worker`: claims and runs ingestion, transform, stats and rollup jobs (see [Job lifecycle](#job-lifecycle)). It can be restarted safely. In dev it runs under `docker compose watch` with the backend's sync rules, and restarts on a change because it has no `--reload`.
  - `live-receiver`: added later for streaming sources (#135).
- **Why not microservices:** one developer, one database, and every stage shares the same tables. Split something into its own service only when it needs to scale independently, needs a different runtime, or gets a separate owner.

## Sources beyond StatsBomb open data

| Source type | Fit | What changes |
|---|---|---|
| Other APIs | Same batch shape | Poll with "changed since" cursors; rate limits, API keys, retries |
| Scraping | Same shape, more fragile | Store raw HTML or the parsed result with a parser version, so you can re-parse without re-scraping; check each site's terms |
| Live feeds | Needs a long-running receiver | Write `provisional` payloads; the worker reprocesses the live match every few seconds (stable ids keep event ids fixed, but replacing ~3k rows each time may call for upserting by external id instead); season and career rows update when the match is final; corrections arrive as `final`; the API pushes updates (SSE or WebSocket) |

**Identity is the hard part.** Each provider gives players and teams different ids. Some tables also still keep `statsbomb_id` columns next to `(source_id, external_id)`: `event`, `soccer_match` and `player`, plus `frame360.event_statsbomb_id` (#146). A second provider needs:

- canonical entities plus a per-provider id mapping;
- matching rules, with manual review of uncertain matches;
- per-field rules for which provider wins when they disagree;
- coordinate normalization (StatsBomb's 120×80 grid versus 0–100 percentages elsewhere), done in each source adapter.

## Technology choices

| Tool | Decision | When to revisit |
|---|---|---|
| Postgres | Holds every layer and the job queue | — |
| procrastinate | Job queue, locks, retries and periodic tasks, in Postgres | When dependencies between jobs outgrow it |
| Plain Python + SQL transforms | In use | When there are about a dozen calculated tables, or dependencies between them get hard to follow |
| dbt (`dbt-postgres`) | Later: incremental SQL models, dependency tracking, tests | As above |
| Dagster | Later: per-match partitions, lineage | When a second source arrives, or dependencies between jobs outgrow procrastinate. It emits OpenLineage (#38). Put it in its own uv workspace package. Scheduled ingest (#151) uses procrastinate's periodic tasks instead |
| DuckDB | Not for serving the API, and not for full rebuilds (those rerun the normal pipeline code) | Use for ML feature sets and full model recomputes; it reads Postgres directly |
| Message broker (Kafka etc.) | Not needed | Only with many concurrent live matches or several independent consumers; until then the Postgres queue is enough |

**Why DuckDB isn't the serving layer:**
- **Postgres is fast enough here.** With stats precomputed, each API read is an indexed lookup of a few rows, which Postgres answers in milliseconds. DuckDB's strength is scanning and aggregating large tables.
- **The cost of a second database.** Serving from DuckDB would mean keeping it in sync with Postgres, and rebuilding or swapping its file after every ingest. It also allows only a single writer at a time.

## Model-based metrics

Stats like xG, totals and per-90 are additive and stay incremental. Strength-of-opposition adjustments aren't: one new result changes a team's rating, and that ripples into the adjusted numbers for everyone that team has played. Model outputs (#136) therefore:

- are recomputed in full on a schedule, for example with DuckDB reading Postgres;
- are written with a `model_version`;
- are served with the version that produced them.

## What's next

None of these is started.

- **Scheduled ingest (#151).** An hourly check for new commits to StatsBomb's open-data repo. Changed files map to targeted per-season and per-match ingests, for every catalog season. A nightly full scan is the fallback, and a weekly `transform_all` reprocesses everything.
- **Provider-neutral ids (#146).** Replace the remaining `statsbomb_id` columns with `(source_id, external_id)`. This is the groundwork for #134.
- **Later, not scheduled:**
  - #134: multi-source identity;
  - #135: live data ingestion;
  - #136: opposition-adjusted metrics with versioned model outputs.
- **Follow-ups:**
  - #152: remove the unused `GET /soccer/matches/teams`.
  - #153: server-paged tables sort only the current page. Sorting is off on the player match log and season stats tables for this reason.
  - #154: seed match data so the match and player e2e specs run in CI (related to #52).
  - #155: `alembic check` drift (event indexes, `soccer_match` foreign-key cascade).
  - #156: an order-dependent backend test failure.
- **Team pages.** Team stats have endpoints, but no frontend page uses them yet. There's no issue for this.

Related: #123 (the E2E suite runs on every `compose watch`), #38 (OpenLineage).
