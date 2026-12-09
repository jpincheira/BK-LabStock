#!/usr/bin/env bash
# Actualiza LabStock a una nueva versión sin perder datos ni la configuración institucional.
#   ./scripts/update.sh              descarga la versión nueva (git pull), respalda, reconstruye y verifica
#   ./scripts/update.sh --local      igual, pero usa los archivos ya copiados en esta carpeta (sin git)
#   ./scripts/update.sh --rollback   vuelve al código anterior a la última actualización
# Detalle paso a paso: docs/15_ACTUALIZACIONES.md
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh
MODE="${1:-}"
STATE="$LOG_DIR/update-previous.txt"

require_docker
require_env

current_version() {
  docker compose exec -T backend python -c "import urllib.request,json;print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/public-info/'))['version'])" 2>/dev/null || echo "desconocida"
}

if [ "$MODE" = "--rollback" ]; then
  [ -f "$STATE" ] || fail "no hay registro de una actualización anterior ($STATE)."
  PREV_COMMIT=$(sed -n 1p "$STATE"); PREV_BACKUP=$(sed -n 2p "$STATE")
  [ -d .git ] || fail "la reversión automática requiere una instalación con git. Copie los archivos de la versión anterior y ejecute ./scripts/update.sh --local"
  info "Se volverá al código $PREV_COMMIT."
  confirm "La reversión reconstruye la aplicación con la versión anterior." REVERTIR || fail "operación cancelada."
  git checkout --quiet "$PREV_COMMIT"
  docker compose build
  docker compose up -d
  if ! wait_backend 240; then
    warn "La versión anterior no arranca con la base de datos actual (migraciones de la versión nueva)."
    info "Restaure el respaldo previo a la actualización: ./scripts/restore.sh $PREV_BACKUP"
    exit 1
  fi
  info "Reversión completada (versión $(current_version)). Si los datos no son compatibles, restaure: ./scripts/restore.sh $PREV_BACKUP"
  exit 0
fi

pin_compose_project
info "Proyecto Docker: $COMPOSE_PROJECT_NAME (solo se actúa sobre este proyecto)"
docker volume inspect "${COMPOSE_PROJECT_NAME}_db_data" >/dev/null 2>&1 \
  || fail "no existe el volumen de datos ${COMPOSE_PROJECT_NAME}_db_data. Defina COMPOSE_PROJECT_NAME en .env con el nombre correcto antes de actualizar."
info "Versión instalada: $(current_version)"
if [ "$MODE" != "--local" ]; then
  [ -d .git ] || fail "esta carpeta no es un repositorio git. Copie la versión nueva sobre ella y ejecute: ./scripts/update.sh --local"
  [ -z "$(git status --porcelain --untracked-files=no)" ] || fail "hay archivos del programa modificados localmente (git status). Respáldelos o descártelos antes de actualizar."
  git fetch --quiet
  info "Cambios disponibles:"
  git log --oneline HEAD..@{u} | head -20
  [ -n "$(git log --oneline HEAD..@{u})" ] || { info "Ya tiene la versión más reciente."; exit 0; }
  info "Lea las notas de la versión (docs/CAMBIOS.md) antes de continuar."
fi
confirm "Se respaldarán los datos y se actualizará la aplicación." ACTUALIZAR || fail "operación cancelada."

info "1/6 Respaldo previo (verificado con SHA-256)…"
./scripts/backup.sh
BACKUP=$(ls -1t backups/*.dump | head -1)
docker compose exec -T backend sh -c "cd /backups && sha256sum -c $(basename "$BACKUP").sha256" >/dev/null \
  || fail "el respaldo previo no pudo verificarse; no se actualiza."
ok "respaldo: $BACKUP"
printf '%s\n%s\n' "$( [ -d .git ] && git rev-parse HEAD || echo local)" "$BACKUP" > "$STATE"

if [ "$MODE" != "--local" ]; then
  info "2/6 Descargando la versión nueva…"
  git pull --ff-only --quiet
fi
info "3/6 Construyendo imágenes…"
docker compose build --pull
info "4/6 Aplicando migraciones y reiniciando solo los servicios de LabStock…"
docker compose stop web worker backend
docker compose up -d db redis
docker compose run --rm --no-deps backend python manage.py migrate --noinput \
  || fail "las migraciones fallaron (no se borró ningún dato). Para volver atrás: ./scripts/update.sh --rollback y ./scripts/restore.sh $BACKUP"
docker compose up -d   # nunca «down --volumes»
info "5/6 Esperando al backend…"
if ! wait_backend 300; then
  warn "El backend no arrancó. Registros recientes:"
  docker compose logs --tail 30 backend
  fail "actualización fallida. Para volver atrás: ./scripts/update.sh --rollback (y si hace falta ./scripts/restore.sh $BACKUP)"
fi
info "6/6 Verificación…"
docker compose exec -T backend python manage.py check --deploy --fail-level ERROR >/dev/null 2>&1 && ok "configuración de Django válida"
docker compose exec -T backend python manage.py migrate --check >/dev/null && ok "migraciones aplicadas"
./scripts/healthcheck.sh || warn "el diagnóstico encontró problemas; revíselos."
info "Actualización completada. Versión instalada: $(current_version)"
