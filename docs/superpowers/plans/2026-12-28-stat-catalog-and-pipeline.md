# Unified Stat Catalog & Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Unify all 135 soccer stats under a DB-backed `stat_definition` catalog and 6 unified `*_stat_value` tables, remove all active backend/doc soccer `"metric"` terminology in favor of `"stat"`, standardize the 4-layer stat authoring pipeline, and publish `docs/adding-stats.md`.

**Architecture:** `app/core/event_fields.py` becomes the single registry for promoted event fields shared by `transform` and `stats`. `stat_definition` (keyed by snake_case `key` PK + `display_name`) becomes the single DB-backed catalog for all stats, FK-referenced by the 6 unified `*_stat_value` tables and `stat_group_member.stat_key`. `stats/calculators/` writes all match-level values into `{entity}_match_stat_value` and rolls them up via a single `SUM(total)` SQL path; `api/services/stat_formulas.py` + `stat_assembly.py` resolve `column`/`formula` stats in $O(1)$ and shape backward-compatible `key_stats` responses from `stat_definition` metadata.

**Tech Stack:** Python, FastAPI, SQLModel, SQLAlchemy 2, PostgreSQL, Alembic, pytest, pytestarch, uv

**Spec:** `docs/superpowers/specs/2026-12-28-stat-catalog-and-pipeline-design.md`

## Global Constraints

- **Module isolation:** `app.ingestion`, `app.transform`, `app.stats`, and `app.api` each import only `app.core`; `core` imports none of them; inside a module `routes → services → repositories` (`backend/tests/test_architecture.py`).
- **Schema drift:** Alembic migrations must pass `backend/tests/migrations/test_model_drift.py` (`compare_metadata == []`).
- **Backward-compatible public API:** `key_stats` responses continue returning `name` (= `stat_definition.display_name`), `group`, `rated`, `decimal`, `total`/`count`, `per_90`, `per_match`, and `pct`; OpenAPI snapshots (`backend/tests/test_api_snapshots.py`) and frontend code remain unchanged.
- **No per-request event aggregation:** API reads precomputed rows and runs only $O(1)$ arithmetic for non-additive rates, percentages, ratios, averages, and differences.
- **Terminology:** Zero active backend/doc soccer `\bmetrics?\b` references in `backend/app/`, `backend/tests/`, `docs/data-architecture.md`, `docs/adding-stats.md`, and `CLAUDE.md`. Leave immutable historical `backend/app/alembic/versions/` files, older `docs/superpowers/` specs, and `frontend/src/components/Common/MetricStrip.tsx` untouched.
- **Shootout exclusion:** Match-level stats SQL excludes penalty shootout events (`period <> 5`).
- **Style:** Minimize unnecessary comments; use clear variable, function, and table names.
- **Safe in-place migration:** Preserve existing `*_key_stat`, `*_metric`, and `stat_group_member` rows in place with a full `downgrade()` rather than wiping data.

## Review Focus

1. **In-place migration & roundtrip fidelity** (Task 2): existing `*_key_stat` rows, `*_metric` rows (including `_`-prefixed `component` rows), and `stat_group_member` placements must survive `upgrade → downgrade → upgrade` with exact numeric values.
2. **Inactive stat safety** (Tasks 3 & 4): inserting a `stat_definition` row with `is_active = False` and no calculator/resolver must neither break `stats` writes/rollups/API reads nor leak `0` values into player/team responses.
3. **Unplaced active stat ordering** (Task 4): an active, non-hidden stat with no `stat_group_member` row must land in `"Other"` ordered deterministically by `(sort_order, key)`, and a team's `"Goalkeeping"` section must remain last before `"Other"`.
4. **Zero denominators, ratios, and keeper rates** (Task 4): every `formula` stat and `rated_of_key` (including hidden component `_final_third_passes_total`) must return `0.0` / `None` cleanly on zero/missing denominators; `ratio = True` stats must stay invariant in `per_90`/`per_match`; `keeper_only = True` stats must scale by `minutes_in_goal` and be omitted for outfield players without GK minutes.
5. **DB integrity constraints** (Tasks 2 & 3): Postgres FKs must reject unknown `stat_key` inserts into `*_stat_value` and `stat_group_member`; the partial unique index (`WHERE NOT is_hidden`) must reject duplicate visible `display_name`s; deleting a parent `*_stats` row must cascade-delete its `*_stat_value` rows.

---

## File Structure

### Created
- `backend/app/core/event_fields.py` — `CountRow`, `EVENT_QUALIFIERS` (21), `EVENT_FLAGS` (33), `EVENT_NUMERIC_FIELDS` (3), `PROMOTED_EVENT_FIELDS` (56).
- `backend/app/core/models/stat_definition.py` — `StatKind`, `StatScope`, `StatDefinition` (`stat_definition` table).
- `backend/app/alembic/stat_helpers.py` — reusable migration helpers (`upsert_stat_definitions`, `remove_stat_definitions`, `ensure_stat_group`, `place_stats`, `remove_stat_placements`).
- `backend/app/alembic/versions/20261228_190000_unified_stat_catalog.py` — in-place migration revising `d4e5f6a1b2c3`.
- `backend/app/stats/calculators/__init__.py` — `Entity`, `Calculator`, `CALCULATORS`, `write_match`.
- `backend/app/stats/calculators/event_counts.py` — `Term`, `CountRule`, `COUNT_RULES` (40), `totals`, `write_match`.
- `backend/app/stats/calculators/progression.py` — crosses completed, pass/carry progression, progressive passes received, touches, field tilt, opponents bypassed.
- `backend/app/stats/calculators/finishing.py` — xAG, big chances created, shot finishing, SCA/GCA, finishing components.
- `backend/app/stats/calculators/possession.py` — passing profile, possession/build-up components.
- `backend/app/stats/calculators/defending.py` — PPDA components, pressure/counterpress regains, high turnovers, def action height & PAdj components.
- `backend/app/stats/calculators/goalkeeping.py` — GK crosses/distribution, on-pitch plus-minus, shot congestion components.
- `backend/app/stats/repositories/stat_values.py` — delegates `write_match`, provides unified `season_sql(entity)` and `career_sql(entity)`.
- `backend/app/api/repositories/stat_catalog.py` — `StatCatalogRepository` (`definitions()`, `layout()`).
- `backend/app/api/services/stat_formulas.py` — `StatResolver`, `FORMULA_RESOLVERS` (5 `column` + 20 `formula` keys).
- `backend/app/api/services/stat_assembly.py` — `AssembledStat`, `assemble_stats(...)`, `GOALKEEPING`, `OTHER`.
- `docs/adding-stats.md` — standalone repeatable contributor guide for humans and AI agents.
- `backend/tests/core/test_event_fields.py`, `backend/tests/migrations/test_stat_catalog_migration.py`.

