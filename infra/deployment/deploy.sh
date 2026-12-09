#!/usr/bin/env bash
# Deploy (or redeploy) Azra SolarOps on the pilot server (ADR 0021).
#
#   ./infra/deployment/deploy.sh            deploy the commit that is checked out
#
# Steps: build the new images while the site keeps running, back up the live database and
# files with the running version, start the new version (the API applies database migrations
# on start), wait until every service is healthy, then record the version for rollback.
set -euo pipefail

cd "$(dirname "$0")/../.."
ENV_FILE=.env.production
if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing $ENV_FILE. Copy infra/deployment/production.env.example and fill it in." >&2
  exit 1
fi

new_version=$(git rev-parse --short=12 HEAD)
current_version=$(cat .azra-version 2>/dev/null || true)

compose() {
  local version=$1
  shift
  AZRA_VERSION="$version" docker compose --env-file "$ENV_FILE" -f docker-compose.prod.yml "$@"
}

backup_dir=$(sed -n 's/^AZRA_BACKUP_DIR=//p' "$ENV_FILE")
backup_dir=${backup_dir:-./backups}
mkdir -p "$backup_dir"
# The app containers run as uid 10001 and write the backups there.
if [[ "$(stat -c %u "$backup_dir")" != "10001" ]]; then
  chown 10001 "$backup_dir" 2>/dev/null || sudo chown 10001 "$backup_dir"
fi

echo "==> Building version $new_version"
compose "$new_version" build api web

if [[ -n "$current_version" && "$current_version" != "$new_version" ]]; then
  echo "==> Backing up with the running version $current_version before migrating"
  compose "$current_version" run --rm --no-deps backup python -m azra_api.cli backup
fi

echo "==> Starting version $new_version"
compose "$new_version" up -d --remove-orphans --wait --wait-timeout 600

echo "==> Checking readiness (database, Redis and ClamAV answering)"
compose "$new_version" exec -T api python -c \
  "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready', timeout=5)"

if [[ -n "$current_version" && "$current_version" != "$new_version" ]]; then
  echo "$current_version" > .azra-version.previous
fi
echo "$new_version" > .azra-version
echo "==> Version $new_version is live. Roll back with: ./infra/deployment/rollback.sh"
