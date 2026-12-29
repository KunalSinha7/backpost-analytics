# Unified Stat Catalog & Pipeline Design

**Date:** 2026-12-28
**Status:** Draft (pending user approval)

## Intent & Why

Backpost Analytics tracks soccer statistics across four layers (`raw → clean → calculated → API`), but recent additions introduced the word **"metric"** inside the backend (`core/metrics.py`, `*_metric` tables, `stats/repositories/metrics*.py`, `transform/statsbomb.py`'s `METRIC_FIELDS`). That creates two problems:

1. **Terminology collision:** As application/infrastructure observability (Prometheus, OpenTelemetry, Sentry custom metrics) is added, `"metric"` should mean application/system telemetry exclusively, while `"stat"` means soccer domain statistics.
2. **Fragmented source of truth:** Today, soccer stat names and metadata are scattered across six places:
   - `backend/app/core/key_stats.py` (`KEY_STATS`, 40 event-count sums)
   - `backend/app/core/metrics.py` (`METRICS`, 48 SQL-calculated additive stats)
   - Raw `_`-prefixed string literals in `backend/app/stats/repositories/metrics*.py` (22 hidden rollup intermediates)
   - Ad-hoc dicts in `backend/app/api/services/event_counts.py`, `player.py`, and `team.py` (25 `column`/`formula` stats: 5 column-backed + 20 read-time formulas)
   - Parallel metadata sets in `backend/app/api/services/event_counts.py` (`DECIMAL`, `RATIO_STATS`, `KEEPER_STATS`, `RATED`) and a manually duplicated 25-stat set in `backend/tests/api/services/test_event_counts.py`
   - `stat_group` / `stat_group_member`, keyed by unvalidated `stat_name` strings (no foreign key)

This design unifies storage into one set of `*_stat_value` tables, creates a single DB-backed `stat_definition` catalog keyed by stable snake_case `key` slugs, removes all active backend/doc soccer `"metric"` references in favor of `"stat"`, and standardizes a smooth 4-layer workflow for adding new raw event fields and stats.

## Goals, Non-Goals, and Anti-Goals

### Goals
- **Zero active backend/doc soccer `"metric"` references:** Reserve `metric` for observability; use `stat` throughout `backend/app/`, `backend/tests/`, `docs/data-architecture.md`, and `CLAUDE.md`.
- **Single DB-backed catalog (`stat_definition`):** Store all **135** existing stats (40 `event_count`, 48 `calculated`, 5 `column`, 20 `formula`, 22 hidden `component` intermediates) with stable snake_case `key` PK + `display_name` and all display/behavior metadata (`kind`, `scope`, `decimal`, `ratio`, `keeper_only`, `rated_of_key`, `is_hidden`, `is_active`, `sort_order`).
- **Unified storage:** Replace the 6 `*_key_stat` tables and 6 `*_metric` tables with 6 unified `*_stat_value` tables (`total: float`), FK-constrained to `stat_definition.key`.
- **DB-driven section layout with FK integrity:** Keep `stat_group` / `stat_group_member` in Postgres so sections remain reorderable without deploys, switching `stat_name` → `stat_key` FK → `stat_definition.key`.
- **Consistent 4-layer authoring workflow & contributor guide:** Consolidate promoted event fields into `core/event_fields.py`, stat calculators into `stats/calculators/`, read-time formula/column resolvers into `api/services/stat_formulas.py`, Alembic helpers into `app/alembic/stat_helpers.py`, enforce consistency with contract tests, and publish a standalone repeatable guide at `docs/adding-stats.md` (linked from `CLAUDE.md`, `docs/data-architecture.md`, and `docs/Home.md`) for both human contributors and AI agents.
- **Backward-compatible public API:** `key_stats` API responses continue returning `name` (= `stat_definition.display_name`), `group`, `rated`, `decimal`, `total`/`count`, `per_90`, `per_match`, and `pct` — zero frontend breaking changes and OpenAPI snapshots remain unchanged.
- **Precalculated reads:** The API never aggregates raw events per request. It reads precomputed match/season/career rows and performs only $O(1)$ arithmetic for non-additive rates (`per_90`, `per_match`), percentages (`pct`), ratios/averages (`PPDA`, `Possession %`, `npxG / shot`, etc.), and simple differences (`Goals prevented`, `npG - npxG`, `On-pitch GD`, `On-pitch xG diff`).
- **Preserve architectural boundaries:** Maintain all `pytestarch` rules in `backend/tests/test_architecture.py` (`api`, `ingestion`, `transform`, `stats` import only `core`; `routes → services → repositories`; `core` imports no other module) and zero Alembic drift (`backend/tests/migrations/test_model_drift.py`).

### Non-Goals
- Renaming frontend `frontend/src/components/Common/MetricStrip.tsx` (generic label/value UI primitive also used for Referee/Stadium; user confirmed leaving it alone).
- Rewriting already-applied Alembic migration files or older specs in `docs/superpowers/`.
- Changing public REST routes, URL paths, or OpenAPI response schemas (including keeping `EventBase`/`EventPublic` separate from stats-only `Event` columns).
- Implementing Prometheus/OpenTelemetry application metrics.
- Changing any soccer stat formulas or numeric outputs.

### Anti-Goals
- Forcing a destructive data wipe when an in-place Alembic data migration can migrate existing `*_key_stat` and `*_metric` rows cleanly.
- Leaking fake `0` values into player/team pages when a `stat_definition` row is inserted ahead of its calculator code (`is_active = false` must suppress display).
- Violating `pytestarch` module isolation (e.g., `api` importing `stats` or `core` importing `stats`/`api`).

## Constraints

- **Database:** Single Postgres database; Alembic migrations must pass `backend/tests/migrations/test_model_drift.py` (`compare_metadata == []`).
- **Module isolation:** `app.ingestion`, `app.transform`, `app.stats`, and `app.api` may each import only `app.core` (`backend/tests/test_architecture.py`).
- **API contract:** `backend/tests/test_api_snapshots.py`, `test_player_stats.py`, and `test_team_stats.py` must remain compatible without frontend changes.
- **Rebuilds:** After changing event fields or calculations, `transform_all` and `stats_all` remain idempotent single-code-path rebuilds.
- **Code style:** Minimize unnecessary comments; favor clear variable, function, and table names.

## Approaches Considered

### Naming & Storage
1. **Reserve `"stats"` for soccer by renaming `*_metric` → `*_derived_stat`:** Clean boundary and cheap rename-only migration, but preserves the arbitrary split between `*_key_stat` (`int`) and `*_derived_stat` (`float`) tables despite identical primary keys and merged API output.
2. **Unify `*_key_stat` + `*_metric` into one `*_stat_value` table set *(chosen)*:** Eliminates `"metric"` *and* removes the artificial storage/query split (`Crosses` in one table, `Crosses completed` in another). Rollups and API reads each collapse from two queries to one. Slightly heavier migration than a rename, mitigated by migrating rows in place.
3. **Domain-qualify as `soccer_metrics`:** Keeps `"metric"` in the soccer domain, making it easy to slip back into bare `metrics` and mixing two nouns (`stat`/`metric`) for the same concepts.
4. **Namespace separation + `"telemetry"` for app observability:** Minimal churn, but leaves `*_metric` tables and `metrics*.py` files ambiguous.

### Stat Catalog Source of Truth
1. **Code-first catalog (`core/stat_catalog.py`):** Metadata stays next to Python calculations with no migration per metadata tweak, but Postgres cannot FK-enforce `stat_key` in `*_stat_value` or `stat_group_member`.
2. **DB-backed `stat_definition` table *(chosen)*:** Hard FK referential integrity across `*_stat_value` and `stat_group_member`, queryable directly from SQL/BI tools, and safe to seed ahead of calculator code via `is_active = false`.

### Primary Key of `stat_definition`
1. **Stable snake_case `key` slug PK + `display_name` *(chosen)*:** Renaming UI copy is a 1-row `UPDATE` with zero cascading updates to value tables or SQL calculators.
2. **Display `name` PK:** Smaller one-time diff, but couples SQL and DB rows to UI wording.

## Detailed Design

### 1. Schema & Models (`backend/app/core/models/`)

#### New `stat_definition.py`
Add `StatKind` and `StatScope` enums (`str, Enum` or `StrEnum`) and the `StatDefinition` table (`__tablename__ = "stat_definition"`):

| Column | Type | Constraints / Default | Purpose |
|---|---|---|---|
| `key` | `VARCHAR(100)` | `PRIMARY KEY` | Stable snake_case identifier (e.g., `goals`, `progressive_passes`, `xg`, `ppda`, `_ppda_opp_passes`) |
| `display_name` | `VARCHAR(100)` | `NOT NULL`, partial unique index `WHERE NOT is_hidden` | Human-readable label returned as `name` in API responses |
| `kind` | `VARCHAR(20)` | `NOT NULL`, CHECK IN (`'event_count'`, `'calculated'`, `'column'`, `'formula'`, `'component'`) | How the stat is produced |
| `scope` | `VARCHAR(10)` | `NOT NULL`, CHECK IN (`'both'`, `'player'`, `'team'`) | Entity applicability |
| `decimal` | `BOOLEAN` | `NOT NULL DEFAULT false` | Display to 2 decimal places even when whole |
| `ratio` | `BOOLEAN` | `NOT NULL DEFAULT false` | Already-averaged rate/percentage; stays invariant in `per_90` / `per_match` modes |
| `keeper_only` | `BOOLEAN` | `NOT NULL DEFAULT false` | Per-90 uses `minutes_in_goal`; omitted for outfield players without GK minutes |
| `rated_of_key` | `VARCHAR(100)` | `NULL`, FK → `stat_definition.key` (`ON DELETE RESTRICT`, `ON UPDATE CASCADE`) | Denominator stat for `pct` (supports both visible stats like `passes` and hidden components like `_final_third_passes_total`) |
| `is_hidden` | `BOOLEAN` | `NOT NULL DEFAULT false` | `true` for internal `component` intermediates not shown in API output |
| `is_active` | `BOOLEAN` | `NOT NULL DEFAULT true` | `false` suppresses display in API output so definitions can be inserted before calculator code ships |
| `sort_order` | `INTEGER` | `NOT NULL DEFAULT 0` | Deterministic fallback ordering for unplaced stats landing in `"Other"` |

#### Updated `stat_group.py`
Keep `StatGroup` (`stat_group`) unchanged. Update `StatGroupMember` (`stat_group_member`):
- Replace `stat_name` with `stat_key: str = Field(max_length=100, primary_key=True, foreign_key="stat_definition.key", ondelete="CASCADE", onupdate="CASCADE")` (keeping `group_id` as the second PK column with `ondelete="CASCADE"`).

#### Updated `player_stats.py` and `team_stats.py`
Remove the 12 old value table models:
- `PlayerMatchKeyStatValue`, `PlayerCompetitionSeasonKeyStatValue`, `PlayerCareerKeyStatValue`
- `PlayerMatchMetric`, `PlayerCompetitionSeasonMetric`, `PlayerCareerMetric`
- `TeamMatchKeyStatValue`, `TeamCompetitionSeasonKeyStatValue`, `TeamCareerKeyStatValue`
- `TeamMatchMetric`, `TeamCompetitionSeasonMetric`, `TeamCareerMetric`

Add 6 unified table models:
- `PlayerMatchStatValue` (`player_match_stat_value`)
- `PlayerCompetitionSeasonStatValue` (`player_competition_season_stat_value`)
- `PlayerCareerStatValue` (`player_career_stat_value`)
- `TeamMatchStatValue` (`team_match_stat_value`)
- `TeamCompetitionSeasonStatValue` (`team_competition_season_stat_value`)
- `TeamCareerStatValue` (`team_career_stat_value`)

Each table has:
- Existing entity/scope PK columns with `ON DELETE CASCADE` FK to its parent `*_stats` row (unchanged cascade contract)
- `stat_key: str = Field(max_length=100, primary_key=True, foreign_key="stat_definition.key", ondelete="RESTRICT", onupdate="CASCADE")` (indexed where useful for lookups)
- `total: float` (Postgres `double precision`)

Import `app.core.models.stat_definition` in `backend/app/core/schema.py` so Alembic and `test_model_drift.py` register the new table alongside the updated `player_stats`, `team_stats`, and `stat_group` models.

#### Removed `core/` modules
- Delete `backend/app/core/metrics.py` (replaced by `stat_definition` table rows).
- Delete `backend/app/core/key_stats.py` (rules move to `app/stats/calculators/event_counts.py`; `CountRow = tuple[str, str, str, int]` moves to `app/core/event_fields.py`).

### 2. Layer 1 — Raw → Clean (`core/event_fields.py` + `transform`)

Create `backend/app/core/event_fields.py` as the single code registry for promoted event fields shared by `transform` and `stats` (both import `core`):
- `CountRow = tuple[str, str, str, int]`
- `EVENT_QUALIFIERS: tuple[str, ...]` — the 21 text qualifier columns counted in `*_event_count`
- `EVENT_FLAGS: tuple[str, ...]` — the 33 boolean flag columns counted in `*_event_count` (including `under_pressure`, which already lives on `EventBase`)
- `EVENT_NUMERIC_FIELDS: tuple[str, ...]` — flat-copied numeric event columns (`shot_statsbomb_xg`, `pass_length`, `pass_angle`)
- `PROMOTED_EVENT_FIELDS: tuple[str, ...]` — the 56 flat-copied columns replacing `statsbomb.METRIC_FIELDS`: all entries from `EVENT_QUALIFIERS`, `EVENT_FLAGS` (excluding `under_pressure`, which is copied as a base event field), and `EVENT_NUMERIC_FIELDS`. Derived adapter fields extracted from nested arrays (such as `end_location_z` from `*_end_location`) remain documented in the adapter.

Changes:
- `backend/app/transform/statsbomb.py`: delete `METRIC_FIELDS` and import `PROMOTED_EVENT_FIELDS` from `app.core.event_fields`.
- `backend/app/stats/repositories/qualifiers.py`: import `EVENT_QUALIFIERS` and `EVENT_FLAGS` from `app.core.event_fields` to build `BREAKDOWN`.
- `backend/app/core/models/event.py`: update `"Metric/qualifier columns"` comments to `"Promoted qualifier/stat columns"`. Preserve the clean separation between `EventBase`/`EventPublic` (served directly to the UI for Match Events, Visualize pitch, and Player Match event logs) and stats-only `Event` columns (internal clean-layer inputs to `stats`).

### 3. Layer 2 — Clean → Calculated (`stats/calculators/` + `stat_values.py`)

Replace `backend/app/stats/repositories/key_stats.py` and `backend/app/stats/repositories/metrics*.py` with:

- **`backend/app/stats/calculators/`** package:
  - `event_counts.py`: declarative `Term` and `CountRule(stat_key, plus, minus=(), team_only=False)` definitions migrated from `core/key_stats.py` (using snake_case `stat_key`s), plus `write_match(session, entity, match_id)` inserting non-zero totals into `{entity}_match_stat_value`.
  - Domain SQL calculator modules (all writing `stat_key` values into `{entity}_match_stat_value`, with zero `"metric"` terminology):
    - `progression.py` (crosses completed, pass/carry progression, progressive passes received, touches by zone, final third passes & `_final_third_passes_total`, opponents bypassed)
    - `finishing.py` (xAG, big chances created, shot finishing, SCA/GCA, `_np_shots`, `_shot_distance_sum`, `_shot_distance_count`)
    - `possession.py` (passing profile + team possession/build-up components)
    - `defending.py` (PPDA components, pressure/counterpress regains, high turnovers, def action height components, PAdj possession components)
    - `goalkeeping.py` (GK crosses faced, launches, sweeper components, shot congestion components, on-pitch goals/xG)
  - `__init__.py`: defines `Entity = Literal["player", "team"]`, `Calculator`, `CALCULATORS: tuple[Calculator, ...]`, and `write_match(session, entity, match_id)` which invokes `event_counts.write_match` followed by each SQL calculator.
- **`backend/app/stats/repositories/stat_values.py`**:
  - `write_match(session, entity, match_id)` delegating to `app.stats.calculators.write_match`
  - Single `season_sql(entity)` summing `{entity}_match_stat_value` → `{entity}_competition_season_stat_value`
  - Single `career_sql(entity)` summing `{entity}_competition_season_stat_value` → `{entity}_career_stat_value`
- **`backend/app/stats/repositories/player.py` & `team.py`**: call `stat_values` once per method (`replace_match`, `rollup`, `rollup_career`) instead of calling both `key_stats` and `metrics`.

### 4. Layer 3 — Calculated → API (`StatCatalogRepository` + `stat_formulas.py` + unified assembler)

- **`backend/app/api/repositories/stat_catalog.py`** (replacing or expanding `stat_group.py`):
  - `definitions(active_only: bool = True) -> list[StatDefinition]` ordered by `sort_order, key`
  - `layout() -> dict[str, list[tuple[str, int, int]]]` mapping `stat_key → [(section_name, section_position, member_position), ...]`
- **`backend/app/api/repositories/player.py` & `team.py`**:
  - Replace the 6 `*_key_stats` + `*_metrics` methods with 3 unified methods each:
    - `season_stat_values(entity_id) -> dict[uuid.UUID, dict[str, float]]`
    - `career_stat_values(entity_id) -> dict[str, float]`
    - `match_stat_values(entity_id, match_id) -> dict[str, float]`
- **`backend/app/api/services/stat_formulas.py`**:
  - Declarative `FORMULA_RESOLVERS: dict[str, StatResolver]` mapping every `formula` key (20) and `column` key (5) to a pure function `(stored: Mapping[str, float], columns: Mapping[str, float]) -> float`:
    - `column` keys: `xg`, `xga`, `clean_sheets`, `goals_conceded`, `xg_faced`
    - `formula` keys: `goals_prevented`, `npg_minus_npxg`, `npxg_per_shot`, `avg_shot_distance`, `possession_pct`, `passes_per_possession`, `avg_possession_seconds`, `direct_speed`, `challenge_win_pct`, `avg_def_action_height`, `ppda`, `padj_tackles`, `padj_interceptions`, `padj_pressures`, `crosses_stopped_pct`, `gk_launch_pct`, `avg_sweeper_distance`, `avg_shot_congestion`, `on_pitch_gd`, `on_pitch_xg_diff`
- **`backend/app/api/services/stat_assembly.py`** (replacing stat-shaping logic in `event_counts.py`; raw event-type `by_type()` remains cleanly in `event_counts.py` or alongside it):
  - Single `assemble_stats(definitions, layout, stored_values, column_values, *, team: bool, keeper: bool) -> list[AssembledStat]` returning dataclass/NamedTuple `(key, name, group, total, pct, rated, decimal, ratio, keeper_only)`.
  - Steps:
    1. Filter `definitions` to `is_active and not is_hidden`, matching `scope` (`"both"` or `"team"` / `"player"`).
    2. Resolve `total`: `event_count`/`calculated` from `stored_values.get(defn.key, 0.0)`, `column`/`formula` via `FORMULA_RESOLVERS[defn.key](stored_values, column_values)`.
    3. Compute `pct`: when `defn.rated_of_key` is set, read base from `stored_values.get(defn.rated_of_key, 0.0)` (falling back to resolved values if needed); `round(100.0 * total / base, 1) if base else None`.
    4. Place via `layout.get(defn.key)` (falling back to `"Other"` ordered by `defn.sort_order, defn.key`).
    5. Apply keeper/team section ordering: if `not team and not keeper`, drop `keeper_only` stats and the `"Goalkeeping"` section; if `team`, move `"Goalkeeping"` last before `"Other"`.
  - Eliminates hardcoded `DECIMAL`, `RATED`, `RATIO_STATS`, and `KEEPER_STATS` sets completely.
  - `PlayerService` and `TeamService` emit `name=stat.name` (= `display_name`), `group=stat.group`, `rated=stat.rated`, `decimal=stat.decimal`, `total`/`count=round(stat.total, 2)`, `per_90`/`per_match` respecting `stat.ratio` and `stat.keeper_only`, and `pct=stat.pct` — identical JSON output to before.

### 5. Alembic Migration & Shared Authoring Helper

#### New `backend/app/alembic/stat_helpers.py`
Shared, reusable helpers replacing the ~80 lines of copy-pasted `_insert_after`/`_remove` boilerplate in recent migrations:
- `upsert_stat_definitions(conn, definitions)`
- `remove_stat_definitions(conn, keys)`
- `ensure_stat_group(conn, name, *, before=None, after=None)`
- `place_stats(conn, placements)` (supporting `anchor` positioning within a group)
- `remove_stat_placements(conn, keys, *, group_name=None)`

#### In-place Schema & Data Migration
Create one new Alembic revision revising `d4e5f6a1b2c3` (`20261228_180000_event_ball_location.py`):
1. Create `stat_definition` table (with CHECK constraints and partial unique index on `display_name WHERE NOT is_hidden`).
2. Seed all **135** existing stat definitions via `stat_helpers.upsert_stat_definitions`.
3. Create the 6 `*_stat_value` tables with parent `ON DELETE CASCADE` FKs and `stat_key` FKs (`ON DELETE RESTRICT`, `ON UPDATE CASCADE`).
4. Copy existing rows into `*_stat_value`:
   - From `*_key_stat`: join `stat_definition sd ON sd.display_name = old.name AND sd.kind = 'event_count'`, inserting `old.total::double precision`.
   - From `*_metric`: join `stat_definition sd ON (sd.display_name = old.name AND sd.kind = 'calculated') OR (sd.key = old.name AND sd.kind = 'component')`, inserting `old.total`.
5. Migrate `stat_group_member`: add `stat_key`, backfill by joining `stat_definition sd ON sd.display_name = stat_group_member.stat_name AND NOT sd.is_hidden`, enforce `NOT NULL`, swap PK from `(stat_name, group_id)` to `(stat_key, group_id)`, add FK → `stat_definition.key` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`), drop `stat_name`.
6. Drop the 6 `*_key_stat` tables and 6 `*_metric` tables.
7. Implement `downgrade()` recreating the 12 old tables, restoring `stat_group_member.stat_name`, copying rows back by `kind` (`'event_count'` → `*_key_stat` cast to integer; `'calculated'`/`'component'` → `*_metric`), and dropping the 6 `*_stat_value` tables and `stat_definition`.

*(Because rows are migrated in place, existing deployments keep their data without requiring an immediate `stats_all` wipe/rebuild; `stats_all` remains fully compatible and safe to re-run.)*

### 6. Consistent 4-Layer Authoring Playbook & Contributor Guide (`docs/adding-stats.md`)

As a dedicated deliverable, create **`docs/adding-stats.md`** as a standalone, repeatable step-by-step guide for both human contributors and AI agents, and cross-link it from `CLAUDE.md`, `docs/data-architecture.md`, and `docs/Home.md`. (Also update `docs/data-architecture.md`'s summary table and `CLAUDE.md`'s module notes to remove `"metric"` references and match the new layout.)

`docs/adding-stats.md` must contain:

1. **Decision tree ("Which kind of stat are you adding?")** mapping every case to its exact path:
   - **Raw event field** (`raw → clean`) — when a provider field isn't on the `event` table yet (explicitly noting when to put it on `EventBase`/`EventPublic` vs `Event`-only).
   - **Event-count aggregated stat** (`kind = 'event_count'`) — additive sums/differences of event types and qualifiers (`CountRule` in `stats/calculators/event_counts.py`).
   - **SQL-calculated additive stat** (`kind = 'calculated'`) — match-level SQL totals over clean tables that roll up via `SUM()` (domain module in `stats/calculators/`).
   - **Column-backed stat** (`kind = 'column'`) — values stored directly as columns on `*_stats` tables and exposed via `FORMULA_RESOLVERS`.
   - **Read-time formula / non-additive stat** (`kind = 'formula'`) — ratios, averages, percentages, or differences computed in $O(1)$ at read time over additive hidden `component` rows stored in `*_stat_value` (in `api/services/stat_formulas.py`).

2. **Quick-reference matrix:**

   | Adding a… | Exact steps | Rebuild needed |
   |---|---|---|
   | **Raw event field** | 1. Add column on `Event` (`core/models/event.py`; or `EventBase` only if served directly to UI) + Alembic migration · 2. Register in `core/event_fields.py` (`EVENT_QUALIFIERS`, `EVENT_FLAGS`, or `EVENT_NUMERIC_FIELDS`; update adapter only if provider field name differs or needs extraction from nested arrays) | `transform_all` (+ `stats_all` if counted) |
   | **Event-count stat** (`event_count`) | 1. Add `CountRule` in `stats/calculators/event_counts.py` · 2. Alembic migration using `stat_helpers` to add `stat_definition` + `stat_group_member` | `stats_all` |
   | **SQL-calculated stat** (`calculated`) | 1. Add SQL in `stats/calculators/<domain>.py` (register in `CALCULATORS` if new function) · 2. Alembic migration using `stat_helpers` | `stats_all` |
   | **Column-backed stat** (`column`) | 1. Add column on the `*_stats` tables + fill in `stats/repositories/{player,team}.py` + rollup SQL · 2. Register resolver in `api/services/stat_formulas.py` · 3. Alembic migration using `stat_helpers` | `stats_all` |
   | **Read-time formula stat** (`formula`) | 1. Add any hidden `component` rows (`stats/calculators/` + `stat_definition` with `kind = 'component'`, `is_hidden = true`) · 2. Add $O(1)$ resolver in `api/services/stat_formulas.py` · 3. Alembic migration using `stat_helpers` | `stats_all` only if new components were added |

3. **Concrete checklists & minimal templates** for each of the 5 paths:
   - Exact file locations and minimal copy-pasteable snippets for `CountRule`, a domain SQL calculator writing to `{entity}_match_stat_value`, a `FORMULA_RESOLVERS` entry, and an Alembic migration using `app/alembic/stat_helpers.py` (`upsert_stat_definitions`, `place_stats`, `remove_stat_definitions`, `remove_stat_placements`).
   - Staging workflow: inserting a `stat_definition` row with `is_active = false` ahead of its calculator/resolver, then flipping `is_active = true` when code ships so no fake `0`s leak into the UI.
   - Rebuild & verification checklist: when to run `transform_all` vs `stats_all`, and the exact test/check commands (`pytest` contract tests, `test_architecture.py`, `test_model_drift.py`, `test_api_snapshots.py`).

4. **Pitfalls & guardrails:**
   - Exclude penalty shootouts (`period <> 5`) in match-level stats SQL.
   - Never sum per-match averages or ratios during rollups — store additive numerator/denominator `component` rows and divide in `api/services/stat_formulas.py`.
   - Set metadata flags accurately (`decimal`, `ratio` for rate-invariant stats, `keeper_only` for GK-minutes-based stats, `rated_of_key` for `pct` columns, `scope` for `player`/`team`/`both`).
   - Respect `pytestarch` module boundaries (`api`, `ingestion`, `transform`, `stats` import only `core`).
   - Keep `alembic` migrations drift-free (`test_model_drift.py`).
   - Reserve `"metric"` for application/infrastructure observability; always name soccer domain concepts `"stat"`.

### 7. Contract Tests & Verification

Add/update tests in `backend/tests/`:
- **Layout coverage:** Every active non-hidden `stat_definition` has at least one `stat_group_member` row (replaces the hardcoded 25-item set in `test_every_key_stat_is_placed_in_a_section`).
- **Event-count parity:** Set of active `event_count` `stat_definition.key`s equals the set of `stat_key`s in `stats/calculators/event_counts.py`'s `COUNT_RULES`.
- **Formula/column parity:** Set of active `formula` and `column` `stat_definition.key`s equals `set(FORMULA_RESOLVERS)`.
- **Event field parity:** Every column listed in `core/event_fields.py` exists on `Event` with matching Python/SQL type (`str`, `bool`, or `float`).
- **Inactive stat safety:** Regression test asserting that inserting a `stat_definition` row with `is_active = false` and no calculator neither breaks `stats` writes/rollups nor appears in player/team API responses.
- **Existing suites:** `test_architecture.py`, `test_model_drift.py`, `test_api_snapshots.py`, `test_player_stats.py`, `test_team_stats.py`, `test_event_counts.py`, `test_stats.py`, and `test_statsbomb_rows.py` pass.
- **Terminology check:** Grep `backend/app/`, `backend/tests/`, `docs/data-architecture.md`, and `CLAUDE.md` confirming no remaining soccer `"metric"` identifiers or table names (excluding historical `alembic/versions/` files).

## What's Left to the Builder

- **Exact `key` mapping table** for all 135 stats (convention: lowercase, replace non-alphanumeric runs with `_`, trim leading/trailing `_` except keeping the leading `_` on `component` intermediates), verified 1-to-1 against all `KEY_STATS`, `METRICS`, `column`/`formula` stats, `component` literals, and existing `stat_group_member` rows.
- **Internal decomposition** of `stats/calculators/*.py` and `api/services/stat_formulas.py` (exact helper function boundaries and SQL CTE structure while preserving identical numeric outputs).
- **Exact Alembic revision ID** and updates to test fixtures/helpers (`backend/tests/utils/stats.py`, etc.).
- **Whether to keep `by_type()`** in `api/services/event_counts.py` alongside `stat_assembly.py` or co-locate both in `api/services/stats.py`.