### Modified
- `backend/app/core/models/event.py` — rename `"Metric/qualifier"` comments.
- `backend/app/core/models/stat_group.py` — `StatGroupMember.stat_name → stat_key` FK to `stat_definition.key`.
- `backend/app/core/models/player_stats.py` & `team_stats.py` — replace 12 `*KeyStatValue`/`*Metric` models with 6 unified `*StatValue` models.
- `backend/app/core/schema.py` — import `app.core.models.stat_definition`.
- `backend/app/transform/statsbomb.py` — import `PROMOTED_EVENT_FIELDS` from `app.core.event_fields`, delete `METRIC_FIELDS`.
- `backend/app/stats/repositories/qualifiers.py` — import `EVENT_QUALIFIERS`/`EVENT_FLAGS` from `app.core.event_fields`.
- `backend/app/stats/repositories/player.py` & `team.py` — call `stat_values` once instead of `key_stats` + `metrics`.
- `backend/app/api/repositories/player.py` & `team.py` — replace 6 `*_key_stats`/`*_metrics` methods with 3 `*_stat_values` methods each.
- `backend/app/api/services/event_counts.py` — retain only `by_type()` (raw event-type breakdown helper).
- `backend/app/api/services/player.py` & `team.py` — use `StatCatalogRepository` + `assemble_stats`.
- `backend/tests/soccer/test_statsbomb_rows.py`, `backend/tests/stats/test_stats.py`, `backend/tests/api/services/test_event_counts.py`.
- `docs/data-architecture.md`, `docs/Home.md`, `CLAUDE.md`.

### Deleted
- `backend/app/stats/repositories/key_stats.py`, `metrics.py`, `metrics_defending.py`, `metrics_goalkeeping.py`, `metrics_possession.py` (Task 3).
- `backend/app/api/repositories/stat_group.py`, `backend/app/core/key_stats.py`, `backend/app/core/metrics.py` (Task 4).

---

## Canonical 135-Stat Key Mapping

All keys are snake_case. Visible `display_name`s match existing API strings verbatim; `component` rows keep their leading `_` and use `display_name = key`, `decimal = true`, `is_hidden = true`. `sort_order` is ascending 0..134 in table order.

### `event_count` (40)
| `key` | `display_name` | `scope` | `keeper_only` | `rated_of_key` |
|---|---|---|---|---|
| `goals` | Goals | both | false | — |
| `shots` | Shots | both | false | — |
| `shots_on_target` | Shots on target | both | false | `shots` |
| `assists` | Assists | both | false | — |
| `key_passes` | Key passes | both | false | — |
| `passes` | Passes | both | false | — |
| `passes_completed` | Passes completed | both | false | `passes` |
| `crosses` | Crosses | both | false | — |
| `through_balls` | Through balls | both | false | — |
| `cutbacks` | Cutbacks | both | false | — |
| `switches` | Switches | both | false | — |
| `dribbles` | Dribbles | both | false | — |
| `dribbles_completed` | Dribbles completed | both | false | `dribbles` |
| `dispossessed` | Dispossessed | both | false | — |
| `miscontrols` | Miscontrols | both | false | — |
| `turnovers` | Turnovers | both | false | — |
| `tackles` | Tackles | both | false | — |
| `tackles_won` | Tackles won | both | false | `tackles` |
| `dribbled_past` | Dribbled past | both | false | — |
| `aerial_duels` | Aerial duels | both | false | — |
| `aerial_duels_won` | Aerial duels won | both | false | `aerial_duels` |
| `interceptions` | Interceptions | both | false | — |
| `interceptions_won` | Interceptions won | both | false | `interceptions` |
| `pressures` | Pressures | both | false | — |
| `ball_recoveries` | Ball recoveries | both | false | — |
| `clearances` | Clearances | both | false | — |
| `blocks` | Blocks | both | false | — |
| `fouls_committed` | Fouls committed | both | false | — |
| `fouls_won` | Fouls won | both | false | — |
| `yellow_cards` | Yellow cards | both | false | — |
| `red_cards` | Red cards | both | false | — |
| `shots_on_target_faced` | Shots on target faced | both | true | — |
| `saves` | Saves | both | true | `shots_on_target_faced` |
| `penalties_saved` | Penalties saved | both | true | — |
| `claims` | Claims | both | true | — |
| `punches` | Punches | both | true | — |
| `sweeper_actions` | Sweeper actions | both | true | — |
| `smothers` | Smothers | both | true | — |
| `own_goals` | Own goals | both | false | — |
| `opponent_own_goals` | Opponent own goals | team | false | — |

*(All `event_count` rows have `decimal = false`, `ratio = false`, `is_hidden = false`.)*

