#!/usr/bin/env bash
# Detiene los contenedores. Los datos (volúmenes) se conservan.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh
require_docker
info "Deteniendo servicios (los datos se conservan)…"
docker compose stop || fail "no fue posible detener los servicios."
