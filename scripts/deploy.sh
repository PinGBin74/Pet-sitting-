#!/bin/bash
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
[[ $# == 2 && $1 =~ ^sha-[0-9a-f]{7}$ && $2 =~ ^(true|false)$ ]] || exit 64
cd /etc/petsitting
exec 9>/run/petsitting-deploy.lock
flock -n 9 || exit 75
export IMAGE_TAG="$1"
compose() {
  docker compose --env-file stand.env -f compose.prod.yaml "$@"
}
image="ghcr.io/pingbin74/petsitting-booking:$1"
if ! docker image inspect "$image" >/dev/null 2>&1; then
  docker pull "$image"
fi
docker image inspect "$image" --format '{{range .Config.Env}}{{println .}}{{end}}' | grep -Fx "APP_VERSION=$1"
compose up -d --wait --wait-timeout 120 db broker cache
if [[ $2 == true ]]; then
  compose run --rm --no-deps migrate
fi
compose up -d --no-deps worker
compose up -d --wait --wait-timeout 90 --no-deps api
compose ps --status running --services | grep -Fx worker
curl -fsS --max-time 5 http://127.0.0.1:8080/version |
  python3 -c 'import json,sys; sys.exit(json.load(sys.stdin)["version"] != sys.argv[1])' "$1"
echo "Running $1"
