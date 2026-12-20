#!/usr/bin/env bash
# Installed on the VPS as a forced SSH command for Didban's dedicated CI key.
set -euo pipefail
umask 077

base=/opt/didban-day0
project=didban-day0
repository=https://github.com/mohsentouiser83/didban-mali.git

if [[ ! ${SSH_ORIGINAL_COMMAND:-} =~ ^deploy\ ([0-9a-f]{40})$ ]]; then
  echo 'Expected deploy followed by a full Git commit SHA.' >&2
  exit 2
fi
sha=${BASH_REMATCH[1]}
exec 9>"$base/deploy.lock"
flock 9

if [[ ! -d "$base/repository.git" ]]; then
  git init --bare "$base/repository.git"
fi
git --git-dir="$base/repository.git" fetch --no-tags "$repository" +refs/heads/main:refs/heads/main
if [[ $(git --git-dir="$base/repository.git" rev-parse refs/heads/main) != "$sha" ]]; then
  cat >/dev/null
  echo "Skipping $sha because a newer main commit is available."
  exit 0
fi

release="$base/releases/$sha"
mkdir -p "$release"
git --git-dir="$base/repository.git" archive "$sha" | tar -xf - -C "$release"
ln -sfn "$base/.env" "$release/.env"
cat >"$release/images.yml" <<IMAGES
services:
  api:
    image: didban-day0-api:$sha
  migrate:
    image: didban-day0-api:$sha
  worker:
    image: didban-day0-api:$sha
  web:
    image: didban-day0-web:$sha
    networks:
      default:
      public_ingress:
        aliases:
          - didban-day0-web
networks:
  public_ingress:
    name: didban-day0-ingress
    external: true
IMAGES

gzip -dc | docker load
docker image inspect "didban-day0-api:$sha" "didban-day0-web:$sha" >/dev/null

compose() {
  local directory=$1
  shift
  docker compose -p "$project" --env-file "$base/.env" \
    -f "$directory/docker-compose.yml" -f "$directory/images.yml" "$@"
}

docker network inspect didban-day0-ingress >/dev/null 2>&1 || docker network create didban-day0-ingress
compose "$release" config --quiet
if [[ -L "$base/current" ]]; then
  previous=$(readlink -f "$base/current")
  if [[ "$previous" == "$release" ]]; then
    echo "$sha is already deployed."
    exit 0
  fi
  backup="$base/backups/$(date -u +%Y%m%dT%H%M%SZ)-$sha"
  # Stop all application writers before saving a coordinated database and files snapshot.
  compose "$previous" stop web api worker
  if ! COMPOSE_FILE="$previous/docker-compose.yml:$previous/images.yml" \
    python3.11 "$previous/scripts/backup.py" --mode compose --project "$project" --output "$backup" --no-pause; then
    compose "$previous" up -d --no-build web api worker
    exit 1
  fi
  # Verify recoverability and the next migration against a separate database copy.
  rehearsal="$project-rehearsal-${sha:0:12}-$(date +%s)"
  if ! (
    export COMPOSE_FILE="$previous/docker-compose.yml:$previous/images.yml"
    python3.11 "$previous/scripts/restore.py" --mode compose --input "$backup" \
      --project "$rehearsal" --db-port 55443 || exit 1
    DIDBAN_DB_PORT=55443 DIDBAN_API_PORT=56443 DIDBAN_WEB_PORT=57443 \
      docker compose -p "$rehearsal" --env-file "$base/.env" \
      -f "$release/docker-compose.yml" -f "$release/images.yml" run --rm --no-deps migrate
  ); then
    echo "Recovery rehearsal failed. Backup retained at $backup." >&2
    compose "$previous" up -d --no-build web api worker
    exit 1
  fi
  DIDBAN_DB_PORT=55443 DIDBAN_API_PORT=56443 DIDBAN_WEB_PORT=57443 \
    docker compose -p "$rehearsal" --env-file "$base/.env" \
    -f "$previous/docker-compose.yml" -f "$previous/images.yml" down --volumes
fi

compose "$release" up -d --no-build --wait --wait-timeout 180 db
compose "$release" run --rm --no-deps -T migrate
compose "$release" up -d --no-build --no-deps api worker web
curl --fail --silent --show-error --retry 20 --retry-all-errors --retry-delay 3 \
  http://127.0.0.1:18000/api/health/ready >/dev/null
curl --fail --silent --show-error --retry 20 --retry-all-errors --retry-delay 3 \
  http://127.0.0.1:13000/ >/dev/null
worker=$(compose "$release" ps -q worker)
if [[ -z "$worker" || $(docker inspect --format '{{.State.Running}} {{.RestartCount}}' "$worker") != 'true 0' ]]; then
  echo 'The Didban worker failed to start cleanly.' >&2
  exit 1
fi
ln -sfn "$release" "$base/current"
printf '%s\n' "$sha" > "$base/deployed-sha"
echo "Deployed $sha to $project."
