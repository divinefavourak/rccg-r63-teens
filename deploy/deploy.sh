#!/usr/bin/env bash
# Deploy whatever is on main: pull the code and the image, migrate, restart,
# check.
#
#   /srv/faithtribe/deploy/deploy.sh          # deploy if main has moved on
#   /srv/faithtribe/deploy/deploy.sh force    # rebuild and restart regardless
#
# GitHub Actions runs it on every merge that touches the backend
# (.github/workflows/deploy-api.yml), through an SSH key that can run this and
# nothing else, after it has built and pushed the image. Running it by hand on
# the server does the same thing, with the newest image GitHub has built.
# docs/ops/11-vps-deployment.md, "Deploying a change".
#
# Everything is inside main(), so bash has read the whole script before the
# `git merge` below can replace this file with a newer version. After the pull
# the script runs itself again, so a change to it takes effect in the same
# deploy rather than the next one.
set -euo pipefail

REPO=/srv/faithtribe
STATE=/var/lib/faithtribe/deployed   # the commit last deployed successfully
LOCK=/run/lock/faithtribe-deploy.lock

dc() { docker compose -f deploy/docker-compose.yml "$@"; }
say() { printf '\n==> %s\n' "$*"; }

main() {
  cd "$REPO"
  # Over SSH the key's forced command passes what the client asked for here.
  local mode="${1:-${SSH_ORIGINAL_COMMAND:-}}"
  case "$mode" in
    ''|force) ;;
    *) echo "deploy.sh: unknown argument '$mode' (expected nothing or 'force')" >&2; exit 2 ;;
  esac

  if [ -z "${DEPLOY_PULLED:-}" ]; then
    # One deploy at a time; a second one waits for the first.
    exec 9>"$LOCK"
    flock -w 900 9 || { echo "Another deploy has held the lock for 15 minutes." >&2; exit 1; }

    say "Pulling main"
    git fetch --quiet origin main
    # --ff-only: refuse rather than merge if anyone committed on the server.
    git merge --ff-only --quiet origin/main
    DEPLOY_PULLED=1 exec "$REPO/deploy/deploy.sh" "$mode"
  fi

  local head short last
  head=$(git rev-parse HEAD)
  short=$(git rev-parse --short HEAD)
  last=$(cat "$STATE" 2>/dev/null || true)

  if [ "$head" = "$last" ] && [ "$mode" != force ]; then
    say "Already running $short. Nothing to deploy (pass 'force' to redeploy)."
    exit 0
  fi
  echo "Deploying $short: $(git log -1 --format=%s)"

  # GitHub builds the image (deploy-api.yml); this server never does. Only the
  # app image is pulled: pulling postgres or caddy here could restart them for
  # a patch release nobody asked for.
  say "Pulling the API image"
  dc pull --quiet web

  # The `release` service (backend/release.sh: migrations and the post-deploy
  # commands) runs to the end first; web and worker wait for it. If it fails,
  # `up` stops before touching them and the old web keeps serving.
  say "Migrating and restarting"
  if ! dc up -d; then
    echo "up failed. release.sh said:" >&2
    dc logs --no-log-prefix --tail 40 release >&2 || true
    exit 1
  fi
  dc logs --no-log-prefix --tail 6 release

  # The Caddyfile is mounted on its own, so a new version needs Caddy
  # recreated. Its certificates live in a volume and are kept. --no-deps, or
  # Compose would walk caddy -> web -> release and run release.sh again.
  if [ -n "$last" ] && ! git diff --quiet "$last" "$head" -- deploy/Caddyfile; then
    say "Caddyfile changed: recreating caddy"
    dc up -d --no-deps --force-recreate caddy
  fi

  say "Waiting for web to report healthy"
  local web status=''
  web=$(dc ps -q web)
  for _ in $(seq 1 30); do
    status=$(docker inspect -f '{{.State.Health.Status}}' "$web" 2>/dev/null || echo missing)
    [ "$status" = healthy ] && break
    sleep 5
  done
  if [ "$status" != healthy ]; then
    echo "web is '$status' after 150 seconds. Last log lines:" >&2
    dc logs --tail 40 web >&2 || true
    exit 1
  fi
  if [ "$(docker inspect -f '{{.State.Running}}' "$(dc ps -q worker)")" != true ]; then
    echo "worker is not running. Last log lines:" >&2
    dc logs --tail 40 worker >&2 || true
    exit 1
  fi

  mkdir -p "$(dirname "$STATE")"
  echo "$head" > "$STATE"

  # Images left untagged by this build. Images in use are never removed.
  docker image prune -f > /dev/null

  say "Deployed $short"
  dc ps --format 'table {{.Service}}\t{{.Status}}'
  df -h / | awk 'NR==2 {print "Disk: " $5 " used"}'
}

main "$@"
