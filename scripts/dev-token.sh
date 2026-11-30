#! /usr/bin/env bash
# Print an access token for the first superuser, for curl-ing the local API:
#   TOKEN=$(bash scripts/dev-token.sh)
#   curl -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/soccer/matches/
set -euo pipefail

cd "$(dirname "$0")/.."
# .env is sourced as shell: quote values containing $ or spaces.
# shellcheck disable=SC1091
source .env

curl -fsS -X POST "${API_URL:-http://localhost:8000}/api/v1/login/access-token" \
    --data-urlencode "username=${FIRST_SUPERUSER}" \
    --data-urlencode "password=${FIRST_SUPERUSER_PASSWORD}" |
    python3 -c '
import json, sys
token = json.load(sys.stdin).get("access_token")
if not token:
    sys.exit("dev-token: login succeeded but returned no access_token")
print(token)'
