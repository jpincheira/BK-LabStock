#!/usr/bin/env bash
# Respaldo manual en ./backups: base de datos y adjuntos, verificado y con huella SHA-256.
# Es el mismo procedimiento del respaldo automático diario y queda registrado en la aplicación
# (Configuración → Respaldos). Requiere que la aplicación esté en ejecución.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh
require_docker
docker compose exec -T backend python manage.py backup || fail "el respaldo falló. ¿Está la aplicación en ejecución? (./scripts/start.sh)"
log "respaldo manual completado"
