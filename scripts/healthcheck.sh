#!/usr/bin/env bash
# Diagnóstico de LabStock: Docker, configuración, contenedores, acceso web, disco, respaldos y certificados.
# No modifica nada. Termina con código 0 si todo está bien y 1 si hay problemas.
#   ./scripts/healthcheck.sh
set -uo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh
PROBLEMS=0
bad() { echo "  [FALLA] $*"; log "FALLA $*"; PROBLEMS=$((PROBLEMS + 1)); }

info "== Docker"
require_docker
ok "Docker $(docker version --format '{{.Server.Version}}') y Compose $(docker compose version --short)"

info "== Configuración (.env)"
require_env
ok ".env presente con claves definidas"
[ "$(stat -c %a .env 2>/dev/null)" = "600" ] || warn ".env es legible por otros usuarios del servidor (sugerido: chmod 600 .env)"
SITE=$(env_get LABSTOCK_SITE); SITE=${SITE:-:80}
TLS=$(env_get LABSTOCK_TLS); TLS=${TLS:-off}
HTTP_PORT=$(env_get LABSTOCK_PORT); HTTP_PORT=${HTTP_PORT:-8080}
HTTPS_PORT=$(env_get LABSTOCK_HTTPS_PORT); HTTPS_PORT=${HTTPS_PORT:-8443}
USE_HTTPS=$(env_get USE_HTTPS)
case "$TLS" in
  off) [ "$USE_HTTPS" = "true" ] && bad "USE_HTTPS=true pero LABSTOCK_TLS=off: el navegador no guardará la sesión por HTTP." ;;
  internal|files)
    case "$SITE" in https://*) ;; *) bad "LABSTOCK_TLS=$TLS requiere LABSTOCK_SITE=https://<nombre>";; esac
    [ "$USE_HTTPS" = "true" ] || warn "con HTTPS conviene USE_HTTPS=true (cookies seguras)"
    if [ "$TLS" = "files" ]; then
      [ -f certs/cert.pem ] && [ -f certs/key.pem ] || bad "faltan certs/cert.pem o certs/key.pem"
    fi
    for h in $(echo "$SITE" | tr ',' ' '); do
      origin="${h}"; [ "$HTTPS_PORT" != "443" ] && origin="${h}:${HTTPS_PORT}"
      grep -E '^DJANGO_CSRF_TRUSTED_ORIGINS=' .env | grep -q "$origin" || bad "agregue $origin a DJANGO_CSRF_TRUSTED_ORIGINS en .env"
    done ;;
  *) bad "LABSTOCK_TLS debe ser off, internal o files (valor actual: $TLS)" ;;
esac
ok "modo de acceso: ${SITE} (certificados: ${TLS})"

info "== Contenedores"
for svc in db redis backend worker web; do
  id=$(docker compose ps -q "$svc" 2>/dev/null)
  if [ -z "$id" ]; then bad "$svc no existe (ejecute ./scripts/start.sh)"; continue; fi
  state=$(docker inspect --format '{{.State.Status}}' "$id")
  health=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}sin chequeo{{end}}' "$id")
  restarts=$(docker inspect --format '{{.RestartCount}}' "$id")
  if [ "$state" != "running" ] || [ "$health" = "unhealthy" ]; then
    bad "$svc: $state / $health (revise: docker compose logs --tail 50 $svc)"
  else
    ok "$svc: $state / $health${restarts:+, reinicios: $restarts}"
  fi
done

info "== Aplicación"
if docker compose exec -T backend python -c "import urllib.request,json;print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/public-info/'))['version'])" > /tmp/labstock-version 2>/dev/null; then
  ok "backend responde, versión $(cat /tmp/labstock-version)"
else
  bad "el backend no responde (docker compose logs --tail 50 backend)"
fi
if [ "$TLS" = "off" ]; then
  curl -sf --noproxy '*' -o /dev/null "http://127.0.0.1:${HTTP_PORT}/api/public-info/" && ok "acceso web http://<servidor>:${HTTP_PORT}" || bad "no responde http://127.0.0.1:${HTTP_PORT}"
else
  host=$(echo "$SITE" | cut -d, -f1 | sed 's#https://##; s#[/ ].*##')
  if curl -sf --noproxy '*' -o /dev/null --cacert <(docker compose exec -T web cat /data/caddy/pki/authorities/local/root.crt 2>/dev/null || cat certs/cert.pem) \
       --resolve "${host}:${HTTPS_PORT}:127.0.0.1" "https://${host}:${HTTPS_PORT}/api/public-info/"; then
    ok "acceso web https://${host}:${HTTPS_PORT} con certificado válido"
  else
    bad "no responde https://${host}:${HTTPS_PORT} con un certificado válido"
  fi
  if [ "$TLS" = "files" ] && command -v openssl >/dev/null; then
    end=$(openssl x509 -enddate -noout -in certs/cert.pem 2>/dev/null | cut -d= -f2)
    [ -n "$end" ] && { openssl x509 -checkend $((30*86400)) -noout -in certs/cert.pem >/dev/null && ok "certificado vigente hasta $end" || bad "el certificado vence pronto o venció: $end"; }
  fi
fi

info "== Base de datos"
size=$(docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select pg_size_pretty(pg_database_size(current_database()))"' 2>/dev/null)
[ -n "$size" ] && ok "tamaño de la base de datos: $size" || bad "no fue posible consultar PostgreSQL"

info "== Disco y respaldos"
free_kb=$(df -Pk . | awk 'NR==2{print $4}')
if [ "$free_kb" -lt $((2*1024*1024)) ]; then bad "queda poco espacio en disco: $((free_kb/1024)) MiB"; else ok "espacio libre: $((free_kb/1024/1024)) GiB"; fi
last=$(ls -1t backups/*.dump 2>/dev/null | head -1)
if [ -z "$last" ]; then
  warn "no hay respaldos en ./backups"
else
  age_h=$(( ( $(date +%s) - $(stat -c %Y "$last") ) / 3600 ))
  [ "$age_h" -le 26 ] && ok "último respaldo: $(basename "$last") (hace ${age_h} h)" || bad "el último respaldo tiene ${age_h} horas: $(basename "$last")"
fi

info "== Seguridad"
fails=$(docker compose exec -T backend python manage.py shell -c "
from datetime import timedelta; from django.utils import timezone; from apps.core.models import AuditLog
print(AuditLog.objects.filter(action__in=['login_failed','2fa_failed','login_blocked'], created_at__gte=timezone.now()-timedelta(days=1)).count())" 2>/dev/null | tail -1)
[ -n "$fails" ] && { [ "$fails" -gt 20 ] && warn "$fails intentos fallidos de acceso en 24 h (revise Auditoría)" || ok "$fails intentos fallidos de acceso en 24 h"; }

echo
if [ "$PROBLEMS" -eq 0 ]; then info "Diagnóstico: sin problemas."; else info "Diagnóstico: $PROBLEMS problema(s). Vea docs/16_RESOLUCION_DE_PROBLEMAS.md"; exit 1; fi
