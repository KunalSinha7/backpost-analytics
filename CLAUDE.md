# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Full stack (Docker Compose — recommended for development)
```bash
docker compose watch          # start all services with live reload
docker compose logs backend   # tail a specific service
```
In dev, open the app at **http://localhost:5173**. That's the dev-only `frontend` service: a Vite server with HMR that forwards `/api` to the backend. The API is at http://localhost:8000 and Mailpit at http://localhost:8025.

Frontend and backend don't restart each other (#97):
- Edits under `frontend/` are synced into the `frontend` container only. The backend never rebuilds for them.
- Edits under `backend/` sync into the backend; only a `backend/pyproject.toml` change rebuilds it.

The `worker` service runs queued jobs (ingest, transform, stats) with [procrastinate](https://procrastinate.readthedocs.io/): ingest tasks are in `backend/app/ingestion/tasks.py`, the queue and its periodic maintenance tasks in `backend/app/core/queue.py`. Under `docker compose watch` it gets the backend's sync rules and restarts on edits under `backend/`; a job it was running is put back in the queue by the `retry_stalled_jobs` periodic task (every 10 minutes), and `remove_old_jobs` deletes succeeded jobs after 30 days. Each failed attempt's error is stored in `job_error`.
Ingestion only fetches: it stores each StatsBomb payload in `raw_payload` (#129). A row is written only when its content hash changes, and the same transaction enqueues a `transform` job for that match or competition season. `transform` (`backend/app/transform/tasks.py`, #130) rebuilds that match's clean rows from its latest raw rows in one transaction, with stable `uuid5` ids, and enqueues a `stats` job. `stats` (`backend/app/stats/tasks.py`, #131, #132, #133) rebuilds that match's `player_match_stats` and `team_match_stats` rows, xG included, and enqueues a `rollup` per affected player or team and competition season, which re-sums the season row and enqueues `rollup_career` for the career row. Each hop writes and enqueues in one transaction, and the API reads only these tables for player and team stats. The `sync_catalog` task fills the `competitions` raw rows that `GET /soccer/competitions/available` reads. It runs daily, from the Ingest page's Refresh button, and when a worker starts: the worker's `command` in `compose.yml` runs `procrastinate defer --ignore-already-enqueued sync_catalog` first. Events, lineups and frames rows keep the match's `last_updated` (`last_updated_360` for frames) in `source_version`, and are refetched when it changes.
To rebuild the clean tables from `raw_payload` (after changing a transform, or for the #130 cutover):
```bash
docker compose exec -T backend python -m app.transform.row_counts > before.json
# A match keeps its clean events, lineups or frames if it has no raw row of that
# kind. To rebuild those too, run the events ingest for its season first.
docker compose exec worker python -m app.worker --app=app.worker.app.procrastinate_app defer transform_all
# Once /api/v1/soccer/jobs/stats shows nothing waiting or running:
docker compose exec -T backend python -m app.transform.row_counts --diff - < before.json
```
To rebuild the stats tables from the clean layer (after changing a stats calculation, or when deploying #131, #132, #133, #166, or #197: run it right after the migration; after #197's `d7e8f9a0b1c2`, run `transform_all` first so the new `event` flags and `end_location_z` populate, then `stats_all` so aerial duels, ball recoveries, and `*_stat_value` rows rebuild; after #133's, existing rows report 0 xG until then, and after #166's, key stats read as 0 and qualifier breakdowns are missing or partial; after the goalkeeping migration (`b987a4315f95`), minutes in goal, goals conceded, clean sheets and xG faced read as 0, so no player gets a Goalkeeping section; also after adding or changing a stat in `stat_definition`, `app/stats/calculators/`, or `app/api/services/stat_formulas.py`, see `docs/adding-stats.md`), defer `stats_all`. It enqueues `stats` for every match and a rollup for every existing season and career row, players' and teams'; the rollups follow. Until the jobs drain, `/players/{id}/stats`, `/players/{id}/matches`, `/teams/{id}/stats` and `/teams/{id}/matches` are empty and `/players/{id}/matches/{match_id}` and `/teams/{id}/matches/{match_id}` return 404. A stats job holds one shared advisory lock per player and per team in the match (about 32), within Postgres's `max_locks_per_transaction`. Events by players who aren't in a lineup aren't counted for players, but are for their team. Penalty shootout events (period 5) aren't counted for either; the event lists still return them.
```bash
docker compose exec worker python -m app.worker --app=app.worker.app.procrastinate_app defer stats_all
```
Stop the worker while deploying the #130 migrations, `e2f3a4b5c6d7` (cutover step 4, which drops the legacy `raw` / `raw_event` columns) and `f3a4b5c6d7e8` (#166, which rebuilds the event-count tables' primary keys) with `docker compose stop worker`: they validate foreign keys, build indexes and drop columns on `event` and `frame360`, or rebuild the count tables' keys, which takes locks that running jobs would block, or wait for.
The ingest endpoints return `202` with a job; poll `/api/v1/soccer/jobs/{id}` for its status and `last_error` (`/jobs/stats` for counts per status).
procrastinate's schema is a second Alembic branch, so migrations run with `alembic upgrade heads` (plural).

FastAPI on :8000 also serves a copy of the SPA baked into the backend image at build time, as in production and CI. In dev that copy is stale until `docker compose up -d --build backend`.

Don't run `bun run dev` on the host while the `frontend` service is up, because both use port 5173.

Start the `frontend` service with `docker compose watch`, not just `up`. Without watch, edits aren't synced and it serves the image's snapshot of `frontend/`. Watch pushes the whole tree once when it starts (`initial_sync`). If the container is recreated while watch is running, restart watch so the sync happens again.

Sync only goes from host to container. If you add a route, the regenerated `src/routeTree.gen.ts` exists only in the container. Before committing, copy it back:
```bash
docker compose cp frontend:/app/frontend/src/routeTree.gen.ts frontend/src/
```
Or run `bun run build` on the host.

`bash ../scripts/e2e.sh` tests against the `frontend` service when it's running. Component edits mid-run are fine (HMR). Edits to non-component modules (hooks, `lib/`, route files) make Vite reload the open pages, which can fail the tests that are running.

CI seeds match data for the match and player specs with `python -m tests.utils.seed_e2e` (it runs the real transform and stats jobs on checked-in payloads, and only when `ENVIRONMENT=local`). To seed the dev database, run `docker compose exec backend python -m tests.utils.seed_e2e`; it adds two fake 2099 matches.

### Backend (local, without Docker)
```bash
cd backend
uv sync                       # install dependencies
uv run fastapi dev app/main.py  # run dev server at http://localhost:8000
bash ../scripts/test.sh       # run tests with coverage
```

All `/api/v1/soccer/*` endpoints require a logged-in user. To curl them locally:
```bash
TOKEN=$(bash ../scripts/dev-token.sh)   # first superuser from .env
curl -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/soccer/matches/
```
In Swagger (`/docs`), use the **Authorize** button with the same credentials.

Run a subset of backend tests (via Docker):
```bash
docker compose exec backend bash scripts/tests-start.sh -x             # stop on first failure
docker compose exec backend bash scripts/tests-start.sh tests/api/test_items.py  # single file
```

### Frontend (local, without Docker)
```bash
cd frontend
bun install                   # required before first run — node_modules not pre-installed
# Create frontend/.env pointing at the local backend (required, or login will fail):
echo "VITE_API_URL=http://localhost:8000" > .env
bun run dev                   # dev server at http://localhost:5173
bun run lint                  # biome check + auto-fix
bunx playwright test          # E2E tests (requires backend running)
bunx playwright test --ui     # interactive Playwright UI
bash ../scripts/e2e.sh        # E2E in Docker against the running stack (no restart);
                              # extra args go to `playwright test`
```
E2E specs share the dev database; `tests/global-teardown.ts` deletes the
`test_*@example.com` users they create once the run ends.

### Linting (pre-commit / prek)
```bash
# From backend/ directory:
uv run prek run --all-files   # runs ruff, ruff-format, biome, yaml/toml checks
uv run prek install -f        # install git pre-commit hook
```

### Generate frontend API client
Run this any time the backend OpenAPI schema changes:
```bash
bash ./scripts/generate-client.sh
```

### Database migrations (Alembic — run inside backend container)
```bash
docker compose exec backend bash
alembic revision --autogenerate -m "Add column X to Y"
alembic upgrade heads
```

## Architecture

### Backend (`backend/app/`)
Modules talk through the database (tables, the job queue), not by calling each other. Each of `ingestion`, `transform`, `stats` and `api` imports only `core`; `core` imports none of them. `tests/test_architecture.py` enforces this with pytestarch. Inside a module, routes → services → repositories. See `docs/data-architecture.md`.
- `core/` — `config.py` (`pydantic-settings`, reads top-level `.env`), `db.py` (engine, `init_db()` seeds the first superuser), `security.py`, `models/` (every SQLModel table and schema, `XBase → XCreate/XUpdate → X (table=True) → XPublic`, including `stat_definition`, `stat_group`, `player_*_stat_value`, and `team_*_stat_value`), `event_fields.py` (`EVENT_QUALIFIERS`, `EVENT_FLAGS`, `EVENT_NUMERIC_FIELDS`, `PROMOTED_EVENT_FIELDS`), `queue.py` (procrastinate app, `job_error` middleware, periodic tasks), `services/job.py` (defers jobs by task name, reads their status), `locks.py` (advisory locks shared by ingestion, transform and stats)
- `ingestion/` — StatsBomb fetch into `raw_payload`: `services/raw.py`, `repositories/raw_payload.py`, `tasks.py` (ingest tasks)
- `transform/` — raw → clean, one match per transaction: `statsbomb.py` (source adapter, parses the provider JSON), `canonical.py` (what adapters produce), `services/match.py` (the unit of work), `repositories/` (the writes), `tasks.py`
- `stats/` — clean → calculated: `tasks.py` (`stats`, `rollup`, `rollup_career`, `stats_all`), `services/stats.py` (change propagation and locks), `calculators/` (`event_counts.py`, `progression.py`, `finishing.py`, `possession.py`, `defending.py`, `goalkeeping.py`, `__init__.py`), `repositories/player.py` and `repositories/team.py` (the player and team tables' SQL), `repositories/stat_values.py` (`write_match`, `season_sql`, `career_sql` for `*_stat_value` tables)
- `api/` — `main.py` (aggregates routers; `private` only in `local`), `deps.py` (DB session, current user, superuser guard), `routes/`, `services/` (including `stat_formulas.py`, `stat_assembly.py`, `event_counts.py`) and `repositories/` (including `stat_catalog.py`, read queries, users), `utils.py` (emails, reset tokens)
- Composition roots, outside every module: `main.py` (FastAPI app, CORS, Sentry, mounts `api_router` at `/api/v1`), `worker/` (worker entry point; imports each module's `tasks` to register them), `initial_data.py`, `backend_pre_start.py`, `tests_pre_start.py`, `alembic/` (migration scripts; always create a revision after changing `core/models/`)

### Frontend (`frontend/src/`)
- `client/` — **auto-generated** OpenAPI client; never edit manually, regenerate via `generate-client.sh`
- `routes/` — TanStack Router file-based routing; `_layout.tsx` is the authenticated shell (redirects to `/login` if not logged in); pages live under `_layout/`
- `components/` — shared React components (shadcn/ui based)
- `hooks/` — custom hooks including `useAuth` (exposes `isLoggedIn`, current user)
- `routeTree.gen.ts` — auto-generated by TanStack Router plugin; do not edit

### Data flow
Frontend (`TanStack Query` + generated client) → `GET /api/v1/...` → FastAPI route → service → repository → SQLModel/PostgreSQL

### Authentication
JWT tokens. The `/_layout` route group enforces auth client-side; the backend enforces it via `deps.get_current_user` / `deps.get_current_active_superuser`.

### Docker Compose files
- `compose.yml` — base config for all services
- `compose.override.yml` — development overrides (volume mounts, hot reload, local Traefik)
- `compose.traefik.yml` — production/staging Traefik config

## Key conventions

- Add new API endpoints by creating/editing a file in `backend/app/api/routes/`, then registering it in `backend/app/api/main.py`
- Add new DB tables/columns by editing `backend/app/core/models/`, then running an Alembic migration
- Add or modify soccer stats by following `docs/adding-stats.md` (and use `stat_helpers.py` for catalog/group migrations)
- After any backend model or route change that affects the OpenAPI schema, regenerate the frontend client
- Email templates are React components in `packages/react-email/emails/*.tsx`; edit them there, preview with `bun run dev` (port 3333) and export the compiled HTML to `backend/app/email-templates/` with `bun run export`
- API is versioned at `/api/v1`; the `private` router is for internal/test use and is excluded in non-local environments
