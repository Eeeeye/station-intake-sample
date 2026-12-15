#!/bin/sh
# Start an isolated demo and run the database integration suite plus the UI on it.
set -eu
cd "$(dirname "$0")"
export COMPOSE_PROJECT_NAME="intake-verify-$(date +%s)-$$" INTAKE_PORT=0
dc() { docker compose --profile checks "$@"; }
cleanup() { dc down -v >/dev/null; }
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
dc up --build --wait -d intake
dc exec -T intake python -m unittest discover -v
dc build browser
dc run --no-deps --rm -T browser
