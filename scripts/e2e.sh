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
    # `docker compose watch` rebuilds and restarts the backend whenever app
    # code under frontend/ or backend/ changes. Starting mid-restart fails the
    # first specs with ECONNREFUSED, so wait for the container to be healthy.
    for _ in $(seq 1 60); do
        [ "$(docker inspect -f '{{.State.Health.Status}}' \
            "$(docker compose ps -q backend)")" = healthy ] && break
        sleep 2
    done
fi

exec docker compose run --rm ${deps[@]+"${deps[@]}"} playwright bunx playwright test "$@"
