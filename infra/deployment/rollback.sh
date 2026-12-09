#!/usr/bin/env bash
# Roll the pilot server back to the previous version (ADR 0021).
#
#   ./infra/deployment/rollback.sh            back to the version before the last deploy
#   ./infra/deployment/rollback.sh <version>  back to a specific earlier version (image tag)
#
# If the release being rolled back added database migrations, they are undone first with the
# newer image (only it knows how). Undoing a migration can drop data entered since the deploy
# in new columns or tables, so the script takes a backup first and asks for confirmation.
# If anything looks wrong, restore the pre-deploy backup instead (backup-and-restore.md).
set -euo pipefail

cd "$(dirname "$0")/../.."
ENV_FILE=.env.production
current_version=$(cat .azra-version)
target_version=${1:-$(cat .azra-version.previous 2>/dev/null || true)}
if [[ -z "$target_version" ]]; then
  echo "No previous version recorded; pass the version (image tag) to roll back to." >&2
  exit 1
fi
if [[ "$target_version" == "$current_version" ]]; then
  echo "Version $target_version is already live." >&2
  exit 1
fi
if ! docker image inspect "azra-solarops-api:$target_version" >/dev/null 2>&1; then
  echo "Image azra-solarops-api:$target_version is not on this server." >&2
  echo "Check out that commit and run deploy.sh instead." >&2
  exit 1
fi

compose() {
  local version=$1
  shift
  AZRA_VERSION="$version" docker compose --env-file "$ENV_FILE" -f docker-compose.prod.yml "$@"
}
heads() {
  compose "$1" run --rm --no-deps -T api alembic heads | awk '/\(head\)/ {print $1}'
}

echo "==> Backing up before rolling back from $current_version to $target_version"
compose "$current_version" run --rm --no-deps backup python -m azra_api.cli backup

target_head=$(heads "$target_version")
current_head=$(heads "$current_version")
if [[ "$target_head" != "$current_head" ]]; then
  echo "Version $current_version changed the database (migration $target_head -> $current_head)."
  echo "Undoing it may remove data entered since that deploy in the new columns or tables."
  if [[ "${AZRA_ROLLBACK_YES:-}" != "yes" ]]; then
    read -r -p "Type 'undo migrations' to continue: " answer
    [[ "$answer" == "undo migrations" ]] || { echo "Stopped; nothing changed."; exit 1; }
  fi
  compose "$current_version" stop api worker monitor backup
  compose "$current_version" run --rm --no-deps -T api alembic downgrade "$target_head"
fi

echo "==> Starting version $target_version"
compose "$target_version" up -d --remove-orphans --wait --wait-timeout 600
echo "$target_version" > .azra-version
echo "$current_version" > .azra-version.previous
echo "==> Version $target_version is live (rolled back from $current_version)."
