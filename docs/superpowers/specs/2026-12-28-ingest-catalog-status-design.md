# Design: Ingest Panel Competition Status & Last Updated (`#165`)

## Intent & Why
On `/soccer/ingest`, the **Events, Lineups & 360 Frames** panel lists ~70+ StatsBomb competition-seasons in a plain `<Select>` with no indication of what has already been ingested or when. Making ingestion state and last-updated timestamps immediately scannable lets superusers spot un-ingested or partial seasons without cross-referencing `/soccer` or guessing.

## Goals, Non-Goals & Anti-Goals
- **Goals:**
  - Show whether each available competition-season has been ingested (events/lineups/360 frames), its match coverage, and when its raw data was last updated (or `Never`).
  - Support fast filtering (search + `All / Not ingested / Ingested`), sorting (including by `Last updated`), and inline per-row `Ingest` / `Re-ingest` with live job status.
  - Keep zero write-path or schema coupling.
- **Non-goals:** Tracking no-op ingest runs (when StatsBomb data didn't change), upstream StatsBomb staleness comparison, or changing the `Competitions & Matches` ("Ingest All") section.
- **Anti-goals:** No new DB migrations or tables; no pipeline changes (`ingestion`, `transform`, `stats` untouched); no floating card boxes or noisy pills (follow the Almanac design system).

## Constraints
- `tests/test_architecture.py` boundaries remain unchanged (`api` imports only `core`).
- `backend/tests/snapshots/openapi.json` and `frontend/src/client/` must be updated together for the new response fields.
- Query must avoid reading TOASTed `events`/`lineups`/`frames` JSONB payloads.

## Approaches Considered
- **Approach A — Filterable catalog table with inline Ingest *(Selected)***: Almanac `DataTable` + `FilterBar` + per-row action & job status. Best scannability across ~70+ seasons and matches the rest of the app.
- **Approach B — Annotated `<Select>` + status filter**: Smaller diff, but ~70+ items with badges and dates remain cramped inside a dropdown with no search or sort.
- **Approach C — Grouped `<Select>` (Not ingested vs Ingested)**: Splits a single competition's seasons across two groups and still has cramped dropdown scanning.

## Decided Design

### Backend (`GET /api/v1/soccer/competitions/available`)
- Extend `StatsBombCompetition` in `backend/app/api/routes/competition.py` with:
  - `last_ingested_at: datetime | None = None` — `MAX(raw_payload.fetched_at)` across `events`, `lineups`, and `frames` rows for that season's matches (`None` if never ingested).
  - `ingested_match_count: int = 0` — count of distinct matches in that season with a `raw_payload` row of `kind = 'events'`.
  - `match_count: int = 0` — count of distinct matches in that season with a `raw_payload` row of `kind = 'matches'`.
- Compute the aggregate purely inside `raw_payload` in `backend/app/api/repositories/competition.py` by left-joining `kind = 'matches'` rows to `kind IN ('events', 'lineups', 'frames')` rows on `(source_id, external_id)` and grouping by `(payload->'competition'->>'competition_id', payload->'season'->>'season_id')`. This keeps zero coupling to the clean tables and never touches TOASTed event/lineup/frame JSONB payloads.

### Frontend (`frontend/src/routes/_layout/soccer/ingest.tsx`)
- Widen the page container from `max-w-3xl` to standard Almanac width (`w-full min-w-0` inside `_layout.tsx`'s `max-w-7xl`).
- Keep **Competitions & Matches** (`Ingest All`) as-is above.
- **Events, Lineups & 360 Frames** section:
  - Move `Refresh catalog` into `SectionBlock`'s `right` slot (with its `JobStatus` below when active).
  - `FilterBar` with:
    - Live client-side search `<Input>` (matches competition name, country, or season).
    - Segmented `Tabs` filter: `All` | `Not ingested` (`last_ingested_at === null`) | `Ingested` (`last_ingested_at !== null`).
    - `360° frames only` checkbox toggle (with total 360° season count).
    - Right-aligned season count (`N seasons`).
  - `DataTable` (client-side sorting & pagination) with columns:
    1. **Competition** (`competition_name`)
    2. **Country** (`country_name`)
    3. **Season** (`season_name` in `tabular-nums`)
    4. **360°** (`has_360`, sortable with `sortDescFirst`; high-contrast heritage-green `360° Frames` badge with tooltip, or muted `—`)
    5. **Coverage** (`tabular-nums`: `{ingested_match_count} / {match_count}` when matches exist, or `—` when `match_count === 0` and `ingested_match_count === 0`)
    6. **Last updated** (sortable by timestamp with `sortDescFirst`; formatted date like `Dec 27, 2026` with exact timestamp in a `<Tooltip>`, or muted `Never`)
    7. **Action** (not sortable; `Ingest` for un-ingested rows, outline `Re-ingest` for ingested rows, with per-row job status polling keyed by `${competition_id}:${season_id}` so multiple seasons can be queued independently and errors surface cleanly).
  - Default order: Competition ascending, then Season descending.
  - When an `ingest_events` or `ingest_competitions` job succeeds, existing `["competitions"]` query invalidation automatically refreshes `["competitions", "available"]` (updating coverage and `Last updated` live).

## Left to the Builder
- Date formatting helper (`Intl.DateTimeFormat`), exact column spacing, and whether to extract the catalog table into `frontend/src/components/Ingest/IngestCatalogTable.tsx`.
- Backend unit/route tests in `backend/tests/api/routes/test_soccer.py` and frontend unit/Playwright coverage.
