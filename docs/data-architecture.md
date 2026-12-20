# Data architecture: ingest → transform → stats → API

Status: **proposed** (2026-12-20). Tracking issue: #137.

## Goals

- **Layered data.** Keep what a provider sent, separately from the cleaned data, and separately from calculated stats, so each layer can be rebuilt from the one below.
- **Incremental processing.** A new or corrected match reprocesses only that match and the players, teams and competition seasons in it, not unrelated data.
- **Fast reads.** The API serves precomputed rows. Nothing is aggregated per request.
- **Room to grow.** More stats (xG, team stats), more providers (other APIs, scraping), live data, and model-based metrics such as strength of opposition, without redesigning the pipeline.
- **Stay simple.** One repo, one Docker image, one Postgres database. New infrastructure is added only when a concrete need appears.

Non-goals: real-time serving today, and microservices.

## Current state

- **Fetching and parsing happen together.** StatsBomb open data is fetched and normalized in one step:
  - `POST /soccer/competitions/ingest` runs competitions and matches synchronously inside the request.
  - `POST /soccer/events/ingest` runs events, lineups (including stints) and 360 frames as a FastAPI `BackgroundTask` in the web process.
- **Existing matches are never re-read.** Ingest only inserts rows it doesn't already have, so StatsBomb corrections to existing matches are never picked up.
- **Source payloads are kept, but only per table.** They live in `raw` / `raw_event` jsonb columns on the normalized tables, not in a separate layer.
- **Player stats are computed per request.** `GET /soccer/players/{id}/stats` runs its queries against the clean tables every time. There are no per-match or team stats.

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
  CLEAN[("Clean layer<br/>match, event, lineup,<br/>lineup_position, ...")]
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
| Raw | Payloads exactly as each provider sent them: `source`, `kind`, `external_id`, `payload`, `content_hash`, `fetched_at`, `status` (provisional/final) | `ingestion` | the provider |
| Clean | Canonical normalized model (today's tables) | `transform` | raw |
| Calculated | Precomputed stats, keyed by what they describe (player × match, player × competition season, team × match, …) | `stats` | clean |

### Work queue and change propagation

A Postgres `job` table is the only coordination between stages. Nothing calls across modules directly.

1. **Ingest** writes raw rows. When a payload's hash is new or has changed, it enqueues a **transform job for that match**.
2. **Transform** rebuilds that match's clean rows in one transaction, replacing them so that corrections take effect, then enqueues a **stats job for that match**.
3. **Stats** rebuilds that match's per-match rows, works out which players, teams and competition seasons were affected, and rebuilds only their season and career rows.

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
    I->>Q: enqueue transform(match_id)
  else unchanged
    I->>I: skip
  end
  Q->>T: transform(match_id)
  T->>T: replace the match's clean rows (one transaction)
  T->>Q: enqueue stats(match_id)
  Q->>S: stats(match_id)
  S->>S: rebuild per-match rows
  S->>S: find affected players, teams, competition seasons
  S->>S: rebuild only their season and career rows
```

What a single match reprocesses:

```mermaid
flowchart TD
  M["New or corrected match<br/>e.g. Real Madrid vs Barcelona"] --> PM["player_match_stats<br/>~30 players in the match"]
  M --> TM["team_match_stats<br/>2 teams"]
  PM --> PS["player_competition_season_stats<br/>those players, 1 competition season"]
  PS --> PC["player_career_stats<br/>those players"]
  TM --> TS["team_competition_season_stats<br/>2 teams, 1 competition season"]
  TS --> TC["team_career_stats<br/>2 teams"]
  X["Every other player, team and competition season<br/>not touched"]:::untouched
  classDef untouched stroke-dasharray: 5 5
```

Rules that keep this correct:

- **Every job is safe to re-run.** Running a job twice produces the same rows, so retries need no special handling.
- **Higher-level stats are sums of per-match rows.** Season and career rows are never computed independently of the match rows they summarize.
- **A full rebuild must match the incremental path.** Rebuilding everything has to produce the same tables, and that's tested.

Postgres materialized views don't fit, because `REFRESH MATERIALIZED VIEW` recomputes the whole view.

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

- **How modules communicate:** only through the database. Boundaries are enforced with pytestarch, which already checks routes → services → repositories. For example, `api` may not import `ingestion`, `transform` or `stats`.
- **One image, several processes:**
  - `api`: FastAPI. It serves reads and enqueues jobs, and never runs pipeline work itself.
  - `worker`: claims jobs (`FOR UPDATE SKIP LOCKED`, or pgmq/procrastinate) and runs ingest, transform and stats. It can be restarted safely.
  - `live-receiver`: added later for streaming sources.
- **Why not microservices:** one developer, one database, and every stage shares the same tables. Split something into its own service only when it needs to scale independently, needs a different runtime, or gets a separate owner.

## Sources beyond StatsBomb open data

| Source type | Fit | What changes |
|---|---|---|
| Other APIs | Same batch shape | Poll with "changed since" cursors; rate limits, API keys, retries |
| Scraping | Same shape, more fragile | Store raw HTML or the parsed result with a parser version, so you can re-parse without re-scraping; check each site's terms |
| Live feeds | Needs a long-running receiver | Write `provisional` payloads; the worker reprocesses the live match every few seconds; season and career rows update when the match is final; corrections arrive as `final`; the API pushes updates (SSE or WebSocket) |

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
| DuckDB | Not for serving the API | Use for full rebuilds, ML feature sets and model recomputes; it reads Postgres directly |
| Message broker (Kafka etc.) | Not needed | Only with many concurrent live matches or several independent consumers; until then the Postgres queue is enough |

**Why DuckDB isn't the serving layer:** once stats are precomputed, each API read is an indexed lookup of a few rows, which Postgres answers in milliseconds. DuckDB's strength is scanning and aggregating large tables. Serving from it would also mean keeping a second database in sync, rebuilding or swapping its file after every ingest, and living with a single writer at a time.

## Model-based metrics

Stats like xG, totals and per-90 are additive and stay incremental. Strength-of-opposition adjustments aren't: one new result changes a team's rating, and that ripples into the adjusted numbers for everyone that team has played. Model outputs therefore:

- are recomputed in full on a schedule, for example with DuckDB reading Postgres;
- are written with a `model_version`;
- are served with the version that produced them.

## Plan

Each phase depends on the one before it. The frontend issues can start as soon as the API they need exists. Dashed arrows lead to later, unscheduled work.

```mermaid
flowchart LR
  P0["#127 P0: job queue + worker"] --> P1["#128 P1: modules"] --> P2["#129 P2: raw layer"] --> P3["#130 P3: transforms"] --> P4["#131 P4: calculated layer"]
  P4 --> S125["#125 player match stats"] --> S126["#126 player season/career"]
  P4 --> S132["#132 team stats"]
  S125 & S126 & S132 --> S133["#133 xG"]
  S125 & S126 --> F121["#121 player pages"]
  F124["#124 match pages (can start now)"]
  P1 -.-> L134["#134 multi-source identity (later)"]
  P2 -.-> L135["#135 live ingestion (later)"]
  S133 -.-> L136["#136 opposition-adjusted (later)"]
```

| Phase | Issue | Summary |
|---|---|---|
| P0 | #127 | Postgres job queue and a `worker` process; ingest endpoints enqueue jobs and expose their status |
| P1 | #128 | Split into `core` / `ingestion` / `transform` / `stats` / `api` modules with pytestarch boundaries |
| P2 | #129 | Raw layer: `raw_payload` with content hashes; changed payloads enqueue their match |
| P3 | #130 | Per-match transforms from raw to the clean layer; source adapter interface |
| P4 | #131 | Calculated layer: change propagation framework |
| Stats | #125 | Player stats and events for a single match (`player_match_stats`) |
| Stats | #126 | Player season and career stats (sums of match rows) |
| Stats | #132 | Team match, season and career stats |
| Stats | #133 | xG for players and teams |
| Frontend | #124 | Match pages (`/match/{id}` overview, events, visualize). Uses existing endpoints; can start now |
| Frontend | #121 | Player pages (`/player/{id}`, `/player/{id}/match/{match_id}`). Needs #125 and #126 |
| Later | #134 | Multi-source identity |
| Later | #135 | Live data ingestion |
| Later | #136 | Opposition-adjusted metrics with versioned model outputs |

Related, but separate from this plan: #122 (closed by #124), #123 (the E2E suite runs on every `compose watch`), #52 (soccer E2E coverage), #38 (OpenLineage).
