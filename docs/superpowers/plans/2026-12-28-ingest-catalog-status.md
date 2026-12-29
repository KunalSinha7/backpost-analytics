# Ingest Panel Competition Status & Last Updated (#165) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show whether each StatsBomb competition-season in the Ingest page's **Events, Lineups & 360 Frames** panel has been ingested, its match coverage, and when its raw data was last updated (or `Never`), inside a filterable, sortable Almanac catalog table with inline per-row `Ingest` / `Re-ingest`.

**Architecture:** Extend `GET /api/v1/soccer/competitions/available` with `last_ingested_at`, `ingested_match_count`, and `match_count` computed purely from `raw_payload` (left-joining `kind='matches'` to `kind IN ('events', 'lineups', 'frames')`, avoiding TOASTed event/lineup/frame JSONB payloads and keeping zero clean-layer or write-path coupling). Regenerate the frontend OpenAPI client, add unit-tested catalog filter/sort/format helpers in `frontend/src/lib/ingestCatalog.ts`, and replace the `<Select>` in `frontend/src/routes/_layout/soccer/ingest.tsx` with an Almanac `IngestCatalogTable` component built on `DataTable`, `FilterBar`, segmented `Tabs`, `Tooltip`, and per-row job status polling.

**Tech Stack:** FastAPI, SQLModel, SQLAlchemy 2.0 (PostgreSQL JSONB), pytest, React 19, TypeScript, TanStack Query, TanStack Table v9, Tailwind v4, shadcn/ui, Bun (`bun test`, `biome`).

**Spec:** `docs/superpowers/specs/2026-12-28-ingest-catalog-status-design.md`

## Global Constraints

- Zero pipeline / write-path / schema changes: do not edit `backend/app/ingestion/`, `backend/app/transform/`, `backend/app/stats/`, `backend/app/core/models/`, or add Alembic migrations.
- Module boundaries: `backend/tests/test_architecture.py` must continue to pass (`api` imports only `core`; routes -> services -> repositories).
- Minimal comments: minimize comments; prefer clearly named variables and functions.
- OpenAPI snapshot & client sync: update `backend/tests/snapshots/openapi.json` and regenerate `frontend/src/client/` via `scripts/generate-client.sh` (never hand-edit `frontend/src/client/`).
- Almanac UI tokens: cardless paper layout (`w-full min-w-0`), `1px` `border-border` rules, `tabular-nums` for counts/dates, crisp white-on-paper tactile controls (`Input`, segmented `Tabs`), no floating cards or noisy filled pills.

## Review Focus

1. Null `last_ingested_at` sorting: descending puts most-recently-updated seasons first and `Never` (`null`) at the bottom; ascending orders deterministically without `NaN`.
2. Pagination stability on row ingest & reset on filter change: clicking `Ingest` / `Re-ingest` on page 2+ must NOT reset pagination back to page 1 (memoize `filtered` on `[items, searchQuery, statusFilter]`).
3. Multi-kind raw payload aggregation without double-counting: `last_ingested_at = MAX(fetched_at)` across `events`, `lineups`, `frames`; `ingested_match_count` counts distinct matches with `events` only; `matches`-only season reports `last_ingested_at = None`, `ingested_match_count = 0`, `match_count = N`.
4. Independent per-row job tracking: track each season's `jobId` independently by `${competition_id}:${season_id}`, disabling only the active row's button while `todo`/`doing`, and re-enabling on `failed`/`succeeded`.
5. Malformed `matches` payload resilience & source scoping: skip `raw_payload(kind='matches')` rows missing `competition.competition_id` or `season.season_id` (or non-integer values) cleanly without raising `500`, and exclude non-`statsbomb` `DataSource` rows.

---

### Task 1: Save Approved Design Spec & Implementation Plan

- [x] Write `docs/superpowers/specs/2026-12-28-ingest-catalog-status-design.md`
- [x] Write `docs/superpowers/plans/2026-12-28-ingest-catalog-status.md`

### Task 2: Backend — Catalog Ingest Status & `last_ingested_at`

- [x] Update `test_get_available_competitions_reads_the_synced_catalog` and add `test_get_available_competitions_reports_ingest_status_and_last_ingested_at` in `backend/tests/api/routes/test_soccer.py`
- [x] Add `CatalogIngestSummary` and `CompetitionRepository.catalog_ingest_summary()` in `backend/app/api/repositories/competition.py`
- [x] Add `CompetitionService.catalog_ingest_summary()` in `backend/app/api/services/competition.py`
- [x] Extend `StatsBombCompetition` and `get_available_competitions` in `backend/app/api/routes/competition.py`
- [x] Update `backend/tests/snapshots/openapi.json`
- [x] Run pytest (`test_soccer.py`, `test_architecture.py`, `test_api_snapshots.py`), ruff, and mypy

### Task 3: Regenerate Frontend OpenAPI Client

- [x] Run `bash ./scripts/generate-client.sh` and verify `frontend/src/client/types.gen.ts` and `frontend/src/client/index.ts`

### Task 4: Frontend Pure Catalog Helpers & Unit Tests

- [x] Write unit tests in `frontend/tests/unit/ingestCatalog.test.ts`
- [x] Run `cd frontend && bun test tests/unit/ingestCatalog.test.ts` (verify fail)
- [x] Implement `frontend/src/lib/ingestCatalog.ts`
- [x] Run `cd frontend && bun test tests/unit/ingestCatalog.test.ts` (verify pass)

### Task 5: Frontend `IngestCatalogTable` & `ingest.tsx` Page Integration

- [x] Create `frontend/src/components/Ingest/IngestCatalogTable.tsx`
- [x] Update `frontend/src/routes/_layout/soccer/ingest.tsx`

### Task 6: Full Verification & Quality Gate

- [x] Run `cd frontend && bun test`
- [x] Run `cd frontend && bun run lint && bun run build`
- [x] Run backend tests + ruff + mypy
- [x] Confirm no Playwright specs target `/soccer/ingest`
- [x] Review `git status` and `git diff --stat`
