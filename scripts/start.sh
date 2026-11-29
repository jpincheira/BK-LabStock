#!/usr/bin/env bash
# Inicia LabStock (Linux o WSL2). No borra datos.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh
require_docker
require_env
info "Iniciando servicios…"
docker compose up -d || fail "no fue posible iniciar los servicios (docker compose logs)."
docker compose ps
