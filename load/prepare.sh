#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
test "$COMPOSE_PROJECT_NAME" = guap-load
mkdir -p results
nproc
free -h
lscpu | grep 'Model name'
docker compose up -d --wait db kc1
docker compose stop kc1
docker compose exec -T db psql -U keycloak -d keycloak < load/seed.sql
docker compose up -d --wait --build
docker compose logs kc2 | grep 'Received new cluster view' | tail -1
docker compose ps
if ! python -u load/run.py smoke; then
  docker compose logs kc1 kc2 | grep -oE 'error="?[a-zA-Z_]+"?' | sort | uniq -c
  exit 1
fi