### `calculated` (48)
| `key` | `display_name` | `scope` | `decimal` | `keeper_only` | `rated_of_key` |
|---|---|---|---|---|---|
| `crosses_completed` | Crosses completed | both | false | false | `crosses` |
| `progressive_passes` | Progressive passes | both | false | false | — |
| `progressive_pass_distance` | Progressive pass distance | both | true | false | — |
| `progressive_passes_received` | Progressive passes received | player | false | false | — |
| `progressive_carries` | Progressive carries | both | false | false | — |
| `progressive_carry_distance` | Progressive carry distance | both | true | false | — |
| `passes_into_final_third` | Passes into final third | both | false | false | — |
| `carries_into_final_third` | Carries into final third | both | false | false | — |
| `passes_into_penalty_area` | Passes into penalty area | both | false | false | — |
| `carries_into_penalty_area` | Carries into penalty area | both | false | false | — |
| `deep_completions` | Deep completions | both | false | false | — |
| `opponents_bypassed` | Opponents bypassed | both | false | false | — |
| `final_third_passes` | Final third passes | team | false | false | `_final_third_passes_total` |
| `touches_def_3rd` | Touches (Def 3rd) | both | false | false | — |
| `touches_mid_3rd` | Touches (Mid 3rd) | both | false | false | — |
| `touches_att_3rd` | Touches (Att 3rd) | both | false | false | — |
| `touches_att_pen` | Touches (Att Pen) | both | false | false | — |
| `xag` | xAG | both | true | false | — |
| `sca` | SCA | both | false | false | — |
| `gca` | GCA | both | false | false | — |
| `big_chances_created` | Big chances created | both | false | false | — |
| `non_penalty_goals` | Non-penalty goals | both | false | false | — |
| `npxg` | npxG | both | true | false | — |
| `big_chances` | Big chances | both | false | false | — |
| `penalties` | Penalties | both | false | false | — |
| `penalties_scored` | Penalties scored | both | false | false | `penalties` |
| `open_play_shots` | Open-play shots | both | false | false | — |
| `open_play_xg` | Open-play xG | both | true | false | — |
| `set_piece_shots` | Set-piece shots | both | false | false | — |
| `set_piece_xg` | Set-piece xG | both | true | false | — |
| `short_passes` | Short passes | both | false | false | — |
| `short_passes_completed` | Short passes completed | both | false | false | `short_passes` |
| `medium_passes` | Medium passes | both | false | false | — |
| `medium_passes_completed` | Medium passes completed | both | false | false | `medium_passes` |
| `long_passes` | Long passes | both | false | false | — |
| `long_passes_completed` | Long passes completed | both | false | false | `long_passes` |
| `passes_under_pressure` | Passes under pressure | both | false | false | — |
| `passes_under_pressure_completed` | Passes under pressure completed | both | false | false | `passes_under_pressure` |
| `pressure_regains` | Pressure regains | both | false | false | — |
| `counterpress_regains` | Counterpress regains | both | false | false | — |
| `high_turnovers` | High turnovers | both | false | false | — |
| `high_turnovers_to_shot` | High turnovers to shot | both | false | false | — |
| `gk_launches` | GK launches | both | false | true | — |
| `gk_launches_completed` | GK launches completed | both | false | true | `gk_launches` |
| `team_goals_on_pitch` | Team goals on pitch | player | false | false | — |
| `opp_goals_on_pitch` | Opp goals on pitch | player | false | false | — |
| `team_xg_on_pitch` | Team xG on pitch | player | true | false | — |
| `opp_xg_on_pitch` | Opp xG on pitch | player | true | false | — |

*(All `calculated` rows have `ratio = false`, `is_hidden = false`.)*

### `column` (5)
| `key` | `display_name` | `scope` | `decimal` | `keeper_only` |
|---|---|---|---|---|
| `xg` | xG | both | true | false |
| `xga` | xGA | team | true | false |
| `clean_sheets` | Clean sheets | both | false | true |
| `goals_conceded` | Goals conceded | both | false | true |
| `xg_faced` | xG faced | both | true | true |

*(All `column` rows have `ratio = false`, `rated_of_key = None`, `is_hidden = false`.)*

### `formula` (20)
| `key` | `display_name` | `scope` | `decimal` | `ratio` | `keeper_only` |
|---|---|---|---|---|---|
| `goals_prevented` | Goals prevented | both | true | false | true |
| `npg_minus_npxg` | npG - npxG | both | true | false | false |
| `npxg_per_shot` | npxG / shot | both | true | true | false |
| `avg_shot_distance` | Avg shot distance | both | true | true | false |
| `possession_pct` | Possession % | team | true | true | false |
| `passes_per_possession` | Passes / possession | team | true | true | false |
| `avg_possession_seconds` | Avg possession (s) | team | true | true | false |
| `direct_speed` | Direct speed (yd/s) | team | true | true | false |
| `challenge_win_pct` | Challenge win % | both | true | true | false |
| `avg_def_action_height` | Avg def action height | both | true | true | false |
| `ppda` | PPDA | team | true | true | false |
| `padj_tackles` | PAdj tackles | both | true | false | false |
| `padj_interceptions` | PAdj interceptions | both | true | false | false |
| `padj_pressures` | PAdj pressures | both | true | false | false |
| `crosses_stopped_pct` | Crosses stopped % | both | true | true | true |
| `gk_launch_pct` | GK launch % | both | true | true | true |
| `avg_sweeper_distance` | Avg sweeper distance | both | true | true | true |
| `avg_shot_congestion` | Avg shot congestion | both | true | true | false |
| `on_pitch_gd` | On-pitch GD | player | false | false | false |
| `on_pitch_xg_diff` | On-pitch xG diff | player | true | false | false |

*(All `formula` rows have `rated_of_key = None`, `is_hidden = false`.)*

