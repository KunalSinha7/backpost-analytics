# Data architecture: ingest → transform → stats → API

How soccer data moves from providers to the API, and the rules that keep it correct. It describes the system as built for StatsBomb open data. Tracking issue: #137. The original proposal and the phase-by-phase migration are in this file's git history.

## Goals

- **Layered data.** Keep what a provider sent, separately from the cleaned data, and separately from calculated stats, so each layer can be rebuilt from the one below.
- **Incremental processing.** A new or corrected match reprocesses only that match and the players, teams and competition seasons in it.
- **Fast reads.** Stats endpoints serve precomputed rows and never aggregate events per request.
- **Room to grow.** More stats, more providers, live data and model-based stats, without redesigning the pipeline.
- **Stay simple.** One repo, one Docker image, one Postgres database. New infrastructure is added only when a concrete need appears.

Non-goals: real-time serving, and microservices.

## Overview

```mermaid
flowchart LR
  SB["Providers<br/>(StatsBomb open data)"]
  UI["Frontend"]
  subgraph api["api process"]
    RD["read routes"]
    JB["start ingest, job status"]
  end
  subgraph worker["worker process (same image)"]
    ING["ingestion"]
    TR["transform"]
    ST["stats + rollups"]
    PER["periodic tasks"]
  end
  RAW[("raw layer<br/>payloads as sent")]
  CLEAN[("clean layer<br/>canonical model")]
  CALC[("calculated layer<br/>precomputed stats")]
  Q[("job queue")]
  UI --> RD & JB
  JB -->|enqueue| Q
  PER --> Q
  Q --> ING & TR & ST
  ING -->|fetch| SB
  ING -->|"changed payloads + enqueue transform"| RAW
  RAW --> TR -->|"replace one match + enqueue stats"| CLEAN
  CLEAN --> ST -->|"per-match rows, then sums"| CALC
  CALC -->|"stats"| RD
  CLEAN -->|"matches, events, lineups"| RD
```

