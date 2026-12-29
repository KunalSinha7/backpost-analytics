# Adding Stats

Repeatable guide for adding soccer stats across the pipeline (`core` -> `transform` -> `stats` -> `api`).

## 1. Decision tree: which kind of stat are you adding?

1. **Does the underlying data already exist in the clean layer (`event`, `lineup`, `lineup_position`, `frame360`, `shot_freeze_frame`)?**
   - **No** -> Start by adding a **raw event field**:
     - If it should be returned by `GET /api/v1/soccer/matches/.../events`, add the column to `EventBase` in `backend/app/core/models/event.py` (inherited by `Event` and `EventPublic`).
     - If it is only an input for stats calculators, add the column to `Event` in `backend/app/core/models/event.py`.
     - If it is a direct StatsBomb qualifier string, boolean flag, or numeric field on flattened events, register it in `backend/app/core/event_fields.py` (`EVENT_QUALIFIERS`, `EVENT_FLAGS`, or `EVENT_NUMERIC_FIELDS`).
     - If it needs custom parsing or entity resolution, update `backend/app/transform/canonical.py`, `backend/app/transform/statsbomb.py`, and `backend/app/transform/repositories/`.
   - **Yes** -> Go to step 2.

2. **Is the stat an integer count expressible as `sum(plus) - sum(minus)` over `(type_name, qualifier, value)` rows already in `player_match_event_count` / `team_match_event_count`?**
   - **Yes** -> **`event_count`** (`StatKind.EVENT_COUNT`). Add a `CountRule` in `backend/app/stats/calculators/event_counts.py` and register its `stat_definition` row via Alembic.
   - **No** -> Go to step 3.

3. **Is the stat additive across matches (`season = sum(matches)`, `career = sum(seasons)`)?**
   - **Yes**:
     - Needs a dedicated typed column on `player_match_stats` / `team_match_stats` (for sorting, filtering, or dedicated response fields like `xg` or `clean_sheets`)? -> **`column`** (`StatKind.COLUMN`).
     - Otherwise -> **`calculated`** (`StatKind.CALCULATED`). Add a SQL calculator in `backend/app/stats/calculators/<domain>.py` writing to `{entity}_match_stat_value`.
   - **No** (a ratio, percentage, average, or difference across totals, such as `npxg_per_shot`, `ppda`, `possession_pct`, `avg_shot_distance`, or `goals_prevented`):
     - If you only need a percentage alongside a visible count/total (such as `Shots on target` as `% of Shots`), set `rated_of_key` on the visible stat's `stat_definition` row instead of creating a new stat.
     - Otherwise -> **`formula`** (`StatKind.FORMULA`). Decompose non-additive inputs into additive hidden **`component`** (`StatKind.COMPONENT`) rows (with keys prefixed by `_`), compute those components in a SQL calculator, and combine them at read time in `backend/app/api/services/stat_formulas.py`.

---

## 2. Quick-reference matrix

| Kind | Primary files | Migration | Rebuild required | Key contract tests |
|---|---|---|---|---|
| **Raw event field** | `core/models/event.py`, `core/event_fields.py`, optional `transform/statsbomb.py` | Schema (add column) | `transform_all`, then `stats_all` if used in stats | `tests/core/test_event_fields.py`, `tests/migrations/test_model_drift.py`, `tests/stats/test_stats.py::test_every_promoted_event_qualifier_is_counted` |
| **`event_count`** | `stats/calculators/event_counts.py` (`COUNT_RULES`) | Data (`upsert_stat_definitions` + `place_stats`) | `stats_all` | `tests/stats/test_stats.py::test_event_count_rules_match_active_definitions`, `tests/api/services/test_event_counts.py::test_every_key_stat_is_placed_in_a_section` |
| **`calculated`** | `stats/calculators/<domain>.py`, `stats/calculators/__init__.py` | Data (`upsert_stat_definitions` + `place_stats`) | `stats_all` | `tests/api/services/test_event_counts.py::test_every_key_stat_is_placed_in_a_section` |
| **`column`** | `core/models/{player,team}_stats.py`, `stats/repositories/{player,team}.py`, `api/services/{player,team}.py`, `api/services/stat_formulas.py` | Schema + Data (`upsert_stat_definitions` + `place_stats`) | `stats_all` | `tests/migrations/test_model_drift.py`, `tests/api/services/test_event_counts.py::test_formula_resolvers_match_active_definitions` |
| **`formula` + `component`** | `stats/calculators/<domain>.py` (components), `api/services/stat_formulas.py` (`FORMULA_RESOLVERS`) | Data (`upsert_stat_definitions` for components + formula + `place_stats` for formula) | `stats_all` (if new components added) | `tests/api/services/test_event_counts.py::test_formula_resolvers_match_active_definitions`, `test_every_key_stat_is_placed_in_a_section` |