### `component` (22, all `is_hidden = true`, `decimal = true`, `ratio = false`, `keeper_only = false`, `display_name = key`)
- `team`: `_final_third_passes_total`, `_ppda_opp_passes`, `_ppda_def_actions`, `_possession_seconds`, `_match_possession_seconds`, `_possessions`, `_possession_passes`, `_direct_forward_yards`, `_direct_seconds`
- `both`: `_np_shots`, `_shot_distance_sum`, `_shot_distance_count`, `_def_action_x_sum`, `_def_action_count`, `_padj_opp_poss_seconds`, `_padj_match_poss_seconds`, `_gk_crosses_faced`, `_gk_passes_total`, `_gk_sweeper_x_sum`, `_gk_sweeper_count`, `_shot_congestion_sum`, `_shot_congestion_count`

---

### Task 1: Shared Event Fields Registry (`core/event_fields.py`) & Transform/Qualifier Deduplication

**Files:**
- Create: `backend/app/core/event_fields.py`
- Create: `backend/tests/core/test_event_fields.py`
- Modify: `backend/app/transform/statsbomb.py`
- Modify: `backend/app/stats/repositories/qualifiers.py`
- Modify: `backend/app/core/models/event.py`
- Modify: `backend/tests/soccer/test_statsbomb_rows.py`

**Interfaces:**
- Consumes: `Event` columns in `backend/app/core/models/event.py`
- Produces: `backend/app/core/event_fields.py` exporting:
  - `CountRow = tuple[str, str, str, int]`
  - `EVENT_QUALIFIERS: tuple[str, ...]` (21 text columns)
  - `EVENT_FLAGS: tuple[str, ...]` (33 bool columns, including `under_pressure`)
  - `EVENT_NUMERIC_FIELDS: tuple[str, ...]` (`"shot_statsbomb_xg"`, `"pass_length"`, `"pass_angle"`)
  - `PROMOTED_EVENT_FIELDS: tuple[str, ...]` (56 flat-copied columns = `EVENT_QUALIFIERS + tuple(f for f in EVENT_FLAGS if f != "under_pressure") + EVENT_NUMERIC_FIELDS`)

- [ ] **Step 1: Write the failing contract test in `backend/tests/core/test_event_fields.py`**
  - Assert counts: `len(EVENT_QUALIFIERS) == 21`, `len(EVENT_FLAGS) == 33`, `len(EVENT_NUMERIC_FIELDS) == 3`, `len(PROMOTED_EVENT_FIELDS) == 56`, and no duplicates within each tuple.
  - Assert `"under_pressure" in EVENT_FLAGS` and `"under_pressure" not in PROMOTED_EVENT_FIELDS`.
  - Inspect `Event.__table__.columns` and assert every field in `EVENT_QUALIFIERS` maps to a string column, every field in `EVENT_FLAGS` maps to a boolean column, and every field in `EVENT_NUMERIC_FIELDS` maps to a float column.
  - Assert `set(PROMOTED_EVENT_FIELDS) == (set(EVENT_QUALIFIERS) | (set(EVENT_FLAGS) - {"under_pressure"}) | set(EVENT_NUMERIC_FIELDS))`.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `docker compose exec backend bash scripts/tests-start.sh tests/core/test_event_fields.py` (or local `pytest backend/tests/core/test_event_fields.py` if running against local Postgres).
  - Expected: FAIL with `ModuleNotFoundError: No module named 'app.core.event_fields'`.

- [ ] **Step 3: Create `backend/app/core/event_fields.py` and wire callers**
  - Move the exact 21 qualifier names and 33 flag names from `backend/app/stats/repositories/qualifiers.py`, add `EVENT_NUMERIC_FIELDS = ("shot_statsbomb_xg", "pass_length", "pass_angle")`, define `PROMOTED_EVENT_FIELDS`, and define `CountRow = tuple[str, str, str, int]`.
  - In `backend/app/transform/statsbomb.py`: delete `METRIC_FIELDS`, import `PROMOTED_EVENT_FIELDS` from `app.core.event_fields`, replace the flat-copy comprehension and update comments (lines 45, 122) to refer to promoted event fields.
  - In `backend/app/stats/repositories/qualifiers.py`: import `EVENT_FLAGS` and `EVENT_QUALIFIERS` from `app.core.event_fields` to construct `BREAKDOWN`.
  - In `backend/app/core/models/event.py`: replace `"Metric/qualifier columns"` and `"Headline metric"` comments (lines 93, 101) with `"Promoted qualifier/stat columns"` and `"Expected goals"`. Keep `EventBase`/`EventPublic` columns unchanged.
  - In `backend/tests/soccer/test_statsbomb_rows.py`: update the docstring word `"metric fields"` to `"promoted event fields"`.

- [ ] **Step 4: Run tests to verify pass**
  - Run: `tests/core/test_event_fields.py tests/soccer/test_statsbomb_rows.py tests/test_architecture.py`
  - Expected: PASS.

- [ ] **Step 5: Commit**
  - `git add backend/app/core/event_fields.py backend/app/transform/statsbomb.py backend/app/stats/repositories/qualifiers.py backend/app/core/models/event.py backend/tests/core/test_event_fields.py backend/tests/soccer/test_statsbomb_rows.py`
  - `git commit -m "refactor: centralize promoted event fields in core/event_fields.py"`

---

### Task 2: `stat_definition` & Unified `*_stat_value` Models, `alembic/stat_helpers.py`, and In-Place Migration

**Files:**
- Create: `backend/app/core/models/stat_definition.py`
- Create: `backend/app/alembic/stat_helpers.py`
- Create: `backend/app/alembic/versions/20261228_190000_unified_stat_catalog.py`
- Create: `backend/tests/migrations/test_stat_catalog_migration.py`
- Modify: `backend/app/core/models/stat_group.py`
- Modify: `backend/app/core/models/player_stats.py`
- Modify: `backend/app/core/models/team_stats.py`
- Modify: `backend/app/core/schema.py`

