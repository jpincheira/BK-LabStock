# Funciones comunes de los scripts de LabStock (se cargan con «source»; no se ejecuta por sí solo).
# Cada script deja un registro en logs/scripts.log (fecha, script y mensaje) para diagnosticar errores.

LOG_DIR="logs"
mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/scripts.log"
SCRIPT_NAME="$(basename "$0")"

log()  { printf '%s [%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$SCRIPT_NAME" "$*" >> "$LOG_FILE"; }
info() { echo "$*"; log "INFO $*"; }
ok()   { echo "  [OK] $*"; log "OK $*"; }
warn() { echo "  [ADVERTENCIA] $*"; log "ADVERTENCIA $*"; }
fail() { echo "ERROR: $*" >&2; log "ERROR $*"; exit 1; }
trap 'rc=$?; [ $rc -ne 0 ] && log "terminó con código $rc"' EXIT

# Lee una variable de .env (sin ejecutar el archivo).
env_get() { [ -f .env ] && grep -E "^$1=" .env | tail -1 | cut -d= -f2- || true; }

require_docker() {
  command -v docker >/dev/null || fail "Docker no está instalado. Vea docs/03_INSTALACION_LINUX.md."
  docker compose version >/dev/null 2>&1 || fail "falta el complemento Docker Compose v2."
  docker info >/dev/null 2>&1 || fail "el servicio Docker no está en ejecución o su usuario no tiene permiso para usarlo (pruebe con sudo)."
  use_compose_project
}

# Proyecto de Docker Compose (1.5.0): se detecta el nombre que ya usa la instalación y todos los comandos
# «docker compose» actúan solo sobre él (nunca sobre otras aplicaciones).
use_compose_project() {
  [ -n "${COMPOSE_PROJECT_NAME:-}" ] && { export COMPOSE_PROJECT_NAME; return; }
  local p; p="$(env_get COMPOSE_PROJECT_NAME)"
  if [ -z "$p" ]; then
    local here; here="$(pwd -P)"
    p="$(docker ps -a --filter label=com.docker.compose.service=backend \
          --format '{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.project.working_dir"}}' 2>/dev/null \
          | awk -F'|' -v d="$here" '$2==d {print $1; exit}')"
  fi
  [ -n "$p" ] || p="$(basename "$(pwd -P)" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')"
  export COMPOSE_PROJECT_NAME="$p"
  log "Proyecto Docker Compose: $p"
}

pin_compose_project() {
  if [ -f .env ] && [ -z "$(env_get COMPOSE_PROJECT_NAME)" ]; then
    printf '\n# Proyecto Docker de esta instalación (detectado por los scripts 1.5.0; no lo cambie)\nCOMPOSE_PROJECT_NAME=%s\n' "$COMPOSE_PROJECT_NAME" >> .env
    log "COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME fijado en .env"
  fi
}

require_env() {
  [ -f .env ] || fail "no existe el archivo .env. Ejecute primero ./scripts/install.sh."
  local v
  for v in DJANGO_SECRET_KEY POSTGRES_PASSWORD; do
    [ -n "$(env_get $v)" ] || fail "la variable $v está vacía en .env."
  done
}

confirm() {  # confirm "texto" PALABRA  → exige escribir PALABRA (o LABSTOCK_ASSUME_YES=PALABRA)
  [ "${LABSTOCK_ASSUME_YES:-}" = "$2" ] && return 0
  local answer
  read -r -p "$1 Escriba $2 para continuar: " answer
  [ "$answer" = "$2" ]
}

# Espera a que el backend esté sano (chequeo de salud del contenedor). $1 = segundos máximos.
wait_backend() {
  local limit="${1:-240}" i state
  for i in $(seq 1 $((limit / 3))); do
    state=$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q backend 2>/dev/null)" 2>/dev/null || true)
    [ "$state" = "healthy" ] && return 0
    sleep 3
  done
  return 1
}