---

## 3. Step-by-step checklists & templates

### A. `event_count` stat

1. Add a `CountRule` to `COUNT_RULES` in `backend/app/stats/calculators/event_counts.py`:

```python
# In backend/app/stats/calculators/event_counts.py
CountRule("passes", (Term("Pass"),)),
CountRule(
    "passes_completed",
    (Term("Pass"),),
    minus=(Term("Pass", "pass_outcome", None),),
),
CountRule("through_balls", (_is("Pass", "pass_through_ball", "true"),)),
CountRule("opponent_own_goals", (Term("Own Goal For"),), team_only=True),
```

`Term(type_name, qualifier="", values=("",))` matches `type_name == term.type_name and qualifier == term.qualifier and (term.values is None or value in term.values)`. Set `team_only=True` when `scope == "team"`.

2. Add an Alembic migration calling `upsert_stat_definitions` and `place_stats` (template in [F. Alembic catalog & placement migration template](#f-alembic-catalog--placement-migration-template)).
3. Add or update unit/integration assertions in `backend/tests/stats/test_stats.py` and `backend/tests/api/services/test_event_counts.py`.

---

### B. `calculated` stat (and hidden `component` rows)

1. Add a calculator function in `backend/app/stats/calculators/<domain>.py` (`progression.py`, `finishing.py`, `possession.py`, `defending.py`, or `goalkeeping.py`) and append it to that module's `CALCULATORS` tuple (already unpacked into `CALCULATORS` in `backend/app/stats/calculators/__init__.py`).

```python
import uuid
from typing import Literal

from sqlalchemy import text
from sqlmodel import Session

Entity = Literal["player", "team"]


def _my_stat(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH agg AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       count(*)::double precision AS my_stat
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Pass'
                GROUP BY e.{entity}_id, e.match_id
            )
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT entity_id, match_id, 'my_stat', my_stat
            FROM agg
            WHERE my_stat > 0
            """
        ),
        {"match_id": match_id},
    )


CALCULATORS = (
    # ... existing calculators ...
    _my_stat,
)
```

For `scope == "player"` or `scope == "team"` only, guard with `if entity != "player": return` (or `"team"`). Write multiple keys at once with `CROSS JOIN LATERAL (VALUES (...)) AS v(stat_key, total) WHERE v.total > 0`.

2. Add an Alembic migration calling `upsert_stat_definitions` and `place_stats`.
3. Rollups (`backend/app/stats/repositories/stat_values.py`) automatically sum `{entity}_match_stat_value` into `{entity}_competition_season_stat_value` and `{entity}_career_stat_value`.

---

### C. `formula` stat (plus hidden `component` rows)

1. If any additive numerator or denominator is not already stored in `{entity}_match_stat_value`, add a hidden `component` row (`kind="component"`, `is_hidden=True`, `decimal=True`, `key` prefixed with `_`, `display_name == key`) and populate it in a SQL calculator (template B).
2. Add a resolver to `FORMULA_RESOLVERS` in `backend/app/api/services/stat_formulas.py`:

```python
# In backend/app/api/services/stat_formulas.py
FORMULA_RESOLVERS: dict[str, StatResolver] = {
    # ... existing resolvers ...
    "my_rate_pct": lambda stored, _cols: _safe_pct(
        stored.get("my_numerator", 0.0),
        stored.get("_my_denominator", 0.0),
    ),
}
```

Use `_safe_div` for ratios/averages and `_safe_pct` for `0..100` percentages so zero denominators return `0.0`.

3. Add an Alembic migration registering the `component` definitions (with `is_hidden=True`), registering the visible `formula` definition (with `ratio=True`, `decimal=True`), and placing only the visible `formula` key via `place_stats`.
4. Add coverage to `test_formula_resolvers_values` in `backend/tests/api/services/test_event_counts.py`.

---

### D. `column` stat

1. Add the column to `backend/app/core/models/player_stats.py` and/or `backend/app/core/models/team_stats.py` (match, season, career, and `*Public` schemas as appropriate).
2. Update the match insert and season/career `SUM()` SQL in `backend/app/stats/repositories/player.py` and/or `team.py`.
3. Pass the column value in `column_values` inside `_totals()` in `backend/app/api/services/player.py` and/or `team.py`.
4. Add a `FORMULA_RESOLVERS` entry in `backend/app/api/services/stat_formulas.py` reading `cols.get("my_column", 0.0)`.
5. Create an Alembic migration (`alembic revision --autogenerate`) that adds the columns and calls `upsert_stat_definitions` + `place_stats`. If `OpenAPI` / response schemas change, regenerate the frontend client (`bash ./scripts/generate-client.sh`) and update API snapshots (`backend/tests/test_api_snapshots.py`).

---

### E. Raw event field

1. Add the field to `EventBase` (exposed in `EventPublic`) or `Event` (internal only) in `backend/app/core/models/event.py`.
2. If it is a StatsBomb event field copied directly from the flattened JSON:
   - Append the column name to `EVENT_QUALIFIERS`, `EVENT_FLAGS`, or `EVENT_NUMERIC_FIELDS` in `backend/app/core/event_fields.py`.
   - `backend/app/transform/statsbomb.py` copies every `PROMOTED_EVENT_FIELDS` entry automatically, and `backend/app/stats/repositories/qualifiers.py` (`BREAKDOWN`) automatically counts every `EVENT_QUALIFIERS` and `EVENT_FLAGS` column.
   - Update counts in `backend/tests/core/test_event_fields.py`.
3. Generate and verify the Alembic schema migration (`alembic revision --autogenerate`).

---

### F. Alembic catalog & placement migration template

Use the helpers in `backend/app/alembic/stat_helpers.py`:

- `upsert_stat_definitions(conn, definitions)`
- `remove_stat_definitions(conn, keys)` (automatically removes placements first and clears `rated_of_key`)
- `ensure_stat_group(conn, name, *, before=None, after=None)`
- `place_stats(conn, placements)` where each tuple is `(stat_key, group_name, anchor_stat_key)` (`anchor_stat_key=None` appends to the end of `group_name`)
- `remove_stat_placements(conn, keys, *, group_name=None)`

```python
from alembic import op

from app.alembic.stat_helpers import (
    ensure_stat_group,
    place_stats,
    remove_stat_definitions,
    upsert_stat_definitions,
)

NEW_STATS = [
    {
        "key": "_my_denominator",
        "display_name": "_my_denominator",
        "kind": "component",
        "scope": "both",
        "decimal": True,
        "ratio": False,
        "keeper_only": False,
        "rated_of_key": None,
        "is_hidden": True,
        "is_active": True,
        "sort_order": 200,
    },
    {
        "key": "my_rate_pct",
        "display_name": "My rate %",
        "kind": "formula",
        "scope": "both",
        "decimal": True,
        "ratio": True,
        "keeper_only": False,
        "rated_of_key": None,
        "is_hidden": False,
        "is_active": True,
        "sort_order": 201,
    },
]

PLACEMENTS = [
    ("my_rate_pct", "Possession & Passing", "passes_completed"),
]


def upgrade() -> None:
    conn = op.get_bind()
    upsert_stat_definitions(conn, NEW_STATS)
    # Optional if adding a new UI section:
    # ensure_stat_group(conn, "New Section", after="Possession & Passing")
    place_stats(conn, PLACEMENTS)


def downgrade() -> None:
    conn = op.get_bind()
    remove_stat_definitions(conn, [d["key"] for d in NEW_STATS])
```

Note: `test_stat_catalog_repository_orders_definitions_and_maps_layout` in `backend/tests/api/services/test_event_counts.py` and `test_stat_definition_catalog_counts_and_flags` in `backend/tests/migrations/test_stat_catalog_migration.py` assert exact catalog counts on `stat_definition`; update those test expectations if you add new definitions.

---

### G. Staging new stats safely (`is_active = False`)

To land a `stat_definition` row ahead of its calculator or `FORMULA_RESOLVERS` entry (or roll out across multiple PRs):

1. Insert the `stat_definition` row with `"is_active": False` (no placement needed yet).
2. `StatCatalogRepository.definitions()` (`active_only=True` by default) and `assemble_stats()` ignore inactive rows, and `test_inactive_stat_definition_does_not_break_stats_jobs` guarantees stats jobs stay safe.
3. Active-only contract tests (`test_event_count_rules_match_active_definitions`, `test_formula_resolvers_match_active_definitions`, `test_every_key_stat_is_placed_in_a_section`) only enforce parity for `is_active = True`.
4. Once the calculator/resolver is deployed, flip `"is_active": True`, call `place_stats`, and run `stats_all`.

---

### H. Rebuild & verification commands

```bash
# 1. Apply migrations
docker compose exec backend alembic upgrade heads

# 2. Rebuild clean layer if raw -> clean changed (raw event fields / transform changes)
docker compose exec worker python -m app.worker --app=app.worker.app.procrastinate_app defer transform_all

# 3. Rebuild calculated layer once transform_all finishes (or alone if only stats changed)
docker compose exec worker python -m app.worker --app=app.worker.app.procrastinate_app defer stats_all
```

Run lint and tests before opening a PR:

```bash
cd backend
uv run ruff check app tests
uv run ruff format --check app tests
docker compose exec backend bash scripts/tests-start.sh
```

---

## 4. Pitfalls & guardrails

- **Always filter `period <> 5`:** StatsBomb puts penalty shootouts in period 5. Every SQL calculator and `player_match_event_count` / `team_match_event_count` query must exclude `period = 5`.
- **Never sum per-match ratios or averages:** `stat_values.season_sql` and `career_sql` aggregate `{entity}_match_stat_value` with `SUM(total)`. Any rate, percentage, average, or difference must be `kind = "formula"` computed from additive `component` rows, with `ratio = True` on `stat_definition` so `api/services/{player,team}.py` does not divide it again by `minutes / 90` or `matches`.
- **Set `StatDefinition` flags carefully:**
  - `decimal`: `True` for floats/averages/percentages; `False` for integer counts.
  - `ratio`: `True` for rates/percentages/averages; `False` for additive totals.
  - `keeper_only`: `True` hides the stat on outfield player views and uses `minutes_in_goal` for player `per_90`.
  - `rated_of_key`: optional FK to another `stat_definition.key` to populate `pct = round(100.0 * total / base, 1)`.
  - `scope`: `"both"`, `"player"`, or `"team"`.
  - Visible (`NOT is_hidden`) `display_name` values must be globally unique (`uq_stat_definition_visible_display_name`). Prefix hidden `component` keys with `_` and set `display_name = key`.
- **Respect `pytestarch` module boundaries (`tests/test_architecture.py`):** `ingestion`, `transform`, `stats`, and `api` may import only `core` (never each other); `core` imports none of them; inside each module, `routes -> services -> repositories`.
- **Keep models and migrations in sync (`tests/migrations/test_model_drift.py`):** Any change to `core/models/` fails `compare_metadata` until an Alembic migration matches it.
- **Honor the contract tests:**
  - Active `event_count` definitions == `COUNT_RULES` keys (`test_event_count_rules_match_active_definitions`).
  - Active `column` + `formula` definitions == `FORMULA_RESOLVERS` keys (`test_formula_resolvers_match_active_definitions`).
  - Every active visible definition has at least one `stat_group_member` row (`test_every_key_stat_is_placed_in_a_section`).
  - Every `EVENT_QUALIFIERS` / `EVENT_FLAGS` column appears on `Event` and is counted (`test_event_fields.py`, `test_every_promoted_event_qualifier_is_counted`).
- **Terminology:** Reserve the word `metric` strictly for observability and monitoring (e.g., application/infrastructure telemetry). Use `stat` / `stats` everywhere for soccer statistics.