**Interfaces:**
- Consumes: Alembic head `d4e5f6a1b2c3` (`20261228_180000_event_ball_location.py`), Canonical 135-Stat Key Mapping above.
- Produces:
  - `app.core.models.stat_definition`:
    - `StatKind(StrEnum)`: `EVENT_COUNT = "event_count"`, `CALCULATED = "calculated"`, `COLUMN = "column"`, `FORMULA = "formula"`, `COMPONENT = "component"`
    - `StatScope(StrEnum)`: `BOTH = "both"`, `PLAYER = "player"`, `TEAM = "team"`
    - `StatDefinition(SQLModel, table=True)` (`__tablename__ = "stat_definition"`) with columns: `key` (PK), `display_name`, `kind` (CHECK), `scope` (CHECK), `decimal`, `ratio`, `keeper_only`, `rated_of_key` (FK → `stat_definition.key`, `ON DELETE RESTRICT`, `ON UPDATE CASCADE`), `is_hidden`, `is_active`, `sort_order`; partial unique index `uq_stat_definition_visible_display_name` on `(display_name)` `WHERE NOT is_hidden`.
  - `app.core.models.stat_group.StatGroupMember` with `(stat_key, group_id, position)` where `stat_key` FKs `stat_definition.key` (`ON DELETE CASCADE`, `ON UPDATE CASCADE`).
  - `app.core.models.player_stats`: `PlayerMatchStatValue` (`player_match_stat_value`), `PlayerCompetitionSeasonStatValue` (`player_competition_season_stat_value`), `PlayerCareerStatValue` (`player_career_stat_value`) with `stat_key` FK (`ON DELETE RESTRICT`, `ON UPDATE CASCADE`) and `total: float`, plus parent `ON DELETE CASCADE` FK.
  - `app.core.models.team_stats`: `TeamMatchStatValue` (`team_match_stat_value`), `TeamCompetitionSeasonStatValue` (`team_competition_season_stat_value`), `TeamCareerStatValue` (`team_career_stat_value`) with identical FK structure.
  - `app.alembic.stat_helpers`:
    - `upsert_stat_definitions(conn: sa.Connection, definitions: Sequence[Mapping[str, Any]]) -> None`
    - `remove_stat_definitions(conn: sa.Connection, keys: Sequence[str]) -> None`
    - `ensure_stat_group(conn: sa.Connection, name: str, *, before: str | None = None, after: str | None = None) -> uuid.UUID`
    - `place_stats(conn: sa.Connection, placements: Sequence[tuple[str, str, str | None]]) -> None` (tuples of `(stat_key, group_name, anchor_stat_key)`)
    - `remove_stat_placements(conn: sa.Connection, keys: Sequence[str], *, group_name: str | None = None) -> None`

- [ ] **Step 1: Write the failing migration & constraint tests in `backend/tests/migrations/test_stat_catalog_migration.py`**
  - Verify `stat_definition` contains exactly 135 rows after `upgrade heads` (40 `event_count`, 48 `calculated`, 5 `column`, 20 `formula`, 22 `component`), all `is_active = True`, and `component` rows all have `is_hidden = True`.
  - Verify FK enforcement: inserting a row with `stat_key = 'does_not_exist'` into `player_match_stat_value` and into `stat_group_member` raises `IntegrityError`.
  - Verify partial unique index: inserting a second non-hidden `stat_definition` with `display_name = 'Goals'` raises `IntegrityError`, while inserting a hidden `stat_definition` (`is_hidden = True`) with an existing display name succeeds (and clean up in rollback/transaction).
  - Verify `downgrade d4e5f6a1b2c3` → seed sample rows in `player_match_key_stat`, `player_match_metric` (including `_np_shots`), `team_career_key_stat`, `team_career_metric` (including `_ppda_opp_passes`), and `stat_group_member` → `upgrade heads` preserves every value accurately under its canonical `stat_key`, and a second `downgrade d4e5f6a1b2c3` restores the original rows before re-upgrading to `heads`.

- [ ] **Step 2: Run test to verify it fails**
  - Run: `tests/migrations/test_stat_catalog_migration.py`
  - Expected: FAIL (`stat_definition` table does not exist).

- [ ] **Step 3: Implement models, `schema.py`, `stat_helpers.py`, and migration**
  - Create `backend/app/core/models/stat_definition.py` with explicit `CheckConstraint`s for `kind` and `scope`, `ForeignKey("stat_definition.key", ondelete="RESTRICT", onupdate="CASCADE")` for `rated_of_key`, and partial unique `Index(..., postgresql_where=text("NOT is_hidden"), unique=True)` matching Alembic reflection cleanly.
  - Update `backend/app/core/models/stat_group.py` (`StatGroupMember.stat_key` with `ondelete="CASCADE"`, `onupdate="CASCADE"`).
  - Update `backend/app/core/models/player_stats.py` and `team_stats.py`: replace the 12 `*KeyStatValue`/`*Metric` classes with the 6 `*StatValue` classes.
  - Import `app.core.models.stat_definition` in `backend/app/core/schema.py`.
  - Create `backend/app/alembic/stat_helpers.py` implementing the 5 helpers cleanly (reusable by future stat migrations).
  - Create `backend/app/alembic/versions/20261228_190000_unified_stat_catalog.py` (`down_revision = "d4e5f6a1b2c3"`):
    1. Create `stat_definition` and seed all 135 rows in the exact Canonical 135-Stat Key Mapping order (`sort_order = 0..134`) via `stat_helpers.upsert_stat_definitions`. (Insert non-self-referencing rows before rows with `rated_of_key`, or insert with `rated_of_key = None` then update `rated_of_key` so FK checks always pass.)
    2. Create the 6 `*_stat_value` tables.
    3. Copy rows from `*_key_stat` (joining `sd.display_name = old.name AND sd.kind = 'event_count'`, casting `total::double precision`) and `*_metric` (joining `(sd.display_name = old.name AND sd.kind = 'calculated') OR (sd.key = old.name AND sd.kind = 'component')`) into `*_stat_value`.
    4. Migrate `stat_group_member` (`stat_name → stat_key`, backfill via `sd.display_name = stat_name AND NOT sd.is_hidden`, swap PK to `(stat_key, group_id)`, add FK `ON DELETE CASCADE ON UPDATE CASCADE`, drop `stat_name`).
    5. Drop the 6 `*_key_stat` and 6 `*_metric` tables.
    6. Implement `downgrade()` reversing steps 1–5 cleanly (casting `event_count` totals back to `integer`).