Everything lives in one Postgres database: the three data layers and the job queue ([procrastinate](https://procrastinate.readthedocs.io/)). The stages never call each other. Each one reads its input layer, writes its own, and enqueues the next stage's job.

## Layers

| Layer | Holds | Written by | Rebuilt from |
|---|---|---|---|
| Raw | Each payload as the provider sent it, with a content hash | `ingestion` | the provider |
| Clean | One canonical model of matches, events, lineups, players, teams, … | `transform` | raw |
| Calculated | Precomputed stats per player and team, at match, competition season and career level | `stats` | clean |

**Raw.** There's one row per match and kind (matches, events, lineups, 360 frames), plus one per competition season for the catalog, so a change can be traced to a single match. Rows are upserted, so the layer holds the latest payload rather than a history. A hash of canonical JSON decides whether anything changed, and the provider's own version fields (StatsBomb's `last_updated`) decide what to fetch again. Ingestion never reads the clean layer: it finds a season's matches from its own raw rows, so it doesn't depend on transform having run.

**Clean.** A transform treats three kinds of rows differently:
- **The match itself** is upserted on its provider id, and its id never changes. URLs and stats foreign keys stay valid.
- **Shared entities** (players, teams, competition seasons, …) are get-or-created and never deleted by a match. Several matches can set the same attribute. The most recently fetched payload wins, and a missing value never overwrites a known one.
- **Match-owned rows** (events, lineups, frames, …) are deleted and re-inserted in one transaction. They get deterministic `uuid5` ids from the provider's natural keys. So reprocessing a match recreates the same ids, links and frontend keys survive corrections, and rebuilding from scratch gives identical rows.

A source adapter turns a provider's payloads into the canonical model, so a new provider adds an adapter, not a new pipeline. A kind with no raw row means "not fetched", not "empty": the transform leaves that kind's clean rows alone. That makes the order of ingests and transforms irrelevant.

**Calculated.** Per-match rows come from the clean layer. Season rows are sums of per-match rows, and career rows are sums of season rows; no level is computed independently of the one below. Additive stats (counts, minutes, goals, xG) fit this shape, and rates such as per 90 are computed from the totals when they're read. Event counts are kept per type and per value of each qualifier (`app/core/event_fields.py`: `EVENT_QUALIFIERS` and `EVENT_FLAGS`), such as passes by outcome. All stat definitions (visible stats and hidden additive components) live in the `stat_definition` table (`kind` in `event_count`, `calculated`, `column`, `formula`, `component`), and per-match/season/career values for `event_count`, `calculated`, and `component` rows live in the unified `*_stat_value` tables (`player_*_stat_value`, `team_*_stat_value`). Named `event_count` stats are defined by `COUNT_RULES` in `app/stats/calculators/event_counts.py`; SQL-computed `calculated` and `component` totals live in `app/stats/calculators/` (`progression.py`, `finishing.py`, `possession.py`, `defending.py`, `goalkeeping.py`) and roll up via `SUM(total)` in `app/stats/repositories/stat_values.py`. Read-time `column` and `formula` stats are resolved by `FORMULA_RESOLVERS` in `app/api/services/stat_formulas.py`, and `app/api/services/stat_assembly.py` (`assemble_stats`) merges catalog definitions, `stat_group` layout, stored values, and column values for the API. Adding or changing a stat requires a `stat_definition` migration (`app/alembic/stat_helpers.py`) and a `stats_all` rebuild when calculated values change (see [adding-stats.md](adding-stats.md)). Which page sections (goalkeeping, overview, attacking, midfield, defense, etc.) each visible stat appears in is data in `stat_group` and `stat_group_member` (matched by `stat_key`), so sections can be regrouped without a deploy. A stat can be in several sections, such as goals in Overview and Attacking. For example, to move a stat:

```sql
UPDATE stat_group_member
SET group_id = (SELECT id FROM stat_group WHERE name = 'Midfield'), position = 5
WHERE stat_key = 'crosses'
  AND group_id = (SELECT id FROM stat_group WHERE name = 'Attacking');
```

Stats are matched by `stat_key`, so a visible stat with no `stat_group_member` row appears under "Other".

Goalkeeping stats come from both sources:
- **Event counts.** Saves, shots on target faced, and claims and punches are key stats like any other. Save % is saves as a share of shots on target faced.
- **Stats rows.** The stats job matches opponent shots and goals to the player's Goalkeeper stints by period and clock. The clock restarts each period, so first-half stoppage time shares minutes with the start of the second half. A stint's end is exclusive, so a goal at the second of a keeper change counts for the one coming on. That gives minutes in goal, goals conceded (own goals by the keeper's team included), xG faced (every shot) and clean sheets. A clean sheet means at least 60 minutes in goal without conceding, the Premier League's rule.
- **Combined.** Goals prevented is xG faced less the goals scored past the keeper. Those goals come from the keeper's own events, so own goals, which have no xG, are left out of both. The open data has no post-shot xG, so this uses the pre-shot xG of every shot faced, and so it rates the defence in front of the keeper too. Counting only on-target shots would be worse: pre-shot xG undervalues them, which put every keeper well below 0.

A keeper stat's per-90 rate is per 90 minutes in goal.

The Goalkeeping section, and keeper stats in any section, are shown only to a player with minutes in goal in their career, or, on a match page, in that match. It comes first, as the section order puts it. A team page shows it after the other sections, though before Other; there, goals conceded and xG faced are the goals and xG against, and a clean sheet is a match the opponent didn't score in.

## Change propagation

```mermaid
sequenceDiagram
  autonumber
  participant P as Provider
  participant I as ingestion
  participant Q as job queue
  participant T as transform
  participant S as stats
  I->>P: fetch
  I->>I: compare content hash with stored raw row
  alt new or changed
    I->>Q: write raw row + enqueue transform(match), one transaction
  else unchanged
    I->>I: skip
  end
  Q->>T: transform(match)
  T->>Q: replace match-owned rows + enqueue stats(match), one transaction
  Q->>S: stats(match)
  S->>S: affected = entities in old stats rows ∪ entities in new clean rows
  S->>Q: rebuild per-match rows + enqueue rollup per affected entity and season
  Q->>S: rollup → re-sum season row, enqueue rollup_career
  Q->>S: rollup_career → re-sum career row
```

What a single corrected match touches:

```mermaid
flowchart TD
  M["Corrected match"] --> PM["per-match rows<br/>~30 players, 2 teams"]
  PM -->|rollup| PS["season rows<br/>those players and teams, 1 competition season"]
  PS -->|rollup_career| PC["career rows<br/>those players and teams"]
  X["Every other player, team and season<br/>not touched"]:::untouched
  classDef untouched stroke-dasharray: 5 5
```

Rules that keep this correct:

- **Write and enqueue together.** Every hop commits its write and the next job in one transaction. Otherwise a crash between the two would leave a changed payload whose hash already matches, and the match would never be reprocessed. This is the main reason the queue lives in Postgres.
- **Every job is safe to re-run**, and reads current state, not a snapshot. That's what makes it safe to collapse duplicate jobs and to retry.
- **The affected set includes removals.** A correction can take a player out of a match, or move a match to another season. The stats job rolls up the entities in the match's old stats rows as well as the new ones. A rollup with nothing left below it deletes its row.
- **One code path.** A full rebuild (`transform_all`, `stats_all`) runs the same per-match jobs for every match. It's not a separate batch implementation, so incremental and full results can't drift.

Materialized views don't fit, because refreshing one recomputes the whole view.

## Concurrency

The design assumes several workers.

- **Duplicate jobs collapse.** Every job is keyed by the entity it works on. The queue keeps at most one waiting job per key, and runs at most one job per key at a time.
- **Rollups are their own jobs.** Season and career sums aren't computed inside a match's stats job, because two matches of the same team would each sum without the other's uncommitted rows. Career rollups get their own key, so a league match and a cup match for the same player can't overwrite each other's career row.
- **Advisory locks inside transactions.** The queue's locks are held by job status, not by a transaction, so a job can be reclaimed while a stalled worker still writes. Jobs that delete and re-insert therefore also take a Postgres advisory lock on their entity. A writer holds the next job's lock while it commits its rows and the enqueue. Otherwise the next job could start early and read stale data. Locks are taken in a fixed order to avoid deadlocks.

These cases are tested concurrently: stats for two matches of one team, rollups for one player in two seasons, and two copies of the same stats job.

## Job lifecycle

- **Claim and reclaim.** Workers claim jobs with `SKIP LOCKED` and send heartbeats. A periodic task puts the jobs of a worker with a stale heartbeat back in the queue.
- **Retries** use exponential backoff, for transient errors only (provider fetch, network, database connection). Anything else fails at once.
- **Errors.** Each failed attempt's error is stored in a table, and the job-status endpoints return it.
- **Retention.** Succeeded jobs are deleted after 30 days. Failed ones are kept.
- **Size.** Transform, stats and rollup jobs each cover one match or one entity, so a retry repeats a small piece of work.
- **Monitoring.** A job-stats endpoint reports counts per status and the age of the oldest waiting job. Without it, a stuck pipeline looks like stale data with no error.
- **Triggers.** The competition catalog syncs daily and when a worker starts. Match and event ingests start from the Ingest page until #151 schedules them.

## Modules and processes (modular monolith)

```mermaid
flowchart LR
  subgraph modules["Allowed imports: every module depends only on core"]
    direction TB
    api --> core
    ingestion --> core
    transform --> core
    stats --> core
  end
```

- **Modules:**
  - `core`: database, settings, table models, the job queue and locks;
  - `ingestion`: providers → raw;
  - `transform`: raw → clean;
  - `stats`: clean → calculated;
  - `api`: read routes, plus creating jobs and reporting their status.
- **Boundaries.** Modules communicate only through the database, and none imports another. pytestarch enforces this in the tests.
- **One image, two processes.**
  - `api` serves reads and enqueues jobs, and never runs pipeline work itself.
  - `worker` runs every job and can be restarted safely.
  - A `live-receiver` process would join them for streaming sources (#135).
- **Why not microservices:** one developer, one database, and every stage shares the same tables. Split something out only when it needs to scale independently, needs a different runtime, or gets a separate owner.

## Extending it

| Change | What it needs |
|---|---|
| A new stat | Follow [adding-stats.md](adding-stats.md): register in `stat_definition` + `stat_group_member` via `app/alembic/stat_helpers.py`, add a `CountRule` (`app/stats/calculators/event_counts.py`), SQL calculator (`app/stats/calculators/`), or `FORMULA_RESOLVERS` entry (`app/api/services/stat_formulas.py`), and defer `stats_all` |
| Another batch provider (API, scraper) | A fetcher writing raw rows and a source adapter; scrapers store the raw HTML or a versioned parse, so it can be re-parsed without re-scraping |
| Live feeds (#135) | A long-running receiver writing *provisional* raw rows; frequent reprocessing of the live match; *final* payloads replace provisional ones; push updates to the UI |
| Multiple providers for the same entities (#134, #146) | Provider-neutral ids, canonical entities with per-provider id mappings, matching rules with review, per-field precedence, coordinate normalization in each adapter |
| Model-based stats (#136) | Not incremental: one result changes ratings across many teams. Recomputed in full on a schedule (e.g. DuckDB reading Postgres), written and served with a `model_version` |

## Technology choices

| Tool | Decision | When to revisit |
|---|---|---|
| Postgres | Holds every layer and the job queue | — |
| procrastinate | Job queue, locks, retries and periodic tasks, in Postgres | When dependencies between jobs outgrow it |
| Plain Python + SQL transforms | In use | Around a dozen calculated tables, or dependencies that get hard to follow; then consider dbt |
| Dagster | Not used | A second source, or job dependencies beyond procrastinate; it also brings lineage (#38) |
| DuckDB | Not for serving or rebuilds | Feature sets and full model recomputes |
| Message broker | Not needed | Many concurrent live matches, or several independent consumers |

**Why Postgres serves the stats, not DuckDB.** With stats precomputed, every read is an indexed lookup of a few rows, and Postgres answers in milliseconds. Serving from DuckDB would mean a second database to keep in sync after every ingest, with a single writer at a time.

## What's next

None of these is started.

- **#151:** schedule ingest, triggered by changes in StatsBomb's repo, with a nightly full scan and a weekly full reprocess.
- **#146:** provider-neutral ids in place of the remaining StatsBomb ids, as groundwork for #134.
- **Later:**
  - #134: multi-source identity;
  - #135: live data;
  - #136: opposition-adjusted stats.
- **Follow-ups:**
  - #152: remove an unused endpoint;
  - #153: tables that page on the server but sort in the browser;
  - #154: seeding data so the end-to-end tests run in CI;
  - #155: schema drift between the models and the migrations;
  - #156: a test that fails depending on run order.
- **Team pages** in the frontend, for the team stats that already exist. There's no issue for this.
