#!/usr/bin/env bash
# Installed on the VPS as a forced SSH command for Didban's dedicated CI key.
set -euo pipefail
umask 077

base=/opt/didban-day0
project=didban-day0
repository=https://github.com/mohsentouiser83/didban-mali.git

# Approved 2026-12-25: skip backup and recovery rehearsal only for visual changes.
# Check the entire deployed-to-candidate diff, including pushes skipped by CI.
visual_only() {
  local old=$1
  git --git-dir="$base/repository.git" merge-base --is-ancestor "$old" "$sha" || return 1
  python3.11 - "$base/repository.git" "$old" "$sha" <<'PY'
import re
import subprocess
import sys

repo, old, new = sys.argv[1:]

def git(*args):
    return subprocess.check_output(["git", "--git-dir=" + repo, *args])

changes = git("diff", "--raw", "--no-renames", "-z", old, new).split(b"\0")
if len(changes) == 1:
    sys.exit(1)

# Only literal JSX attributes. Expressions, text, event handlers and other
# source changes must take the full deployment path.
classes = re.compile(rb'(?<=\s)className="[-a-zA-Z0-9_ :./%\[\]#]+?"')
for entry, path in zip(changes[::2], changes[1::2]):
    if not entry.startswith(b":100644 100644 ") or not entry.endswith(b" M"):
        sys.exit(1)
    if not path.startswith((b"apps/web/app/", b"apps/web/components/")):
        sys.exit(1)
    if path.endswith(b".css"):
        continue
    if not path.endswith(b".tsx"):
        sys.exit(1)
    before = git("show", old + ":" + path.decode())
    after = git("show", new + ":" + path.decode())
    if classes.sub(b'className=""', before) != classes.sub(b'className=""', after):
        sys.exit(1)
PY
}

if [[ ! ${SSH_ORIGINAL_COMMAND:-} =~ ^(plan|deploy)\ ([0-9a-f]{40})$ ]]; then
  echo 'Expected plan or deploy followed by a full Git commit SHA.' >&2
  exit 2
fi
operation=${BASH_REMATCH[1]}
sha=${BASH_REMATCH[2]}
exec 9>"$base/deploy.lock"
flock 9

if [[ ! -d "$base/repository.git" ]]; then
  git init --bare "$base/repository.git"
fi
git --git-dir="$base/repository.git" fetch --no-tags "$repository" +refs/heads/main:refs/heads/main
if [[ $(git --git-dir="$base/repository.git" rev-parse refs/heads/main) != "$sha" ]]; then
  if [[ "$operation" == plan ]]; then
    echo skip
    exit 0
  fi
  cat >/dev/null
  echo "Skipping $sha because a newer main commit is available."
  exit 0
fi

release="$base/releases/$sha"
api_sha=$sha
visual=false
if [[ -L "$base/current" ]]; then
  previous=$(readlink -f "$base/current")
  old=${previous##*/}
  if [[ "$previous" == "$release" && ! -e "$base/deploying" ]]; then
    if [[ "$operation" == plan ]]; then
      echo skip
      exit 0
    fi
    cat >/dev/null
    echo "$sha is already deployed."
    exit 0
  fi
  if [[ "$old" =~ ^[0-9a-f]{40}$ && "$previous" == "$base/releases/$old" &&
        ! -e "$base/deploying" && -f "$base/deployed-sha" &&
        $(<"$base/deployed-sha") == "$old" && -f "$previous/images.yml" ]]; then
    # Compare against the actual API image, which can predate the current web release.
    previous_api=$(sed -n 's/^    image: didban-day0-api://p' "$previous/images.yml" | sort -u)
    if [[ "$previous_api" =~ ^[0-9a-f]{40}$ ]] &&
        git --git-dir="$base/repository.git" merge-base --is-ancestor "$previous_api" "$sha" &&
        git --git-dir="$base/repository.git" diff --quiet "$previous_api" "$sha" -- \
          apps/api/didban apps/api/requirements.txt apps/api/Dockerfile \
          apps/web/app/fonts/iranyekanx docker-compose.yml .dockerignore .github/workflows/deploy.yml &&
        docker image inspect "didban-day0-api:$previous_api" >/dev/null; then
      api_sha=$previous_api
      if [[ "$operation" == deploy ]] && visual_only "$old"; then
        visual=true
      fi
    fi
  fi
fi
if [[ "$operation" == plan ]]; then
  if [[ "$api_sha" == "$sha" ]]; then echo full; else echo web; fi
  exit 0
fi

mkdir -p "$release"
git --git-dir="$base/repository.git" archive "$sha" | tar -xf - -C "$release"
ln -sfn "$base/.env" "$release/.env"
cat >"$release/images.yml" <<IMAGES
services:
  api:
    image: didban-day0-api:$api_sha
  migrate:
    image: didban-day0-api:$api_sha
  worker:
    image: didban-day0-api:$api_sha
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
docker image inspect "didban-day0-api:$api_sha" "didban-day0-web:$sha" >/dev/null

compose() {
  local directory=$1
  shift
  docker compose -p "$project" --env-file "$base/.env" \
    -f "$directory/docker-compose.yml" -f "$directory/images.yml" "$@"
}

docker network inspect didban-day0-ingress >/dev/null 2>&1 || docker network create didban-day0-ingress
compose "$release" config --quiet
check_web() {
  curl --fail --silent --show-error --retry 20 --retry-all-errors --retry-delay 3 \
    http://127.0.0.1:13000/ >/dev/null
}

full_deploy() {
  if [[ -L "$base/current" ]]; then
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
  check_web
  worker=$(compose "$release" ps -q worker)
  if [[ -z "$worker" || $(docker inspect --format '{{.State.Running}} {{.RestartCount}}' "$worker") != 'true 0' ]]; then
    echo 'The Didban worker failed to start cleanly.' >&2
    exit 1
  fi
}

if [[ "$visual" == true ]]; then
  echo "Visual changes only. Updating web against API $api_sha."
  curl --fail --silent --show-error http://127.0.0.1:18000/api/health/ready >/dev/null
  : > "$base/deploying"
  if ! compose "$release" up -d --no-build --no-deps web || ! check_web; then
    compose "$previous" up -d --no-build --no-deps web
    check_web
    rm -f "$base/deploying"
    exit 1
  fi
else
  : > "$base/deploying"
  full_deploy
fi
ln -sfn "$release" "$base/current"
printf '%s\n' "$sha" > "$base/deployed-sha"
rm -f "$base/deploying"
echo "Deployed $sha to $project."