- [ ] **Step 4: Run migration and drift tests**
  - Run: `tests/migrations/test_stat_catalog_migration.py tests/migrations/test_model_drift.py tests/test_architecture.py`
  - Expected: PASS (`compare_metadata == []`).

- [ ] **Step 5: Commit**
  - `git add backend/app/core/models/stat_definition.py backend/app/core/models/stat_group.py backend/app/core/models/player_stats.py backend/app/core/models/team_stats.py backend/app/core/schema.py backend/app/alembic/stat_helpers.py backend/app/alembic/versions/20261228_190000_unified_stat_catalog.py backend/tests/migrations/test_stat_catalog_migration.py`
  - `git commit -m "feat: add stat_definition catalog and unify *_stat_value tables"`

---

### Task 3: Unified `stats/calculators/` Package & `stats/repositories/stat_values.py`

**Files:**
- Create: `backend/app/stats/calculators/__init__.py`
- Create: `backend/app/stats/calculators/event_counts.py`
- Create: `backend/app/stats/calculators/progression.py`
- Create: `backend/app/stats/calculators/finishing.py`
- Create: `backend/app/stats/calculators/possession.py`
- Create: `backend/app/stats/calculators/defending.py`
- Create: `backend/app/stats/calculators/goalkeeping.py`
- Create: `backend/app/stats/repositories/stat_values.py`
- Modify: `backend/app/stats/repositories/player.py`
- Modify: `backend/app/stats/repositories/team.py`
- Modify: `backend/tests/stats/test_stats.py`
- Delete: `backend/app/stats/repositories/key_stats.py`
- Delete: `backend/app/stats/repositories/metrics.py`
- Delete: `backend/app/stats/repositories/metrics_defending.py`
- Delete: `backend/app/stats/repositories/metrics_goalkeeping.py`
- Delete: `backend/app/stats/repositories/metrics_possession.py`

**Interfaces:**
- Consumes: `CountRow` from `app.core.event_fields`; `StatDefinition` (`stat_definition` table) and `*_stat_value` tables from Task 2.
- Produces:
  - `app.stats.calculators.event_counts`: `Term`, `CountRule(stat_key, plus, minus=(), team_only=False)`, `COUNT_RULES: tuple[CountRule, ...]` (40 rules), `totals(rows: Iterable[CountRow], *, team: bool = False) -> dict[str, int]`, `write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None`.
  - `app.stats.calculators`: `Entity = Literal["player", "team"]`, `Calculator = Callable[[Session, Entity, uuid.UUID], None]`, `CALCULATORS: tuple[Calculator, ...]`, `write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None`.
  - `app.stats.repositories.stat_values`: `write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None`, `season_sql(entity: Entity) -> str`, `career_sql(entity: Entity) -> str`.

*(Note: Leave `backend/app/core/key_stats.py` and `backend/app/core/metrics.py` in place during Task 3 because `app.api` still imports them until Task 4 deletes them.)*

- [ ] **Step 1: Update `backend/tests/stats/test_stats.py` and add contract/safety tests**
  - Update table/column references from `*_key_stat` / `*_metric` (`name`) to `*_stat_value` (`stat_key`) and assertions to canonical snake_case keys (removing `_metric_map` / `match_metrics` naming in favor of `_stat_map` / `match_stat_values`).
  - Import `COUNT_RULES` / `totals` from `app.stats.calculators.event_counts`.
  - Add `test_event_count_rules_match_active_definitions(db: Session)`: assert `{r.stat_key for r in COUNT_RULES}` equals the set of active `event_count` `stat_definition.key`s in Postgres.
  - Add `test_inactive_stat_definition_does_not_break_stats_jobs(db: Session)`: insert a `stat_definition(key="future_stat", display_name="Future stat", kind="calculated", scope="both", is_active=False)` with no calculator, run match stats + rollup + career rollup, and assert jobs succeed and no row exists for `"future_stat"`.
  - Verify parent `ON DELETE CASCADE` on `player_*_stat_value` and `team_*_stat_value` when removing parent `*_stats` rows.

- [ ] **Step 2: Run tests to verify they fail**
  - Run: `tests/stats/test_stats.py`
  - Expected: FAIL (`ModuleNotFoundError: No module named 'app.stats.calculators'`).

- [ ] **Step 3: Implement `stats/calculators/`, `stat_values.py`, and update `stats/repositories/{player,team}.py`**
  - Split existing calculators cleanly while keeping all SQL logic, thresholds, and `period <> 5` filters identical — changing only target table (`{entity}_match_stat_value`), column (`stat_key`), and emitted string values (canonical keys from the mapping table above).
  - Map old functions to new modules:
    - `progression.py`: `_crosses_completed`, `_pass_progression`, `_progressive_passes_received`, `_carry_progression`, `_touches`, `_field_tilt`, `_opponents_bypassed`.
    - `finishing.py`: `_chance_creation`, `_shot_finishing`, `_shot_creating_actions`.
    - `possession.py`: `_passing_profile`, `_possession_buildup`.
    - `defending.py`: `_ppda`, `_pressure_regains`, `_high_turnovers`, `_defensive_action_height`, `_padj_possession`.
    - `goalkeeping.py`: `_gk_crosses_and_distribution`, `_on_pitch_plus_minus`, `_shot_congestion`.
  - Implement `stats/calculators/event_counts.py` using `CountRow` from `app.core.event_fields` and snake_case `stat_key`s.
  - Implement `stats/calculators/__init__.py` calling `event_counts.write_match` followed by each calculator in `CALCULATORS`.
  - Implement `stats/repositories/stat_values.py` with `_checked(entity)`, `write_match`, `season_sql`, and `career_sql` querying `*_stat_value`.
  - Update `stats/repositories/player.py` and `team.py` to import and call only `stat_values`.
  - Delete `stats/repositories/{key_stats,metrics,metrics_defending,metrics_goalkeeping,metrics_possession}.py`.

