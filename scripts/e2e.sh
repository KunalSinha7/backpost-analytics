#! /usr/bin/env bash
# Run the Playwright suite in Docker. Extra args go to `playwright test`:
#   bash scripts/e2e.sh                     # whole suite
#   bash scripts/e2e.sh tests/admin.spec.ts
#
# If the dev stack is already up, run with --no-deps so Compose does not
# recreate db/backend underneath a `docker compose watch` session (#54).
# Otherwise let depends_on start the stack, as CI does.
set -euo pipefail
cd "$(dirname "$0")/.."

deps=()
if [ -n "$(docker compose ps -q --status running backend)" ]; then
    deps=(--no-deps)
    # `docker compose watch` rebuilds and restarts the backend when
    # backend/pyproject.toml changes. Starting mid-restart fails the first
    # specs with ECONNREFUSED, so wait for the container to be healthy.
    healthy=
    for _ in $(seq 1 60); do
        if [ "$(docker inspect -f '{{.State.Health.Status}}' \
            "$(docker compose ps -q backend)" 2>/dev/null)" = healthy ]; then
            healthy=1
            break
        fi
        sleep 2
    done
    if [ -z "$healthy" ]; then
        echo "e2e.sh: backend not healthy after 120s; see 'docker compose logs backend'" >&2
        exit 1
    fi
fi

# The dev stack serves the current SPA from the Vite `frontend` service; the
# copy baked into the backend image is only as fresh as its last build (#97).
# CI never starts `frontend`, so it keeps testing the built image on :8000.
if [ -n "$(docker compose ps -q --status running frontend)" ]; then
    deps+=(-e PLAYWRIGHT_BASE_URL=http://frontend:5173)
    ready=
    for _ in $(seq 1 30); do
        if curl -fsS -o /dev/null http://localhost:5173; then
            ready=1
            break
        fi
        sleep 2
    done
    if [ -z "$ready" ]; then
        echo "e2e.sh: frontend dev server not answering on :5173; see 'docker compose logs frontend'" >&2
        exit 1
    fi
fi

exec docker compose run --rm ${deps[@]+"${deps[@]}"} playwright bunx playwright test "$@"