- [ ] **Step 4: Run tests to verify pass**
  - Run: `tests/stats/test_stats.py tests/test_architecture.py tests/migrations/test_model_drift.py`
  - Expected: PASS.

- [ ] **Step 5: Commit**
  - `git add backend/app/stats/ backend/tests/stats/test_stats.py`
  - `git commit -m "refactor: unify stats calculators and rollups on *_stat_value"`

---

### Task 4: `StatCatalogRepository`, `stat_formulas.py`, `stat_assembly.py`, API Wiring & Legacy Cleanup

**Files:**
- Create: `backend/app/api/repositories/stat_catalog.py`
- Create: `backend/app/api/services/stat_formulas.py`
- Create: `backend/app/api/services/stat_assembly.py`
- Modify: `backend/app/api/repositories/player.py`
- Modify: `backend/app/api/repositories/team.py`
- Modify: `backend/app/api/services/event_counts.py`
- Modify: `backend/app/api/services/player.py`
- Modify: `backend/app/api/services/team.py`
- Modify: `backend/tests/api/services/test_event_counts.py`
- Delete: `backend/app/api/repositories/stat_group.py`
- Delete: `backend/app/core/key_stats.py`
- Delete: `backend/app/core/metrics.py`

**Interfaces:**
- Consumes: `StatDefinition`, `StatKind`, `StatScope` from `app.core.models.stat_definition`; `StatGroup`, `StatGroupMember` from `app.core.models.stat_group`; `Player*StatValue` / `Team*StatValue`; `CountRow` from `app.core.event_fields`.
- Produces:
  - `StatCatalogRepository(session)`:
    - `definitions(self, *, active_only: bool = True) -> list[StatDefinition]` (ordered by `sort_order, key`)
    - `layout(self) -> dict[str, list[tuple[str, int, int]]]` (`stat_key → [(group_name, group_position, member_position), ...]`)
  - `PlayerRepository` & `TeamRepository`: replace `season_key_stats`/`career_key_stats`/`match_key_stats`/`season_metrics`/`career_metrics`/`match_metrics` with:
    - `season_stat_values(self, entity_id: uuid.UUID) -> dict[uuid.UUID, dict[str, float]]`
    - `career_stat_values(self, entity_id: uuid.UUID) -> dict[str, float]`
    - `match_stat_values(self, entity_id: uuid.UUID, match_id: uuid.UUID) -> dict[str, float]`
  - `app.api.services.stat_formulas`:
    - `StatResolver = Callable[[Mapping[str, float], Mapping[str, float]], float]`
    - `FORMULA_RESOLVERS: dict[str, StatResolver]` covering all 5 `column` keys and all 20 `formula` keys (using exact formulas from current `event_counts.py`).
  - `app.api.services.stat_assembly`:
    - `GOALKEEPING = "Goalkeeping"`, `OTHER = "Other"`
    - `AssembledStat(NamedTuple | dataclass)`: `key: str`, `name: str`, `group: str`, `total: float`, `pct: float | None`, `rated: bool`, `decimal: bool`, `ratio: bool`, `keeper_only: bool`
    - `assemble_stats(definitions: Sequence[StatDefinition], layout: Layout, stored_values: Mapping[str, float], column_values: Mapping[str, float], *, team: bool, keeper: bool) -> list[AssembledStat]`

- [ ] **Step 1: Write failing contract & unit tests in `backend/tests/api/services/test_event_counts.py`**
  - Update imports to `stat_assembly`, `stat_formulas`, `StatCatalogRepository`, and `app.stats.calculators.event_counts` (no imports from `app.core.key_stats` or `app.core.metrics`).
  - Replace hardcoded 25-stat check in `test_every_key_stat_is_placed_in_a_section(db: Session)` with: every active non-hidden `StatDefinition.key` is present in `StatGroupMember.stat_key`.
  - Add `test_formula_resolvers_match_active_definitions(db: Session)`: assert `set(FORMULA_RESOLVERS)` equals the set of active `column` and `formula` `StatDefinition.key`s.
  - Add `test_inactive_stat_hidden_from_assembled_output`: an `is_active = False` definition (with no resolver or stored row) does not appear in `assemble_stats(...)` output.
  - Add `test_unplaced_active_stat_orders_in_other`: two active non-hidden stats absent from `layout` land in `"Other"` sorted by `(sort_order, key)`, and for `team=True`, `"Goalkeeping"` still comes before `"Other"`.
  - Add `test_zero_denominators_ratios_and_keeper_stats`: verify all `FORMULA_RESOLVERS` return `0.0` (not `ZeroDivisionError`) on empty `stored_values`/`column_values`; `final_third_passes` computes `pct` from hidden component `_final_third_passes_total` (and `None` when `0`); `ratio=True` stats preserve their value in `per_90`/`per_match`; `keeper_only=True` stats are omitted when `keeper=False` and `team=False`, and scale by `minutes_in_goal` when `keeper=True`.

- [ ] **Step 2: Run tests to verify they fail**
  - Run: `tests/api/services/test_event_counts.py`
  - Expected: FAIL (`ModuleNotFoundError` for new modules).

- [ ] **Step 3: Implement `StatCatalogRepository`, `stat_formulas.py`, `stat_assembly.py`, rewire services/repos, and delete legacy files**
  - Create `backend/app/api/repositories/stat_catalog.py`.
  - Create `backend/app/api/services/stat_formulas.py` with all 25 resolvers (`xg`, `xga`, `clean_sheets`, `goals_conceded`, `xg_faced`, plus the 20 formula stats matching existing arithmetic verbatim, reading canonical snake_case keys).
  - Create `backend/app/api/services/stat_assembly.py` implementing `assemble_stats(...)`: filter `is_active and not is_hidden` + `scope`; resolve `event_count`/`calculated` from `stored_values` and `column`/`formula` via `FORMULA_RESOLVERS`; compute `pct` from `rated_of_key` (checking `stored_values` first); place via `layout` (fallback `(OTHER, 1 << 30, defn.sort_order)`); drop `keeper_only` / `GOALKEEPING` when `not team and not keeper`; move `GOALKEEPING` before `OTHER` when `team`.
  - Update `backend/app/api/repositories/player.py` and `team.py` to replace the 6 `*_key_stats`/`*_metrics` methods with `season_stat_values`, `career_stat_values`, `match_stat_values`.
  - Update `backend/app/api/services/player.py` and `team.py` to call `StatCatalogRepository` + `assemble_stats(...)` (passing `column_values` for `xg`, `xga`, `clean_sheets`, `goals_conceded`, `xg_faced`), eliminating all references to `DECIMAL`, `RATED`, `RATIO_STATS`, `KEEPER_STATS`, `key_stats()`, `metric_stats()`, and `with_values()`.
  - Slim `backend/app/api/services/event_counts.py` down to `by_type()` only (updating its import of `CountRow` to `app.core.event_fields`).
  - Delete `backend/app/api/repositories/stat_group.py`, `backend/app/core/key_stats.py`, and `backend/app/core/metrics.py`.

- [ ] **Step 4: Run API, service, snapshot, architecture, and drift tests**
  - Run: `tests/api/services/test_event_counts.py tests/api/routes/test_player_stats.py tests/api/routes/test_team_stats.py tests/test_api_snapshots.py tests/test_architecture.py tests/migrations/test_model_drift.py`
  - Expected: PASS with unchanged OpenAPI snapshot.

- [ ] **Step 5: Commit**
  - `git add backend/app/api/ backend/app/core/ backend/tests/api/services/test_event_counts.py`
  - `git commit -m "refactor: serve stats from stat_definition catalog and remove core/metrics.py"`

---

### Task 5: Contributor Guide (`docs/adding-stats.md`), Docs Updates & Final Verification

**Files:**
- Create: `docs/adding-stats.md`
- Modify: `docs/data-architecture.md`
- Modify: `docs/Home.md`
- Modify: `CLAUDE.md`

**Interfaces:**
- Consumes: Final paths, helpers, and contracts from Tasks 1–4.
- Produces: Complete repeatable contributor documentation and verified clean repository.

- [ ] **Step 1: Write `docs/adding-stats.md`**
  - Include all 4 required sections from the spec:
    1. **Decision tree ("Which kind of stat are you adding?")** covering raw event field (`EventBase`/`EventPublic` vs `Event`-only), `event_count`, `calculated`, `column`, and `formula` (with additive hidden `component` rows).
    2. **Quick-reference matrix** (steps + rebuild required: `transform_all` vs `stats_all`).
    3. **Step-by-step checklists & minimal copy-pasteable templates** for `CountRule`, SQL calculator writing `{entity}_match_stat_value`, `FORMULA_RESOLVERS` entry, Alembic migration via `app/alembic/stat_helpers.py`, staging with `is_active = False`, and rebuild/verification commands.
    4. **Pitfalls & guardrails** (`period <> 5`, never summing per-match ratios/averages, `decimal`/`ratio`/`keeper_only`/`rated_of_key`/`scope`, `pytestarch` boundaries, `test_model_drift.py`, and reserving `"metric"` for observability).

- [ ] **Step 2: Update `docs/data-architecture.md`, `docs/Home.md`, and `CLAUDE.md`**
  - In `docs/data-architecture.md`: replace `core/key_stats.py`, `core/metrics.py`, `stats/repositories/metrics.py`, and `*_metric` references with `stat_definition`, `*_stat_value`, `core/event_fields.py`, `stats/calculators/`, `api/services/stat_formulas.py`, `api/services/stat_assembly.py`, and link `docs/adding-stats.md`.
  - In `docs/Home.md`: add `- [Adding Stats](Adding-Stats) — Repeatable guide for adding raw event fields, event-count stats, SQL-calculated stats, and formula stats.` (slug matches `scripts/sync_wiki.py`).
  - In `CLAUDE.md`: update `core/`, `stats/`, and `api/` module bullets and rebuild guidance to reflect `stat_definition`, `*_stat_value`, `core/event_fields.py`, `stats/calculators/`, and link `docs/adding-stats.md`.

- [ ] **Step 3: Run terminology audit, linting, and full backend test suite**
  - Run terminology check:
    `grep -rnEi '\bmetrics?\b' backend/app/ backend/tests/ docs/data-architecture.md docs/adding-stats.md CLAUDE.md --exclude-dir=versions --exclude-dir=__pycache__`
    Expected: zero soccer `"metric"` hits (only observability/comment notes explaining that `metric` is reserved for observability, if any).
  - Run lint/format: `cd backend && uv run ruff check app tests && uv run ruff format --check app tests` (and `uv run prek run --all-files` if available).
  - Run full backend suite: `docker compose exec backend bash scripts/tests-start.sh` (or `bash scripts/test-local.sh`).
  - Expected: PASS with 0 failures.

- [ ] **Step 4: Commit**
  - `git add docs/adding-stats.md docs/data-architecture.md docs/Home.md CLAUDE.md`
  - `git commit -m "docs: add repeatable adding-stats guide and update architecture docs"`
